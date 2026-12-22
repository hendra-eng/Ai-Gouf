import importlib.util
from pathlib import Path
from datetime import date
from decimal import Decimal
import unittest

spec=importlib.util.spec_from_file_location("advanced_policy",Path(__file__).resolve().parents[1]/"modules/transactions/advanced_policy.py")
p=importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

class AdvancedPolicyTest(unittest.TestCase):
    def test_month_end_anchor(self):
        self.assertEqual(p.next_occurrence(date(2026,1,31),31),date(2026,2,28))
        self.assertEqual(p.next_occurrence(date(2026,2,28),31),date(2026,3,31))
        self.assertEqual(p.next_occurrence(date(2027,12,31),31),date(2028,1,31))
        self.assertEqual(p.next_occurrence(date(2028,1,31),31),date(2028,2,29))
    def test_cash_in_and_out(self):
        self.assertTrue(p.cash_match(0,100,100,0))
        self.assertTrue(p.cash_match(100,0,0,100))
    def test_wrong_direction(self):
        self.assertFalse(p.cash_match(100,0,100,0))
    def test_cash_exact_and_one_side(self):
        self.assertFalse(p.cash_match(0,100,Decimal("100.01"),0))
        self.assertFalse(p.cash_match(10,10,10,10))
        self.assertFalse(p.cash_match(0,0,0,0))
        self.assertFalse(p.cash_match(-1,100,100,-1))
    def row(self,**changes):
        return dict(dict(id="a",module="sales",number="INV001",reference="",party="Acme",amount=100,currency="IDR",day=date(2026,12,1)),**changes)
    def test_reference(self):
        self.assertIsNotNone(p.duplicate_reason(self.row(),self.row(id="b",module="journal-entry",reference=" inv001 ")))
        self.assertIn("differs",p.duplicate_reason(self.row(),self.row(id="b",amount=101)))
    def test_duplicate_guard(self):
        self.assertIsNone(p.duplicate_reason(self.row(),self.row()))
        self.assertIsNone(p.duplicate_reason(self.row(),self.row(id="b",currency="USD")))
    def test_party_date(self):
        self.assertIsNotNone(p.duplicate_reason(self.row(),self.row(id="b",number="INV002",day=date(2026,12,8))))
        self.assertIsNone(p.duplicate_reason(self.row(),self.row(id="b",number="INV002",day=date(2026,12,9))))
        self.assertIsNone(p.duplicate_reason(self.row(),self.row(id="b",module="purchase",number="BILL001")))
    def test_canonical(self):
        self.assertEqual(p.canonical_pair("sales","1","bank-feed","2"),p.canonical_pair("bank-feed","2","sales","1"))

if __name__=="__main__": unittest.main()
