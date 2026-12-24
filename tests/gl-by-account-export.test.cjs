const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const ExcelJS = require('exceljs');

const read = name => fs.readFileSync(path.join(__dirname, '../src/lib', name + '.ts'), 'utf8');
function compile(source, resolve = require) {
  const code = ts.transpileModule(source, { compilerOptions: {
    module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020, esModuleInterop: true,
  }}).outputText;
  const mod = { exports: {} };
  new Function('require', 'module', 'exports', code)(resolve, mod, mod.exports);
  return mod.exports;
}
const layout = compile(read('glExcelLayout'));
const helpers = {
  './glExcelLayout': layout,
  './glDetailExcel': compile(read('glDetailExcel')),
  './transactionTime': compile(read('transactionTime')),
};
const resolve = name => helpers[name] || require(name);
const { buildGlByAccountReport, buildGlByAccountWorkingExcel, GL_BY_ACCOUNT_COLUMNS } = compile(read('glByAccountExport'), resolve);
const printer = read('printExport');
const { buildExcel } = compile("import { buildGlDetailExcel } from './glDetailExcel';\nimport { formatGlExportTable } from './glExcelLayout';\nimport ExcelJS from 'exceljs';\nconst printedAt = () => 'test';\n" +
  printer.slice(printer.indexOf('async function buildExcel('), printer.indexOf('// ── PDF ──')) + '\nexport { buildExcel };', resolve);
const longDescription = 'Pelunasan piutang — original long description. '.repeat(25);
const headers = ['Date','Journal No.','Source','Ref. No.','Description','Debit','Credit','Balance'];
const gl = {
  filter: { start_date:'2026-12-01', end_date:'2027-01-31', status_filter:'posted', include:'selected', account_codes:['001','002','003'] },
  totals: { accounts:3, lines:4, debit:112500000, credit:12220000 },
  accounts: [
    { account_code:'001', account_name:'Bank', opening_balance:0, total_debit:110000000,total_credit:2220000,closing_balance:107780000,
      balance_basis:'cumulative', monthly:[{month:'2026-12',debit:110000000,credit:2220000,closing_balance:107780000}],
      lines:[
        { date:'2026-12-01', journal_voucher_no:'JV-2026-000001', source:'Other', number:'OT-2026-0001', description:'Setoran modal',debit:100000000,credit:0,balance:100000000 },
        { date:'2026-12-23', journal_voucher_no:'JV-2026-000004', source:'Cash & Bank', number:'CP-2612-0001', description:'Pelunasan utang',debit:0,credit:2220000,balance:97780000 },
        { date:'2026-12-23', journal_voucher_no:'JV-2026-000005', source:'Cash & Bank', number:'CR-2612-0001', description:longDescription,debit:10000000,credit:0,balance:107780000 },
      ] },
    { account_code:'002', account_name:'Payable', opening_balance:-10000000,total_debit:0,total_credit:0,closing_balance:-10000000,balance_basis:'cumulative',monthly:[],lines:[] },
    { account_code:'003', account_name:'Expense', opening_balance:10000000,total_debit:2500000,total_credit:0,closing_balance:2500000,balance_basis:'ytd',monthly:[],
      lines:[{ date:'2027-01-01', source:'Journal Entry', number:'JE-001', description:'Expenses',debit:2500000,credit:0,balance:2500000,year_reset:true }] },
  ],
};

