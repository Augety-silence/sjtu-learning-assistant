import pytest

from sjtu_learning_assistant.campus_facilities import FacilityRequestGate, rate_limited
from sjtu_learning_assistant.campus_web import CampusWebError


def test_persistent_cooldown_retry_after_growth_and_account_isolation(tmp_path):
    now=[1000.0];gate=FacilityRequestGate(tmp_path,clock=lambda:now[0])
    assert gate.penalize('default','library_seat',90)==90
    restarted=FacilityRequestGate(tmp_path,clock=lambda:now[0])
    with pytest.raises(CampusWebError) as error:
        with restarted.enter('default','library_seat'):pytest.fail('cooldown bypassed')
    assert error.value.category=='rate_limited' and error.value.retry_after_seconds==90
    with restarted.enter('secondary','library_seat'):pass
    with restarted.enter('default','meeting'):pass
    now[0]+=90
    assert restarted.penalize('default','library_seat')==120
    now[0]+=120;restarted.succeeded('default','library_seat')
    assert restarted.penalize('default','library_seat')==60


def test_cross_instance_lease_and_minimum_interval_do_not_block(tmp_path):
    now=[1000.0];first=FacilityRequestGate(tmp_path,clock=lambda:now[0]);second=FacilityRequestGate(tmp_path,clock=lambda:now[0])
    with first.enter('default','library_seat',interval=30):
        with pytest.raises(CampusWebError) as error:
            with second.enter('default','library_seat'):pytest.fail('overlap')
        assert error.value.category=='conflict'
    with second.enter('default','library_seat',respect_interval=False):pass
    with pytest.raises(CampusWebError):
        with first.enter('default','library_seat'):pytest.fail('write cleared read pacing')
    now[0]+=30
    with first.enter('default','library_seat'):pass


@pytest.mark.parametrize('body', [{'code':-1,'message':'请求频繁,请稍后再试'}, {'code':429},
    {'code':500,'msg':'操作过于频繁'}, {'code':500,'message':'Too many requests'}])
def test_only_explicit_server_limit_is_classified(body):assert rate_limited(body)


@pytest.mark.parametrize('body',[{'code':0,'message':'请求频繁'}, {'code':500,'message':'时间冲突'}, None])
def test_other_business_rejections_are_not_limits(body):assert not rate_limited(body)
