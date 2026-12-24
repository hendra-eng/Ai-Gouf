const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const ExcelJS = require('exceljs');

// Test builder and the actual shared Excel renderer, without loading browser-only PDF dependencies.
function compile(source, suffix = '', resolver = require) {
  const code = ts.transpileModule(source + suffix, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true } }).outputText;
  const mod = { exports: {} };
  new Function('require', 'module', 'exports', code)(resolver, mod, mod.exports);
  return mod.exports;
}
const { buildGlDetailReport, GL_DETAIL_COLUMNS } = compile(fs.readFileSync(path.join(__dirname, '../src/lib/glDetailExport.ts'), 'utf8'));
const printer = fs.readFileSync(path.join(__dirname, '../src/lib/printExport.ts'), 'utf8');
const layout = compile(fs.readFileSync(path.join(__dirname, '../src/lib/glExcelLayout.ts'), 'utf8'));
const { buildExcel } = compile("import { formatGlExportTable } from './glExcelLayout';\nimport ExcelJS from 'exceljs';\nconst printedAt = () => 'test';\n" +
  printer.slice(printer.indexOf('async function buildExcel('), printer.indexOf('// ── PDF ──')), '\nexport { buildExcel };', id => id === './glExcelLayout' ? layout : require(id));
const mk = (date, id, seq, lineNo, debit, credit, difference = 0) => ({
  date, journal_id: id, number: 'TX-' + id, source: 'Journal Entry', description: 'Test', debit, credit,
  detail: { posting_sequence: seq, journal_line_no: lineNo, journal_no: 'JV-' + id, journal_difference_idr: difference, journal_validation: difference ? 'Unbalanced' : 'Balanced' },
});
const account = (code, initial, lines, basis = 'cumulative') => ({
  account_code: code, account_name: code, opening_balance: initial, normal_balance: 'DEBIT', balance_basis: basis, lines,
});
async function main() {
  const gl = {
    detail_company: {company_code:'001', company_name:'Test'},
    filter: { start_date:'2026-12-01', end_date:'2027-01-31', status_filter:'posted' },
    accounts: [
      account('100', 100, [mk('2026-12-10','B',2,2,0,5), mk('2026-12-10','A',1,1,20,0)]),
      account('600', 30, [mk('2026-12-10','A',1,2,0,20), mk('2026-12-10','B',2,1,5,0), mk('2027-01-01','C',3,1,10,0,10)], 'ytd'),
    ],
  };
  const r = buildGlDetailReport(gl,'Test');
  assert.equal(GL_DETAIL_COLUMNS.length,65);
  assert.equal(new Set(GL_DETAIL_COLUMNS.map(c=>c.key)).size,65);
  assert.deepEqual(GL_DETAIL_COLUMNS.slice(5,14).map(c=>c.key),[
    'source_module','line_description','debit_idr','credit_idr','net_movement_idr',
    'opening_balance_idr','running_balance_idr','transaction_no','journal_difference_idr',
  ]);
  assert.deepEqual(r.table.rows.map(x=>x.journal_id),['A','A','B','B','C']);
  assert.deepEqual(r.table.rows.map(x=>x.journal_line_no),[1,2,1,2,1]);
  assert.deepEqual(r.table.rows.map(x=>x.opening_balance_idr),[100,30,null,null,0]);
  assert.deepEqual(r.table.rows.map(x=>x.running_balance_idr),[120,10,15,115,10]);
  assert.equal(r.table.rows[4].journal_difference_idr,10);
  assert.equal(r.table.totals.debit_idr,35);
  assert.equal(r.table.totals.credit_idr,25);
  const filtered = buildGlDetailReport({...gl,accounts:[gl.accounts[0]]}, 'Test');
  assert.equal(filtered.table.rows[0].journal_validation,'Balanced');
  assert.throws(()=>buildGlDetailReport({...gl,detail_company:undefined}, 'Test'));
  const blob = await buildExcel(r);
  const wb = new ExcelJS.Workbook();
  await wb.xlsx.load(Buffer.from(await blob.arrayBuffer()));
  const ws = wb.getWorksheet(1);
  assert.equal(ws.getCell('B6').value,'Transaction Date');
  assert.equal(ws.getCell('BN6').value,'Last Modified At');
  assert.equal(ws.getCell('A6').value,null);
  assert.equal(ws.getCell('B7').value.toISOString().slice(0,10),'2026-12-10');
  assert.deepEqual(['G6','H6','I6','J6','K6','L6','M6','N6','O6'].map(a=>ws.getCell(a).value),[
    'Source Module','Line Description','Debit (IDR)','Credit (IDR)','Net Movement (IDR)',
    'Opening Balance (IDR)','Running Balance (IDR)','Transaction No.','Journal Difference (IDR)',
  ]);
  assert.deepEqual(['G7','H7','I7','J7','K7','L7','M7','N7','O7'].map(a=>ws.getCell(a).value),[
    'Journal Entry','Test',20,0,20,100,120,'TX-A',0,
  ]);
  assert.deepEqual([7,8,9,10,11].map(row=>ws.getCell(row,14).value),['TX-A','TX-A','TX-B','TX-B','TX-C']);
  assert.deepEqual([7,8,9,10,11].map(row=>ws.getCell(row,13).value),[120,10,15,115,10]);
  assert.equal(ws.getCell('H12').value,'TOTAL');
  assert.equal(ws.getCell('I12').value,35);
  assert.equal(ws.getCell('J12').value,25);
  assert.equal(ws.getCell('K12').value,10);
  assert.equal(ws.getCell('N12').value,null);
  assert.equal(ws.getCell('B6').fill.fgColor.argb,'FF1E293B');
  assert.equal(ws.autoFilter,'B6:BN11');
  for (let c=2;c<=66;c++) {
    assert.equal(ws.getCell(6,c).alignment.horizontal,'center');
    assert.equal(ws.getCell(6,c).alignment.vertical,'middle');
    assert.equal(ws.getCell(6,c).alignment.wrapText,true);
  }
  assert.equal(ws.getCell('B7').alignment.horizontal,'center'); // date
  assert.equal(ws.getCell('C7').alignment.horizontal,'center'); // voucher
  assert.equal(ws.getCell('H7').alignment.horizontal,'left'); // description
  assert.equal(ws.getCell('I7').alignment.horizontal,'right'); // debit
  assert.equal(ws.getCell('M7').alignment.horizontal,'right'); // running balance
  assert.equal(ws.getCell('N7').alignment.horizontal,'center'); // transaction number
  assert.equal(ws.getCell('I7').numFmt,'#,##0.00');
  assert.equal(ws.getCell('M7').numFmt,'#,##0.00');
  assert.equal(ws.getCell('N7').numFmt,undefined);
  assert.equal(ws.getCell('O7').numFmt,'#,##0.00');
  assert.equal(ws.getCell('S7').numFmt,'0'); // fiscal year, not 2,026
  assert.equal(ws.getCell('I7').value,20);
  assert.equal(ws.getCell('A6').value,null);
  // GL by Account generic Excel branch (actual). Section rows remain left-aligned.
  const accountReport = { ...r, excelGutter:false, excelGlLayout:true, table: {
    columns: [{key:'date',header:'Date',width:14},{key:'description',header:'Description',width:48},{key:'debit',header:'Debit',type:'money',width:18}],
    rows:[{date:'100 – Account name'},{date:'2026-12-10',description:'A long description '.repeat(18),debit:80500000000}],
    rowStyles:['section',undefined], totals:{description:'GRAND TOTAL',debit:80500000000}
  }};
  const wa = new ExcelJS.Workbook(); await wa.xlsx.load(Buffer.from(await (await buildExcel(accountReport)).arrayBuffer()));
  const a = wa.getWorksheet(1);
  assert.equal(a.getCell('A6').alignment.horizontal,'center');
  assert.equal(a.getCell('A7').alignment.horizontal,'left');
  assert.equal(a.getCell('A8').alignment.horizontal,'center');
  assert.equal(a.getCell('B8').alignment.horizontal,'left');
  assert.equal(a.getCell('C8').alignment.horizontal,'right');
  assert.ok(a.getRow(8).height>30);
  assert.equal(a.getCell('C9').value,80500000000);
  // Working by Account sheet uses native formulas/merged section and existing header order.
  const working = new ExcelJS.Workbook(); const w = working.addWorksheet('GL');
  w.addRow(['heading']); w.addRow(['No','COA','Account Name','Transaction Date','MONTH','Ref No.','Description','Supplier/Customer','Debit','Credit','Balance','D/C','Category','Bank','Payment ID','Order ID','Refund','Room No./Recon No.','Notes','Transaction Status']);
  w.addRow(['SECTION']); w.mergeCells('A3:T3');
  w.addRow([1,'001','Bank',new Date('2026-12-01'),12,'JV001','Very long description '.repeat(12),'Customer',125000000,0,{formula:'I4-J4',result:125000000},'Dr','Operating','Bank','PAY001','ORDER01','Refund','R01','Notes','Posted']);
  w.getCell('K4').numFmt='#,##0.00';
  for (let c=1;c<=20;c++) w.getColumn(c).width=8.43;
  layout.formatGlExportTable(w,{headerRow:2,firstCol:1,lastCol:20,firstDataRow:4});
  assert.equal(w.getCell('N2').alignment.horizontal,'center');
  assert.equal(w.getCell('R2').alignment.horizontal,'center');
  assert.equal(w.getCell('S2').alignment.horizontal,'center');
  assert.equal(w.getCell('B4').alignment.horizontal,'center');
  assert.equal(w.getCell('C4').alignment.horizontal,'left');
  assert.equal(w.getCell('I4').alignment.horizontal,'right');
  assert.equal(w.getCell('Q4').alignment.horizontal,'center');
  assert.equal(w.getCell('K4').formula,'I4-J4');
  assert.equal(w.getCell('K4').numFmt,'#,##0.00');
  assert.ok(w.getColumn(7).width>w.getColumn(1).width);
  assert.ok(w.getCell('A3').isMerged);
  assert.ok(w.getRow(4).height>30);
  // Working detail retains green header; generic non-GL exports remain unchanged.
  const wg = new ExcelJS.Workbook(); await wg.xlsx.load(Buffer.from(await (await buildExcel({...r,excelGlWorking:true})).arrayBuffer()));
  assert.equal(wg.getWorksheet(1).getCell('B6').fill.fgColor.argb,'FF0F7D4E');
  const wn = new ExcelJS.Workbook(); await wn.xlsx.load(Buffer.from(await (await buildExcel({...accountReport,excelGlLayout:false})).arrayBuffer()));
  assert.equal(wn.getWorksheet(1).getCell('A6').alignment.horizontal,undefined);

  if (process.env.GL_DETAIL_TEST_XLSX) fs.writeFileSync(process.env.GL_DETAIL_TEST_XLSX,Buffer.from(await blob.arrayBuffer()));
  // Optional: validate alignment against the real exported file provided by the user, without changing that file.
  if (process.env.GL_DETAIL_INPUT_XLSX) {
    const actual = new ExcelJS.Workbook(); await actual.xlsx.readFile(process.env.GL_DETAIL_INPUT_XLSX);
    const sheet = actual.getWorksheet(1);
    const values = () => {
      const result = [];
      for (let row=1;row<=sheet.rowCount;row++) for (let col=1;col<=66;col++) {
        const cell = sheet.getCell(row,col);
        result.push([cell.address,cell.value,cell.numFmt]);
      }
      return JSON.stringify(result);
    };
    const before = values();
    layout.formatGlExportTable(sheet,{headerRow:6,firstCol:2,lastCol:66,firstDataRow:7});
    assert.equal(values(),before);
    for(let col=2;col<=66;col++) assert.equal(sheet.getCell(6,col).alignment.horizontal,'center');
    const colOf = header => {
      for (let col=2;col<=66;col++) if (sheet.getCell(6,col).text===header) return col;
      throw new Error('Missing header: '+header);
    };
    assert.equal(sheet.getCell(7,colOf('Debit (IDR)')).alignment.horizontal,'right');
    assert.equal(sheet.getCell(7,colOf('Line Description')).alignment.horizontal,'left');
    assert.equal(sheet.getCell(7,colOf('Transaction No.')).alignment.horizontal,'center');
    assert.equal(sheet.getCell('B7').alignment.horizontal,'center');
    console.log('User export: all 65 headers centered; existing values, types and number formats unchanged.');
  }
  console.log('GL Detail + GL by Account: XLSX alignment, widths, wrapping, totals, formulas, scope and original export checks passed.');
}
main().catch(e=>{console.error(e);process.exitCode=1;});
