import io
import pytest
from openpyxl import load_workbook,Workbook
from sjtu_learning_assistant.office_documents import generate_office
from sjtu_learning_assistant.office_preview import office_preview
from sjtu_learning_assistant.office_integrity import OfficeDocumentError
from sjtu_learning_assistant.spreadsheet_preview import display_value,PreviewCalculator


def financial_spec():
    return {'title':'财务模型','sheets':[
        {'name':'假设','style':'financial','rows':[[None,'假设','2025'],[None,'增长率',{'value':.15,'role':'assumption','number_format':'percent'}]]},
        {'name':'损益表','style':'financial','row_roles':['header','data','data','total','note'],
         'rows':[[None,'科目',2024,'2025'],[None,{'value':'收入','indent':1},{'value':100,'role':'historical'},120],
                 [None,'费用',-30,0],[None,'合计',{'formula':'=SUM(C2:C3)'},{'formula':'=SUM(D2:D3)'}],
                 [None,{'value':'YoY辅助说明','role':'note'},{'formula':"='假设'!C2"}, {'value':1.5,'number_format':'multiple'}]]}]}


def test_financial_workbook_has_semantic_formatting_and_audit_layout():
    payload,_=generate_office('xlsx',financial_spec());book=load_workbook(io.BytesIO(payload))
    sheet=book['损益表'];assumptions=book['假设']
    assert sheet.sheet_view.showGridLines is False and sheet.freeze_panes=='C2'
    assert sheet.column_dimensions['A'].width==3
    assert sheet.column_dimensions['C'].width==sheet.column_dimensions['D'].width==13
    assert sheet['C1'].number_format=='0' and sheet['C1'].font.color.rgb[-6:]=='24282D'
    assert sheet['B1'].fill.fgColor.rgb[-6:]=='F1F3F5'
    assert sheet['C2'].font.color.rgb[-6:]=='000000' and sheet['D2'].font.color.rgb[-6:]=='0000FF'
    assert sheet['C4'].font.color.rgb[-6:]=='000000' and sheet['C5'].font.color.rgb[-6:]=='008000'
    assert assumptions['C2'].fill.fgColor.rgb[-6:]=='FFF2CC'
    assert sheet['B5'].font.italic and sheet['B5'].font.color.rgb[-6:]=='6B7280'
    assert sheet['B2'].alignment.indent==1
    assert sheet['B4'].font.bold and sheet['C4'].border.top.style=='double'
    assert sheet['C3'].number_format=='#,##0;(#,##0);"-"'
    assert sheet['D5'].number_format=='0.0"x";(0.0"x");"-"'
    assert sheet['B2'].font.name=='微软雅黑' and sheet['D2'].font.name=='Arial'
    assert sheet['B2'].fill.patternType is None and sheet['B3'].fill.patternType is None
    book.close()


@pytest.mark.parametrize('value,fmt,expected',[(-123,'#,##0;(#,##0);"-"','(123)'),(0,'#,##0;(#,##0);"-"','-'),(1.5,'0.0"x";(0.0"x");"-"','1.5x'),(-1.5,'0.0"x";(0.0"x");"-"','(1.5x)'),(.15,'0.0%;(0.0%);"-"','15.0%')])
def test_preview_formats_financial_numbers(value,fmt,expected):assert display_value(value,fmt)==expected


def test_preview_keeps_formula_original_and_displays_verified_simple_result():
    payload,_=generate_office('xlsx',financial_spec());preview=office_preview(payload,'财务.xlsx')
    sheet=preview['sheets'][1]
    assert sheet['rows'][3][2]=='=SUM(C2:C3)'
    assert sheet['cells'][3][2]['display']=='70' and sheet['cells'][3][2]['formula']=='=SUM(C2:C3)'
    assert sheet['cells'][4][2]['display']=='0.15' and sheet['cells'][4][2]['style']['color']=='#008000'
    assert sheet['cells'][2][2]['display']=='(30)' and sheet['cells'][2][3]['display']=='-'
    assert sheet['cells'][4][3]['display']=='1.5x'
    assert sheet['frozen_columns']==2 and sheet['frozen_rows']==1
    assert sheet['column_widths'][0]==3


