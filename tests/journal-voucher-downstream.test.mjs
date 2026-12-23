import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';

// Exercise the real pure grouping function without loading Next.js or a database.
const source=readFileSync(new URL('../src/app/reports/journal-report/components/JournalReportClient.tsx',import.meta.url),'utf8');
const code=source.slice(source.indexOf('function groupJournals('),source.indexOf('const isBalanced ='));
const group=new Function(ts.transpileModule(code,{compilerOptions:{target:ts.ScriptTarget.ES2022}}).outputText+'\nreturn groupJournals;')();
const line=(id,voucher,debit,credit)=>({journal_id:id,journal_voucher_no:voucher,date:'2026-12-24',source:'Purchase',number:'REF-001',debit,credit});
test('distinct journals sharing a reference stay separate; legs and totals reconcile',()=>{
 const gl={accounts:[
 {account_code:'100',account_name:'Bank',lines:[line('purchase:a','V1',100,0),line('purchase:b','V2',200,0),line('purchase_rv:a','V3',0,100)]},
 {account_code:'200',account_name:'Payable',lines:[line('purchase:a','V1',0,100),line('purchase:b','V2',0,200),line('purchase_rv:a','V3',100,0)]}
 ]};
 const journals=group(gl);
 assert.equal(journals.length,3);
 assert.deepEqual(journals.map(j=>[j.voucherNo,j.debit,j.credit]),[['V1',100,100],['V2',200,200],['V3',100,100]]);
 assert.equal(journals.reduce((a,j)=>a+j.debit,0),400);
});
test('no fabricated journal voucher when none exists',()=>{
 const journals=group({accounts:[{account_code:'100',lines:[line('opening:1',null,100,0)]}]});
 assert.equal(journals[0].voucherNo,'');
 assert.equal(journals[0].number,'REF-001');
});
