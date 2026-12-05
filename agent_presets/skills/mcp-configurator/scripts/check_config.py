"""检查 MCP JSON 的结构、依赖和缺少字段；不输出凭据、不保存、不联网。"""
import argparse
import json
import re
import shutil
from urllib.parse import urlparse

def check(data):
    errors=[];services=[]
    if not isinstance(data,dict) or not isinstance(data.get('mcpServers'),dict) or not data['mcpServers']:
        return {'ok':False,'errors':['需要非空 mcpServers 对象'],'services':[]}
    for name,spec in data['mcpServers'].items():
        if not isinstance(name,str) or not name.strip() or len(name)>64 or not isinstance(spec,dict):
            errors.append('服务名称或配置对象无效');continue
        transport=spec.get('type',spec.get('transport','streamable-http' if 'url' in spec else 'stdio'))
        transport={'http':'streamable-http','streamableHttp':'streamable-http'}.get(transport,transport)
        missing=[];dependency=None
        if transport=='stdio':
            command=spec.get('command')
            if not isinstance(command,str) or not command.strip():errors.append(name+': 需要 command')
            else:dependency=bool(shutil.which(command))
            args=spec.get('args',[])
            if not isinstance(args,list) or any(not isinstance(v,str) for v in args):errors.append(name+': args 需要字符串数组')
            elif any('/replace/with/' in v for v in args):missing.append('local_path')
        elif transport in ('streamable-http','sse'):
            try:
                url=urlparse(spec.get('url',''))
                if not url.hostname or not (url.scheme=='https' or url.scheme=='http' and url.hostname in ('localhost','127.0.0.1','::1')):errors.append(name+': URL 无效')
                if url.hostname=='mcp.example.com':missing.append('service_url')
            except (TypeError,ValueError):errors.append(name+': URL 无效')
        else:errors.append(name+': 传输方式无效')
        for field in ('env','headers'):
            mapping=spec.get(field,{})
            if not isinstance(mapping,dict) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in mapping.items()):
                errors.append(name+': '+field+' 需要字符串键值对象');continue
            for key,value in mapping.items():
                secret=field=='headers' or re.search(r'key|secret|token|password|credential',key,re.I)
                if (secret or key=='APP_ID') and (not value.strip() or value.strip().lower() in ('bearer','basic')):missing.append(field+'.'+key)
        services.append({'id':name,'transport':transport,'missing':missing,'command_installed':dependency})
    return {'ok':not errors,'errors':errors,'services':services,'credentials_printed':False,'configuration_saved':False}

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--json',required=True)
    args=parser.parse_args()
    try:data=json.loads(args.json)
    except ValueError:
        print(json.dumps({'ok':False,'errors':['JSON 格式无效']},ensure_ascii=False));return 1
    report=check(data);print(json.dumps(report,ensure_ascii=False,indent=2));return 0 if report['ok'] else 1
if __name__=='__main__':raise SystemExit(main())
