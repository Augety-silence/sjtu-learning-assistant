"""本机生成可编辑 XLSX；保留公式与图表，预览仅计算受支持的基础公式。"""
from __future__ import annotations
import io
import math
import re
from datetime import date, datetime

from .office_integrity import OfficeDocumentError

MAX_CELLS = 100_000
FUNCTIONS = {'SUM','AVERAGE','MIN','MAX','COUNT','COUNTA','ROUND','ROUNDUP','ROUNDDOWN','ABS','IF','AND','OR','NOT','SUMIF','SUMIFS','COUNTIF','COUNTIFS','IFERROR'}


def safe_formula(value, worksheet_names=None):
    from openpyxl.formula import Tokenizer
    if (type(value) is not str or not value.startswith('=') or len(value)>2000
            or any(ord(c)<32 for c in value) or any(c in value for c in ('[',']','|','{','}'))):
        raise OfficeDocumentError('公式仅支持当前工作簿的运算和常用统计函数，不支持外链。')
    try:
        tokens = Tokenizer(value).items
    except Exception:
        raise OfficeDocumentError('Excel 公式无法解析。') from None
    if not tokens or value.count('(')!=value.count(')'):
        raise OfficeDocumentError('Excel 公式结构无效。')
    for token in tokens:
        if token.type=='FUNC' and token.subtype=='OPEN' and token.value[:-1].upper() not in FUNCTIONS:
            raise OfficeDocumentError('Excel 公式函数暂不支持；可使用 SUM、AVERAGE、IF 等常用统计函数。')
        if token.type=='OPERAND' and token.subtype=='RANGE':
            address=token.value
            if '!' in address:
                prefix,address=address.rsplit('!',1)
                if prefix.startswith("'") and prefix.endswith("'"):
                    prefix=prefix[1:-1].replace("''", "'")
                elif "'" in prefix or any(c.isspace() for c in prefix):
                    raise OfficeDocumentError('跨表引用的工作表名须使用正确的单引号。')
                if not prefix or re.search(r'[\[\]:*?/\\!\x00-\x1f]',prefix):
                    raise OfficeDocumentError('跨表引用只能指向当前工作簿内的工作表。')
                if worksheet_names is not None and prefix not in worksheet_names:
                    raise OfficeDocumentError('跨表公式引用了不存在的工作表，请核对sheet名称。')
            if not re.fullmatch(r'\$?[A-Z]{1,3}\$?[1-9]\d{0,6}(?::\$?[A-Z]{1,3}\$?[1-9]\d{0,6})?',address,re.I):
                raise OfficeDocumentError('公式范围须为当前工作簿内的单元格地址。')
        if token.type=='OPERAND' and token.subtype=='ERROR':
            raise OfficeDocumentError('公式包含 Excel 错误值。')
    return value


def _cell(value):
    if value is None or type(value) is bool:
        return value, None, False
    if type(value) in (int,float):
        if not math.isfinite(value) or abs(value)>1e100:
            raise OfficeDocumentError('Excel 数值超出范围。')
        return value, None, False
    if type(value) is str:
        if len(value)>10_000 or any(ord(c)<32 and c not in '\n\t\r' for c in value):
            raise OfficeDocumentError('Excel 单元格文本过长或含控制字符。')
        # 普通字符串始终保持文本；只有显式 formula 才成为公式。
        return value, None, False
    if type(value) is dict and set(value).issubset({'value','formula','date','number_format','role','indent','bold'}) and sum(k in value for k in ('value','formula','date'))==1:
        fmt=value.get('number_format')
        if fmt is not None and (type(fmt) is not str or len(fmt)>80 or any(ord(c)<32 for c in fmt)):
            raise OfficeDocumentError('Excel 数字格式无效。')
        if 'formula' in value:
            return safe_formula(value['formula']), fmt, True
        if 'value' in value:
            if isinstance(value['value'],dict):raise OfficeDocumentError('value 不接受嵌套单元格对象。')
            raw,_,formula=_cell(value['value'])
            return raw,fmt,formula
        try:
            dt=date.fromisoformat(value['date'])
        except (TypeError,ValueError):
            raise OfficeDocumentError('Excel 日期须为 YYYY-MM-DD。') from None
        return dt, fmt or 'yyyy-mm-dd', False
    raise OfficeDocumentError('Excel 单元格须为文本、数值、布尔、空值或显式 formula/date 对象。')