async function readSheet(blob) {
  const wb = new ExcelJS.Workbook(); await wb.xlsx.load(Buffer.from(await blob.arrayBuffer())); return wb.getWorksheet(1);
}
function checkSheet(ws, headerRow, expectedHeaderColor) {
  assert.equal(ws.columnCount,8);
  assert.deepEqual(ws.getRow(headerRow).values.slice(1),headers);
  for(let c=1;c<=8;c++) {
    assert.equal(ws.getCell(headerRow,c).alignment.horizontal,'center');
    assert.equal(ws.getCell(headerRow,c).alignment.vertical,'middle');
    assert.ok(!ws.getCell(headerRow,c).alignment.wrapText);
    assert.ok(!ws.getCell(headerRow,c).alignment.shrinkToFit);
    assert.ok(ws.getColumn(c).width>=Math.ceil(headers[c-1].length*1.05)+5);
    assert.equal(ws.getCell(headerRow,c).font.name,'Calibri');
    assert.equal(ws.getCell(headerRow,c).font.size,11);
    assert.equal(ws.getCell(headerRow,c).font.bold,true);
    assert.equal(ws.getCell(headerRow,c).fill.fgColor.argb,expectedHeaderColor);
  }
  assert.equal(ws.getRow(headerRow).height,28);
  assert.equal(ws.views[0].showGridLines,false);
  assert.equal(ws.views[0].ySplit,headerRow);
  assert.equal(ws.autoFilter,`A${headerRow}:H${ws.rowCount}`);
  assert.equal(ws.getCell('A1').font.size,14);
  assert.equal(ws.getCell('A2').font.size,12);
  assert.equal(ws.getCell('A3').font.size,10);
  assert.equal(ws.getCell('A4').font.size,9);
  assert.ok(ws.getCell(headerRow+1,1).isMerged);
  assert.equal(ws.getCell(headerRow+1,1).fill.fgColor.argb,'FFD9E4EC');
  const data = [];
  for (let i=headerRow+1;i<=ws.rowCount;i++) data.push(ws.getRow(i));
  const desc = text => data.filter(r=>r.getCell(5).value===text);
  assert.equal(desc('Opening Balance').length,3);
  assert.equal(desc('Total Movement').length,3);
  assert.equal(desc('Closing Balance').length,3);
  assert.deepEqual(desc('Opening Balance').map(r=>r.getCell(8).value),[0,-10000000,10000000]);
  assert.deepEqual(desc('Closing Balance').map(r=>r.getCell(8).value),[107780000,-10000000,2500000]);
  assert.deepEqual(desc('Total Movement').map(r=>[r.getCell(6).value,r.getCell(7).value,r.getCell(8).value]),[[110000000,2220000,null],[0,0,null],[2500000,0,null]]);
  for(const row of [...desc('Total Movement'),...desc('Closing Balance')]) assert.equal(row.getCell(5).font.bold,true);
  const first = data.find(r=>r.getCell(5).value==='Setoran modal');
  assert.equal(first.getCell(1).value.toISOString().slice(0,10),'2026-12-01');
  assert.deepEqual(Array.from({length:7},(_,i)=>first.getCell(i+2).value),['JV-2026-000001','Other','OT-2026-0001','Setoran modal',100000000,0,100000000]);
  assert.equal(first.getCell(2).alignment.horizontal,'left');
  assert.equal(first.getCell(5).alignment.horizontal,'left');
  assert.equal(first.getCell(6).alignment.horizontal,'right');
  const reset = data.find(r=>String(r.getCell(5).value).includes('Fiscal year 2027'));
  assert.ok(reset);
  const expense=data.find(r=>r.getCell(5).value==='Expenses');
  assert.equal(expense.getCell(2).value,'-');
  assert.equal(expense.getCell(8).value,2500000);
  const tx = data.filter(r=>r.getCell(1).value instanceof Date);
  for(const row of tx) {
    assert.equal(row.height,15);
    const align=['center','left','left','left','left','right','right','right'];
    for(let c=1;c<=8;c++) {
      const cell=row.getCell(c);
      assert.equal(cell.alignment.horizontal,align[c-1]);
      assert.equal(cell.alignment.vertical,'middle');
      assert.ok(!cell.alignment.wrapText);
      assert.ok(!cell.alignment.shrinkToFit);
      assert.equal(cell.font.name,'Calibri');
      assert.equal(cell.font.size,11);
      assert.notEqual(cell.value,null);
    }
    assert.equal(row.getCell(1).numFmt,'dd/mm/yyyy');
    for(let c=6;c<=8;c++) assert.equal(row.getCell(c).numFmt,'#,##0.00;-#,##0.00;"-"');
  }
  assert.deepEqual(tx.map(row=>row.getCell(1).fill.fgColor.argb),['FFFFFFFF','FFF3F6F8','FFFFFFFF','FFFFFFFF']);
  assert.equal(tx[2].getCell(5).value,longDescription);
  assert.equal(ws.getColumn(5).width,48);
  for (const row of desc('Opening Balance')) {
    assert.equal(row.getCell(5).font.italic,true);
    assert.equal(row.getCell(5).fill.fgColor.argb,'FFFFFFFF');
  }
  for(const row of desc('Total Movement')) {
    assert.equal(row.getCell(5).border.top.style,'thin');
    assert.equal(row.getCell(5).fill.fgColor.argb,'FFFFFFFF');
  }
  for(const row of desc('Closing Balance')) assert.equal(row.getCell(5).fill.fgColor.argb,'FFE2EBF2');
  assert.equal(ws.getCell(ws.rowCount,5).value,'Closing Balance');
  assert.equal(ws.getCell(ws.rowCount,8).value,2500000);
  assert.ok(!data.some(r=>String(r.getCell(5).value).startsWith('Balance end of')));
}
async function main(){
  assert.deepEqual(GL_BY_ACCOUNT_COLUMNS.map(c=>c.header),headers);
  const report=buildGlByAccountReport(gl,'Test Co','Tester',code=>'DISPLAY-'+code);
  assert.equal(report.table.rows.length,17); // 3 sections, 3x opening/movement/closing, 4 lines, 1 fiscal reset
  assert.equal(report.table.rows[0].date,'DISPLAY-001 — Bank');
  assert.equal(report.excelGlWorking,false);
  const ws=await readSheet(await buildExcel(report));
  checkSheet(ws,6,'FF203648');
  const working={...gl,filter:{...gl.filter,status_filter:'all'}};
  const wr=buildGlByAccountReport(working,'Test Co','Tester');
  assert.equal(wr.excelGlWorking,true);
  const w=await readSheet(await buildGlByAccountWorkingExcel(working,wr));
  assert.equal(w.name,'GL by Account');
  assert.equal(w.getCell('A1').value,'Test Co');
  assert.equal(w.getCell('A2').value,'General Ledger');
  checkSheet(w,6,'FF203648');
  assert.ok(w.getCell('A7').isMerged);
  assert.ok(!w.getColumn(8).hidden);
  // No activity and no accounts should not create synthetic transactions or extra columns.
  const empty={...gl,accounts:[]};
  const er=buildGlByAccountReport(empty,'Empty'); assert.equal(er.table.rows.length,0);
  const e=await readSheet(await buildExcel(er)); assert.equal(e.columnCount,8);
  if(process.env.GL_BY_ACCOUNT_TEST_XLSX) fs.writeFileSync(process.env.GL_BY_ACCOUNT_TEST_XLSX,Buffer.from(await (await buildExcel(report)).arrayBuffer()));
  console.log('GL by Account: both scopes, exact 8 columns, account sections, balances, fiscal reset, totals, styles and empty data passed.');
}
main().catch(e=>{console.error(e);process.exitCode=1});
