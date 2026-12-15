import fs from 'node:fs';
const css=fs.readFileSync(new URL('../public/product-theme.css',import.meta.url),'utf8')+'\n'+fs.readFileSync(new URL('../public/product-brand.css',import.meta.url),'utf8');
export function enhanceTheme(html) {
 const begin='  /* sjtu-product-theme-start */', end='  /* sjtu-product-theme-end */';
 html=html.replace(/  \/\* sjtu-product-theme-start \*\/[\s\S]*?  \/\* sjtu-product-theme-end \*\/\n/,'');
 const anchor='  documents[path]=html;building.delete(path);return html;';
 if(html.split(anchor).length!==2) throw new Error('无法定位内嵌产品主题装配');
 const hook=begin+'\n  html=html.replace(\'</head>\',\'<style data-product-theme="20261216">\'+ '+JSON.stringify(css)+' +\'</style></head>\');\n'+end+'\n';
 return html.replace(anchor,hook+anchor);
}
