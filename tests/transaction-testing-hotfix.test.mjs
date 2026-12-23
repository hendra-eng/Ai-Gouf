import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeBillFormOptions } from '../src/lib/purchaseFormOptions.ts';
import { salesJournalAmounts } from '../src/lib/salesJournalDisplay.ts';

const base = {next_number:'PUR-2026-12-0001', vendors: []};
test('legacy account dictionaries and default objects are converted to exact account codes', () => {
  const o = normalizeBillFormOptions({...base, accounts:[
    {acc_no:'210001',account_name:'Trade Payables',is_active:true},
    {acc_no:'510001',account_name:'Expense',is_active:true},
    {acc_no:'140001',account_name:'Inactive VAT',is_active:false},
  ], defaults:{ap:{account_code:'210001'},line:{account_code:'510001'},tax:{account_code:'140001'}}});
  assert.deepEqual(o.defaults,{ap:'210001',tax:null,line:'510001',biaya:null});
  assert.equal(o.accounts[0].code,'210001');
  assert.equal(o.defaults.ap.trim(),'210001');
});
test('new response keys work; no mapping remains null', () => {
  const o=normalizeBillFormOptions({...base,accounts:[{code:'210001',name:'Payables'}],defaults:{ap:'210001',line:'bogus'}});
  assert.equal(o.defaults.ap,'210001'); assert.equal(o.defaults.line,null);
});
test('no COA is allowed, malformed response fails without render crash',()=>{
  assert.deepEqual(normalizeBillFormOptions({...base,accounts:[],defaults:{}}).accounts,[]);
  assert.throws(()=>normalizeBillFormOptions({...base,accounts:{}}),/Invalid bill options/);
  assert.throws(()=>normalizeBillFormOptions({...base,accounts:[{unexpected:true}]}),/Invalid chart/);
});
test('tax-free, 11%, 12% and mixed rates reflect journal amounts',()=>{
  assert.deepEqual(salesJournalAmounts({gross_amount:10000000,dpp:10000000,ppn:0}),{dpp:10000000,ppn:0,vatRate:'0% (Non-PPN)'});
  assert.equal(salesJournalAmounts({gross_amount:111,dpp:100,ppn:11}).vatRate,'11% (effective)');
  assert.equal(salesJournalAmounts({gross_amount:112,dpp:100,ppn:12}).vatRate,'12% (effective)');
  assert.equal(salesJournalAmounts({gross_amount:211,dpp:200,ppn:11}).vatRate,'5.5% (effective)');
  assert.equal(salesJournalAmounts({gross_amount:100,dpp:0,ppn:0}).ppn,0);
  assert.equal(salesJournalAmounts({gross_amount:111,dpp:0,ppn:0,journal_dpp:100,journal_ppn:11}).ppn,11);
});
