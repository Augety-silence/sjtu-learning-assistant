import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const data=readFileSync(new URL('../dashboard-web/src/test/assets/player-fixture.mp4',import.meta.url));
function atoms(start=0,end=data.length){const items=[];for(let p=start;p+8<=end;){let size=data.readUInt32BE(p),header=8;if(size===1){size=Number(data.readBigUInt64BE(p+8));header=16;}if(!size)size=end-p;assert.ok(size>=header&&p+size<=end,'合法MP4 box边界');items.push({type:data.toString('ascii',p+4,p+8),start:p+header,end:p+size});p+=size;}return items;}
const child=(box,name)=>atoms(box.start,box.end).find(item=>item.type===name);
const moov=atoms().find(item=>item.type==='moov');
test('课堂仿真MP4实际编码为30秒、30fps、1280×720且无音轨',()=>{
 assert.ok(moov,'自包含MP4必须有索引');assert.ok(atoms().find(item=>item.type==='mdat'),'有真实编码帧');
 const tracks=atoms(moov.start,moov.end).filter(item=>item.type==='trak');assert.equal(tracks.length,1,'仅视频轨');
 const mdia=child(tracks[0],'mdia');const handler=child(mdia,'hdlr');assert.equal(data.toString('ascii',handler.start+8,handler.start+12),'vide');
 const mdhd=child(mdia,'mdhd');assert.equal(data[mdhd.start],0);const scale=data.readUInt32BE(mdhd.start+12),duration=data.readUInt32BE(mdhd.start+16);assert.equal(duration/scale,30);
 const table=child(child(mdia,'minf'),'stbl');const timing=child(table,'stts');let frames=0,ticks=0;for(let p=timing.start+8;p+8<=timing.end;p+=8){const count=data.readUInt32BE(p),delta=data.readUInt32BE(p+4);frames+=count;ticks+=count*delta;}assert.equal(frames,900);assert.equal(frames*scale/ticks,30);
 const stsd=child(table,'stsd');const avc=atoms(stsd.start+8,stsd.end).find(item=>item.type==='avc1');assert.ok(avc,'播放器兼容H264');assert.equal(data.readUInt16BE(avc.start+24),1280);assert.equal(data.readUInt16BE(avc.start+26),720);
});
