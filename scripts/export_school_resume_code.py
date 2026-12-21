from pathlib import Path
import argparse,base64,difflib,gzip,hashlib,json,subprocess
parser=argparse.ArgumentParser()
parser.add_argument('--candidate',type=Path,required=True)
a=parser.parse_args()
project=Path(__file__).resolve().parents[1]
files=('dashboard-web/src/components/ASRSettingsPanel.tsx', 'dashboard-web/src/components/RecordingASRPanel.tsx', 'dashboard-web/src/lib/types.ts', 'dashboard-web/src/test/ASRSettingsPanel.test.tsx', 'dashboard-web/src/test/RecordingASRSchoolProvider.test.tsx', 'desktop_app.py', 'scripts/complete_automatic_content.py', 'scripts/install_school_resume_candidate_macos.py', 'scripts/prepare_school_resume_candidate_macos.py', 'scripts/verify_school_recording_session_macos.py', 'sjtu_learning_assistant/compiled_knowledge.py', 'sjtu_learning_assistant/course_markdown_sync.py', 'sjtu_learning_assistant/current_term_markdown.py', 'sjtu_learning_assistant/current_term_md_conversion.py', 'sjtu_learning_assistant/dashboard_service.py', 'sjtu_learning_assistant/knowledge_wiki.py', 'sjtu_learning_assistant/recording_asr_service.py', 'sjtu_learning_assistant/recording_audio.py', 'sjtu_learning_assistant/sjtu_transcription.py', 'sjtu_learning_assistant/system_config_changes.py', 'sjtu_learning_assistant/transcript_service.py', 'tests/test_additional_foundation_text.py', 'tests/test_automatic_content_drain.py', 'tests/test_current_term_bootstrap_validation.py', 'tests/test_current_term_conversion_compatibility.py', 'tests/test_current_term_local_foundation.py', 'tests/test_current_term_markdown.py', 'tests/test_desktop_app.py', 'tests/test_lesson_notes_bridge.py', 'tests/test_lesson_notes_recovery.py', 'tests/test_markdown_bootstrap.py', 'tests/test_recording_asr_app_resume.py', 'tests/test_recording_asr_course_scope.py', 'tests/test_recording_asr_integration.py', 'tests/test_recording_asr_scan_stop.py', 'tests/test_recording_asr_school_resume.py', 'tests/test_recording_asr_wiki.py', 'tests/test_recording_audio_restart.py', 'tests/test_school_recording_backend.py', 'tests/test_speech_config_reporting.py', 'tests/test_wiki_cache_compatibility.py', 'tests/test_wiki_single_cancellation.py')
snapshot=a.candidate/'source'
extras=('scripts/verify_school_recording_session_macos.py','scripts/install_school_resume_candidate_macos.py')
contents=dict()
for file in files:
    root=project if file in extras else snapshot
    contents[file]=(root/file).read_text()
patch=''
for file,new in contents.items():
    r=subprocess.run(('git','show','abf9646:'+file),cwd=project,capture_output=True,text=True)
    old=r.stdout if r.returncode==0 else ''
    patch+=''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='a/'+file if old else '/dev/null',tofile='b/'+file))
contents['CHANGES.patch']=patch
raw=json.dumps(contents,ensure_ascii=False).encode()
payload=base64.b64encode(gzip.compress(raw)).decode()
output=project/'evidence/school-recording-20261220/code-artifact.b64'
output.write_text(payload)
print(json.dumps(dict(length=len(payload),files=len(contents),sha256=hashlib.sha256(raw).hexdigest())))
