"""Offline V15 validation, queue definitions and export-safety tests."""
import importlib.util
from datetime import date,timedelta
from pathlib import Path
import unittest

path=Path(__file__).resolve().parents[1]/"modules"/"transactions"/"action_policy_v15.py"
spec=importlib.util.spec_from_file_location("action_policy_v15",path)
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
NOW=date(2026,12,22)

class PeriodTests(unittest.TestCase):
    def test_month(self):self.assertEqual(p.period("month",None,None,NOW),(date(2026,12,1),NOW))
    def test_month_first_day(self):self.assertEqual(p.period("month",None,None,date(2027,1,1)),(date(2027,1,1),date(2027,1,1)))
    def test_rolling(self):self.assertEqual(p.period("last30",None,None,NOW),(date(2026,11,23),NOW))
    def test_dynamic_ignores_old_date(self):self.assertEqual(p.period("month",date(2020,1,1),date(2020,2,1),NOW),(date(2026,12,1),NOW))
    def test_single_day(self):self.assertEqual(p.period("custom",NOW,NOW,NOW),(NOW,NOW))
    def test_max_366(self):self.assertEqual(p.period("custom",NOW-timedelta(days=365),NOW,NOW),(NOW-timedelta(days=365),NOW))
    def test_over_366(self):
        with self.assertRaises(ValueError):p.period("custom",NOW-timedelta(days=366),NOW,NOW)
    def test_future(self):
        with self.assertRaises(ValueError):p.period("custom",NOW,NOW+timedelta(days=1),NOW)
    def test_reverse(self):
        with self.assertRaises(ValueError):p.period("custom",NOW,NOW-timedelta(days=1),NOW)
    def test_missing_dates(self):
        with self.assertRaises(ValueError):p.period("custom",None,NOW,NOW)
    def test_unknown_mode(self):
        with self.assertRaises(ValueError):p.period("bad",NOW,NOW,NOW)

class QueueTests(unittest.TestCase):
    def test_queue_families(self):
        self.assertEqual(len(p.QUEUES),15)
        self.assertEqual(sum(v[0]=="documents" for v in p.QUEUES.values()),6)
        self.assertEqual(sum(v[0]=="bank" for v in p.QUEUES.values()),3)
        self.assertEqual(sum(v[0]=="tasks" for v in p.QUEUES.values()),6)
    def test_document_tasks(self):
        self.assertEqual({k:v[1] for k,v in p.QUEUES.items() if v[0]=="documents"},{'review':'review','ready':'review','issues':'correction','aging':'follow_up','missing_evidence':'evidence','awaiting_evidence':'evidence'})
    def test_bank_never_offers_task(self):self.assertTrue(all(v[1] is None for v in p.QUEUES.values() if v[0]=="bank"))
    def test_tasks_never_offer_duplicate_task(self):self.assertTrue(all(v[1] is None for v in p.QUEUES.values() if v[0]=="tasks"))
    def test_valid_filter(self):self.assertEqual(p.validate_filters("review","journal-entry",True,"  rent  "),"rent")
    def test_all_modules(self):
        for q in p.QUEUES:
            for m in ("all",*p.MODULES):self.assertEqual(p.validate_filters(q,m,False,""),"")
    def test_invalid_module(self):
        with self.assertRaises(ValueError):p.validate_filters("review","wrong",False,"")
    def test_invalid_queue(self):
        with self.assertRaises(ValueError):p.validate_filters("wrong","all",False,"")
    def test_bank_only_new_denied(self):
        with self.assertRaises(ValueError):p.validate_filters("bank_low","all",True,"")
    def test_tasks_only_new_denied(self):
        with self.assertRaises(ValueError):p.validate_filters("overdue","all",True,"")
    def test_search_limit(self):
        with self.assertRaises(ValueError):p.validate_filters("review","all",False,"x"*151)
    def test_search_nul(self):
        with self.assertRaises(ValueError):p.validate_filters("review","all",False,"x\x00")
    def test_age_boundary(self):
        self.assertFalse(p.aging(NOW-timedelta(days=30),NOW));self.assertTrue(p.aging(NOW-timedelta(days=31),NOW))
    def test_undated(self):self.assertTrue(p.aging(None,NOW))
    def test_future_age(self):self.assertFalse(p.aging(NOW+timedelta(days=1),NOW))
    def test_due_boundary(self):
        self.assertEqual(p.task_due("open",NOW,NOW),"today");self.assertEqual(p.task_due("blocked",NOW-timedelta(days=1),NOW),"overdue")
    def test_due_closed(self):self.assertEqual(p.task_due("completed",NOW-timedelta(days=1),NOW),"closed")
    def test_due_missing(self):self.assertEqual(p.task_due("open",None,NOW),"no_due")
    def test_due_future(self):self.assertEqual(p.task_due("ready_for_review",NOW+timedelta(days=1),NOW),"upcoming")

class ViewsTests(unittest.TestCase):
    def test_name(self):self.assertEqual(p.name("  Closing review  "),"Closing review")
    def test_blank(self):
        with self.assertRaises(ValueError):p.name("  ")
    def test_name_limit(self):
        with self.assertRaises(ValueError):p.name("a"*81)
    def test_control(self):
        with self.assertRaises(ValueError):p.name("one\nother")
    def test_dynamic_save(self):
        v=p.view_payload("review","all","month",None,None,True,"check",NOW)
        self.assertIsNone(v["start"]);self.assertIsNone(v["end"]);self.assertEqual(v["mode"],"month")
    def test_fixed_save(self):
        v=p.view_payload("overdue","sales","custom",NOW,NOW,False,"",NOW)
        self.assertEqual(v["start"],NOW.isoformat());self.assertEqual(v["end"],NOW.isoformat())
    def test_view_rejects_bad_filter(self):
        with self.assertRaises(ValueError):p.view_payload("bank_low","all","month",None,None,True,"",NOW)
    def test_limits(self):self.assertEqual((p.MAX_VIEWS,p.MAX_EXPORT,p.PAGE_SIZE),(20,5000,30))

class ExportTests(unittest.TestCase):
    def test_formula(self):
        for v in ("=1+1","+1","-1","@SUM(A1)","  =1","\ttext","\rtext","\ntext"):self.assertEqual(p.safe_csv(v),"'"+v)
    def test_normal(self):self.assertEqual(p.safe_csv("INV-01"),"INV-01")
    def test_number(self):self.assertEqual(p.safe_csv(-123),-123)
    def test_none(self):self.assertIsNone(p.safe_csv(None))

if __name__=="__main__":unittest.main()