def test_chart_preview_uses_original_values_and_labels():
    doc={'title':'学习统计','sheets':[{'name':'统计','rows':[['科目','时数'],['建模',3],['优化',5],['合计',{'formula':'=SUM(B2:B3)'}]],'charts':[{'type':'bar','title':'学习时数'}]}]}
    payload,_=generate_office('xlsx',doc);sheet=office_preview(payload,'学习.xlsx')['sheets'][0]
    assert sheet['charts'][0]['labels']==['建模','优化']
    assert sheet['charts'][0]['series'][0]['values']==[3,5]
    assert sheet['cells'][3][1]['display']=='8'


@pytest.mark.parametrize('formula',['=IF(1,2,3)','=1/0','=SUM(A1:A2)'])
def test_unsupported_errors_and_cycles_are_not_fabricated(formula):
    book=Workbook();sheet=book.active;sheet['A1']=formula
    calc=PreviewCalculator(book)
    assert calc.value(sheet.title,'A1') is None
    sheet['B1']='=SUM(A1)'
    assert calc.value(sheet.title,'B1') is None
    book.close()


def test_financial_requires_margin_column_without_silently_rebasing_formulas():
    spec=financial_spec();spec['sheets'][0]['rows'][0][0]='错误'
    with pytest.raises(OfficeDocumentError,match='空白A列'):generate_office('xlsx',spec)


def test_cross_sheet_reference_must_exist_and_external_workbook_is_rejected():
    for formula in ["='不存在'!C2","='[外部.xlsx]Sheet1'!C2"]:
        spec=financial_spec();spec['sheets'][1]['rows'][4][2]={'formula':formula}
        with pytest.raises(OfficeDocumentError):generate_office('xlsx',spec)


def test_formula_colors_use_real_references_even_in_headers():
    doc={'title':'样式','sheets':[{'name':'数据','rows':[['数值'],[5]]},
        {'name':'结果','rows':[[{'formula':'=SUM(1,2)'},{'formula':"='数据'!A2"},{'formula':'=IF(1,"!","")'}]],'auto_filter':False}]}
    payload,_=generate_office('xlsx',doc);book=load_workbook(io.BytesIO(payload))
    assert [book['结果'].cell(1,i).font.color.rgb[-6:] for i in (1,2,3)]==['000000','008000','000000']
    book.close()


def test_bad_financial_document_can_be_corrected_without_mode_or_overwriting(tmp_path):
    from sqlalchemy import create_engine
    from sjtu_learning_assistant.ai_workspace import AIWorkspace,AIFileChangeStore
    from sjtu_learning_assistant.agent_runtime.tools import ReadOnlyToolRegistry,AgentToolError
    root=tmp_path/'workspace';root.mkdir();engine=create_engine('sqlite://')
    registry=ReadOnlyToolRegistry(engine,workspace=AIWorkspace(root,changes_dir=tmp_path/'changes'))
    args={'path':'金融.xlsx','document':{**financial_spec(),'style':'financial'}}
    try:
        with pytest.raises(AgentToolError) as err:registry.execute('propose_office_document',args,('propose_office_document',))
        assert err.value.retryable and 'document' in str(err.value) and 'sheets' in str(err.value)
        args['document']=financial_spec()
        result=registry.execute('propose_office_document',args,('propose_office_document',)).result
        assert result['mode']=='create' and not (root/'金融.xlsx').exists()
        AIFileChangeStore(tmp_path/'changes').apply(result['change_id'],current_root=str(root))
        before=(root/'金融.xlsx').read_bytes()
        with pytest.raises(AgentToolError) as conflict:registry.execute('propose_office_document',args,('propose_office_document',))
        assert not conflict.value.retryable and (root/'金融.xlsx').read_bytes()==before
        args['path']='其它.xlsx';args['mode']='wrong'
        with pytest.raises(AgentToolError) as invalid:registry.execute('propose_office_document',args,('propose_office_document',))
        assert invalid.value.retryable and 'mode' in str(invalid.value)
    finally:engine.dispose()
