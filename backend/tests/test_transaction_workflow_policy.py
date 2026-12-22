import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location("workflow_policy",Path(__file__).resolve().parents[1]/"modules/transactions/workflow_policy.py")
policy=importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)

class WorkflowTests(unittest.TestCase):
    def test_status_partition(self):
        rows=policy.summarize_statuses({"draft":2,"approved":3,"Posted":4,"paid":1,"rejected":2,"cancelled":1})
        self.assertEqual(rows,dict(total=13,review=2,ready=3,issues=2,posted=5,terminal=1,other=0))
    def test_empty(self):
        self.assertEqual(policy.summarize_statuses({})["total"],0)
    def test_exact_balance(self):
        self.assertIsNone(policy.validate_je_lines([dict(account_code="1",debit=.1),dict(account_code="2",debit=.2),dict(account_code="3",credit=.3)]))
    def test_one_cent_mismatch(self):
        self.assertIsNotNone(policy.validate_je_lines([dict(account_code="1",debit=100),dict(account_code="2",credit=100.01)]))
    def test_bad_amounts(self):
        for bad in (-1, float("nan"), float("inf"), 1.001):
            self.assertIsNotNone(policy.validate_je_lines([dict(account_code="1",debit=bad),dict(account_code="2",credit=1)]))
    def test_blank_or_both(self):
        self.assertIsNotNone(policy.validate_je_lines([dict(account_code="1",debit=1,credit=1),dict(account_code="2",credit=1)]))
        self.assertIsNotNone(policy.validate_je_lines([dict(account_code="",debit=1),dict(account_code="2",credit=1)]))

if __name__=="__main__":
    unittest.main()
