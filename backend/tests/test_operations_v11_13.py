"""Offline deterministic tests for V11–V13. No database or external API required."""
import importlib.util
from pathlib import Path
from datetime import date
from decimal import Decimal
from collections import Counter
import unittest, json, csv, io
ROOT=Path(__file__).resolve().parents[1]/"modules"/"transactions"
def module(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/(name+".py"))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
p=module("operations_policy_v11_13")
v8=module("import_center_policy")
D=date(2026,12,1)
def line(jid="purchase:a",code="6001",party="Vendor Bali",description="office supplies",status="posted",debit="100.10",credit="0",day=D):
    return dict(jurnal_id=jid,nomor=jid,tanggal=day,pihak=party,keterangan=description,account_code=code,debit=debit,kredit=credit,status=status)
def source(**kw):return dict({"module":"purchase","id":"current","party":"Vendor Bali","description":"office supplies"},**kw)
def movement(**kw):return dict({"debit":"0","credit":"100.10","status":"unmatched","transaction_id":None,"day":D,"description":"PAY INV 123 Vendor Bali","reference":"","currency":"IDR"},**kw)
def invoice(**kw):return dict({"type":"sales","id":"a","no":"INV 123","party":"Vendor Bali","date":date(2026,11,29),"currency":"IDR","outstanding":"100.10"},**kw)
def moves(*lines):return p.aggregate_movements(lines,"6001",date(2026,12,1),date(2026,12,31))

class MoneyAndDates(unittest.TestCase):
    def test_exact_decimal(self):self.assertEqual(p.money("0.1")+p.money("0.2"),Decimal("0.30"))
    def test_nonfinite(self):
        for x in ["NaN","Infinity","bad"]:
            with self.assertRaises(ValueError):p.money(x)
    def test_period_dec(self):self.assertEqual(p.month_range("2026-12"),(D,date(2026,12,31)))
    def test_period_leap(self):self.assertEqual(p.month_range("2028-02")[1],date(2028,2,29))
    def test_period_invalid(self):
        for x in ["2026-13","2026-2","abcd-01","9999-12"]:
            with self.assertRaises(ValueError):p.month_range(x)
    def test_fingerprint_order(self):self.assertEqual(p.fingerprint({"a":1,"b":2}),p.fingerprint({"b":2,"a":1}))
    def test_fingerprint_changed(self):self.assertNotEqual(p.fingerprint({"amount":1}),p.fingerprint({"amount":2}))
    def test_csv_text_formula(self):
        for x in ("=SUM(A1)","+x","-x","@x","  =x","\tTEXT","\nxxx"):self.assertTrue(p.csv_safe(x).startswith("'"))
        self.assertEqual(p.csv_safe(Decimal("-12.00")),"-12.00")

class AccountHistory(unittest.TestCase):
    def test_normalized_phrase(self):self.assertTrue(p.match_pattern("Vendor, Bali","Payment VENDOR Bali 2026"))
    def test_no_substring(self):self.assertFalse(p.match_pattern("Bali","Balinese"))
    def test_empty(self):self.assertFalse(p.match_pattern("","anything"))
    def test_history_distinct(self):
        a=p.rank_history(source(),[line(),line(),line("purchase:b")],{"6001"},[])
        self.assertEqual((a[0]["support"],a[0]["sample_size"]),(2,2))
    def test_exclude_current(self):self.assertEqual(p.rank_history(source(),[line("purchase:current")],{"6001"},[]),[])
    def test_exclude_draft(self):self.assertEqual(p.rank_history(source(),[line(status="draft")],{"6001"},[]),[])
    def test_exclude_reversed(self):self.assertEqual(p.rank_history(source(),[line("purchase_rv:a",status="reversed")],{"6001"},[]),[])
    def test_module_scope(self):self.assertEqual(p.rank_history(source(),[line("sales:a")],{"6001"},[]),[])
    def test_inactive_account(self):self.assertEqual(p.rank_history(source(),[line()],{},[]),[])
    def test_no_match_no_suggestion(self):self.assertEqual(p.rank_history(source(),[line(party="Unknown",description="food")],{"6001"},[]),[])
    def test_rule_only(self):
        a=p.rank_history(source(),[],{"6001"},[dict(id="r",account_code="6001",field="party",pattern="Vendor Bali")])
        self.assertEqual((a[0]["score"],a[0]["support"]),(20,0))
    def test_rule_inactive_account(self):
        self.assertFalse(p.rank_history(source(),[],{},[dict(id="r",account_code="6001",field="party",pattern="Vendor Bali")]))
    def test_rule_examples_and_score(self):
        a=p.rank_history(source(),[line()],{"6001"},[dict(id="r",account_code="6001",field="party",pattern="Vendor Bali")])
        self.assertEqual(a[0]["rule_ids"],["r"]);self.assertLessEqual(a[0]["score"],100)
    def test_journal_module_alias(self):self.assertEqual(p.module_for("je:a"),"journal-entry")
    def test_unsupported_prefix(self):self.assertIsNone(p.module_for("inventory:a"))
    def test_v8_csv_seed_shape(self):
        raw=b"reference,date,description,account,debit,credit\nJ-2026,2026-12-01,Reviewed copy,6001,100.10,0.00\nJ-2026,2026-12-01,Reviewed copy,2001,0.00,100.10\n"
        parsed=v8.parse_file(raw,"v11.csv")
        groups=v8.mapped_groups("journal-entry",parsed,v8.suggestions("journal-entry",parsed["headers"]))
        self.assertFalse(groups[0]["errors"]);self.assertEqual(len(groups),1)

