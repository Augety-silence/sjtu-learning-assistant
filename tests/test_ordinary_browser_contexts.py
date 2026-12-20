"""真实普通发送边界与独立状态判定；合成传输不访问校园或用户账户。"""
from copy import deepcopy
import json

import pytest

from scripts import verify_ordinary_browser_contexts as verification


def state(*sites,windows=False):
    return dict(contexts=[dict(context=site,site=site,profile='default',phase='loaded',auth='signed_in',
        surface_mode='window' if windows and site in verification.TARGETS else 'embedded',
        placement='detached' if windows and site in verification.TARGETS else 'hidden',
        visibility='visible' if windows and site in verification.TARGETS else 'hidden') for site in sites])


class CLI:
    def __init__(self,*,unknown=False,changed=False):
        self.calls=[];self.unknown=unknown;self.changed=changed;self.sent=0
        self.session=dict(id='original-session',model='original-model',thinking_depth='original-depth',
            preset_id='original-preset',messages=[],traces=[],operation_receipts=[])
        self.tasks={}
    def __call__(self,action,root,**arguments):
        self.calls.append((action,deepcopy(arguments)))
        if action=='session':return deepcopy(self.session),dict(action=action)
        if action=='send':
            self.sent+=1
            if self.unknown:raise verification.Incomplete('synthetic-unknown')
            identity='task-'+str(self.sent)
            self.session['messages'].append(dict(role='user',content=arguments['content']))
            runs=[dict(tool_name='campus_web_open',status='ok',result_summary=dict(site=site,status='opening'))
                for site in verification.TARGETS]
            self.tasks[identity]=dict(id='trace-'+identity,status='completed',tool_runs=runs)
            return dict(task_id=identity),dict(operation='assistant_chat_stream_start')
        assert action=='status'
        identity=arguments['task_id'];trace=self.tasks[identity]
        if trace not in self.session['traces']:self.session['traces'].append(trace)
        if self.changed:self.session['model']='changed-model'
        return dict(task=dict(id=identity,status='completed',result=dict(chat_result=dict(trace=trace))),
            events=[dict(kind='chat_binding',payload=dict(session_id='original-session'))]),dict(action=action)


def runner(tmp_path,cli=None,statuses=None):
    calls=[];values=iter(statuses or [])
    def status():calls.append('status');return deepcopy(next(values))
    return verification.BrowserContextsSuite(tmp_path/'profile','original-session',tmp_path/'evidence',
        cli=cli or CLI(),status_reader=status,poll_interval=.01),calls


def test_default_prepare_makes_no_application_or_browser_request(tmp_path):
    cli=CLI();suite,calls=runner(tmp_path,cli)
    plan=suite.prepare_browser()
    assert cli.calls==calls==[]
    assert plan['status']=='prepared_not_executed' and not plan['business_write_executed']
    assert [turn['content'] for turn in plan['cases'][0]['turns']]==list(verification.WORDS)


def test_original_words_and_configuration_are_used_and_three_contexts_independently_verified(tmp_path):
    cli=CLI();suite,calls=runner(tmp_path,cli,[state('library_seat'),
        state('library_seat',*verification.TARGETS),state('library_seat',*verification.TARGETS,windows=True)])
    report=suite.run_browser()
    assert report['status']=='three_contexts_evidence_ready'
    sent=[args for action,args in cli.calls if action=='send']
    assert [args['content'] for args in sent]==list(verification.WORDS)
    assert all(set(args)=={'content','request_id'} for args in sent)
    assert calls==['status']*3 and report['three_contexts_verified'] and not report['native_gui_verified']
    assert not report['library_bookings_requested'] and report['operation_receipts']==[]
    assert report['mechanical']['saved_configuration_unchanged']
    assert len(report['tasks'])==2 and len(report['tool_runs'])==4
    assert json.loads((suite.root/'browser-after_windows.json').read_text())['arguments']=={}


