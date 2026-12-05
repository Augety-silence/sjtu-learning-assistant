"""本机工作表样式：金融语义、数字格式、紧凑排版，无斑马纹。"""
from __future__ import annotations
import re
from copy import copy
from .office_integrity import OfficeDocumentError

ROLES={'input','historical','assumption','note'}
FORMATS={
    'integer':'#,##0;(#,##0);"-"',
    'decimal':'#,##0.0;(#,##0.0);"-"',
    'percent':'0.0%;(0.0%);"-"',
    'multiple':'0.0"x";(0.0"x");"-"',
    'calculation':'#,##0.########;(#,##0.########);"-"',
}


def cell_options(raw):
    from openpyxl.styles import Alignment,Font,PatternFill
    value=raw if not isinstance(raw,dict) else raw.get('value',raw.get('formula',raw.get('date')))
    options=raw if isinstance(raw,dict) else {}
    role=options.get('role','input')
    if role not in ROLES:raise OfficeDocumentError('Excel cell.role 须为 input、historical、assumption 或 note。')
    indent=options.get('indent',0);bold=options.get('bold',False)
    if type(indent) is not int or not 0<=indent<=8 or type(bold) is not bool:
        raise OfficeDocumentError('Excel indent 须为0–8整数，bold须为布尔值。')
    numeric=type(value) in (int,float)
    formula=isinstance(raw,dict) and 'formula' in raw
    cross=False
    if formula:
        from openpyxl.formula import Tokenizer
        cross=any(t.type=='OPERAND' and t.subtype=='RANGE' and '!' in t.value for t in Tokenizer(value).items)
    color='008000' if cross else '000000' if formula or role=='historical' else '6B7280' if role=='note' else '0000FF' if numeric else '24282D'
    font='微软雅黑' if isinstance(value,str) and re.search(r'[\u4e00-\u9fff]',value) and not formula else 'Arial'
    return Font(name=font,size=11,color=color,bold=bold,italic=role=='note'),Alignment(horizontal='right' if numeric or formula else 'left',vertical='center',indent=indent),PatternFill('solid',fgColor='FFF2CC') if role=='assumption' else PatternFill()


def number_format(value,requested):
    if requested=='0.0x':requested='multiple'
    if requested in FORMATS:return FORMATS[requested]
    if requested:return requested
    if type(value) in (int,float):return FORMATS['integer'] if float(value).is_integer() else FORMATS['decimal']
    return None


def apply_sheet_style(sheet,spec,rows,width):
    from openpyxl.styles import Font,PatternFill,Border,Side
    style=spec.get('style','clean')
    if style not in {'clean','financial'}:raise OfficeDocumentError('Excel style 须为 clean 或 financial。')
    if style=='financial' and (width<2 or any(row[0] is not None and row[0]!='' for row in rows)):
        raise OfficeDocumentError('financial样式须预留空白A列：rows每行首项使用null，科目从B列开始；相应公式与图表引用使用实际列号。')
    sheet.sheet_view.showGridLines=False
    roles=spec.get('row_roles',[])
    if type(roles) is not list or len(roles)>len(rows) or any(v not in {'data','header','section','subtotal','total','note'} for v in roles):
        raise OfficeDocumentError('row_roles 须为 data/header/section/subtotal/total/note 的逐行数组。')
    for index,row in enumerate(rows,1):
        label=next((v for v in row if isinstance(v,str) and v.strip()),'')
        inferred='total' if re.fullmatch(r'合计|总计|总额|Total|Grand Total',label,re.I) else 'subtotal' if re.fullmatch(r'.*小计|Subtotal',label,re.I) else 'data'
        role=roles[index-1] if index<=len(roles) else 'header' if index==1 and spec.get('header',True) else inferred
        sheet.row_dimensions[index].height=25 if role in {'header','total','section'} else 22
        for column in range(1,width+1):
            cell=sheet.cell(index,column)
            if role in {'header','total','subtotal','section'}:
                font=copy(cell.font);font.bold=True
                if role=='header' and cell.data_type!='f':font.color='24282D'
                cell.font=font
            if role=='header':
                cell.fill=PatternFill('solid',fgColor='F1F3F5')
                cell.border=Border(bottom=Side(style='thin',color='BCC3CC'))
                if type(cell.value) is int and 1900<=cell.value<=2200:cell.number_format='0'
            elif role in {'total','subtotal'}:
                cell.border=Border(top=Side(style='double' if role=='total' else 'thin',color='AAB2BC'))
            elif role=='section':
                cell.fill=PatternFill('solid',fgColor='F6F7F8')
                cell.border=Border(top=Side(style='thin',color='D5D9DF'))
            elif role=='note':
                if cell.data_type!='f':
                    font=copy(cell.font);font.color='6B7280';font.italic=True;cell.font=font
    if style=='financial':
        widths=spec.get('column_widths',[])
        if widths and not 2<=widths[0]<=4:raise OfficeDocumentError('金融表空白A列宽度须为2–4。')
        sheet.column_dimensions['A'].width=widths[0] if widths else 3
        for cell in sheet['A']:cell.fill=PatternFill();cell.border=Border()
