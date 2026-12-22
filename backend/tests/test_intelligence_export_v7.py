"""Validate actual XLSX bytes with openpyxl, independent of Postgres."""
import importlib.util,sys,types,unittest
from pathlib import Path
from io import BytesIO
from openpyxl import load_workbook
ROOT=Path(__file__).resolve().parents[1]/"modules"/"transactions"
# Isolate pure export module relative import without booting the backend.
pkg=types.ModuleType("v7test");pkg.__path__=[str(ROOT)];sys.modules["v7test"]=pkg
spec=importlib.util.spec_from_file_location("v7test.intelligence_export",ROOT/"intelligence_export.py")
e=importlib.util.module_from_spec(spec);spec.loader.exec_module(e)
class ExportTest(unittest.TestCase):
    def sample(self):
        return dict(month="2026-05",as_of="2026-05-31",period_lock=None,source_rows=2,history_rows=10,ledger_journal_count=2,digest="a"*64,source_digest="b"*64,ledger_digest="c"*64,readiness=dict(status="blocked",complete=True,period_ended=True,blockers=1,open_warnings=0,acknowledged=0,manual_pending=1),findings=[dict(severity="blocker",rule="ARAP_DIFFERENCE",title="Mismatch",detail="Check",action="Review",review_status="open",review={"actor_name":"Reviewer","note":"=SUM(1,2)"},key="f"*64,fingerprint="d"*64,evidence={"large":"x"*40000},references=[dict(module="sales",id="1",number="=HYPERLINK(\"x\")",day="2026-05-01",party="A",amount="100.25",currency="IDR",status="posted")])],arap=[dict(module="sales",account="AR",count=1,subledger="100.25",ledger="100.00",difference="-0.25",shared=False)],bank_balances=[dict(account="BANK",name="Bank",ledger="123456789012345678.90",statement_balance=None,difference=None,statements=0)],manual_checks=[dict(key="tax_reconciled",done=False,note="review",actor_id="u",updated_at="2026-05-31")],ledger_module_totals=dict(sales=dict(journals=1,lines=2,debit="100.25",credit="100.25",issues=0)))
    def workbook(self):return load_workbook(BytesIO(e.workbook_bytes(self.sample())),data_only=False)
    def test_sheets_and_amount(self):
        w=self.workbook()
        self.assertEqual(w.sheetnames,["Summary","Exceptions","Sources","Rule Evidence","AR AP","Bank","Checklist","Ledger Activity"])
        self.assertEqual(w["AR AP"]["D2"].value,100.25)
        self.assertEqual(w["AR AP"]["F2"].value,-0.25)
        self.assertEqual(w["AR AP"].freeze_panes,"A2")
        self.assertEqual(w["AR AP"].auto_filter.ref,"A1:G2")
        self.assertEqual(w["Bank"]["C2"].value,"123456789012345678.90")
        w.close()
    def test_formula_literal_and_evidence_chunks(self):
        w=self.workbook()
        self.assertEqual(w["Sources"]["D2"].data_type,"s")
        self.assertEqual(w["Sources"]["D2"].value,'=HYPERLINK("x")')
        self.assertEqual(w["Exceptions"]["H2"].data_type,"s")
        self.assertEqual(w["Exceptions"]["H2"].value,"=SUM(1,2)")
        self.assertEqual(w["Rule Evidence"].max_row,3)
        self.assertIn("xxxxx",w["Rule Evidence"]["C3"].value)
        w.close()
if __name__=="__main__":unittest.main()
