import io
from dataclasses import replace
from pathlib import Path
import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sjtu_learning_assistant.office_documents import generate_office
from sjtu_learning_assistant.office_integrity import OfficeDocumentError, validate_office, edit_office_xml, inspect_office
from sjtu_learning_assistant.office_workspace import propose_office, office_change_payload
from sjtu_learning_assistant.office_preview import office_preview
from sjtu_learning_assistant.ai_workspace import AIWorkspace, AIFileChangeStore
from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry


def spec():
    return {'title':'学习统计','sheets':[{'name':'进度','rows':[['科目','时数','日期'],['建模',3,{'date':'2026-12-05'}],['优化',5,None],['合计',{'formula':'=SUM(B2:B3)'},True]],'charts':[{'type':'bar','category_column':1,'value_columns':[2],'end_row':3}]}, {'name':'说明','rows':[['原文'],['=HYPERLINK("https://example.com")'],['<img src=x onerror=evil()>']]}]}


def test_editable_spreadsheet_types_formula_chart_and_preview():
    data,checked=generate_office('xlsx',spec())
    book=load_workbook(io.BytesIO(data))
    assert checked['unit_count']==2 and checked['formula_count']==1
    sheet=book['进度'];assert sheet['B2'].value==3 and sheet['B4'].data_type=='f'
    assert sheet['C2'].number_format=='yyyy-mm-dd' and sheet['C4'].value is True
    assert sheet.freeze_panes=='B2' and sheet.auto_filter.ref=='A1:C4' and len(sheet._charts)==1
    assert book['说明']['A2'].data_type=='s'
    preview=office_preview(data,'统计.xlsx')
    assert preview['kind']=='spreadsheet' and preview['sheets'][0]['rows'][3][1]=='=SUM(B2:B3)'
    assert 'onerror' in preview['sheets'][1]['rows'][2][0]
    book.close()


@pytest.mark.parametrize('formula',['=WEBSERVICE("https://evil")','=HYPERLINK("https://evil","x")',"='[evil.xlsx]Sheet1'!A1","=cmd|' /C calc'!A1",'=SUM(Sheet2!B2:B4)','=INDIRECT("A1")','=SUM(B2:B3'])
def test_external_or_unsupported_formulas_rejected(formula):
    with pytest.raises(OfficeDocumentError):generate_office('xlsx',{'title':'拒绝','sheets':[{'name':'测试','rows':[[{'formula':formula}]]}]})


@pytest.mark.parametrize('sheets',[[{'name':'同名','rows':[['a']]},{'name':'同名','rows':[['b']]}],[{'name':'bad/name','rows':[['x']]}],[{'name':'a','rows':[[float('nan')]]}],[{'name':'a','rows':[[{'date':'not-date'}]]}],[{'name':'a','rows':[['头','数'],['甲',{'formula':'=1+2'}]],'charts':[{'type':'bar'}]}]])
def test_invalid_specs_fail_without_file(sheets):
    with pytest.raises(OfficeDocumentError):generate_office('xlsx',{'title':'拒绝','sheets':sheets})


def test_workspace_xlsx_pending_apply_preview_edit_backup_conflict(tmp_path):
    root=tmp_path/'out';root.mkdir();workspace=AIWorkspace(root,changes_dir=tmp_path/'changes');store=AIFileChangeStore(workspace.changes_dir)
    change=propose_office(workspace,'统计.xlsx',mode='create',document=spec())
    assert not (root/'统计.xlsx').exists()
    target,data,_=office_change_payload(store,change['change_id'],current_root=str(root))
    assert office_preview(data,target.path.name)['kind']=='spreadsheet'
    assert store.apply(change['change_id'],current_root=str(root))['status']=='applied'
    part='xl/worksheets/sheet1.xml';xml=inspect_office(data,'xlsx',part)['xml'].replace('建模','数学')
    edit=propose_office(workspace,'统计.xlsx',mode='edit_xml',xml_edits=[{'part':part,'xml':xml}])
    assert store.apply(edit['change_id'],current_root=str(root))['status']=='applied'
    assert (workspace.changes_dir/'backups'/edit['change_id']/'统计.xlsx').read_bytes()==data
    other=propose_office(workspace,'冲突.xlsx',mode='create',document=spec())
    (root/'冲突.xlsx').write_bytes(b'user-file')
    assert store.apply(other['change_id'],current_root=str(root))['status']=='conflict'
    assert (root/'冲突.xlsx').read_bytes()==b'user-file'


