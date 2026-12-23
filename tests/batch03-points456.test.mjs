import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,writeFileSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {spawnSync} from 'node:child_process';
import {parseCashAmount} from '../src/app/transactions/bank-cash/lib/cashAmount.ts';
import {cashListFilter,cashListCsv} from '../src/app/transactions/bank-cash/lib/cashTransactionList.ts';
import {formatAccountingDate,formatAuditTime} from '../src/lib/transactionTime.ts';
import {buildJournalEntryPdf} from '../src/app/transactions/journal-entry/components/journalEntryPdfDocument.ts';

test('cash nominal IDR grouping, no silent million-to-ten conversion',()=>{
  for (const [input,expected] of [['10000000',1e7],['10.000.000',1e7],['10.000.000,00',1e7],['2220000',2220000],['12,34',12.34],['1234.56',1234.56],['1.234',1234]]) assert.equal(parseCashAmount(input),expected);
  for(const input of ['10.000000','1e7','-1','1,234,567','Infinity','9007199254740991']) assert(Number.isNaN(parseCashAmount(input)),input);
});
const fixtures=[{id:'1',tx_number:'CR-001',tx_date:'2026-12-22',direction:'receipt',status:'posted',bank_coa_id:'a',counterparty:'Customer',amount:1e7,lines:[{invoice_no:'INV-001'}]},{id:'2',tx_number:'CP-001',tx_date:'2026-12-23',direction:'payment',status:'draft',bank_coa_id:'b',counterparty:'=HYPERLINK("x")',amount:2220000,lines:[{invoice_no:'BILL-003'}]},{id:'3',tx_number:'CP-002',tx_date:'2026-12-21',direction:'payment',status:'reversed',bank_coa_id:'a',amount:5,lines:[]}];
const filter={search:'',status:'all',direction:'all',account:'all',descending:true};
test('cash transaction list filters all statuses, dates, accounts, invoice search',()=>{
  assert.deepEqual(cashListFilter(fixtures,filter).map(t=>t.id),['2','1','3']);
  assert.deepEqual(cashListFilter(fixtures,{...filter,search:'bill-003'}).map(t=>t.id),['2']);
  assert.deepEqual(cashListFilter(fixtures,{...filter,status:'reversed',direction:'payment',account:'a'}).map(t=>t.id),['3']);
  assert.equal(cashListFilter(fixtures,{...filter,account:'unknown'}).length,0);
});
test('CSV preserves numbers and neutralizes spreadsheet formula',()=>{
  const csv=cashListCsv(fixtures);
  assert.match(csv,/"2220000"/);
  assert.match(csv,/"'=HYPERLINK\(""x""\)"/);
});
test('calendar date is not shifted; audit times display actual instant',()=>{
  assert.equal(formatAccountingDate('2026-12-23'),'23 Dec 2026');
  assert.match(formatAuditTime('2026-12-23T16:15:00Z','Asia/Makassar'),/24 Dec 2026.*00:15/);
  assert.match(formatAuditTime('2026-12-23T16:15:00Z','Asia/Jakarta'),/23 Dec 2026.*23:15/);
  assert.match(formatAuditTime('2026-12-23T16:15:00'),/timezone unknown/);
});
test('real A4 PDF wraps header, journal descriptions and notes across pages',()=>{
  const lines=Array.from({length:36},(_,i)=>({account_code:i%2?'220002':'620006',account_name:i%2?'Accrued Expenses':'Utilities',cost_center:'Head Office',description:'STARTROW'+i+' Accrual December '.repeat(9)+' ENDROW'+i,debit:i%2?'0':'1500000',credit:i%2?'1500000':'0'}));
  const data={jeNumber:'JE-2026-12-00001',entryDate:'2026-12-23',period:'Dec 2026',sourceType:'Manual',description:'Long entry description '.repeat(10)+' ENDHEADER',sourceReference:'Ref-001',notes:'STARTNOTE '+'Detailed supporting information '.repeat(180)+' ENDNOTE',typeLabel:'Adjusting entry - Accrual',lines};
  const doc=buildJournalEntryPdf(data,{companyName:'PT RILWOOD JATI INDONESIA',printedBy:'Manager Testing'},null,new Date('2026-12-23T04:00:00Z'));
  assert(doc.getNumberOfPages()>=3);
  const dir=mkdtempSync(join(tmpdir(),'batch03-pdf-'));
  try {
    const path=join(dir,'test.pdf');writeFileSync(path,Buffer.from(doc.output('arraybuffer')));
    const out=spawnSync('pdftotext',['-layout',path,'-'],{encoding:'utf8'});
    if(out.error?.code==='ENOENT')return;
    assert.equal(out.status,0,out.stderr);
    for(const token of ['STARTROW0','ENDROW0','STARTROW35','ENDROW35','ENDHEADER','STARTNOTE','ENDNOTE','Balanced','Page 1 of'])assert(out.stdout.includes(token),token);
    const bbox=spawnSync('pdftotext',['-bbox',path,'-'],{encoding:'utf8'});assert.equal(bbox.status,0);
    for(const match of bbox.stdout.matchAll(/<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"/g)){
      const [x,y,X,Y]=match.slice(1).map(Number);assert(x>=0&&y>=0&&X<=595.4&&Y<=842.1,match[0]);
    }
  }finally{rmSync(dir,{recursive:true,force:true})}
});
