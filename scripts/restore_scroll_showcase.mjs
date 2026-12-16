/** 恢复原纵向介绍外壳，保留当前应用资源、文件节选及流程修复。 */
import {readFileSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {resolve} from 'node:path';
import {createRequire} from 'node:module';
import {prepareExperienceScenes} from './product_gallery_scroll_content.mjs';
const require=createRequire(import.meta.url);
let parse;
try {({parse}=require('@babel/parser'));}
catch {({parse}=require('../dashboard-web/node_modules/@babel/parser/lib/index.js'));}
const [baselinePath,currentPath,outputPath]=process.argv.slice(2).map(resolvePath=>resolve(resolvePath));
if(!outputPath || outputPath===baselinePath || outputPath===currentPath)throw Error('需要原版、当前版和独立输出文件');
const hash=value=>createHash('sha256').update(value).digest('hex');
function read(path){
 const html=readFileSync(path,'utf8'),start=html.indexOf('<script>')+8,end=html.lastIndexOf('</script>');
 if(start<8 || end<start)throw Error('缺少单文件脚本');
 const code=html.slice(start,end),call=parse(code,{sourceType:'script'}).program.body[0]?.expression;
 if(call?.type!=='CallExpression' || call.arguments.length!==8)throw Error('不支持的 Gallery 格式');
 return {html,start,end,code,call,arg:i=>code.slice(call.arguments[i].start,call.arguments[i].end)};
}
const baseline=read(baselinePath),current=read(currentPath);
for(const i of [1,2,7])if(hash(baseline.arg(i))!==hash(current.arg(i)))throw Error('原始数据载荷不匹配：'+i);
const replacements=[
 [0,current.arg(0)],
 [4,'(function(scenes){('+prepareExperienceScenes.toString()+')(scenes);return ('+baseline.arg(4)+')(scenes);})'],
 [5,current.arg(5)]
];
let code=baseline.code;
for(const [index,value] of replacements.sort((a,b)=>b[0]-a[0])){
 const arg=baseline.call.arguments[index];code=code.slice(0,arg.start)+value+code.slice(arg.end);
}
const call=parse(code,{sourceType:'script'}).program.body[0].expression;
const result=baseline.html.slice(0,baseline.start)+code+baseline.html.slice(baseline.end);
const arg=i=>code.slice(call.arguments[i].start,call.arguments[i].end);
for(const i of [0,1,2,5,7])if(hash(arg(i))!==hash(current.arg(i)))throw Error('当前载荷改变：'+i);
for(const i of [3,6])if(hash(arg(i))!==hash(baseline.arg(i)))throw Error('原版外壳改变：'+i);
if(code.includes('lab-shell'))throw Error('工作台外壳尚未移除');
writeFileSync(outputPath,result);
const resources=JSON.parse(arg(0));
const receipt={mode:'scroll-brief-introduction',baseline:baselinePath,current:currentPath,output:outputPath,baselineSha256:hash(baseline.html),previousSha256:hash(current.html),sha256:hash(result),bytes:Buffer.byteLength(result),resourceCount:Object.keys(resources).length,preservedCurrentArguments:[0,1,2,5,7],restoredBaselineArguments:[3,6],payloadHashes:[0,1,2,5,7].map(i=>({argument:i,sha256:hash(arg(i))})),mediaRecoveryPrepared:true};
writeFileSync(outputPath+'.receipt.json',JSON.stringify(receipt,null,2));console.log(JSON.stringify(receipt));
