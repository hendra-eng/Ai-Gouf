import ast
import importlib.util
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
MODULES=ROOT/"modules"/"transactions"
def load(name):
    spec=importlib.util.spec_from_file_location(name,MODULES/(name+".py"))
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

access=load("final_access_policy")
workflow=load("workflow_policy")
advanced=load("advanced_policy")
analytics=load("analytics_policy_v14")
class FinalStabilizationTests(unittest.TestCase):
    def test_firm_and_company_caps(self):
        self.assertEqual(access.company_level("tahap_4","tahap_4",4,4,True,9),2)
        self.assertEqual(access.company_level("tahap_4","tahap_4",4,4,True,8),2)
        self.assertEqual(access.company_level("tahap_4","tahap_4",4,4,True,6),3)
        self.assertEqual(access.company_level("tahap_4","tahap_3",4,3,True,1),3)
        self.assertEqual(access.company_level("tahap_4","tahap_4",4,4,True,1),4)
    def test_expired_mapping_and_role(self):
        self.assertEqual(access.company_level("tahap_5","tahap_4",5,4,False,None),0)
        self.assertEqual(access.company_level("tahap_4","tahap_5",4,5,False,None),0)
        self.assertEqual(access.company_level("tahap_4","tahap_4",4,4,True,None),0)
        self.assertEqual(access.company_level("tahap_5","tahap_5",5,5,False,None),5)
    def test_status_consistency(self):
        for group,states in analytics.GROUPS.items():
            for status in states:
                self.assertEqual(workflow.summarize_statuses({status:1})[group],1)
        self.assertEqual(advanced.REVIEW,set(analytics.GROUPS["review"]))
        self.assertEqual(advanced.POSTED,set(analytics.GROUPS["posted"]))
        self.assertEqual(workflow.summarize_statuses({"Posted":2," posted ":3})["posted"],5)
    def test_raw_purge_guards(self):
        tree=ast.parse((ROOT/"db_client.py").read_text())
        for name in ("hapus_total_source_file","hapus_total_je_source_file","hapus_total_purchase_source_file"):
            body=ast.unparse(next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name))
            self.assertIn("SOURCE_ALREADY_PROMOTED",body)
            self.assertIn("gouf-source-file:",body)
            self.assertLess(body.index("SOURCE_ALREADY_PROMOTED"),body.index(".delete("))
            for model in ("SalesInvoice","PurchaseTransaction","JournalEntryDraft"):
                self.assertNotIn("query("+model+").delete",body)
    def test_promote_serialized(self):
        for file,name in (("sales_import_v1","promote_source_file_to_invoices"),("purchase_import_v1","promote_purchase_source_file_to_transactions"),("journal_entry_v1","promote_source_file_to_journals")):
            tree=ast.parse((MODULES/(file+".py")).read_text())
            body=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name).body
            self.assertIsInstance(body[0],ast.With)
            self.assertIn("source_operation(source_file_id)",ast.unparse(body[0]))
            self.assertIn("source_access(",ast.unparse(body[0]))

if __name__=="__main__":unittest.main()
