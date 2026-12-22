"""Offline V10 work policy tests, no SQLAlchemy or native data required."""
import importlib.util
from datetime import date,datetime,timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4
import unittest
path=Path(__file__).resolve().parents[1]/"modules"/"transactions"/"task_policy_v10.py"
spec=importlib.util.spec_from_file_location("task_policy_v10",path)
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)

def state(status="open",assignee="staff",submitter=None,fingerprint=None):
    return dict(status=status,assignee_id=assignee,created_by="creator",submitted_by=submitter,submitted_fingerprint=fingerprint)
def checked(kind="review"):
    c=p.checklist(kind);return p.checked_items(c,[x["key"] for x in c])
def action(st,act,actor="staff",level=3,c=None,src=True,fingerprint=None):
    return p.verify_transition(st,act,actor,level,src,c if c is not None else p.checklist("review"),"Valid work note",fingerprint)

class AccessTests(unittest.TestCase):
    def test_global_firm_roles(self):
        self.assertEqual(p.effective_level(999,None,True),999)
        self.assertEqual(p.effective_level(2,1,True),0)
    def test_manager_client_role_cap(self):
        self.assertEqual(p.effective_level(4,4),4);self.assertEqual(p.effective_level(4,5),3)
    def test_staff_client_role(self):
        self.assertEqual(p.effective_level(3,7),3);self.assertEqual(p.effective_level(3,1),3)
    def test_unknown_and_readonly_role(self):
        for role in (None,8,9,0,10):self.assertEqual(p.effective_level(4,role),0)
    def test_level2_no_work(self):
        self.assertEqual(p.actions("open","staff","staff","creator",2),[])
    def test_claim_unassigned(self):
        self.assertEqual(action(state(assignee=None),"claim"),"open")
        with self.assertRaises(PermissionError):action(state(),"claim")
    def test_cannot_assign_other(self):
        with self.assertRaises(PermissionError):action(state(),"assign")
    def test_manager_reassign(self):
        self.assertEqual(action(state("ready_for_review"),"assign","manager",4),"open")
    def test_input_only_own_work(self):
        with self.assertRaises(PermissionError):action(state(),"start","other")
    def test_manager_cannot_work_on_behalf(self):
        with self.assertRaises(PermissionError):action(state(),"start","manager",4)
    def test_comments_creator(self):
        self.assertIn("comment",p.actions("open","creator","staff","creator",3))
        self.assertNotIn("comment",p.actions("open","stranger","staff","creator",3))
    def test_no_plan_after_submission(self):
        self.assertNotIn("plan",p.actions("ready_for_review","manager","staff","creator",4))

class TransitionTests(unittest.TestCase):
    def test_start(self):
        self.assertEqual(action(state(),"start"),"in_progress")
    def test_block_and_resume(self):
        self.assertEqual(action(state("in_progress"),"block"),"blocked")
        self.assertEqual(action(state("blocked"),"start"),"in_progress")
    def test_block_unassigned_refuses(self):
        with self.assertRaises(PermissionError):action(state(assignee=None),"block")
    def test_submit_requires_checks(self):
        with self.assertRaisesRegex(ValueError,"entire checklist"):action(state("in_progress"),"submit")
    def test_submit_from_open_refuses(self):
        with self.assertRaises(PermissionError):action(state(),"submit",c=checked())
    def test_submit_after_checks(self):
        self.assertEqual(action(state("in_progress"),"submit",c=checked()),"ready_for_review")
    def test_submitter_resume(self):
        self.assertEqual(action(state("ready_for_review",submitter="staff"),"resume"),"in_progress")
    def test_cannot_complete_own(self):
        with self.assertRaises(PermissionError):action(state("ready_for_review",assignee="manager",submitter="manager",fingerprint="hash"),"complete","manager",4,checked(),fingerprint="hash")
    def test_submitter_cannot_complete_after_assignment_anomaly(self):
        with self.assertRaises(PermissionError):action(state("ready_for_review",assignee="staff",submitter="manager",fingerprint="hash"),"complete","manager",4,checked(),fingerprint="hash")
    def test_independent_manager_complete(self):
        self.assertEqual(action(state("ready_for_review",submitter="staff",fingerprint="hash"),"complete","manager",4,checked(),fingerprint="hash"),"completed")
    def test_stale_source_refuses_completion(self):
        with self.assertRaisesRegex(ValueError,"Source header or evidence changed"):action(state("ready_for_review",submitter="staff",fingerprint="before"),"complete","manager",4,checked(),fingerprint="after")
    def test_missing_snapshot_refuses_completion(self):
        with self.assertRaises(ValueError):action(state("ready_for_review"),"complete","manager",4,checked())
    def test_manager_return(self):
        self.assertEqual(action(state("ready_for_review"),"return","manager",4),"in_progress")
    def test_cancel_manager(self):
        self.assertEqual(action(state("blocked"),"cancel","manager",4),"cancelled")
        with self.assertRaises(PermissionError):action(state(),"cancel")
    def test_unavailable_source_only_cancel(self):
        self.assertEqual(p.actions("ready_for_review","manager","staff","creator",4,False),["cancel"])
        self.assertEqual(p.actions("open","staff","staff","creator",3,False),[])
    def test_terminal_reopen(self):
        self.assertEqual(action(state("completed"),"reopen","manager",4),"open")
        with self.assertRaises(PermissionError):action(state("completed"),"reopen")
        with self.assertRaises(PermissionError):action(state("cancelled"),"reopen","manager",4,src=False)
    def test_terminal_no_other_change(self):
        self.assertEqual(p.actions("completed","manager","staff","creator",4),["reopen"])
    def test_comment_keeps_state(self):
        self.assertEqual(action(state("blocked"),"comment"),"blocked")
    def test_note_required(self):
        with self.assertRaises(ValueError):p.verify_transition(state(),"start","staff",3,True,checked(),"   ")
    def test_due_state(self):
        day=date(2026,12,22)
        self.assertEqual(p.due_state("open",date(2026,12,21),day),"overdue")
        self.assertEqual(p.due_state("blocked",day,day),"today")
        self.assertEqual(p.due_state("open",date(2026,12,23),day),"upcoming")
        self.assertEqual(p.due_state("open",None,day),"no_due")
        self.assertEqual(p.due_state("completed",date(2026,12,21),day),"closed")

