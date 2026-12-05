"""有界工作表预览：格式、基础公式计算与图表数据；不执行宏或Python表达式。"""
from __future__ import annotations
import ast,json,math,re
from datetime import date,datetime
from openpyxl.formula import Tokenizer
from openpyxl.utils import range_boundaries,get_column_letter


class PreviewCalculator:
    def __init__(self,book):self.book=book;self.cache={};self.active=set();self.budget=20000

    def value(self,sheet,coordinate):
        key=(sheet,coordinate)
        if key in self.cache:return self.cache[key]
        if self.budget<=0 or key in self.active or len(self.active)>=32:return None
        self.budget-=1
        cell=self.book[sheet][coordinate]
        if cell.data_type!='f':return cell.value
        self.active.add(key)
        try:
            refs={};source=[]
            for token in Tokenizer(cell.value).items:
                if token.type=='OPERAND' and token.subtype=='RANGE':
                    name=f'R{len(refs)}';target=sheet;address=token.value
                    if '!' in address:
                        target,address=address.rsplit('!',1);target=target.strip("'").replace("''", "'")
                    if target not in self.book.sheetnames:return None
                    left,top,right,bottom=range_boundaries(address)
                    if (right-left+1)*(bottom-top+1)>2000:return None
                    refs[name]=[]
                    for r in range(top,bottom+1):
                        for c in range(left,right+1):
                            coordinate=f'{get_column_letter(c)}{r}';value=self.value(target,coordinate)
                            if value is None and self.book[target][coordinate].data_type=='f':return None
                            refs[name].append(value)
                    source.append(name)
                elif token.type=='FUNC':source.append(token.value.upper())
                elif token.type=='OPERAND' and token.subtype=='NUMBER':source.append(token.value)
                elif token.type in {'OP_PRE','OP_IN','PAREN','SEP','WSPACE'}:
                    if token.value not in {'+','-','*','/','^','(',')',',',' ','\t'}:return None
                    source.append('**' if token.value=='^' else token.value)
                else:return None
            tree=ast.parse(''.join(source),mode='eval')
            if sum(1 for _ in ast.walk(tree))>256:return None
            def evaluate(node):
                self.budget-=1
                if self.budget<0:raise ValueError()
                if isinstance(node,ast.Constant) and type(node.value) in (int,float):return node.value
                if isinstance(node,ast.Name):return refs[node.id]
                def scalar(value):
                    if isinstance(value,list):
                        if len(value)!=1:raise ValueError()
                        value=value[0]
                    if value is None:return 0
                    if type(value) not in (int,float):raise ValueError()
                    return value
                if isinstance(node,ast.UnaryOp):
                    value=scalar(evaluate(node.operand))
                    if isinstance(node.op,ast.USub):return -value
                    if isinstance(node.op,ast.UAdd):return value
                if isinstance(node,ast.BinOp):
                    a,b=scalar(evaluate(node.left)),scalar(evaluate(node.right))
                    if isinstance(node.op,ast.Add):return a+b
                    if isinstance(node.op,ast.Sub):return a-b
                    if isinstance(node.op,ast.Mult):return a*b
                    if isinstance(node.op,ast.Div):return a/b
                    if isinstance(node.op,ast.Pow) and abs(b)<=10 and abs(a)<=1e10:return a**b
                if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and not node.keywords:
                    values=[evaluate(arg) for arg in node.args]
                    numbers=[n for v in values for n in (v if isinstance(v,list) else [v]) if type(n) in (int,float)]
                    name=node.func.id
                    if name=='SUM':return sum(numbers)
                    if name=='COUNT':return len(numbers)
                    if name=='AVERAGE' and numbers:return sum(numbers)/len(numbers)
                    if name=='MIN' and numbers:return min(numbers)
                    if name=='MAX' and numbers:return max(numbers)
                    if name=='ABS' and len(values)==1:return abs(scalar(values[0]))
                    if name=='ROUND' and len(values)==2:
                        from decimal import Decimal,ROUND_HALF_UP
                        precision=int(scalar(values[1]))
                        if not -8<=precision<=8:raise ValueError()
                        return float(Decimal(str(scalar(values[0]))).quantize(Decimal('1').scaleb(-precision),rounding=ROUND_HALF_UP))
                raise ValueError()
            result=evaluate(tree.body)
            if isinstance(result,list):result=result[0] if len(result)==1 else None
            result=result if type(result) in (int,float) and math.isfinite(result) and abs(result)<1e100 else None
            self.cache[key]=result
            return result
        except (ValueError,KeyError,TypeError,ZeroDivisionError,OverflowError,SyntaxError,RecursionError):return None
        finally:self.active.discard(key)