def test_agent_really_calls_xlsx_generator_with_lazy_workspace(tmp_path):
    root=tmp_path/'out';root.mkdir();factory_calls=[]
    def factory():
        factory_calls.append(True)
        return AIWorkspace(root,changes_dir=tmp_path/'changes')
    engine=create_engine('sqlite://')
    registry=ReadOnlyToolRegistry(engine,office_workspace_factory=factory)
    preset=replace(PresetLoader().get('general'),allowed_tools=('propose_office_document',))
    from tests.test_agent_runtime import ScriptedClient
    import json
    client=ScriptedClient([{'role':'assistant','content':'生成文件。','tool_calls':[{'id':'office1','type':'function','function':{'name':'propose_office_document','arguments':json.dumps({'path':'统计.xlsx','mode':'create','document':spec()})}}]}, {'role':'assistant','content':'文件已生成，可预览并确认保存。'}])
    result=AgentLoop(client,registry,preset,max_steps=3).run([{'role':'user','content':'生成一个统计Excel'}],user_text='生成一个统计Excel',max_tokens=2000,temperature=.2)
    assert len(factory_calls)==1
    assert result.tool_runs[0]['status']=='ok'
    ident=result.tool_runs[0]['result_summary']['change_id']
    assert AIFileChangeStore(tmp_path/'changes').apply(ident,current_root=str(root))['status']=='applied'
    assert validate_office((root/'统计.xlsx').read_bytes(),'xlsx')['unit_count']==2
    engine.dispose()


def test_no_tool_refusal_is_repaired_and_prior_mcp_chat_does_not_hide_office(tmp_path):
    import json
    from tests.test_agent_runtime import ScriptedClient
    root=tmp_path/'out';root.mkdir();workspace=AIWorkspace(root,changes_dir=tmp_path/'changes')
    engine=create_engine('sqlite://')
    registry=ReadOnlyToolRegistry(engine,workspace=workspace)
    # Model initially repeats the bad case; the next request must require actual file output.
    client=ScriptedClient([{'content':'我无法生成Excel文件，请自行运行代码。','tool_calls':[]},
        {'content':'','tool_calls':[{'id':'xlsx','type':'function','function':{'name':'propose_office_document','arguments':json.dumps({'path':'统计.xlsx','mode':'create','document':spec()})}}]},
        {'content':'已生成可预览的文件，等待确认保存。','tool_calls':[]}])
    result=AgentLoop(client,registry,replace(PresetLoader().get('general'),allowed_tools=('propose_office_document',)),max_steps=4).run(
        [{'role':'user','content':'之前保存腾讯文档MCP配置'},{'role':'assistant','content':'配置成功。'},{'role':'user','content':'现在生成Excel统计文件'}],user_text='现在生成Excel统计文件',max_tokens=2000,temperature=0)
    assert result.status=='completed' and any(r['tool_name']=='propose_office_document' and r['status']=='ok' for r in result.tool_runs)
    assert '无法生成' not in result.content
    engine.dispose()


def test_default_output_workspace_is_created_once_and_unavailable_selection_is_preserved(tmp_path, monkeypatch):
    from sjtu_learning_assistant.dashboard_service import DashboardService
    from sjtu_learning_assistant.ai_workspace import AIWorkspaceError
    monkeypatch.setattr(Path,'home',lambda:tmp_path)
    service=object.__new__(DashboardService)
    service.ai_workspace_config_path=tmp_path/'settings'/'workspace.json'
    service.ai_changes_dir=tmp_path/'state'/'changes'
    service.archive_root=tmp_path/'archive'
    workspace=service._ensure_office_workspace()
    assert workspace.root==tmp_path/'Documents'/'SJTU Learning Assistant'/'AI Outputs'
    assert service._ensure_office_workspace().root==workspace.root
    workspace.root.rmdir()
    before=service.ai_workspace_config_path.read_bytes()
    with pytest.raises(AIWorkspaceError,match='未更改'):service._ensure_office_workspace()
    assert service.ai_workspace_config_path.read_bytes()==before


def test_save_as_exports_verified_pending_bytes_without_changing_proposal(tmp_path):
    from sjtu_learning_assistant.dashboard_service import DashboardService, DashboardError
    root=tmp_path/'workspace';root.mkdir()
    dest=tmp_path/'exports';dest.mkdir()
    service=object.__new__(DashboardService)
    service.ai_workspace_config_path=tmp_path/'config'/'workspace.json'
    service.ai_changes_dir=tmp_path/'state'/'changes'
    service.archive_root=tmp_path/'archive'
    service.ai_workspace_set(str(root))
    change=propose_office(service._ai_workspace(),'统计.xlsx',mode='create',document=spec())
    result=service.ai_file_change_export(change['change_id'],str(dest/'另存统计.xlsx'))
    assert result['status']=='exported'
    assert validate_office((dest/'另存统计.xlsx').read_bytes(),'xlsx')['sha256']==change['artifact']['sha256']
    assert service.ai_file_change_get(change['change_id'])['status']=='pending'
    assert not (root/'统计.xlsx').exists()
    with pytest.raises(DashboardError):service.ai_file_change_export(change['change_id'],str(dest/'错误.docx'))
    assert not (dest/'错误.docx').exists()


