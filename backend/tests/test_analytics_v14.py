"""Offline V14 policy and real openpyxl workbook tests; no DB/API needed."""
import importlib.util,sys,types,unittest
from datetime import date,timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from openpyxl import load_workbook
ROOT=Path(__file__).resolve().parents[1]/"modules"/"transactions"
pkg=types.ModuleType("analytics_test_package");pkg.__path__=[str(ROOT)];sys.modules[pkg.__name__]=pkg
def module(name):
    full=pkg.__name__+"."+name
    spec=importlib.util.spec_from_file_location(full,ROOT/(name+".py"))
    m=importlib.util.module_from_spec(spec);sys.modules[full]=m;spec.loader.exec_module(m);return m
p=module("analytics_policy_v14");ex=module("analytics_export_v14")
TODAY=date(2026,12,22)
START=date(2026,12,1)
def r(mod="sales",status="posted",count=1,amount="100.10",currency="IDR",**kw):return dict(module=mod,status=status,count=count,amount=amount,currency=currency,**kw)
class PeriodTests(unittest.TestCase):
    def test_equal_length_prior(self):
        a,b=p.bounds(START,TODAY,TODAY)
        self.assertEqual((a,b),(date(2026,11,9),date(2026,11,30)))
        self.assertEqual((b-a).days,(TODAY-START).days)
    def test_one_day(self):self.assertEqual(p.bounds(TODAY,TODAY,TODAY),(TODAY-timedelta(days=1),TODAY-timedelta(days=1)))
    def test_future(self):
        with self.assertRaises(ValueError):p.bounds(START,TODAY+timedelta(days=1),TODAY)
    def test_inverted(self):
        with self.assertRaises(ValueError):p.bounds(TODAY,START,TODAY)
    def test_limit(self):
        self.assertEqual(len(p.trend(TODAY-timedelta(days=365),TODAY,[],[],[])["rows"]),53)
        with self.assertRaises(ValueError):p.bounds(TODAY-timedelta(days=366),TODAY,TODAY)
    def test_early_date(self):
        with self.assertRaises(ValueError):p.bounds(date(1900,1,1),date(1900,1,2),TODAY)
class StatusTests(unittest.TestCase):
    def test_case_and_trim(self):self.assertEqual(p.bucket(" Posted "),"posted")
    def test_partial_paid(self):
        for s in ("partial","paid"):self.assertEqual(p.bucket(s),"posted")
    def test_reversed_not_posted(self):self.assertEqual(p.bucket("reversed"),"terminal")
    def test_pending_approval(self):self.assertEqual(p.bucket("pending_approval"),"review")
    def test_ready(self):self.assertEqual(p.bucket("approved"),"ready")
    def test_void(self):self.assertEqual(p.bucket("void"),"terminal")
    def test_rejected(self):self.assertEqual(p.bucket("rejected"),"issues")
    def test_unknown(self):
        for s in ("custom",None,""):self.assertEqual(p.bucket(s),"unknown")
    def test_empty(self):
        summary=p.summarize([])
        self.assertEqual(len(summary),5);self.assertEqual(p.totals(summary)["total"],0)
        self.assertIsNone(summary[0]["posted_share"])
    def test_exact_count_reconciliation(self):
        rows=[r(status=s,count=i+1) for i,s in enumerate(["posted","partial","draft","approved","rejected","reversed",None])]
        t=p.totals(p.summarize(rows));self.assertEqual(t["total"],sum(range(1,8)));self.assertEqual(sum(t["counts"].values()),t["total"])
        self.assertEqual(t["counts"]["posted"],3)
    def test_only_selected_module(self):
        x=p.summarize([r(),r(mod="purchase")],("purchase",));self.assertEqual(len(x),1);self.assertEqual(x[0]["total"],1)
    def test_distinct_currency(self):
        x=p.summarize([r(amount="2.10"),r(amount="1.20",currency="USD"),r(amount="0.10")])[0]
        self.assertEqual(x["amounts"],[{"currency":"IDR","amount":Decimal("2.20")},{"currency":"USD","amount":Decimal("1.20")}])
    def test_module_values_not_combined(self):
        a,b,*_=p.summarize([r(amount="7"),r(mod="purchase",amount="4")])
        self.assertEqual(a["amounts"][0]["amount"],Decimal("7.00"));self.assertEqual(b["amounts"][0]["amount"],Decimal("4.00"))
    def test_not_posted_excluded_from_amounts(self):
        x=p.summarize([r(status="reversed",amount="99"),r(status="draft",amount="100"),r(amount="1")])[0]
        self.assertEqual(x["amounts"][0]["amount"],Decimal("1.00"))
    def test_missing_amount_visible(self):
        x=p.summarize([r(count=2,amount=None,amount_count=0)])[0];self.assertEqual(x["missing_posted_amount"],2)
    def test_negative_count(self):
        with self.assertRaises(ValueError):p.summarize([r(count=-1)])
    def test_money_nan(self):
        with self.assertRaises(ValueError):p.money("NaN")
    def test_money_exact(self):self.assertEqual(p.money(".10")+p.money(".20"),Decimal(".30"))
