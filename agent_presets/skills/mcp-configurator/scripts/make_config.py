"""从随包实例生成一个无真实凭据的 MCP 配置，不安装软件。"""
from pathlib import Path
import argparse
import json

def main():
    examples=json.loads((Path(__file__).resolve().parents[1]/'references/common-services.json').read_text())
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--example',choices=sorted(examples),required=True)
    parser.add_argument('--name')
    args=parser.parse_args()
    spec=examples[args.example]['config']['mcpServers'][args.example]
    name=args.name or args.example
    if not name.strip() or len(name)>64:parser.error('服务名称不能为空或超过64字。')
    print(json.dumps({'mcpServers':{name:spec}},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