def display_value(value,fmt):
    if value is None:return ''
    if isinstance(value,(datetime,date)):return value.isoformat()[:10]
    if type(value) is bool:return 'TRUE' if value else 'FALSE'
    if type(value) not in (int,float):return str(value)[:1000]
    if fmt=='General':return str(value)
    parts=fmt.split(';');section=parts[1] if value<0 and len(parts)>1 else parts[2] if value==0 and len(parts)>2 else parts[0]
    if value==0 and re.fullmatch(r'\s*"-"\s*',section):return '-'
    # 仅处理常用金融掩码；未知格式保持原始数值，不伪造格式结果。
    mask=re.sub(r'"[^"]*"|\[[^\]]*\]|_.|\*.', '',section)
    if not re.search(r'[0#]',mask):return str(value)
    if re.search(r'[ymdh]',mask,re.I):return str(value)
    match=re.search(r'\.([0#]+)',mask);digits=len(match[1]) if match else 0
    if digits>8:return str(value)
    amount=abs(value)*(100 if '%' in mask else 1)
    text=format(amount,(',' if ',' in mask else '')+f'.{digits}f')
    if match and '#' in match[1]:
        minimum=match[1].count('0')
        while text.endswith('0') and len(text.rsplit('.',1)[-1])>minimum:text=text[:-1]
        if text.endswith('.'):text=text[:-1]
    if '%' in mask:text+='%'
    if '"x"' in section or section.endswith('x'):text+='x'
    if value<0:text=f'({text})' if '(' in section and ')' in section else '-'+text
    return text


def rgb(color,fallback):
    if color is not None and color.type=='rgb' and isinstance(color.rgb,str) and re.fullmatch('[0-9A-Fa-f]{8}',color.rgb):return '#'+color.rgb[-6:]
    return fallback


def cell_preview(cell,calculator,sheet):
    raw=cell.value;formula=raw if cell.data_type=='f' else None
    value=calculator.value(sheet,cell.coordinate) if formula else raw
    top=getattr(cell.border.top,'style',None)
    style=dict(color=rgb(cell.font.color,'#000000'),background=rgb(cell.fill.fgColor,'#FFFFFF') if cell.fill.patternType=='solid' else '#FFFFFF',bold=bool(cell.font.bold),italic=bool(cell.font.italic),indent=min(8,cell.alignment.indent or 0),align=cell.alignment.horizontal if cell.alignment.horizontal in {'left','center','right'} else 'right' if type(value) in (int,float) else 'left',rule='double' if top=='double' else 'thin' if top else '')
    return dict(display=display_value(value,cell.number_format) if value is not None or not formula else '公式',kind='formula' if formula else 'number' if type(raw) in (int,float) else 'text',style=style,**(dict(formula=formula,calculated=value is not None) if formula else {}))


def chart_previews(sheet,book,calculator):
    from openpyxl.chart import BarChart,LineChart,PieChart
    def values(reference):
        target,address=reference.rsplit('!',1);target=target.strip("'").replace("''", "'")
        if target not in book.sheetnames:return []
        left,top,right,bottom=range_boundaries(address)
        if left!=right or bottom-top>199:return []
        return [calculator.value(target,f'{get_column_letter(left)}{r}') for r in range(top,bottom+1)]
    result=[]
    for chart in sheet._charts[:8]:
        kind='bar' if isinstance(chart,BarChart) else 'line' if isinstance(chart,LineChart) else 'pie' if isinstance(chart,PieChart) else None
        if kind is None:continue
        try:
            series=[];labels=[]
            for item in chart.series[:8]:
                if not item.val or not item.val.numRef:continue
                nums=values(item.val.numRef.f)
                if not nums or any(type(v) not in (int,float) or not math.isfinite(v) for v in nums):continue
                ref=item.cat.numRef if item.cat and item.cat.numRef else item.cat.strRef if item.cat else None
                if ref:labels=[str(v or '')[:100] for v in values(ref.f)]
                title=item.tx.v if item.tx and item.tx.v else '数值'
                if item.tx and item.tx.strRef:
                    titles=values(item.tx.strRef.f);title=str(titles[0]) if titles else title
                series.append(dict(name=title,values=nums))
            title=''.join(r.t for p in chart.title.tx.rich.p for r in p.r if r.t) if chart.title and chart.title.tx and chart.title.tx.rich else '图表'
            if series and len(labels)==len(series[0]['values']):result.append(dict(type=kind,title=title or '图表',labels=labels,series=series))
        except (AttributeError,TypeError,ValueError,KeyError):continue
    return result