class ComparisonTests(unittest.TestCase):
    def test_no_prior(self):self.assertIsNone(p.change(4,0)["percent"])
    def test_equal(self):self.assertEqual(p.change(4,4)["percent"],0)
    def test_decline(self):self.assertEqual(p.change(5,10)["percent"],-50)
    def test_zero_denominator_share(self):self.assertIsNone(p.percentage(0,0))
    def test_age(self):
        for d,expected in ((0,"0–7"),(7,"0–7"),(8,"8–30"),(30,"8–30"),(31,"31–60"),(60,"31–60"),(61,"61+")):
            self.assertEqual(p.age_band(TODAY-timedelta(days=d),TODAY),expected)
    def test_undated(self):self.assertEqual(p.age_band(None,TODAY),"undated")
    def test_daily_zero_fill(self):
        t=p.trend(START,START+timedelta(days=2),[r(day=START,count=2)],[],[])
        self.assertEqual([x["documents"] for x in t["rows"]],[2,0,0])
    def test_independent_activity_dates(self):
        t=p.trend(START,START+timedelta(days=2),[r(day=START,count=1)],[r(day=START+timedelta(days=1),count=2)],[r(day=START+timedelta(days=2),count=3)])
        self.assertEqual(t["rows"][0]["posted_documents"],1);self.assertEqual(t["rows"][1]["created"],2);self.assertEqual(t["rows"][2]["posted_activity"],3)
    def test_out_of_range_activity_ignored(self):
        t=p.trend(START,TODAY,[],[r(day=START-timedelta(days=1))],[])
        self.assertEqual(sum(x["created"] for x in t["rows"]),0)
    def test_weekly_partial(self):
        end=START+timedelta(days=64);t=p.trend(START,end,[r(day=end)],[],[])
        self.assertEqual(t["granularity"],"7-day");self.assertEqual(t["rows"][-1]["end"],end);self.assertEqual(t["rows"][-1]["documents"],1)
    def test_snapshot_compare(self):
        c=p.snapshot_compare({"total":4,"task_overdue":2},{"total":5,"task_overdue":0})
        self.assertEqual(c["total"]["delta"],1);self.assertEqual(c["task_overdue"]["delta"],-2)
    def test_digest_order(self):self.assertEqual(p.digest({"b":2,"a":1}),p.digest({"a":1,"b":2}))
    def test_digest_different(self):self.assertNotEqual(p.digest({"total":1}),p.digest({"total":2}))
    def test_decimal_digest_stable(self):self.assertEqual(p.digest({"x":Decimal("1.20")}),p.digest({"x":"1.20"}))
class EvidenceTests(unittest.TestCase):
    def test_empty_rule(self):self.assertEqual(p.evidence_state([],[],[]),"not_configured")
    def test_complete(self):self.assertEqual(p.evidence_state(["invoice"],["invoice"],[]),"complete")
    def test_pending(self):self.assertEqual(p.evidence_state(["invoice"],[],["invoice"]),"awaiting_review")
    def test_missing_priority(self):self.assertEqual(p.evidence_state(["invoice","contract"],[],["invoice"]),"missing")
    def test_verified_wins(self):self.assertEqual(p.evidence_state(["invoice"],["invoice"],["invoice"]),"complete")
class ExportTests(unittest.TestCase):
    def fixture(self):
        mods=p.summarize([r(amount="12345678901234.56")],("sales",))
        mods[0]["comparison"]=p.change(1,0)
        return p.normalized(dict(company_id="company-test",period=dict(start=START,end=TODAY,previous_start=date(2026,11,9),previous_end=date(2026,11,30),module="sales"),observed_on=TODAY,summary=dict(total=1,backlog=0),modules=mods,trend=p.trend(START,TODAY,[r(day=START)],[],[]),backlog=[dict(module="sales",total=0,buckets=dict.fromkeys(p.ACTIVE,0),ages=dict.fromkeys(p.AGES,0))],evidence=[dict(module="sales",complete=1,missing=0,awaiting_review=0,not_configured=0,configured=1,coverage_share=100)],bank=dict(counts={"matched":1},total=1,unmatched_current=0,older_unmatched=0,low_confidence=0,matched_not_posted=0),tasks=dict(counts={"open":1},active=1,overdue=0,due_today=0,unassigned=0,ready_for_review=0,workload=[dict(assignee_id="a",assignee_name="=1+1",active=1,overdue=0,review=0)]),support=dict(corrections={},settlements={},imports={},feedback={},review_cases={},tax_exceptions={},filings={},import_targets_period=0,active_rules=0,tax_entries=0,months=[dict(month="2026-12",monthly_locked=False,fiscal_locked=False,fiscal_partial=False,close_snapshot=None,tax_checkpoint=None)])))
    def test_workbook_readable(self):
        w=load_workbook(BytesIO(ex.make_workbook(self.fixture())))
        self.assertEqual(len(w.sheetnames),13);self.assertIn("Read me",w.sheetnames);self.assertEqual(w["KPIs"]["B2"].value,1)
    def test_module_amount_exact_text(self):
        w=load_workbook(BytesIO(ex.make_workbook(self.fixture())))
        self.assertEqual(w["Document amounts"]["C2"].value,"12345678901234.56");self.assertEqual(w["Document amounts"]["C2"].data_type,"s")
    def test_formula_injection(self):
        w=load_workbook(BytesIO(ex.make_workbook(self.fixture())))
        cell=w["Team workload"]["B2"];self.assertEqual(cell.data_type,"s");self.assertTrue(cell.value.startswith("'"))
    def test_snapshot_note(self):
        w=load_workbook(BytesIO(ex.make_workbook(self.fixture(),dict(id="x",captured_by_name="Manager",created_at="2026-12-22",note="=formula"))))
        v=[x.value for x in w["Read me"]["B"]];self.assertIn("'=formula",v)
    def test_protect_text(self):
        for x in ["=1","+1","-x","@x","  =2","\tfoo","\nfoo"]:self.assertTrue(p.safe_text(x).startswith("'"))
        self.assertEqual(p.safe_text(Decimal("-1.20")),Decimal("-1.20"))
if __name__=="__main__":unittest.main()