def generate_spreadsheet(title, specs):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference
    from openpyxl.chart.series import SeriesLabel
    from openpyxl.utils import get_column_letter
    from openpyxl.workbook.properties import CalcProperties
    from .spreadsheet_styles import apply_sheet_style,cell_options,number_format
    if type(specs) is not list or not 1<=len(specs)<=20:
        raise OfficeDocumentError('Excel 须包含 1–20 张工作表。')
    book=Workbook();book.remove(book.active)
    book.properties.title=title
    book.properties.creator='SJTU Learning Assistant'
    book.calculation=CalcProperties(calcId=0,fullCalcOnLoad=True,forceFullCalc=True)
    total=0;names=set()
    for spec in specs:
        if type(spec) is not dict or set(spec)-{'name','rows','header','freeze_panes','auto_filter','column_widths','charts','style','row_roles'}:
            raise OfficeDocumentError('工作表包含未知字段。')
        name=spec.get('name')
        if (type(name) is not str or not name.strip() or len(name)>31 or re.search(r'[\[\]:*?/\\\x00-\x1f]',name)
                or name.startswith("'") or name.endswith("'") or name.casefold() in names):
            raise OfficeDocumentError('工作表名称无效或重复，最长 31 字符。')
        names.add(name.casefold());sheet=book.create_sheet(name)
        rows=spec.get('rows')
        if type(rows) is not list or not 1<=len(rows)<=10_000:
            raise OfficeDocumentError('每张工作表须包含 1–10000 行。')
        width=0
        for row in rows:
            if type(row) is not list or not 1<=len(row)<=100:
                raise OfficeDocumentError('Excel 每行须包含 1–100 列。')
            total+=len(row);width=max(width,len(row))
            if total>MAX_CELLS:raise OfficeDocumentError('Excel 超过 10 万单元格。')
        for rowidx,row in enumerate(rows,1):
            for colidx,raw in enumerate(row,1):
                value,fmt,formula=_cell(raw)
                cell=sheet.cell(rowidx,colidx,value)
                if type(value) is str and not formula:cell.data_type='s'
                fmt=number_format(value,fmt) or (number_format(0,'calculation') if formula else None)
                if fmt:cell.number_format=fmt
                cell.font,cell.alignment,cell.fill=cell_options(raw)
        header=spec.get('header',True);auto=spec.get('auto_filter',spec.get('style')!='financial')
        if type(header) is not bool or type(auto) is not bool:
            raise OfficeDocumentError('header/auto_filter 须为布尔值。')
        freeze=spec.get('freeze_panes',('C2' if spec.get('style')=='financial' else 'B2') if header else None)
        if freeze is not None and (type(freeze) is not str or not re.fullmatch(r'[A-Z]{1,2}[1-9]\d{0,4}',freeze)):
            raise OfficeDocumentError('freeze_panes 须为单元格地址。')
        sheet.freeze_panes=freeze
        if auto:sheet.auto_filter.ref=f'A1:{get_column_letter(width)}{len(rows)}'
        widths=spec.get('column_widths',[])
        if type(widths) is not list or len(widths)>width or any(type(w) not in (int,float) or not (2 if i==0 and spec.get('style')=='financial' else 8)<=w<=80 for i,w in enumerate(widths)):
            raise OfficeDocumentError('column_widths 须为 8–80 的列宽列表，金融表空白A列允许2–4。')
        for col in range(1,width+1):
            samples=[str(row[col-1] or '') for row in rows[:200] if len(row)>=col]
            numeric=any(type(sheet.cell(r,col).value) in (int,float) or sheet.cell(r,col).data_type=='f' for r in range(2,len(rows)+1))
            sheet.column_dimensions[get_column_letter(col)].width=widths[col-1] if col<=len(widths) else 13 if numeric else min(32,max(12,max((len(s)*1.4 for s in samples),default=10)+2))
        apply_sheet_style(sheet,spec,rows,width)
        charts=spec.get('charts',[])
        if type(charts) is not list or len(charts)>8:raise OfficeDocumentError('每张工作表最多 8 个图表。')
        for idx,item in enumerate(charts):
            if type(item) is not dict or set(item)-{'type','title','category_column','value_columns','start_row','end_row','anchor'}:
                raise OfficeDocumentError('Excel 图表字段无效。')
            kind=item.get('type');category=item.get('category_column',1);values=item.get('value_columns',[2]);start=item.get('start_row',2 if header else 1)
            if kind not in {'bar','line','pie'}:
                raise OfficeDocumentError('charts.type 须为 bar（柱状图）、line 或 pie。')
            if type(category) is not int or not 1<=category<=width:
                raise OfficeDocumentError(f'charts.category_column 须为 1–{width} 的整数列号；A列=1，B列=2，不传字母或0。')
            if (type(values) is not list or not 1<=len(values)<=8 or any(type(v) is not int or not 1<=v<=width for v in values) or len(set(values))!=len(values)):
                raise OfficeDocumentError(f'charts.value_columns 须为不重复的整数列号数组（1–{width}）；B列写 [2]，不是 "B"、2 或 [0]。')
            if kind=='pie' and len(values)!=1:
                raise OfficeDocumentError('饼图 charts.value_columns 只能选一列，例如 [2]；柱状图和折线图可选多列。')
            first=2 if header else 1
            if type(start) is not int or not first<=start<=len(rows):
                raise OfficeDocumentError(f'charts.start_row 须为 {first}–{len(rows)} 的整数行号；行号从1开始，有表头时数据从2开始。')
            end=item.get('end_row')
            if 'end_row' not in item:
                # 未指定范围时只取从起始行连续的已知数值，停在合计公式/空行前。
                end=start-1
                for row in range(start,len(rows)+1):
                    if any(type(sheet.cell(row,col).value) not in (int,float) for col in values):break
                    end=row
            if type(end) is not int or not start<=end<=len(rows):
                raise OfficeDocumentError(f'charts.end_row 须为 start_row–{len(rows)} 的整数，范围内须有数值数据；两条数据加表头时 start_row=2、end_row=3。')
            for row in range(start,end+1):
                for col in values:
                    if type(sheet.cell(row,col).value) not in (int,float):
                        raise OfficeDocumentError(f'图表数据范围包含非数值单元格 {get_column_letter(col)}{row}；公式尚未计算，请将范围限定到原始数值行，合计公式保留在表内。')
            chart={'bar':BarChart,'line':LineChart,'pie':PieChart}[kind]()
            title=item.get('title','')
            if type(title) is not str or len(title)>240:raise OfficeDocumentError('图表标题无效。')
            chart.title=title or None
            for col in values:
                chart.add_data(Reference(sheet,min_col=col,min_row=start,max_row=end),titles_from_data=False)
                if header:
                    chart.series[-1].tx=SeriesLabel(v=str(sheet.cell(1,col).value or get_column_letter(col)))
            chart.set_categories(Reference(sheet,min_col=category,min_row=start,max_row=end))
            chart.width,chart.height=20,11
            anchor=item.get('anchor',f'{get_column_letter(min(width+2,102))}{2+idx*23}')
            if type(anchor) is not str or not re.fullmatch(r'[A-Z]{1,3}[1-9]\d{0,5}',anchor):raise OfficeDocumentError('图表 anchor 无效。')
            sheet.add_chart(chart,anchor)
    for sheet in book:
        for row in sheet:
            for cell in row:
                if cell.data_type=='f':safe_formula(cell.value,set(book.sheetnames))
    stream=io.BytesIO();book.save(stream);book.close()
    return stream.getvalue()