def test_missing_library_can_only_prove_two_target_windows(tmp_path):
    suite,_=runner(tmp_path,statuses=[state(),state(*verification.TARGETS),state(*verification.TARGETS,windows=True)])
    report=suite.run_browser()
    assert report['status']=='two_windows_evidence_ready_library_not_verified'
    assert report['two_windows_verified'] and not report['three_contexts_verified']
    assert report['library_verification']=='not_verified'


@pytest.mark.parametrize('change',[dict(phase='failed'),dict(surface_mode='embedded'),dict(visibility='hidden'),dict(placement='hidden')])
def test_model_success_cannot_replace_actual_window_metadata(tmp_path,change):
    final=state('library_seat',*verification.TARGETS,windows=True);final['contexts'][-1].update(change)
    suite,_=runner(tmp_path,statuses=[state('library_seat'),state('library_seat',*verification.TARGETS),final])
    report=suite.run_browser()
    assert report['mechanical']['status']=='evidence_ready' and report['status']=='needs_review'
    assert not report['two_windows_verified']


def test_library_context_loss_is_not_reported_as_three_business_success(tmp_path):
    suite,_=runner(tmp_path,statuses=[state('library_seat'),state('library_seat',*verification.TARGETS),state(*verification.TARGETS,windows=True)])
    report=suite.run_browser()
    assert report['two_windows_verified'] and report['status']=='needs_review' and not report['three_contexts_verified']


@pytest.mark.parametrize('tool',['campus_library_query','propose_campus_web_action','propose_campus_survey_save'])
def test_prohibited_actual_tools_are_reported_and_cannot_pass(tmp_path,tool):
    class ForbiddenCLI(CLI):
        def __call__(self,action,root,**arguments):
            result,metadata=super().__call__(action,root,**arguments)
            if action=='send':
                self.tasks[result['task_id']]['tool_runs'].append(dict(tool_name=tool,status='ok',result_summary={}))
            return result,metadata
    suite,_=runner(tmp_path,ForbiddenCLI(),[state('library_seat'),
        state('library_seat',*verification.TARGETS),state('library_seat',*verification.TARGETS,windows=True)])
    report=suite.run_browser()
    assert report['status']=='needs_review' and report['prohibited_tools']==[tool,tool]
    assert report['library_bookings_requested']==('library' in tool)


def test_unknown_send_is_never_resent_and_status_only_reads_original_session(tmp_path):
    cli=CLI(unknown=True);suite,_=runner(tmp_path,cli,[state('library_seat'),state('library_seat')])
    assert suite.run_browser()['status']=='needs_review' and cli.sent==1
    resumed,_=runner(tmp_path,cli,[state('library_seat')])
    assert resumed.run_browser(status_only=True)['status']=='needs_review' and cli.sent==1
    assert (resumed.root/'unknown-send-session.json').is_file()
    assert all(action in {'session','send'} for action,args in cli.calls)


def test_foreign_configuration_stops_before_second_message(tmp_path):
    cli=CLI(changed=True);suite,_=runner(tmp_path,cli,[state(),state()])
    assert suite.run_browser()['status']=='needs_review' and cli.sent==1
    assert '模型或预设已变化' in json.loads((suite.root/'browser-report.json').read_text())['incomplete']


def test_empty_status_action_sends_no_messages_and_queries_no_browser(tmp_path):
    cli=CLI();suite,calls=runner(tmp_path,cli)
    assert suite.run_browser(status_only=True)['status']=='not_executed'
    assert cli.calls==calls==[]


def test_duplicate_or_wrong_account_contexts_cannot_satisfy_window_proof():
    before=state('library_seat');pages=state('library_seat',*verification.TARGETS)
    final=state('library_seat',*verification.TARGETS,windows=True)
    final['contexts'].append(deepcopy(final['contexts'][-1]))
    assert not verification.verify_contexts(before,pages,final)['two_windows_verified']
    final=state('library_seat',*verification.TARGETS,windows=True);final['contexts'][-1]['profile']='secondary'
    assert not verification.verify_contexts(before,pages,final)['two_windows_verified']
