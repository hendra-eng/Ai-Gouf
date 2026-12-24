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
const detailExcel = compile(fs.readFileSync(path.join(__dirname, '../src/lib/glDetailExcel.ts'), 'utf8'));
const { buildExcel } = compile("import { buildGlDetailExcel } from './glDetailExcel';\nimport { formatGlExportTable } from './glExcelLayout';\nimport ExcelJS from 'exceljs';\nconst printedAt = () => 'test';\n" +
  printer.slice(printer.indexOf('async function buildExcel('), printer.indexOf('// ── PDF ──')), '\nexport { buildExcel };', id => id === './glExcelLayout' ? layout : id === './glDetailExcel' ? detailExcel : require(id));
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
  const longDescription = 'Full description that must be preserved in the Excel formula bar. '.repeat(15);
  gl.accounts[0].lines[1].description = longDescription;
  gl.accounts[0].lines[1].detail.reference_no = '001-REF';
  gl.accounts[0].lines[1].detail.journal_status = 'Posted';
  gl.accounts[0].lines[1].detail.posted_at = '2026-12-10T12:00:00.123456+00:00';
  const r = buildGlDetailReport(gl,'Test');
  assert.equal(GL_DETAIL_COLUMNS.length,18);
  assert.equal(new Set(GL_DETAIL_COLUMNS.map(c=>c.key)).size,18);
  assert.deepEqual(GL_DETAIL_COLUMNS.slice(5,14).map(c=>c.key),[
    'source_module','line_description','debit_idr','credit_idr','net_movement_idr',
    'opening_balance_idr','running_balance_idr','transaction_no','journal_difference_idr',
  ]);
  assert.deepEqual(r.table.rows.map(x=>x.journal_no),['JV-A','JV-A','JV-B','JV-B','JV-C']);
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
  const expectedHeaders = ['Transaction Date','Journal No.','Journal Line No.','Account Code','Account Name','Source Module','Line Description','Debit (IDR)','Credit (IDR)','Net Movement (IDR)','Opening Balance (IDR)','Running Balance (IDR)','Transaction No.','Journal Difference (IDR)','Journal Validation','Reference No.','Journal Status','Posted At'];
  assert.equal(ws.columnCount,19); // 18 data columns + existing gutter
  assert.deepEqual(Array.from({length:18},(_,i)=>ws.getCell(6,i+2).value),expectedHeaders);
  assert.equal(ws.getCell('A6').value,null);
  assert.equal(ws.getCell('B7').value.toISOString().slice(0,10),'2026-12-10');
  assert.equal(ws.getCell('B7').numFmt,'dd/mm/yyyy');
  assert.deepEqual(['G7','H7','I7','J7','K7','L7','M7','N7','O7','P7','Q7','R7','S7'].map(a=>ws.getCell(a).value),[
    'Journal Entry',longDescription,20,0,20,100,120,'TX-A',0,'Balanced','001-REF','Posted','2026-12-10T12:00:00.123456+00:00',
  ]);
  assert.deepEqual([7,8,9,10,11].map(row=>ws.getCell(row,14).value),['TX-A','TX-A','TX-B','TX-B','TX-C']);
  assert.deepEqual([7,8,9,10,11].map(row=>ws.getCell(row,13).value),[120,10,15,115,10]);
  assert.equal(ws.getCell('L9').value,'-'); // no repeated opening amount, not an invented zero
  assert.equal(ws.getCell('L11').value,0); // fiscal reset stays numeric
  assert.equal(ws.getCell('Q8').value,'-');
  assert.equal(ws.getCell('R8').value,'-');
  assert.equal(ws.getCell('S8').value,'-');
  assert.equal(ws.getCell('H12').value,'TOTAL');
  assert.equal(ws.getCell('I12').value,35);
  assert.equal(ws.getCell('J12').value,25);
  assert.equal(ws.getCell('K12').value,10);
  assert.equal(ws.getCell('N12').value,null);
  for(const c of [2,3,4,5,6,7,12,13,14,15,16,17,18,19]) assert.equal(ws.getCell(12,c).value,null);
  assert.equal(ws.getCell('B1').font.name,'Calibri');
  assert.equal(ws.getCell('B1').font.size,14);
  assert.equal(ws.getCell('B2').font.size,12);
  assert.equal(ws.getCell('B3').font.size,10);
  assert.equal(ws.getCell('B4').font.size,9);
  assert.equal(ws.getRow(6).height,28);
  assert.equal(ws.autoFilter,'B6:S11');
  assert.equal(ws.views[0].showGridLines,false);
  assert.equal(ws.views[0].ySplit,6);
  const aligned = ['center','left','center','center','left','left','left','right','right','right','right','right','left','right','center','left','center','center'];
  for (let c=2;c<=19;c++) {
    const h = ws.getCell(6,c);
    assert.equal(h.fill.fgColor.argb,'FF203648');
    assert.equal(h.font.bold,true);
    assert.equal(h.font.size,11);
    assert.equal(h.alignment.horizontal,'center');
    assert.equal(h.alignment.vertical,'middle');
    assert.ok(!h.alignment.wrapText);
    assert.ok(!h.alignment.shrinkToFit);
    assert.ok(ws.getColumn(c).width>=Math.ceil(expectedHeaders[c-2].length*1.05)+5);
    for(let row=7;row<=11;row++){
      const cell=ws.getCell(row,c);
      assert.notEqual(cell.value,null);
      assert.equal(cell.alignment.horizontal,aligned[c-2]);
      assert.equal(cell.alignment.vertical,'middle');
      assert.ok(!cell.alignment.wrapText);
      assert.ok(!cell.alignment.shrinkToFit);
      assert.equal(cell.font.name,'Calibri');
      assert.equal(cell.font.size,11);
      assert.equal(ws.getRow(row).height,15);
      assert.equal(cell.fill.fgColor.argb,row%2===1?'FFFFFFFF':'FFF3F6F8');
    }
    const total=ws.getCell(12,c);
    assert.equal(total.font.bold,true);
    assert.equal(total.fill.fgColor.argb,'FFE2EBF2');
    assert.equal(total.border.top.style,'thin');
  }
  assert.equal(ws.getColumn(8).width,48);
  assert.equal(ws.getColumn(17).width,22);
  assert.equal(ws.getCell('I7').numFmt,'#,##0.00;-#,##0.00;"-"');
  assert.equal(ws.getCell('J7').value,0); // numeric zero is retained, displayed as dash
  assert.equal(ws.getCell('E7').value,'100'); // account code is preserved as text
  assert.equal(ws.getCell('H7').value,longDescription); // no truncation in stored value
  const empty = buildGlDetailReport({...gl,accounts:[]},'Test');
  const we = new ExcelJS.Workbook(); await we.xlsx.load(Buffer.from(await (await buildExcel(empty)).arrayBuffer()));
  assert.equal(we.getWorksheet(1).autoFilter,'B6:S6');
  assert.equal(we.getWorksheet(1).getCell('H7').value,'TOTAL');
  assert.equal(we.getWorksheet(1).getCell('I7').value,0);
  assert.equal(we.getWorksheet(1).getCell('I7').numFmt,'#,##0.00;-#,##0.00;0.00');
  assert.equal(we.getWorksheet(1).getCell('L7').value,null);
  // GL by Account generic Excel branch (actual). Section rows remain left-aligned.
  const accountReport = { ...r, excelGlDetail:false, excelGutter:false, excelGlLayout:true, table: {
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
  // Both detail scopes share the new navy design; generic non-GL exports remain unchanged.
  const workingDetail=buildGlDetailReport({...gl,filter:{...gl.filter,status_filter:'all'}},'Test');
  assert.match(workingDetail.subtitle,/Working/);
  const wg = new ExcelJS.Workbook(); await wg.xlsx.load(Buffer.from(await (await buildExcel(workingDetail)).arrayBuffer()));
  assert.equal(wg.getWorksheet(1).getCell('B6').fill.fgColor.argb,'FF203648');
  const wn = new ExcelJS.Workbook(); await wn.xlsx.load(Buffer.from(await (await buildExcel({...accountReport,excelGlLayout:false})).arrayBuffer()));
  assert.equal(wn.getWorksheet(1).getCell('A6').alignment.horizontal,undefined);

  if (process.env.GL_DETAIL_TEST_XLSX) fs.writeFileSync(process.env.GL_DETAIL_TEST_XLSX,Buffer.from(await blob.arrayBuffer()));
  // Optional: exercise the real uploaded export's existing values through the actual
  // compact renderer. Preserve IDs, date/amount types, transaction order and totals.
  if (process.env.GL_DETAIL_INPUT_XLSX) {
    const actual = new ExcelJS.Workbook(); await actual.xlsx.readFile(process.env.GL_DETAIL_INPUT_XLSX);
    const sheet = actual.getWorksheet(1);
    const colOf = header => {
      for (let col=2;col<=sheet.columnCount;col++) if (sheet.getCell(6,col).text===header) return col;
      throw new Error('Missing header: '+header);
    };
    const readRow = row => Object.fromEntries(GL_DETAIL_COLUMNS.map(c=>{
      const v = sheet.getCell(row,colOf(c.header)).value;
      return [c.key,v instanceof Date ? v.toISOString().slice(0,10) : v];
    }));
    const realRows = Array.from({length:sheet.rowCount-7},(_,i)=>readRow(i+7));
    const realReport = {...r,table:{columns:GL_DETAIL_COLUMNS,rows:realRows,totals:readRow(sheet.rowCount)}};
    const actualBlob = await buildExcel(realReport);
    const output = new ExcelJS.Workbook(); await output.xlsx.load(Buffer.from(await actualBlob.arrayBuffer()));
    const result=output.getWorksheet(1);
    assert.equal(result.columnCount,19);
    assert.equal(result.rowCount,sheet.rowCount);
    assert.equal(result.getColumn(17).width,22);
    for(let row=7;row<=result.rowCount;row++) for(let c=0;c<18;c++){
      let expected=sheet.getCell(row,colOf(expectedHeaders[c])).value;
      if(expected==null || typeof expected==='string'&&!expected.trim()) expected=row===result.rowCount?null:'-';
      assert.deepEqual(result.getCell(row,c+2).value,expected);
    }
    if(process.env.GL_DETAIL_REAL_TEST_XLSX) fs.writeFileSync(process.env.GL_DETAIL_REAL_TEST_XLSX,Buffer.from(await actualBlob.arrayBuffer()));
    console.log('User export: all 18 retained fields, transaction order, numeric values, original descriptions, and totals verified after write/read.');
  }
  console.log('GL Detail: 18 columns, both scopes, missing/zero values, dates, order, totals, compact design and generic export regressions passed.');
}
main().catch(e=>{console.error(e);process.exitCode=1;});