def test_implicit_chart_range_stops_before_sum_formula():
    source=spec(); source['sheets'][0]['charts']=[{'type':'bar'}]
    payload,_=generate_office('xlsx',source)
    book=load_workbook(io.BytesIO(payload));sheet=book['进度']
    assert sheet['B4'].value=='=SUM(B2:B3)'
    series=sheet._charts[0].series[0]
    assert series.val.numRef.f=="'进度'!$B$2:$B$3"
    assert series.cat.numRef.f=="'进度'!$A$2:$A$3"
    book.close()


@pytest.mark.parametrize('chart,field',[({'category_column':'A'},'category_column'),({'category_column':0},'category_column'),({'value_columns':2},'value_columns'),({'value_columns':['B']},'value_columns'),({'value_columns':[0]},'value_columns'),({'start_row':0},'start_row'),({'end_row':'3'},'end_row'),({'type':'pie','value_columns':[2,3]},'饼图'),({'end_row':4},'B4')])
def test_chart_error_identifies_field_without_silently_changing_explicit_range(chart,field):
    source=spec();source['sheets'][0]['charts']=[{'type':'bar',**chart}]
    with pytest.raises(OfficeDocumentError,match=field):generate_office('xlsx',source)


@pytest.mark.parametrize('header,start,expected',[(True,3,"'数据'!$B$3"),(False,1,"'数据'!$B$1:$B$2")])
def test_chart_subrange_and_headerless_series(header,start,expected):
    rows=[['科目','时数'],['建模',3],['优化',5]] if header else [['建模',3],['优化',5]]
    payload,_=generate_office('xlsx',{'title':'图表','sheets':[{'name':'数据','header':header,'rows':rows,'charts':[{'type':'bar','start_row':start}]}]})
    book=load_workbook(io.BytesIO(payload));series=book['数据']._charts[0].series[0]
    assert series.val.numRef.f==expected
    if header:assert series.tx.v=='时数'
    book.close()


def test_agent_corrects_chart_parameters_and_keeps_formula_and_chart(tmp_path):
    from tests.test_agent_runtime import ScriptedClient
    import json
    root=tmp_path/'out';root.mkdir();engine=create_engine('sqlite://')
    registry=ReadOnlyToolRegistry(engine,workspace=AIWorkspace(root,changes_dir=tmp_path/'changes'))
    bad=spec();bad['sheets'][0]['charts'][0]['value_columns']=['B']
    def call(ident,document):return {'content':'','tool_calls':[{'id':ident,'type':'function','function':{'name':'propose_office_document','arguments':json.dumps({'path':'统计.xlsx','mode':'create','document':document})}}]}
    client=ScriptedClient([call('bad',bad),call('corrected',spec()),{'content':'已生成可预览文件，等待确认保存。','tool_calls':[]}])
    result=AgentLoop(client,registry,replace(PresetLoader().get('general'),allowed_tools=('propose_office_document',)),max_steps=4).run([{'role':'user','content':'生成统计.xlsx，含合计公式和柱状图'}],user_text='生成统计.xlsx，含合计公式和柱状图',max_tokens=2000,temperature=0)
    assert [r['status'] for r in result.tool_runs]==['rejected','ok']
    assert result.tool_runs[0]['result_summary']['retryable'] is True
    assert 'value_columns' in result.tool_runs[0]['result_summary']['error']
    ident=result.tool_runs[1]['result_summary']['change_id'];store=AIFileChangeStore(tmp_path/'changes')
    store.apply(ident,current_root=str(root));book=load_workbook(root/'统计.xlsx')
    assert len(book['进度']._charts)==1 and book['进度']['B4'].data_type=='f'
    book.close();engine.dispose()


def test_workspace_conflicts_remain_nonretryable(tmp_path):
    from sjtu_learning_assistant.agent_runtime.tools import AgentToolError
    root=tmp_path/'out';root.mkdir();(root/'统计.xlsx').write_bytes(b'original')
    engine=create_engine('sqlite://');registry=ReadOnlyToolRegistry(engine,workspace=AIWorkspace(root,changes_dir=tmp_path/'changes'))
    with pytest.raises(AgentToolError) as error:registry.execute('propose_office_document',{'path':'统计.xlsx','mode':'create','document':spec()},('propose_office_document',))
    assert error.value.retryable is False and (root/'统计.xlsx').read_bytes()==b'original'
    engine.dispose()


def test_office_reference_files_are_available_without_extra_skill_entry(tmp_path):
    from sjtu_learning_assistant.skill_packages import SkillPackages
    packages=SkillPackages(tmp_path/'skills.json',Path(__file__).resolve().parents[1])
    assert len([s for s in packages.list() if s['source']=='builtin'])==5
    engine=create_engine('sqlite://');registry=ReadOnlyToolRegistry(engine,skill_packages=packages)
    result=registry.execute('read_skill_file',{'skill_id':'builtin-file-assistant','path':'references/xlsx.md'},('read_skill_file',)).result
    assert 'value_columns' in result['text'] and 'end_row' in result['text']
    packages.update('builtin-file-assistant',enabled=False)
    registry=ReadOnlyToolRegistry(engine,skill_packages=packages)
    assert 'read_skill_file' not in registry.names
    engine.dispose()