class BankRank(unittest.TestCase):
    def test_high_score_exact_reference(self):
        r=p.bank_rank(movement(),[invoice()])[0];self.assertEqual(r["score"],100);self.assertTrue(r["exact"])
    def test_partial_reference(self):
        r=p.bank_rank(movement(),[invoice(outstanding="150.10")])[0];self.assertEqual(r["remaining_after"],"50.00");self.assertFalse(r["exact"])
    def test_overpay_excluded(self):self.assertFalse(p.bank_rank(movement(),[invoice(outstanding="100.09")]))
    def test_insufficient_signals(self):self.assertFalse(p.bank_rank(movement(description="UNKNOWN"),[invoice(outstanding="500")]))
    def test_fx_excluded(self):self.assertFalse(p.bank_rank(movement(currency="USD"),[invoice()]))
    def test_fx_invoice_excluded(self):self.assertFalse(p.bank_rank(movement(),[invoice(currency="USD")]))
    def test_invalid_direction(self):self.assertFalse(p.bank_rank(movement(debit="50"),[invoice()]))
    def test_matched_excluded(self):self.assertFalse(p.bank_rank(movement(status="matched"),[invoice()]))
    def test_transaction_link_excluded(self):self.assertFalse(p.bank_rank(movement(transaction_id="a"),[invoice()]))
    def test_wrong_direction(self):self.assertFalse(p.bank_rank(movement(),[invoice(type="purchase")]))
    def test_payment_direction(self):self.assertTrue(p.bank_rank(movement(debit="100.10",credit="0"),[invoice(type="purchase")]))
    def test_future_invoice(self):self.assertFalse(p.bank_rank(movement(),[invoice(date=date(2026,12,2))]))
    def test_result_cap(self):self.assertEqual(len(p.bank_rank(movement(),[invoice(id=str(i)) for i in range(40)])),20)

class TaxTracking(unittest.TestCase):
    def row(self,**kw):return dict({"tax_type":"vat_input","tax_document_no":"FP-001","dpp":1000,"dpp_estimated":False,"is_manual":False},**kw)
    def test_clean(self):self.assertEqual(p.tax_flags(self.row(),{"status":"posted"}),[])
    def test_missing_invoice(self):self.assertIn("document_number_missing",p.tax_flags(self.row(tax_document_no=None),{"status":"posted"}))
    def test_document_repeated(self):self.assertIn("document_number_repeated",p.tax_flags(self.row(),{"status":"posted"},True))
    def test_estimate(self):self.assertIn("dpp_needs_review",p.tax_flags(self.row(dpp_estimated=True),{"status":"posted"}))
    def test_missing_source(self):self.assertIn("source_unavailable",p.tax_flags(self.row(),None))
    def test_unposted_source(self):self.assertIn("source_not_posted",p.tax_flags(self.row(),{"status":"draft"}))
    def test_manual_no_source(self):self.assertNotIn("source_unavailable",p.tax_flags(self.row(is_manual=True),None))
    def test_filing_missing(self):self.assertEqual(p.filing_flags("not_recorded",None,None),["filing_not_recorded_as_filed"])
    def test_filing_receipt_and_date(self):self.assertEqual(set(p.filing_flags("filed",None,None)),{"receipt_missing","filed_date_missing"})
    def test_filing_not_required(self):self.assertFalse(p.filing_flags("not_required",None,None))
    def test_partial_sales_valid(self):self.assertFalse(p.tax_flags(self.row(),{"status":"partial"}))

