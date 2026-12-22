"""No DB or network needed: python -m unittest discover -s tests -p test_je_controls_policy.py."""
import unittest
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
spec = spec_from_file_location("je_policy", Path(__file__).resolve().parents[1] / "modules/transactions/je_policy.py")
policy = module_from_spec(spec)
spec.loader.exec_module(policy)
next_month, signature, amount_outlier, reversal_amounts, independent_approval = (policy.next_month, policy.signature, policy.amount_outlier, policy.reversal_amounts, policy.independent_approval)

class JournalPolicyTests(unittest.TestCase):
    def test_month_end_anchor(self):
        feb=next_month(date(2026,1,31),31)
        self.assertEqual(feb,date(2026,2,28))
        self.assertEqual(next_month(feb,31),date(2026,3,31))
        self.assertEqual(next_month(date(2028,1,31),31),date(2028,2,29))
    def test_reversal_next_year(self):
        self.assertEqual(next_month(date(2026,12,31)),date(2027,1,1))
    def test_reversal_amounts(self):
        self.assertEqual(reversal_amounts(Decimal("100.12"),Decimal("0")), (Decimal("0"),Decimal("100.12")))
    def test_independent_approval(self):
        self.assertFalse(independent_approval("a","a"))
        self.assertFalse(independent_approval(None,"b"))
        self.assertTrue(independent_approval("a","b"))
    def test_outlier(self):
        self.assertIsNone(amount_outlier(1000,[100]*4))
        self.assertIsNone(amount_outlier(300,[100]*5))
        self.assertEqual(amount_outlier(301,[100]*5),Decimal(100))
    def test_signature_order_independent(self):
        a=SimpleNamespace(account_code="1",debit=Decimal("10.01"),credit=0)
        b=SimpleNamespace(account_code="2",debit=0,credit=Decimal("10.01"))
        self.assertEqual(signature([a,b]),signature([b,a]))
        self.assertNotEqual(signature([a,b]),signature([a,a]))

if __name__ == "__main__": unittest.main()
