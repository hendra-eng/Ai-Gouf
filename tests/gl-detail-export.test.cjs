const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const ExcelJS = require('exceljs');

// Test builder and the actual shared Excel renderer, without loading browser-only PDF dependencies.
function compile(source, suffix = '') {
  const code = ts.transpileModule(source + suffix, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true } }).outputText;
  const mod = { exports: {} };
  new Function('require', 'module', 'exports', code)(require, mod, mod.exports);
  return mod.exports;
}
const { buildGlDetailReport, GL_DETAIL_COLUMNS } = compile(fs.readFileSync(path.join(__dirname, '../src/lib/glDetailExport.ts'), 'utf8'));
const printer = fs.readFileSync(path.join(__dirname, '../src/lib/printExport.ts'), 'utf8');
const { buildExcel } = compile("import ExcelJS from 'exceljs';\nconst printedAt = () => 'test';\n" +
  printer.slice(printer.indexOf('async function buildExcel('), printer.indexOf('// ── PDF ──')), '\nexport { buildExcel };');
const mk = (date, id, seq, lineNo, debit, credit, difference = 0) => ({
  date, journal_id: id, number: id, source: 'Journal Entry', description: 'Test', debit, credit,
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
  assert.equal(ws.getCell('J7').value,20);
  assert.equal(ws.getCell('B6').fill.fgColor.argb,'FF1E293B');
  assert.equal(ws.autoFilter,'B6:BN11');
  if (process.env.GL_DETAIL_TEST_XLSX) fs.writeFileSync(process.env.GL_DETAIL_TEST_XLSX,Buffer.from(await blob.arrayBuffer()));
  console.log('GL Detail export: 65 columns, order, balances, validation, XLSX types and template passed.');
}
main().catch(e=>{console.error(e);process.exitCode=1;});
