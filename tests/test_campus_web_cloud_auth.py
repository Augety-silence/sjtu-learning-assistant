import io
import json
import threading
import time
from pathlib import Path
from sjtu_learning_assistant.campus_web_cloud_auth import CloudWebBinding
from sjtu_learning_assistant.campus_web import CampusWebService

def wait_for(binding,state):
    end=time.monotonic()+2
    while time.monotonic()<end:
        if binding.status()['status']==state:return
        time.sleep(.01)
    raise AssertionError('连接状态没有更新')

def test_validate_then_save_without_public_secret():
    writes=[];checks=[]
    binding=CloudWebBinding(writes.append,validator=lambda token:checks.append(token) or True)
    binding.submit('default','synthetic-user-token');wait_for(binding,'connected')
    assert writes==checks==['synthetic-user-token']
    assert 'synthetic-user-token' not in json.dumps(binding.status())
    binding.submit('default','synthetic-user-token');assert len(writes)==1
    binding.close()

def test_secondary_and_invalid_validation_never_overwrite():
    writes=[];binding=CloudWebBinding(writes.append,validator=lambda token:False)
    binding.submit('secondary','synthetic-user-token');assert binding.status()['status']=='waiting_login'
    binding.submit('default',None);assert not writes
    binding.submit('default','synthetic-user-token');wait_for(binding,'failed');assert not writes
    binding.close()

def test_close_during_validation_prevents_late_save():
    ready=threading.Event();release=threading.Event();writes=[]
    def validate(token):ready.set();release.wait(2);return True
    binding=CloudWebBinding(writes.append,validator=validate)
    binding.submit('default','synthetic-user-token');assert ready.wait(2)
    binding.close();release.set();time.sleep(.03);assert not writes

def test_private_credential_event_not_returned_by_status(tmp_path):
    writes=[];service=CampusWebService(tmp_path,supported=True,cloud_token_handler=writes.append)
    service.cloud_binding.validator=lambda token:True
    class Process:
        stdout=io.StringIO(json.dumps({'type':'cloud_token','credential':'synthetic-private-token'})+'\n')
        def poll(self):return None
    process=Process();service.processes['default']=process;service.states['default']={'phase':'loaded','site':'drive','host':'pan.sjtu.edu.cn'}
    service._read_events('default',process);wait_for(service.cloud_binding,'connected')
    assert writes==['synthetic-private-token'] and 'synthetic-private-token' not in json.dumps(service.status())
    service.cloud_binding.close()
