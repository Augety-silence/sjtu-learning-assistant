/** 为现有纵向 HTML 添加首尾下载页，逐字保留应用、资料与流程载荷。 */
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {mountScrollShowcase} from './product_gallery_scroll.mjs';
import {getDownloadContent} from './product_gallery_download.mjs';
const require=createRequire(import.meta.url);
let parse;
try {({parse}=require('@babel/parser'));}
catch {({parse}=require('../dashboard-web/node_modules/@babel/parser/lib/index.js'));}
const input=resolve(process.argv[2]),output=resolve(process.argv[3]);
if(input===output)throw Error('请保留原文件，指定独立输出');
const html=readFileSync(input,'utf8'),start=html.indexOf('<script>')+8,end=html.lastIndexOf('</script>');
if(start<8 || end<start)throw Error('缺少单文件执行入口');
const code=html.slice(start,end),call=parse(code,{sourceType:'script'}).program.body[0]?.expression;
if(call?.type!=='CallExpression' || call.arguments.length!==8)throw Error('不是受支持的 Gallery 格式');
const mount='(function(modules,plan,style){return ('+mountScrollShowcase.toString()+')(modules,plan,style,('+getDownloadContent.toString()+'));})';
const arg=call.arguments[3],updated=code.slice(0,arg.start)+mount+code.slice(arg.end);
const after=parse(updated,{sourceType:'script'}).program.body[0].expression;
const hash=value=>createHash('sha256').update(value).digest('hex');
const preserved=[0,1,2,4,5,6,7].map(i=>{
 const before=hash(code.slice(call.arguments[i].start,call.arguments[i].end));
 if(before!==hash(updated.slice(after.arguments[i].start,after.arguments[i].end)))throw Error('载荷被改变：'+i);
 return {argument:i,sha256:before};
});
const result=html.slice(0,start)+updated+html.slice(end);writeFileSync(output,result);
const receipt={mode:'scroll-with-downloads',input,output,previousSha256:hash(html),sha256:hash(result),bytes:Buffer.byteLength(result),pages:15,featureModules:13,preservedArguments:preserved,downloadRelease:'https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/v2.1.4',landingStartsPlayback:false};
writeFileSync(output+'.receipt.json',JSON.stringify(receipt,null,2));console.log(JSON.stringify(receipt));
