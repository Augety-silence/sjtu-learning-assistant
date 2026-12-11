#!/usr/bin/env python3
"""独立课堂仿真素材；只生成演示媒体，不读取真实会话或改应用配置。"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
from PIL import Image, ImageDraw, ImageFont

W, H, FPS, DURATION = 1280, 720, 30, 30
PAPER=(252,252,250); INK=(28,34,41); MUTED=(111,119,128)
LINE=(225,229,233); BLUE=(58,113,195); PALE=(234,241,251)


def ease(value):
    value=max(0.0,min(1.0,value))
    return value*value*(3-2*value)


def choose_font(requested):
    candidates=[requested,'/usr/share/fonts/opentype/noto-cjk-sc/NotoSansCJKsc-Regular.otf','/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc','/System/Library/Fonts/PingFang.ttc','/System/Library/Fonts/Supplemental/Arial Unicode.ttf']
    for candidate in candidates:
        if candidate and Path(candidate).is_file(): return candidate
    raise RuntimeError('需要中文字体；用 --font 指定现有字体文件')


class Classroom:
    def __init__(self,font):
        self.font_path=font
        bold='/usr/share/fonts/opentype/noto-cjk-sc/NotoSansCJKsc-Bold.otf'
        self.bold=bold if Path(bold).is_file() else font
        self.fonts={}
        self.static=[self.make_static(i) for i in range(3)]

    def font(self,size,bold=False):
        key=(size,bold)
        if key not in self.fonts:self.fonts[key]=ImageFont.truetype(self.bold if bold else self.font_path,size)
        return self.fonts[key]

    def text(self,d,xy,value,size=24,color=INK,bold=False):
        d.text(xy,value,font=self.font(size,bold),fill=color,anchor='lt')

    def math(self,d,xy,prefix,tail,size=36,color=BLUE):
        x,y=xy
        self.text(d,(x,y),prefix,size,color)
        x+=d.textlength(prefix,font=self.font(size))
        self.text(d,(x+2,y-size*.3),'T',max(12,round(size*.52)),color)
        x+=d.textlength('T',font=self.font(max(12,round(size*.52))))+6
        self.text(d,(x,y),tail,size,color)

    def round(self,d,box,r=20,fill=(255,255,255),outline=LINE,width=1):
        d.rounded_rectangle(box,r,fill=fill,outline=outline,width=width)

    def arrow(self,d,start,end,color=BLUE,width=3,head=10):
        d.line((start,end),fill=color,width=width)
        angle=math.atan2(end[1]-start[1],end[0]-start[0])
        points=[end,(end[0]-head*math.cos(angle-.55),end[1]-head*math.sin(angle-.55)),(end[0]-head*math.cos(angle+.55),end[1]-head*math.sin(angle+.55))]
        d.polygon(points,fill=color)

    def heading(self,d,kicker,line1,line2,description):
        self.text(d,(64,146),kicker,22,BLUE)
        self.text(d,(64,206),line1,52,INK,True)
        self.text(d,(64,276),line2,52,INK,True)
        self.text(d,(66,375),description,25,MUTED)

    def make_static(self,phase):
        im=Image.new('RGB',(W,H),PAPER);d=ImageDraw.Draw(im)
        if phase==0:
            self.heading(d,'01   /   从问题到模型','把现实问题','写成数学模型。','变量定义选择，约束描述边界。')
            self.round(d,(598,136,1216,595),24)
            # 坐标中的多边形仅为概念示意，不冒充课件原图。
            origin=(664,540); sx,sy=98,90
            for i in range(1,5):
                x=origin[0]+i*sx;d.line((x,166,x,540),fill=(240,242,245),width=1)
                y=origin[1]-i*sy;d.line((664,y,1166,y),fill=(240,242,245),width=1)
                self.text(d,(x-5,550),str(i),18,MUTED)
                self.text(d,(640,y-9),str(i),18,MUTED)
            self.arrow(d,(664,540),(1170,540),INK,2,9)
            self.arrow(d,(664,540),(664,164),INK,2,9)
            self.text(d,(1142,552),'x1',22,INK)
            self.text(d,(633,154),'x2',22,INK)
            vertices=[(.5,.6),(3.9,.6),(3.9,1.8),(2.7,3.5),(.5,2.8)]
            polygon=[(origin[0]+x*sx,origin[1]-y*sy) for x,y in vertices]
            d.polygon(polygon,fill=PALE)
            d.line(polygon+[polygon[0]],fill=(161,187,224),width=3)
            self.text(d,(795,376),'可行域',28,BLUE)
            self.text(d,(922,154),'线性规划 · 概念示意',20,MUTED)
        elif phase==1:
            self.heading(d,'02   /   原问题与对偶','换一个视角，','找到同一个边界。','对偶问题给出一个可核验的下界。')
            for box in [(598,140,892,370),(920,140,1216,370)]:self.round(d,box,22)
            self.text(d,(628,172),'原问题',29,INK,True)
            self.text(d,(952,172),'对偶问题',29,INK,True)
            self.math(d,(628,235),'min c','x')
            self.math(d,(952,235),'max b','y')
            self.text(d,(628,303),'Ax ≥ b，x ≥ 0',21,MUTED)
            self.math(d,(952,303),'A','y ≤ c，y ≥ 0',21,MUTED)
            self.arrow(d,(899,253),(913,253),BLUE,2,7)
            self.round(d,(598,398,1216,595),22)
            self.text(d,(628,424),'对偶间隙',24,INK,True)
            d.line((646,500,1170,500),fill=LINE,width=3)
            self.text(d,(628,553),'满足条件时，最优值一致。',24,MUTED)
        else:
            self.heading(d,'03   /   把课堂变成学习线索','抓住关键一步，','复习就有了线索。','定义变量 → 写出约束 → 检查结果')
            self.round(d,(598,140,1216,595),24)
            self.text(d,(628,172),'关联学习资料',28,INK,True)
            for y,name,ext in [(220,'note_3_duality.pdf','PDF'),(297,'建模与优化2026大纲.docx','DOCX')]:
                self.round(d,(628,y,1186,y+62),12,(249,250,252),(235,238,242))
                self.round(d,(646,y+13,695,y+48),8,PALE,None)
                self.text(d,(653,y+23),ext,14,BLUE,True)
                self.text(d,(714,y+22),name,22,INK)
            self.text(d,(628,393),'复习清单',25,INK,True)
            for i,label in enumerate(['说清楚每个变量','把条件写成约束','核对解与问题含义']):
                y=444+i*45
                self.round(d,(628,y,650,y+22),5,(255,255,255),(200,211,225),2)
                self.text(d,(670,y-1),label,23,MUTED)
        return im

    def scene(self,phase,t):
        im=self.static[phase].copy();d=ImageDraw.Draw(im)
        if phase==0:
            # 单个最优方向示意点沿可行域平稳前进。
            q=ease((t-.8)/7.3);x=1.0+1.7*q;y=1.0+2.5*q
            ox,oy,sx,sy=664,540,98,90
            k=x+y
            ends=[]
            for xx,yy in [(0,k),(4.8,k-4.8),(k,0),(k-4.1,4.1)]:
                if 0<=xx<=4.8 and 0<=yy<=4.1:ends.append((ox+xx*sx,oy-yy*sy))
            if len(ends)>=2:d.line((ends[0],ends[1]),fill=(115,157,217),width=3)
            px,py=ox+x*sx,oy-y*sy
            halo=16+2*math.sin(t*2)
            d.ellipse((px-halo,py-halo,px+halo,py+halo),fill=(219,231,248))
            d.ellipse((px-7,py-7,px+7,py+7),fill=BLUE,outline=(255,255,255),width=2)
            label='最优点（示意）' if q>.97 else '寻找更优解'
            self.round(d,(px+17,py-27,px+192,py+18),10,(255,255,255),(221,229,240))
            self.text(d,(px+29,py-14),label,19,BLUE)
            # 因概念名称需要突出，三枚胶囊依次轻柔渐显。
            for i,(xpos,label,width) in enumerate([(66,'变量 x',119),(199,'目标 f(x)',144),(356,'约束',91)]):
                a=ease((t-.9-i*.6)/.55)
                if a:
                    layer=Image.new('RGBA',(W,H));ld=ImageDraw.Draw(layer)
                    self.round(ld,(xpos,444,xpos+width,494),11,(240,244,251),None)
                    self.text(ld,(xpos+14,460),label,22,BLUE)
                    im=Image.composite(layer.convert('RGB'),im,layer.getchannel('A').point(lambda v:int(v*a)))
        elif phase==1:
            q=ease((t-.5)/7.5);left=670+225*q;right=1150-235*q
            d.line((left,500,right,500),fill=BLUE,width=5)
            for p,color,label,y in [(left,BLUE,'下界',520),(right,INK,'可行值',469)]:
                d.ellipse((p-7,493,p+7,507),fill=color,outline=(255,255,255),width=2)
                self.text(d,(p-23,y),label,20,color)
            self.text(d,(998,428),'逐步收敛',22,BLUE)
            a=ease((t-1)/.6)
            if a:
                layer=im.copy();ld=ImageDraw.Draw(layer)
                self.text(ld,(66,452),'两种表达，一起检验。',25,BLUE)
                im=Image.blend(im,layer,a)
        else:
            for i in range(3):
                q=ease((t-(1.1+2*i))/.55)
                if q:
                    y=444+i*45
                    self.round(d,(628,y,650,y+22),5,BLUE,None)
                    path=[(633,y+11),(638,y+16),(646,y+6)]
                    if q<.4:
                        p=(path[0][0]+(path[1][0]-path[0][0])*q/.4,path[0][1]+(path[1][1]-path[0][1])*q/.4)
                        d.line((path[0],p),fill=(255,255,255),width=2)
                    else:
                        p=(path[1][0]+(path[2][0]-path[1][0])*(q-.4)/.6,path[1][1]+(path[2][1]-path[1][1])*(q-.4)/.6)
                        d.line((path[0],path[1],p),fill=(255,255,255),width=2)
            a=ease((t-6)/.7)
            if a:
                layer=im.copy();ld=ImageDraw.Draw(layer)
                self.round(ld,(66,446,464,503),12,PALE,None)
                self.text(ld,(86,465),'从理解，到下一次练习。',25,BLUE)
                im=Image.blend(im,layer,a)
        return im

    def frame(self,t):
        phase=min(2,int(t/10));local=t-phase*10
        im=self.scene(phase,local)
        if local>9.25:
            # 章节之间柔和交叠，末尾回到第一章，可稳定循环。
            next_phase=(phase+1)%3
            next_im=self.scene(next_phase,0)
            im=Image.blend(im,next_im,ease((local-9.25)/.75))
        d=ImageDraw.Draw(im)
        self.text(d,(64,40),'SJTU',25,INK,True)
        self.text(d,(147,42),'学习助手',23,INK)
        self.round(d,(1062,30,1216,73),21,(255,255,255),LINE)
        d.ellipse((1080,47,1088,55),fill=BLUE)
        self.text(d,(1100,42),'课堂仿真',21,INK)
        d.line((64,91,1216,91),fill=LINE,width=1)
        # 画面标识始终可见；章节定位表达推进，不伪造真实授课。
        d.line((64,639,1216,639),fill=LINE,width=2)
        progress=(t%DURATION)/DURATION
        d.line((64,639,64+1152*progress,639),fill=BLUE,width=3)
        for i,label in enumerate(['问题建模','对偶视角','复习线索']):
            x=66+i*210
            color=BLUE if i==phase else MUTED
            self.text(d,(x,661),str(i+1).zfill(2)+'   '+label,20,color)
        self.text(d,(783,662),'关联资料 · note_3_duality.pdf',18,MUTED)
        return im


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg',default=shutil.which('ffmpeg'))
    parser.add_argument('--font')
    parser.add_argument('--output',type=Path,default=Path(__file__).parent/'classroom-simulation.mp4')
    parser.add_argument('--crf',type=int,default=32)
    parser.add_argument('--preset',default='medium')
    parser.add_argument('--frames-only',action='store_true')
    args=parser.parse_args()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    classroom=Classroom(choose_font(args.font))
    for i,t in enumerate([5.5,15.5,26.5],1):classroom.frame(t).save(args.output.parent/f'classroom-frame-{i}.png')
    if args.frames_only:return
    if not args.ffmpeg or not Path(args.ffmpeg).is_file():raise RuntimeError('需要现有 ffmpeg；用 --ffmpeg 指定其路径')
    cmd=[args.ffmpeg,'-hide_banner','-loglevel','error','-y','-f','rawvideo','-vcodec','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',str(FPS),'-i','-','-an','-c:v','libx264','-preset',args.preset,'-tune','animation','-crf',str(args.crf),'-pix_fmt','yuv420p','-g',str(FPS*2),'-movflags','+faststart',str(args.output)]
    encoder=subprocess.Popen(cmd,stdin=subprocess.PIPE)
    try:
        for i in range(FPS*DURATION):encoder.stdin.write(classroom.frame(i/FPS).tobytes())
        encoder.stdin.close()
        if encoder.wait():raise RuntimeError('视频编码失败')
    except BaseException:
        encoder.kill();encoder.wait();raise
    receipt={'file':str(args.output),'width':W,'height':H,'fps':FPS,'durationSeconds':DURATION,'frameCount':FPS*DURATION,'audio':False,'codec':'H264','pixelFormat':'yuv420p','bytes':args.output.stat().st_size,'crf':args.crf,'preset':args.preset,'font':classroom.font_path,'simulation':True}
    args.output.with_suffix('.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2))
    print(json.dumps(receipt,ensure_ascii=False))

if __name__=='__main__':main()
