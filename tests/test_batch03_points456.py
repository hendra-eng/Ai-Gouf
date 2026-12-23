"""Offline targeted regression: actual preview endpoint body + ledger journal function.
DB/session/authorization and allocation are mocked; no live API or DB asserted.
"""
import ast
import unittest
from pathlib import Path
from datetime import datetime, timezone, date
from decimal import Decimal
from types import SimpleNamespace as NS
ROOT=Path(__file__).resolve().parents[1]

def extract(file,name,ns,strip_import=False):
    node=next(n for n in ast.parse((ROOT/file).read_text()).body if isinstance(n,ast.FunctionDef) and n.name==name)
    node.decorator_list=[]
    if strip_import:
        node.body=[n for n in node.body if not isinstance(n,ast.ImportFrom) or n.module != 'final_access']
    for arg in node.args.args: arg.annotation=None
    node.args.defaults=[ast.Constant(None) for _ in node.args.defaults]
    node.returns=None
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),file,'exec'),ns)
    return ns[name]

class Fail(Exception):
    def __init__(self,msg,**kwargs): super().__init__(msg)
class Session:
    def __init__(self): self.events=[]
    def rollback(self): self.events.append('rollback')
    def close(self): self.events.append('close')
    def add(self,*_): raise AssertionError('preview must not add')
    def flush(self): raise AssertionError('preview must not flush')
    def commit(self): raise AssertionError('preview must not commit')

class Tests(unittest.TestCase):
    def setUp(self):
        self.session=Session()
        self.tx=None
        self.counter='contra'
        self.authorized=True
        self.calc=extract('backend/db_client.py','baris_jurnal_kas_bank',{'_angka_gl':float})
        def allow(user,kid,level,session):
            if not self.authorized: raise PermissionError('company')
        def rows(session,kid,direction,lines,**kwargs):
            amount=Decimal('10000000' if direction=='receipt' else '2220000')
            return ([dict(coa_id=self.counter,account_code='130001' if direction=='receipt' else '210001',account_name='Trade counter',description='settlement',debit=0 if direction=='receipt' else amount,credit=amount if direction=='receipt' else 0)],amount,'invoice','party')
        self.preview=extract('backend/modules/transactions/bank_cash_willi.py','preview_transaksi',dict(
            dbc=NS(SessionLocal=lambda:self.session,baris_jurnal_kas_bank=self.calc),
            require_company=allow,LEVEL_INPUT=3,
            _ambil_tx=lambda *_:self.tx,_akun_kas=lambda *_:NS(id='bank',acc_no='120001',account_name='Bank'),
            _susun_baris=rows,_Gagal=Fail,
            _respon_gagal=lambda e:{'error':str(e)},_f=float,_dec=Decimal,sukses=lambda **kw:kw),True)
    def payload(self,direction='receipt'):
        return NS(client_id='client',direction=direction,bank_coa_id='bank',tx_date=date(2026,12,23),lines=[1],description='settlement',adjustment=None)
    def run_preview(self,direction):
        r=self.preview(self.payload(direction),None,{})['data']
        bank,contra=r['journal']
        self.assertEqual(sum(x['debit'] for x in r['journal']),r['amount'])
        self.assertEqual(sum(x['credit'] for x in r['journal']),r['amount'])
        self.assertEqual(bank['account_code'],'120001')
        self.assertEqual(contra['account_code'],'130001' if direction=='receipt' else '210001')
        self.assertEqual(self.session.events,['rollback','close'])
        return bank,contra
    def test_receipt(self):
        bank,contra=self.run_preview('receipt')
        self.assertEqual((bank['debit'],contra['credit']),(10000000,10000000))
    def test_payment(self):
        bank,contra=self.run_preview('payment')
        self.assertEqual((bank['credit'],contra['debit']),(2220000,2220000))
    def test_same_account_rejected(self):
        self.counter='bank'
        self.assertIn('own counter account',self.preview(self.payload(),None,{})['error'])
        self.assertEqual(self.session.events,['rollback','close'])
    def test_posted_not_editable(self):
        self.tx=NS(status='posted')
        self.assertIn('Only draft',self.preview(self.payload(),'id',{})['error'])
        self.assertEqual(self.session.events,['rollback','close'])
    def test_company_denied_no_writes(self):
        self.authorized=False
        with self.assertRaises(PermissionError):self.preview(self.payload(),None,{})
        self.assertEqual(self.session.events,['rollback','close'])
    def test_cash_audit_utc(self):
        now=extract('backend/modules/transactions/bank_cash_helpers.py','_sekarang',dict(datetime=datetime,timezone=timezone))()
        self.assertEqual(now.utcoffset().total_seconds(),0)
if __name__=='__main__':unittest.main()
