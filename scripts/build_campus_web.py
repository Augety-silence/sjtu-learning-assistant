"""构建与打包校内网页专用的原生completion桥接。"""
from pathlib import Path
import argparse
import subprocess
import sys

def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path)
    args=parser.parse_args(argv)
    if sys.platform!='darwin':raise SystemExit('校内网页原生桥接仅在macOS构建。')
    root=Path(__file__).resolve().parents[1]
    output=args.output or root/'build/native/campus_web_callbacks.dylib'
    output.parent.mkdir(parents=True,exist_ok=True)
    subprocess.run(['/usr/bin/xcrun','clang','-dynamiclib','-fobjc-arc','-fblocks','-framework','Foundation','-mmacosx-version-min=14.0','-install_name','@rpath/campus_web_callbacks.dylib',str(root/'packaging/campus_web_callbacks.m'),'-o',str(output)],check=True)
    print('校内网页原生回调桥接已构建。')
if __name__=='__main__':main()
