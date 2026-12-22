"""V6 isolated accounting and real subledger dated calculations without a DB."""
import ast, importlib.util, unittest
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from typing import Optional, List, Tuple, Dict
from dataclasses import dataclass,field
root=Path(__file__).resolve().parents[1]/"modules"
spec=importlib.util.spec_from_file_location("settlement_policy",root/"transactions"/"settlement_policy.py")
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
tree=ast.parse((root/"finance"/"receivables_payables_v1.py").read_text())
ns=dict(dataclass=dataclass,field=field,date=date,Decimal=D,Optional=Optional,List=List,Tuple=Tuple,Dict=Dict,NOL=D(0),TOL=D(".005"))
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name in ("Dok","Pelunasan")],type_ignores=[]),"<native subledger>","exec"),ns)
class SettlementTest(unittest.TestCase):
    def test_sales_credit(self):self.assertEqual(p.effects("credit_note","sales",100),(D(-100),D(0)))
    def test_sales_debit(self):self.assertEqual(p.effects("debit_note","sales",100),(D(100),D(0)))
    def test_purchase_notes(self):
        self.assertEqual(p.effects("debit_note","purchase",100),(D(-100),D(0)))
        self.assertEqual(p.effects("credit_note","purchase",100),(D(100),D(0)))
    def test_returns(self):
        for module in ("sales","purchase"):self.assertEqual(p.effects("return",module,100),(D(-100),D(0)))
    def test_writeoff(self):
        self.assertEqual(p.effects("write_off","sales",100),(D(-100),D(0)))
        with self.assertRaises(ValueError):p.effects("write_off","purchase",100)
    def test_advances(self):
        self.assertEqual(p.effects("advance_apply","sales",100),(D(-100),D(0)))
        self.assertEqual(p.effects("advance_apply","purchase",100),(D(-100),D(0)))
        self.assertEqual(p.effects("advance_refund","sales",100),(D(0),D(0)))
    def test_reallocate(self):
        self.assertEqual(p.effects("reallocate","sales",100),(D(100),D(-100)))
        self.assertEqual(p.reallocation_sides("sales",100,"AR","AR"),[])
        self.assertEqual(p.reallocation_sides("purchase",100,"AP1","AP2"),[("AP1",D(0),D(100)),("AP2",D(100),D(0))])
    def test_journals(self):
        self.assertEqual(p.journal_sides("sales",D(-100),"AR","Revenue"),[("AR",D(0),D(100)),("Revenue",D(100),D(0))])
        self.assertEqual(p.journal_sides("purchase",D(-100),"AP","Expense"),[("AP",D(100),D(0)),("Expense",D(0),D(100))])
        self.assertEqual(p.refund_sides("sales",100,"Deposit","Bank"),[("Deposit",D(100),D(0)),("Bank",D(0),D(100))])
        self.assertEqual(p.refund_sides("purchase",100,"Advance","Bank"),[("Bank",D(100),D(0)),("Advance",D(0),D(100))])
    def test_capacity(self):
        p.assert_capacity(D(100),D(-100))
        with self.assertRaises(ValueError):p.assert_capacity(D(100),D("-100.01"))
    def test_invalid_amount(self):
        for n in ["0","-1","NaN","Infinity","1.001"]:
            with self.assertRaises(ValueError):p.amount(n)
    def test_as_of_actual_subledger(self):
        d=ns["Dok"]("id","INV",None,"PARTY",None,date(2026,1,1),date(2026,1,31),False,D(1000),"AR","AR",None)
        d.pelunasan=[ns["Pelunasan"](date(2026,1,3),D(300),"pay","P1","posted",None)]
        d.adjustments=[(date(2026,1,5),D(-200),"note","credit_note"),(date(2026,2,1),D(200),"note","reversal")]
        self.assertEqual(d.sisa(date(2026,1,2)),D(1000))
        self.assertEqual(d.sisa(date(2026,1,4)),D(700))
        self.assertEqual(d.sisa(date(2026,1,31)),D(500))
        self.assertEqual(d.sisa(date(2026,2,1)),D(700))
        self.assertEqual(d.total,D(1000))
    def test_reallocate_balanced_total(self):
        for module in ("sales","purchase"):
            a,b=p.effects("reallocate",module,75)
            self.assertEqual(a+b,D(0))
            p.assert_capacity(D(0),a);p.assert_capacity(D(75),b)
if __name__=="__main__":unittest.main()