class Intercompany(unittest.TestCase):
    def test_aggregate_same_journal(self):
        a=moves(line(debit="0.10"),line(debit="0.20"))[0]
        self.assertEqual(a["net"],Decimal("0.30"))
    def test_account_filter(self):self.assertFalse(moves(line(code="0000")))
    def test_date_filter(self):self.assertFalse(moves(line(day=date(2026,11,30))))
    def test_opposite(self):self.assertTrue(p.opposites(moves(line())[0],moves(line("je:b",debit="0",credit="100.10"))[0]))
    def test_same_direction(self):self.assertFalse(p.opposites(moves(line())[0],moves(line("je:b"))[0]))
    def test_amount_difference(self):self.assertFalse(p.opposites(moves(line())[0],moves(line("je:b",debit="0",credit="100.11"))[0]))
    def test_both_sides_in_movement(self):self.assertFalse(moves(line(),line(debit="0",credit="50"))[0]["eligible"])
    def test_reversed_manual(self):self.assertFalse(moves(line(status="reversed"))[0]["eligible"])
    def test_unsupported_manual(self):self.assertFalse(moves(line("inventory:a"))[0]["eligible"])
    def test_candidate_claimed(self):
        a=moves(line());b=moves(line("je:b",debit="0",credit="100.10"))
        self.assertFalse(p.candidate_pairs(a,b,{"purchase:a"},set()))
        self.assertFalse(p.candidate_pairs(a,b,set(),{"je:b"}))
    def test_candidate_window(self):
        a=moves(line());b=moves(line("je:b",debit="0",credit="100.10",day=date(2026,12,9)))
        self.assertFalse(p.candidate_pairs(a,b,set(),set(),7));self.assertTrue(p.candidate_pairs(a,b,set(),set(),8))
    def test_ambiguous(self):
        a=moves(line());b=moves(line("je:b",debit="0",credit="100.10"),line("je:c",debit="0",credit="100.10"))
        self.assertTrue(all(r["ambiguous"] for r in p.candidate_pairs(a,b,set(),set())))
    def test_candidate_limit(self):
        a=moves(*(line("purchase:"+str(i)) for i in range(20)))
        b=moves(*(line("je:"+str(i),debit="0",credit="100.10") for i in range(20)))
        r=p.candidate_pairs(a,b,set(),set());self.assertEqual(len(r),200);self.assertTrue(all(x["ambiguous"] for x in r))
    def test_snapshot_current(self):
        a=moves(line())[0];b=moves(line("je:b",debit="0",credit="100.10"))[0]
        fp=p.fingerprint(json.loads(json.dumps([a,b],default=str)))
        self.assertEqual(p.pair_state("confirmed",a,b,fp),"confirmed")
    def test_snapshot_stale(self):
        a=moves(line())[0];b=moves(line("je:b",debit="0",credit="100.10"))[0]
        fp=p.fingerprint([a,b]);b["description"]="changed"
        self.assertEqual(p.pair_state("proposed",a,b,fp),"stale")
    def test_snapshot_missing(self):self.assertEqual(p.pair_state("confirmed",None,None,"x"),"stale")
    def test_independent_confirm(self):self.assertEqual(p.review_transition("proposed","confirm",4,"manager","staff","proposed"),"confirmed")
    def test_self_confirm_denied(self):
        with self.assertRaises(PermissionError):p.review_transition("proposed","confirm",5,"staff","staff","proposed")
    def test_staff_confirm_denied(self):
        with self.assertRaises(PermissionError):p.review_transition("proposed","confirm",3,"staff","other","proposed")
    def test_stale_confirm_denied(self):
        with self.assertRaises(ValueError):p.review_transition("proposed","confirm",4,"manager","staff","stale")
    def test_reject_stale(self):self.assertEqual(p.review_transition("proposed","reject",4,"manager","staff","stale"),"rejected")
    def test_cancel_own_proposal(self):self.assertEqual(p.review_transition("proposed","cancel",3,"staff","staff","stale"),"cancelled")
    def test_cancel_other_proposal_denied(self):
        with self.assertRaises(PermissionError):p.review_transition("proposed","cancel",3,"someone","staff","proposed")
    def test_confirmed_cancel_manager(self):self.assertEqual(p.review_transition("confirmed","cancel",4,"manager","staff","stale"),"cancelled")
    def test_terminal_no_reopen(self):
        with self.assertRaises(PermissionError):p.review_transition("cancelled","confirm",4,"manager","staff","cancelled")
    def test_terminal_preserved(self):self.assertEqual(p.pair_state("cancelled",None,None,"x"),"cancelled")
if __name__=="__main__":unittest.main()
