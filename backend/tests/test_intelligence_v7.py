"""Isolated tests for V7 explainable rules, revision safety, readiness and CSV."""
import importlib.util,unittest
from pathlib import Path
from datetime import date
from decimal import Decimal
ROOT=Path(__file__).resolve().parents[1]/"modules"/"transactions"
spec=importlib.util.spec_from_file_location("intelligence_policy",ROOT/"intelligence_policy.py")
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
START=date(2026,6,1);END=date(2026,6,30)
def rec(i,day=START,module="purchase",status="posted",party="Vendor A",ref=None,amount=100,currency="IDR",segment=None):
    return dict(id=str(i),module=module,number="N-"+str(i),reference=ref or "R-"+str(i),day=day,status=status,party=party,amount=Decimal(str(amount)),currency=currency,peer_segment=segment)
def rules(rows,history=()):
    return p.current_rules(rows,history,START,END,END)
def warning(scope="id",evidence=None):
    return p.finding("TEST","warning",scope,"Warning","Detail","Verify",evidence=evidence)
def review(f,status="acknowledged"):
    return dict(fingerprint=f["fingerprint"],status=status,note="Checked original invoice",revision=1)
class RulesTest(unittest.TestCase):
    def test_calendar_leap(self):
        self.assertEqual(p.month_bounds("2024-02"),(date(2024,2,1),date(2024,2,29)))
        self.assertEqual(p.month_bounds("2026-12")[1],date(2026,12,31))
    def test_unposted_prior_and_current(self):
        result=rules([rec(1,status="approved"),rec(2,date(2026,5,1),status="draft")])
        self.assertEqual([x["rule"] for x in result],["UNPOSTED","UNPOSTED"])
        self.assertTrue(all(x["severity"]=="blocker" for x in result))
    def test_unposted_future_or_rejected(self):
        self.assertFalse(rules([rec(1,date(2026,7,1),status="draft"),rec(2,status="rejected")]))
    def test_undated_and_exception(self):
        self.assertEqual({f["rule"] for f in rules([rec(1,None),rec(2,status="error")])},{"UNDATED","WORKFLOW_ERROR"})
    def test_unknown_status(self):self.assertEqual(rules([rec(1,status="strange")])[0]["rule"],"UNKNOWN_STATUS")
    def test_repeated_vendor_document(self):
        a=rec(1,ref="INV 1");b=rec(2,date(2026,5,10),party="  Vendor   A  ",ref="inv 1",amount=200)
        fs=rules([a],[b]);self.assertEqual(len(fs),1);self.assertEqual(fs[0]["rule"],"REPEATED_REFERENCE")
        self.assertEqual(len(fs[0]["references"]),2)
    def test_vendor_collision_not_duplicate(self):
        self.assertFalse(rules([rec(1,ref="INV1"),rec(2,party="Vendor B",ref="INV1")]))
    def test_robust_outlier(self):
        hist=[rec(i,date(2026,5,i+1),amount=n) for i,n in enumerate([100,110,100,90,105,100])]
        fs=rules([rec("big",amount=1000)],hist)
        f=next(f for f in fs if f["rule"]=="AMOUNT_OUTLIER")
        self.assertEqual(f["evidence"]["peer_count"],6)
        self.assertEqual(f["evidence"]["median"],Decimal("100.00"))
        self.assertFalse(rules([rec("normal",amount=150)],hist))
    def test_insufficient_or_different_cohort(self):
        hist=[rec(i,date(2026,5,i+1)) for i in range(4)]
        self.assertFalse(rules([rec("big",amount=10000)],hist))
        hist+=[rec(7,date(2026,5,7),currency="USD")]
        self.assertFalse(rules([rec("big",amount=10000)],hist))
    def test_bank_direction_isolated(self):
        hist=[rec(i,date(2026,5,i+1),module="bank-cash",segment="receipt") for i in range(6)]
        self.assertFalse(rules([rec("big",module="bank-cash",amount=10000,segment="payment")],hist))
    def test_new_account_evidence(self):
        rows=[dict(sumber="journal_entry",tanggal=date(2026,5,1),jurnal_id=f"je:{i}",account_code="A",debit=100,kredit=0) for i in range(10)]
        rows.append(dict(sumber="journal_entry",tanggal=START,jurnal_id="je:new",account_code="B",debit=100,kredit=0))
        ref=rec("new",module="journal-entry")
        f=p.unusual_accounts(rows,{"je:new":ref},START,END,date(2026,1,1))[0]
        self.assertEqual(f["rule"],"UNUSUAL_ACCOUNT");self.assertEqual(f["evidence"]["accounts"],["B"])
        self.assertFalse(p.unusual_accounts(rows[-3:],{"je:new":ref},START,END,date(2026,1,1)))
    def test_exact_money(self):
        self.assertEqual(p.money("0.1")+p.money("0.2"),Decimal(".30"))
        with self.assertRaises(ValueError):p.money("NaN")
    def test_reference_cap_digest(self):
        refs=[rec(i) for i in range(300)]
        f=p.finding("R","warning","x","T","D","A",refs)
        self.assertEqual(len(f["references"]),250)
        self.assertEqual(f["evidence"]["reference_count"],300)
        self.assertEqual(f["fingerprint"],p.finding("R","warning","x","T","D","A",reversed(refs))["fingerprint"])
    def test_ack_revision(self):
        f=warning(evidence={"amount":Decimal("100.00")});same=warning(evidence={"amount":Decimal("100.00")});changed=warning(evidence={"amount":Decimal("101.00")})
        self.assertEqual(f["key"],changed["key"])
        self.assertNotEqual(f["fingerprint"],changed["fingerprint"])
        self.assertEqual(p.apply_review(same,review(f))["review_status"],"acknowledged")
        self.assertEqual(p.apply_review(changed,review(f))["review_status"],"changed")
    def test_blocker_nonwaivable(self):
        f=p.finding("A","blocker","x","T","D","A")
        self.assertFalse(p.decision_allowed("blocker","acknowledge"))
        self.assertTrue(p.decision_allowed("blocker","investigate"))
        self.assertEqual(p.apply_review(f,review(f))["review_status"],"open")
        self.assertEqual(p.readiness([p.apply_review(f,review(f))],[],True,True)["status"],"blocked")
    def test_readiness(self):
        f=warning();openf=p.apply_review(f,None);ack=p.apply_review(f,review(f))
        self.assertEqual(p.readiness([openf],[],True,True)["status"],"review_required")
        self.assertEqual(p.readiness([ack],[],True,True)["status"],"review_ready")
        self.assertEqual(p.readiness([ack],[{"done":False}],True,True)["status"],"review_required")
        self.assertEqual(p.readiness([ack],[],False,True)["status"],"review_required")
        self.assertEqual(p.readiness([ack],[],True,False)["status"],"incomplete")
    def test_csv_formula_safety(self):
        for v in ("=2+2"," +cmd","-test","@SUM","\tfoo","\rfoo"):self.assertTrue(p.csv_cell(v).startswith("'"))
        self.assertEqual(p.csv_cell("INV-123"),"INV-123")
    def test_repeatable_fingerprint(self):
        a=p.finding("X","warning","id","T","D","A",[rec(2),rec(1)],{"b":2,"a":1})
        b=p.finding("X","warning","id","T","D","A",[rec(1),rec(2)],{"a":1,"b":2})
        self.assertEqual(a["fingerprint"],b["fingerprint"])
if __name__=="__main__":unittest.main()
