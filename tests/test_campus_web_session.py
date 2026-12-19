import json
import os
import stat
import pytest
from cryptography.fernet import Fernet
from sjtu_learning_assistant.campus_web_session import CampusSessionCache,merge_saved_sso_rows,saved_sso_rows


def row(**changes):
    return {'name':'SESSION','domain':'.sjtu.edu.cn','path':'/','value':'synthetic-session-only','secure':True,'http_only':True,'expires':None,**changes}


def test_session_cookie_restarts_with_single_authorization_and_private_ciphertext(tmp_path):
    key=Fernet.generate_key();calls=[];clock=[10000.0]
    def provider(account):calls.append(account);return key
    first=CampusSessionCache(tmp_path,'default',key_provider=provider,clock=lambda:clock[0])
    assert first.save([row()]);assert first.save([row()]);assert len(calls)==1
    assert b'synthetic-session-only' not in first.path.read_bytes()
    if os.name == 'posix': assert stat.S_IMODE(first.path.stat().st_mode)==0o600
    if os.name == 'posix': assert stat.S_IMODE(first.path.parent.stat().st_mode)==0o700
    second=CampusSessionCache(tmp_path,'default',key_provider=provider,clock=lambda:clock[0])
    restored=second.load();assert restored[0]['value']=='synthetic-session-only'
    assert restored[0]['http_only'] and restored[0]['secure'] and restored[0]['expires'] is None
    assert 'synthetic-session-only' not in json.dumps(second.status())
    assert second.save([row()]);assert len(calls)==2


def test_expiry_not_renewed_by_repeated_checkpoints(tmp_path):
    clock=[10000.0];cache=CampusSessionCache(tmp_path,'default',key_provider=lambda _:Fernet.generate_key(),clock=lambda:clock[0])
    assert cache.save([row(),row(name='EXPIRED',expires=9999),row(name='OUTSIDE',domain='evil.example')])
    assert len(cache.rows)==1
    clock[0]+=86000;assert cache.save([row()]);assert cache.rows[0]['captured_at']==10000.0
    clock[0]+=500;assert cache.save([row()]);assert cache.rows==[]


def test_profile_and_root_cache_keys_are_separate(tmp_path):
    key=Fernet.generate_key()
    a=CampusSessionCache(tmp_path,'default',key_provider=lambda _:key)
    b=CampusSessionCache(tmp_path,'secondary',key_provider=lambda _:key)
    assert a.save([row()]) and b.load()==[]
    b.path.write_bytes(a.path.read_bytes());os.chmod(b.path,0o600)
    assert b.load()==[] and b.state=='unavailable'
    assert CampusSessionCache(tmp_path/'other','default').identity!=a.identity


def test_denied_authorization_does_not_repeat_and_explicit_retry_recovers(tmp_path):
    calls=[]
    def denied(account):calls.append(account);raise RuntimeError('synthetic-private-error')
    cache=CampusSessionCache(tmp_path,'default',key_provider=denied)
    assert not cache.save([row()]);assert not cache.save([row()]);assert len(calls)==1
    assert 'synthetic-private-error' not in json.dumps(cache.status())
    cache.key_provider=lambda _:Fernet.generate_key();cache.retry();assert cache.save([row()])


def test_clear_prevents_late_save_and_snapshot_survives_failed_decryption(tmp_path):
    key=Fernet.generate_key();cache=CampusSessionCache(tmp_path,'default',key_provider=lambda _:key)
    assert cache.save([row()]);generation=cache.generation
    original=cache.path.read_bytes();other=CampusSessionCache(tmp_path,'default',key_provider=lambda _:Fernet.generate_key())
    assert other.load()==[] and cache.path.read_bytes()==original
    cache.clear();assert not cache.path.exists();assert not cache.save([row()],generation=generation)
    assert cache.load()==[]


def test_final_checkpoint_invalidates_older_pending_writes(tmp_path):
    key=Fernet.generate_key();cache=CampusSessionCache(tmp_path,'default',key_provider=lambda _:key)
    old=cache.generation;cache.invalidate_pending();assert cache.save([row(value='synthetic-fresh')],generation=cache.generation)
    assert not cache.save([row()],generation=old)
    assert cache.rows[0]['value']=='synthetic-fresh'


def test_symlink_directory_cannot_redirect_cache(tmp_path):
    external=tmp_path/'outside';external.mkdir()
    (tmp_path/'campus-web-sessions').symlink_to(external,target_is_directory=True)
    cache=CampusSessionCache(tmp_path,'default',key_provider=lambda _:Fernet.generate_key())
    assert not cache.save([row()]) and list(external.iterdir())==[]


def test_explicit_local_poc_uses_private_key_without_keychain(tmp_path):
    (tmp_path/'campus-web-local-test.json').write_text(json.dumps({'session_cache':'local_test','web_access':'full'}))
    first=CampusSessionCache(tmp_path,'default');assert first.save([row()])
    second=CampusSessionCache(tmp_path,'default');assert second.load()[0]['value']=='synthetic-session-only'
    assert second.status()['key_storage']=='local_test_file'
    key=first.path.with_suffix('.key')
    if os.name == 'posix': assert stat.S_IMODE(key.stat().st_mode)==0o600


