/** 在原组件库上发布介绍首页，保留原iframe和组件目录。 */
import fs from 'node:fs';import path from 'node:path';import {createHash} from 'node:crypto';
const repo=path.resolve(import.meta.dirname,'../..'),dist=path.join(repo,'dashboard-web/storybook-static');
const homepage=path.join(repo,'website/public/index.html');const html=fs.readFileSync(homepage,'utf8');
if(!html.includes('data-site-release="20261215-1"')||!html.includes('getDownloadContent'))throw Error('缺少当前已验收介绍页');
if(!fs.existsSync(path.join(dist,'iframe.html')))throw Error('原组件展示未构建');
fs.copyFileSync(path.join(dist,'index.html'),path.join(dist,'components.html'));
const preview=path.join(dist,'iframe.html');
const redirect='<script>if(new URLSearchParams(location.search).get("id")==="产品展示-产品与组件--showcase")location.replace("./index.html");</script>';
fs.writeFileSync(preview,fs.readFileSync(preview,'utf8').replace('<head>','<head>'+redirect));
fs.copyFileSync(homepage,path.join(dist,'index.html'));fs.copyFileSync(homepage,path.join(dist,'brief.html'));
fs.writeFileSync(path.join(dist,'site-version.json'),JSON.stringify({release:'20261215-1',sha256:createHash('sha256').update(html).digest('hex'),pages:15,modules:13,source:'公开合成演示',routes:['./','brief.html','components.html','iframe.html']}));
console.log('15页介绍首页、组件库和旧iframe均已准备');
