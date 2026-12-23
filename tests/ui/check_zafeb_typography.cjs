/* Regression check: node tests/ui/check_zafeb_typography.cjs */
const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const ts = require('typescript');
const postcss = require('postcss');
const css = fs.readFileSync('src/styles/zafeb-typography.css', 'utf8');
postcss.parse(css);
const layout = fs.readFileSync('src/app/layout.tsx','utf8');
assert(layout.includes('salesFont.variable') && layout.includes('zafeb-ui'));
assert(layout.indexOf('zafeb-typography.css') > layout.indexOf('zafeb-dropdowns.css'));
assert(layout.indexOf('zafeb-typography.css') > layout.indexOf('zafeb-data-tables.css'));
assert(fs.readFileSync('src/app/transactions/sales/components/salesFont.ts','utf8').includes('--font-zafeb-ui'));
assert(fs.readFileSync('src/components/AppLayout.tsx','utf8').includes('zafeb-workspace'));
assert(css.includes('@media screen') && css.includes('tabular-nums') && css.includes('flex-wrap: wrap'));
assert(css.includes('#invoice-preview-doc') && css.includes('#bill-preview-doc') && css.includes('.nav-wordmark'));
for(const role of ['page-title','page-description','section-title','section-heading','card-title','subsection-title','section-description','kpi-label','kpi-value','kpi-compact','kpi-hero']) assert(css.includes('[data-zafeb-type="'+role+'"]'),role);
let files=0,roleCount=0,headers=0;
function scan(dir){
 for(const e of fs.readdirSync(dir,{withFileTypes:true})){
  const f=path.join(dir,e.name);
  if(e.isDirectory())scan(f);
  else if(/\.(tsx|jsx)$/.test(f)){
   files++;
   const src=fs.readFileSync(f,'utf8');
   const count=(src.match(/\bdata-zafeb-type=/g)||[]).length;
   roleCount+=count;
   headers+=(src.match(/\bdata-zafeb-header=/g)||[]).length;
   if(count){
    const sf=ts.createSourceFile(f,src,ts.ScriptTarget.Latest,true,f.endsWith('.tsx')?ts.ScriptKind.TSX:ts.ScriptKind.JSX);
    assert.equal(sf.parseDiagnostics.length,0,'JSX parse '+f);
   }
  }
 }
}
scan('src');
assert(roleCount>500,'Roles not installed');
assert(headers>30,'Page header layout not installed');
console.log({componentFilesScanned:files,typographyRoles:roleCount,headerLayouts:headers,result:'PASS'});