def read_spreadsheet(payload, *, preview=False):
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter
    from .office_integrity import _entries, parse_xml
    # 始终检查单元格公式 XML；只读模式不会加载外部对象。
    for name,data in _entries(payload).items():
        if name.startswith('xl/worksheets/') and name.endswith('.xml'):
            for node in parse_xml(data).iter('{http://schemas.openxmlformats.org/spreadsheetml/2006/main}f'):
                safe_formula('='+str(node.text or ''))
    book=load_workbook(io.BytesIO(payload),read_only=not preview,data_only=False,keep_links=False)
    try:
        if not 1<=len(book.worksheets)<=20:raise OfficeDocumentError('Excel 工作表数量超出范围。')
        from .spreadsheet_preview import PreviewCalculator,cell_preview,chart_previews
        calculator=PreviewCalculator(book) if preview else None
        sheets=[];texts=[];total=0;preview_total=0;formulas=0
        for sheet in book.worksheets:
            count=(sheet.max_row or 0)*(sheet.max_column or 0)
            total+=count
            if total>MAX_CELLS or (sheet.max_row or 0)>10000 or (sheet.max_column or 0)>100:
                raise OfficeDocumentError('Excel 读取范围超过 10 万单元格、10000 行或 100 列。')
            rows=[];cells=[];texts.append(sheet.title)
            for row in sheet.iter_rows():
                values=[]
                for cell in row:
                    value=cell.value
                    if cell.data_type=='f':
                        formulas+=1
                        safe_formula(value,set(book.sheetnames))
                    if isinstance(value,(date,datetime)):value=value.isoformat()
                    if value is not None and type(value) not in (str,int,float,bool):value=str(value)
                    text='' if value is None else str(value)
                    texts.append(text)
                    values.append(text[:1000])
                if preview and len(rows)<300 and preview_total+len(values)<=10000:
                    rows.append(values);preview_total+=len(values)
                    cells.append([cell_preview(cell,calculator,sheet.title) for cell in row])
            if preview:
                from openpyxl.utils import coordinate_to_tuple
                freeze_row,freeze_col=coordinate_to_tuple(sheet.freeze_panes) if sheet.freeze_panes else (1,1)
                sheets.append(dict(name=sheet.title,rows=rows,cells=cells,row_count=sheet.max_row or 0,column_count=sheet.max_column or 0,truncated=len(rows)<(sheet.max_row or 0),
                    column_widths=[sheet.column_dimensions[get_column_letter(c)].width for c in range(1,(sheet.max_column or 0)+1)],frozen_rows=freeze_row-1,frozen_columns=freeze_col-1,charts=chart_previews(sheet,book,calculator)))
        return dict(text='\n'.join(texts),unit_count=len(book.worksheets),cell_count=total,formula_count=formulas,
                    **(dict(kind='spreadsheet',format='xlsx',sheets=sheets,note='基础公式提供本机预览计算，完整计算结果以 Excel 打开后为准。') if preview else {}))
    finally:book.close()