def test_local_poc_does_not_expire_valid_session_on_client_timer(tmp_path):
    (tmp_path/'campus-web-local-test.json').write_text(json.dumps({'session_cache':'local_test','web_access':'full'}))
    clock=[10000.0]
    first=CampusSessionCache(tmp_path,'default',clock=lambda:clock[0])
    assert first.save([row(),row(name='SHORT',expires=clock[0]+60)])
    clock[0]+=2*86400
    restarted=CampusSessionCache(tmp_path,'default',clock=lambda:clock[0])
    assert [r['name'] for r in restarted.load()]==['SESSION']
    assert restarted.status()['maximum_age_hours'] is None


def test_saved_sso_is_never_read_for_secondary_profile(tmp_path):
    assert saved_sso_rows(tmp_path,'secondary',0,service_factory=lambda _:pytest.fail('read shared account'))==[]


def test_conflicting_default_browser_drops_old_business_tokens_before_restoration():
    saved=[row(name='JAAuthCookie',domain='jaccount.sjtu.edu.cn',value='synthetic-current')]
    cached=[row(name='USER_TOKEN',domain='libseat.sjtu.edu.cn'),row(name='JAAuthCookie',domain='jaccount.sjtu.edu.cn',value='synthetic-old')]
    restored,replace=merge_saved_sso_rows(cached,[],saved)
    assert replace and restored==saved
    cached=cached[:1]
    restored,replace=merge_saved_sso_rows(cached,[row(name='JAAuthCookie',domain='.jaccount.sjtu.edu.cn',value='synthetic-old')],saved)
    assert replace and restored==saved


def test_same_default_sso_keeps_existing_business_session():
    saved=[row(name='JAAuthCookie',domain='jaccount.sjtu.edu.cn',value='synthetic-current')]
    cached=[row(name='USER_TOKEN',domain='libseat.sjtu.edu.cn')]
    restored,replace=merge_saved_sso_rows(cached,saved,saved)
    assert not replace and len(restored)==2


def test_official_library_sso_script_contract():
    import subprocess,shutil
    from pathlib import Path
    node=shutil.which('node')
    if not node:pytest.skip('Node unavailable')
    result=subprocess.run([node,str(Path(__file__).with_name('campus_library_sso_test.mjs'))],capture_output=True,text=True,timeout=10)
    assert result.returncode==0,result.stdout+result.stderr


def test_mac_identity_restore_clears_old_storage_before_setting_shared_cookie(tmp_path,monkeypatch):
    import ast
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import Mock
    from sjtu_learning_assistant import campus_web_session
    tree=ast.parse((Path(__file__).resolve().parents[1]/'sjtu_learning_assistant/campus_web_macos.py').read_text())
    cls=next(node for node in tree.body if isinstance(node,ast.ClassDef) and node.name=='CampusBrowser')
    method=next(node for node in cls.body if isinstance(node,ast.FunctionDef) and node.name=='restore_session')
    saved=[row(name='JAAuthCookie',domain='jaccount.sjtu.edu.cn',value='synthetic-current')]
    monkeypatch.setattr(campus_web_session,'saved_sso_rows',lambda *args:saved)
    events=[]
    foundation=SimpleNamespace(NSDate=SimpleNamespace(dateWithTimeIntervalSince1970_=lambda x:x),NSHTTPCookie=SimpleNamespace(cookieWithProperties_=lambda props:props))
    for name in ['Domain','Path','Name','Value','Secure','Expires']:setattr(foundation,'NSHTTPCookie'+name,name)
    old=[row(name='JAAuthCookie',domain='jaccount.sjtu.edu.cn',value='synthetic-old')]
    jar=SimpleNamespace(getAllCookies_=lambda completed:completed(old),
        setCookie_completionHandler_=lambda cookie,completed:(events.append(('set',cookie['Name'])),completed()))
    store=SimpleNamespace(httpCookieStore=lambda:jar,removeDataOfTypes_modifiedSince_completionHandler_=lambda kinds,since,completed:(events.append(('clear',None)),completed()))
    cache=SimpleNamespace(load=lambda:old+[row(name='USER_TOKEN',domain='pan.sjtu.edu.cn')],invalidate_pending=Mock())
    owner=SimpleNamespace(session_generation=0,campus_login_generation=0,session_cache=cache,profile='default',support_root=tmp_path,
        stopping=False,clearing=False,store=store,cookie_rows=lambda cookies:cookies,session_pending_site='library_seat',
        open_site=lambda site:events.append(('open',site)),checkpoint_session=lambda:None)
    namespace=dict(__name__='sjtu_learning_assistant.campus_web_macos_test',__package__='sjtu_learning_assistant',
        threading=SimpleNamespace(Thread=lambda target,**kwargs:SimpleNamespace(start=target)),Foundation=foundation,
        WebKit=SimpleNamespace(WKWebsiteDataStore=SimpleNamespace(allWebsiteDataTypes=lambda:set())),AppHelper=SimpleNamespace(callAfter=lambda fn,*args:fn(*args)))
    exec(compile(ast.Module(body=[method],type_ignores=[]),'<native-mac-session-restore>','exec'),namespace)
    namespace['restore_session'](owner)
    assert events==[('clear',None),('set','JAAuthCookie'),('open','library_seat')]
    assert owner.session_ready and cache.invalidate_pending.call_count==1
