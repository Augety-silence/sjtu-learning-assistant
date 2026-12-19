import asyncio,json,threading,urllib.error,urllib.request
from unittest.mock import patch
import pytest
from mcp.shared.auth import OAuthToken
from sjtu_learning_assistant.mcp_oauth import KeychainStorage,LoopbackCallback,OAuthError,CALLBACK_URI,provider_for,save_binding

class Backend:
    def __init__(self):self.values={}
    def get_password(self,service,account):return self.values.get((service,account))
    def set_password(self,service,account,value):self.values[(service,account)]=value

def test_tokens_are_bound_to_resource_and_cancelled_write_is_rejected(tmp_path):
    backend=Backend(); cancel=threading.Event()
    one=KeychainStorage(tmp_path/'mcp.json','https://a.example/mcp',backend,cancelled=cancel)
    two=KeychainStorage(tmp_path/'mcp.json','https://b.example/mcp',backend)
    token=OAuthToken(access_token='fixture-access',token_type='Bearer',expires_in=3600,refresh_token='fixture-refresh')
    asyncio.run(one.set_tokens(token)); assert asyncio.run(one.get_tokens()).access_token=='fixture-access'
    assert asyncio.run(two.get_tokens()) is None
    cancel.set()
    with pytest.raises(OAuthError):asyncio.run(one.set_tokens(token))
    assert list(tmp_path.iterdir())==[]

def test_loopback_rejects_wrong_state_and_returns_only_matching_code():
    callback=LoopbackCallback(threading.Event(),timeout=2)
    try:
        callback.expected_state='fixture-state'
        with pytest.raises(urllib.error.HTTPError) as error:urllib.request.urlopen(CALLBACK_URI+'?code=fixture&state=wrong')
        assert error.value.code==400 and callback.result is None
        with urllib.request.urlopen(CALLBACK_URI+'?code=fixture&state=fixture-state') as response:assert response.status==200
        assert asyncio.run(callback.callback())==('fixture','fixture-state')
    finally:callback.close()

def test_loopback_cancellation_and_https_redirect_requirement():
    cancel=threading.Event(); callback=LoopbackCallback(cancel,timeout=2)
    try:
        with pytest.raises(OAuthError):asyncio.run(callback.redirect('http://evil.example/authorize?state=x'))
        cancel.set()
        with pytest.raises(OAuthError):asyncio.run(callback.callback())
    finally:callback.close()

def test_sdk_provider_is_enabled_only_for_bound_endpoint(tmp_path):
    path=tmp_path/'mcp.json'
    assert provider_for(path,'https://a.example/mcp') is None
    save_binding(path,'service','https://a.example/mcp')
    with patch('sjtu_learning_assistant.unified_keychain.unified_backend',return_value=Backend()):provider=provider_for(path,'https://a.example/mcp')
    assert provider.context.server_url=='https://a.example/mcp'
    assert provider.context.client_metadata.token_endpoint_auth_method=='none'
    assert provider.context.client_metadata.redirect_uris[0].unicode_string()==CALLBACK_URI

@pytest.mark.parametrize('auth_method',['none','client_secret_post'])
def test_sdk_authorization_code_pkce_and_registered_client(tmp_path,auth_method):
    import base64,hashlib,httpx
    from urllib.parse import parse_qs
    from mcp.client.auth import OAuthClientProvider
    from mcp.shared.auth import OAuthClientMetadata,OAuthClientInformationFull
    storage=KeychainStorage(tmp_path/'mcp.json','https://resource.example/mcp',Backend())
    metadata=OAuthClientMetadata(client_name='Fixture',redirect_uris=[CALLBACK_URI],grant_types=['authorization_code','refresh_token'],response_types=['code'],token_endpoint_auth_method=auth_method)
    observed={}
    async def redirect(url):
        observed['authorization']=parse_qs(urlparse_for_test(url).query)
    async def callback():return 'fixture-code',observed['authorization']['state'][0]
    provider=OAuthClientProvider('https://resource.example/mcp',metadata,storage,redirect,callback)
    def respond(request):
        path=request.url.path
        if path=='/mcp':
            if request.headers.get('Authorization')=='Bearer fixture-access':return httpx.Response(200,json={'ok':True})
            return httpx.Response(401,headers={'WWW-Authenticate':'Bearer resource_metadata="https://resource.example/.well-known/oauth-protected-resource/mcp"'})
        if path.startswith('/.well-known/oauth-protected-resource'):
            return httpx.Response(200,json={'resource':'https://resource.example/mcp','authorization_servers':['https://issuer.example'],'scopes_supported':['read']})
        if path.startswith('/.well-known/oauth-authorization-server'):
            return httpx.Response(200,json={'issuer':'https://issuer.example','authorization_endpoint':'https://issuer.example/authorize','token_endpoint':'https://issuer.example/token','registration_endpoint':'https://issuer.example/register','response_types_supported':['code'],'grant_types_supported':['authorization_code','refresh_token'],'code_challenge_methods_supported':['S256'],'token_endpoint_auth_methods_supported':['none','client_secret_post']})
        if path=='/register':
            observed['registered']=True
            return httpx.Response(201,json={**metadata.model_dump(mode='json'),'client_id':'fixture-client'})
        if path=='/token':
            body=parse_qs(request.content.decode());observed['token']=body
            verifier=body['code_verifier'][0]
            expected=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
            assert observed['authorization']['code_challenge']==[expected]
            assert observed['authorization']['code_challenge_method']==['S256']
            assert body['code']==['fixture-code'] and body['resource']==['https://resource.example/mcp']
            if auth_method=='client_secret_post':assert body['client_secret']==['fixture-secret']
            return httpx.Response(200,json={'access_token':'fixture-access','token_type':'Bearer','expires_in':3600,'refresh_token':'fixture-refresh'})
        return httpx.Response(404)
    async def run():
        if auth_method!='none':await storage.set_client_info(OAuthClientInformationFull(**metadata.model_dump(),client_id='fixture-client',client_secret='fixture-secret'))
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond),auth=provider) as client:
            response=await client.get('https://resource.example/mcp');assert response.status_code==200
        assert (await storage.get_tokens()).access_token=='fixture-access'
    asyncio.run(run())
    assert observed.get('registered',False)==(auth_method=='none')

def urlparse_for_test(value):
    from urllib.parse import urlparse
    return urlparse(value)