class DataTests(unittest.TestCase):
    def test_all_templates(self):
        for kind in p.KINDS:
            c=p.checklist(kind);self.assertGreater(len(c),2);self.assertEqual(len({x["key"] for x in c}),len(c));self.assertFalse(p.all_checked(c))
    def test_checklist_immutable_inputs(self):
        c=p.checklist("review");out=p.checked_items(c,[c[0]["key"]])
        self.assertTrue(out[0]["done"]);self.assertFalse(c[0]["done"]);self.assertEqual(p.progress(out),{"done":1,"total":len(c)})
    def test_invalid_checklist_keys(self):
        for keys in [["bad"],["source","source"]]:
            with self.assertRaises(ValueError):p.checked_items(p.checklist("review"),keys)
    def test_empty_checklist_incomplete(self):
        self.assertFalse(p.all_checked([]))
    def test_bulk_sorted_and_validated(self):
        a,b=str(uuid4()),str(uuid4());self.assertEqual(p.normalize_sources([("sales",a),("other",b)]),[("other",b),("sales",a)])
    def test_bulk_duplicates(self):
        ident=str(uuid4())
        with self.assertRaisesRegex(ValueError,"Duplicate"):p.normalize_sources([("sales",ident),("sales",ident)])
    def test_bulk_limits(self):
        with self.assertRaises(ValueError):p.normalize_sources([])
        with self.assertRaises(ValueError):p.normalize_sources([("sales",str(uuid4())) for _ in range(31)])
    def test_bulk_invalid_module_and_uuid(self):
        with self.assertRaises(ValueError):p.normalize_sources([("bank-feed",str(uuid4()))])
        with self.assertRaises(ValueError):p.normalize_sources([("sales","bad-id")])
    def test_snapshot_serializes_exact_decimal_date_uuid(self):
        uid=uuid4();snap=p.source_snapshot(dict(module="sales",id=uid,day=date(2026,12,22),amount=Decimal("100000000000.12"),status="draft"),datetime(2026,12,22,tzinfo=timezone.utc))
        self.assertEqual(snap["id"],str(uid));self.assertEqual(snap["amount"],"100000000000.12");self.assertEqual(snap["day"],"2026-12-22")
    def test_digest_stable_and_detects_changes(self):
        a={"status":"draft","amount":"20.00"};b={"amount":"20.00","status":"draft"}
        self.assertEqual(p.digest(a),p.digest(b));self.assertNotEqual(p.digest(a),p.digest({**a,"status":"posted"}))
    def test_evidence_revision_affects_fingerprint(self):
        record={"module":"journal-entry","id":"J1"}
        a=p.source_snapshot(record,evidence={"documents":[{"id":"D","revision":1}]})
        b=p.source_snapshot(record,evidence={"documents":[{"id":"D","revision":2}]})
        self.assertNotEqual(p.digest(a),p.digest(b))
    def test_export_csv_formula_escape(self):
        for value in ("=formula"," +formula","@a","-a","\ttext"):
            self.assertTrue(p.csv_safe(value).startswith("'"))
        self.assertEqual(p.csv_safe("Normal note"),"Normal note")
if __name__=="__main__":unittest.main()
