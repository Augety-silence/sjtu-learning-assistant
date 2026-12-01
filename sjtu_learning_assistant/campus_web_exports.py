"""网页导出只凭本机不透明ref读取，CSV/XLSX统计不上传原文件。"""
from __future__ import annotations
import csv
import io
import zipfile
import math
import uuid
from collections import Counter
from pathlib import Path
from .campus_web import CampusWebError

MAX_BYTES=20*1024*1024
MAX_ROWS=50_000

class CampusExports:
    def __init__(self): self.records={}
    def completed(self,path):
        path=Path(path)
        if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_BYTES: return
        ref=uuid.uuid4().hex
        self.records[ref]=(path,path.stat().st_ino,path.stat().st_mtime_ns)
        if len(self.records)>50: self.records.pop(next(iter(self.records)))
    def list(self):
        return [{'export_ref':ref,'name':path.name,'bytes':path.stat().st_size} for ref,(path,_,_) in self.records.items() if path.is_file() and not path.is_symlink()]
    def read(self,ref,offset=0):
        if type(ref) is not str or ref not in self.records or type(offset) is not int or not 0<=offset<=MAX_ROWS: raise CampusWebError('导出引用或分页无效。')
        path,inode,modified=self.records[ref]
        if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_BYTES or path.stat().st_ino!=inode or path.stat().st_mtime_ns!=modified: raise CampusWebError('导出文件已移动或超过20MB。')
        if path.suffix.lower()=='.csv':
            try: text=path.read_text(encoding='utf-8-sig')
            except UnicodeDecodeError: text=path.read_text(encoding='gb18030')
            try: dialect=csv.Sniffer().sniff(text[:4096])
            except csv.Error: dialect=csv.excel
            rows=csv.reader(io.StringIO(text),dialect)
            return self._summarize(rows,offset)
        if path.suffix.lower()=='.xlsx':
            with zipfile.ZipFile(path) as archive:
                if sum(info.file_size for info in archive.infolist()) > 100*1024*1024:
                    raise CampusWebError("导出文件解压内容超过100MB。")
            import openpyxl
            book=openpyxl.load_workbook(path,read_only=True,data_only=True)
            try: return self._summarize(book.active.iter_rows(values_only=True),offset)
            finally: book.close()
        raise CampusWebError('当前支持CSV和XLSX导出统计，其他格式请在本机打开。')
    def _summarize(self,rows,offset):
        iterator=iter(rows); all_headers=list(next(iterator,()));headers=[str(v or '')[:100] for v in all_headers[:20]]
        counts=[Counter() for _ in headers]; numeric=[[] for _ in headers]; missing=[0 for _ in headers]; page=[]; total=0; truncated=len(all_headers)>20; categorical_truncated=[False for _ in headers]
        for index,row in enumerate(iterator):
            if index>=MAX_ROWS: truncated=True;break
            total+=1
            values=[str(row[i] if i<len(row) and row[i] is not None else '') for i in range(len(headers))]
            if offset<=index<offset+50: page.append([v[:400] for v in values])
            for i,v in enumerate(values):
                if not v.strip(): missing[i]+=1;continue
                key=v[:400]
                if len(counts[i])<1000 or key in counts[i]: counts[i][key]+=1
                else: categorical_truncated[i]=True
                try: number=float(v)
                except ValueError: continue
                if math.isfinite(number): numeric[i].append(number)
        stats=[]
        for i,h in enumerate(headers):
            nums=numeric[i]
            item={'column':h,'missing':missing[i],'top_values':[] if categorical_truncated[i] else counts[i].most_common(10),'categorical_truncated':categorical_truncated[i]}
            if nums: item['numeric']={'count':len(nums),'mean':sum(nums)/len(nums),'min':min(nums),'max':max(nums)}
            stats.append(item)
        return {'status':'ready','headers':headers,'rows':page,'statistics':stats,'total_rows':total,'offset':offset,'next_offset':offset+len(page) if offset+len(page)<total else None,'truncated':truncated,'scope':'最多50000行、20列的本机统计；超限时不是全量结果。'}
