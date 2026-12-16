/** 重建单文件外壳；可用最新生产构建替换应用资源，保留离线文件和日期节选。 */
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {dirname,resolve} from 'node:path';
import {createRequire} from 'node:module';
import {mountExperienceShowcase} from './product_gallery_experience.mjs';
import {getScrollModules,getScrollPlaybackPlan,getExperienceJourneys,getExperienceMetadata,prepareExperienceScenes} from './product_gallery_scroll_content.mjs';
import {getScrollShowcaseStyle} from './product_gallery_scroll_style.mjs';
const require=createRequire(import.meta.url);
let parse;
try {({parse}=require('@babel/parser'));}
catch {({parse}=require('../dashboard-web/node_modules/@babel/parser/lib/index.js'));}
const input=resolve(process.argv[2] || 'original.html');
const output=resolve(process.argv[3] || 'SJTU-学习体验工作台.html');
if(input===output)throw Error('请指定新文件，保留原 HTML');
const original=readFileSync(input,'utf8');
const start=original.indexOf('<script>')+8,end=original.lastIndexOf('</script>');
if(start<8 || end<start)throw Error('缺少单文件执行入口');
const script=original.slice(start,end);
const ast=parse(script,{sourceType:'script'});
const call=ast.program.body.find(s=>s.type==='ExpressionStatement')?.expression;
if(call?.type!=='CallExpression' || call.arguments.length!==8 || call.arguments[3].type!=='FunctionExpression')throw Error('不是受支持的现有 Gallery 单文件格式');
const mount=`(function(modules,plan,style){return (${mountExperienceShowcase.toString()})(modules,plan,style,(${getExperienceJourneys.toString()}),(${getExperienceMetadata.toString()}),(${prepareExperienceScenes.toString()}));})`;
const replacements=[[3,mount],[4,'('+getScrollModules.toString()+')'],[5,'('+getScrollPlaybackPlan.toString()+')'],[6,'('+getScrollShowcaseStyle.toString()+')']];
const resourceIndex=process.argv.indexOf('--resources-from');
let resourceSource=null;
if(resourceIndex>=0){
 if(!process.argv[resourceIndex+1])throw Error('--resources-from需要最新生产导出文件');
 resourceSource=resolve(process.argv[resourceIndex+1]);
 const fresh=readFileSync(resourceSource,'utf8');
 const freshScript=fresh.slice(fresh.indexOf('<script>')+8,fresh.lastIndexOf('</script>'));
 const freshCall=parse(freshScript,{sourceType:'script'}).program.body.find(s=>s.type==='ExpressionStatement')?.expression;
 if(freshCall?.type!=='CallExpression' || !freshCall.arguments[0])throw Error('最新构建缺少资源载荷');
 const resources=freshScript.slice(freshCall.arguments[0].start,freshCall.arguments[0].end);
 replacements.push([0,JSON.stringify(JSON.parse(resources)).replaceAll('<','\\u003c')]);
}
let updated=script;
for(const [index,value] of replacements.sort((a,b)=>b[0]-a[0])){const arg=call.arguments[index];updated=updated.slice(0,arg.start)+value+updated.slice(arg.end);}
const result=original.slice(0,start)+updated+original.slice(end);
parse(updated,{sourceType:'script'});
mkdirSync(dirname(output),{recursive:true});writeFileSync(output,result);
const hash=text=>createHash('sha256').update(text).digest('hex');
const preserved=(resourceSource?[1,2,7]:[0,1,2,7]).map(index=>({argument:index,sha256:hash(script.slice(call.arguments[index].start,call.arguments[index].end))}));
const after=parse(updated,{sourceType:'script'}).program.body.find(s=>s.type==='ExpressionStatement').expression;
for(const item of preserved)if(hash(updated.slice(after.arguments[item.argument].start,after.arguments[item.argument].end))!==item.sha256)throw Error('原始载荷被改变');
const resourceArgument=after.arguments[0];
const resources=JSON.parse(updated.slice(resourceArgument.start,resourceArgument.end));
const receipt={input,output,inputSha256:hash(original),sha256:hash(result),bytes:Buffer.byteLength(result),preservedPayloads:preserved,applicationResourcesPreserved:!resourceSource,applicationResourceCount:Object.keys(resources).length,resourceSource,resourcePayloadSha256:hash(updated.slice(resourceArgument.start,resourceArgument.end)),mode:'experience',defaultAutoplay:false,display:'native'};
writeFileSync(output+'.receipt.json',JSON.stringify(receipt,null,2));console.log(JSON.stringify(receipt));
