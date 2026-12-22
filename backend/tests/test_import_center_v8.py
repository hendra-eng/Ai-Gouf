"""V8 offline policy tests (no database or API credentials required)."""
import importlib.util
from pathlib import Path
from io import BytesIO
from datetime import date
import csv
import unittest
from openpyxl import Workbook
P=Path(__file__).resolve().parents[1]/"modules"/"transactions"/"import_center_policy.py"
spec=importlib.util.spec_from_file_location("v8_import_policy",P)
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
def parsed(s):return p.parse_file(s.encode(),"test.csv")
def grouped(s,mod="journal-entry",mapping=None):
    a=parsed(s);return p.mapped_groups(mod,a,mapping if mapping is not None else p.suggestions(mod,a["headers"]))
JE="reference,date,description,account,debit,credit\n"
ROWS="J-1,2026-01-01,rent,1001,0.1,\nJ-1,2026-01-01,rent,1002,0.2,\nJ-1,2026-01-01,rent,2001,,0.30\n"
SALES="reference,date,customer_code,branch,payment_terms,product,amount,tax_code,tax_inclusive,ar_account,revenue_account,tax_account\n"
class ImportTest(unittest.TestCase):
    def test_exact_balance_and_mapping(self):
        g=grouped(JE+ROWS)[0];self.assertFalse(g["errors"]);self.assertEqual(g["rows"][2]["values"]["credit"],"0.30")
    def test_unbalanced(self):
        self.assertIn("balance",grouped(JE+ROWS.replace("0.30","0.31"))[0]["errors"][0])
    def test_both_sides(self):
        self.assertIn("exactly one",str(grouped(JE+ROWS.replace("0.1,","0.1,0.1"))[0]["errors"]))
    def test_invalid_date(self):
        self.assertIn("date",str(grouped(JE+ROWS.replace("2026-01-01","2026-02-30"))[0]["errors"]))
    def test_mismatched_group_date(self):
        self.assertIn("Header field date",str(grouped(JE+ROWS.replace("2026-01-01","2026-01-02",1))[0]["errors"]))
    def test_duplicate_header(self):
        with self.assertRaisesRegex(ValueError,"Duplicate"):parsed("Account,account\n1,2")
    def test_unsafe_extra_column(self):
        with self.assertRaisesRegex(ValueError,"beyond"):parsed("a,b\n1,2,3")
    def test_mapping_duplicate(self):
        m=p.suggestions("journal-entry",parsed(JE+ROWS)["headers"]);m["credit"]="debit"
        with self.assertRaisesRegex(ValueError,"two target"):grouped(JE+ROWS,mapping=m)
    def test_mapping_required(self):
        with self.assertRaisesRegex(ValueError,"Required"):grouped(JE+ROWS,mapping={})
    def test_quoted_csv_and_bom(self):
        x=p.parse_file('\ufeffa;b\n"one;two";"line\nnext"'.encode(),"file.csv",delimiter=";")
        self.assertEqual(x["rows"][0]["cells"],["one;two","line\nnext"])
    def test_xlsx_date_and_sheet(self):
        w=Workbook();w.active.title="Other";s=w.create_sheet("Data");s.append(["date","amount"]);s.append([date(2026,1,1),1.25]);f=BytesIO();w.save(f)
        x=p.parse_file(f.getvalue(),"data.xlsx");self.assertEqual(x["sheet"],"Data");self.assertEqual(x["rows"][0]["cells"],["2026-01-01","1.25"])
    def test_xlsx_formula_rejected(self):
        w=Workbook();w.active.append(["a"]);w.active.append(["=1+2"]);f=BytesIO();w.save(f)
        with self.assertRaisesRegex(ValueError,"Formula"):p.parse_file(f.getvalue(),"data.xlsx")
    def test_xlsx_invalid(self):
        with self.assertRaises(ValueError):p.parse_file(b"not a zip","data.xlsx")
    def test_max_rows(self):
        with self.assertRaisesRegex(ValueError,"1,000"):parsed("a\n"+"x\n"*1001)
    def test_amount_formats(self):
        for v in ("1,000","1e3","-5","1.001","1000000000000"):
            with self.assertRaises(ValueError):p.parse_money(v)
    def test_explicit_sales_tax(self):
        r=grouped(SALES+"S1,2026-01-01,C01,HO,30 days,Service,100,ppn_11,no,1001,4001,\n","sales")[0]
        self.assertIn("tax account required",str(r["errors"]))
    def test_sales_valid(self):
        r=grouped(SALES+"S1,2026-01-01,C01,HO,30 days,Service,100,non_ppn,no,1001,4001,\n","sales")[0];self.assertFalse(r["errors"])
    def test_purchase_grouping(self):
        header="reference,invoice_number,date,vendor,description,amount,tax_code,tax_inclusive,ap_account,expense_account\n"
        self.assertFalse(grouped(header+"B1,V1,2026-01-01,Vendor,Rent,500,non_ppn,no,2001,6001\n","purchase")[0]["errors"])
    def test_bank_duplicate_reference(self):
        h="reference,date,description,direction,bank_account,offset_account,amount\n"
        r="R1,2026-01-01,Rent,payment,1001,6001,500\n"
        self.assertIn("One row",str(grouped(h+r+r,"bank-cash")[0]["errors"]))
    def test_other_optional_money(self):
        h="reference,date,type_key,subtype,description,amount\n"
        g=grouped(h+"O1,2026-01-01,loan,received,Loan,100\n","other")[0]
        self.assertFalse(g["errors"]);self.assertEqual(g["rows"][0]["values"]["extra_amount"],"0.00")
    def test_canonical_and_preview(self):
        a=grouped(JE+ROWS);b=grouped(JE+"\n"+ROWS.replace("0.30","0.3"));self.assertEqual(p.canonical_digest("journal-entry",a),p.canonical_digest("journal-entry",b))
        self.assertNotEqual(p.preview_digest("x",[{"errors":[]}]),p.preview_digest("x",[{"errors":["locked"]}]))
    def test_ready(self):
        self.assertTrue(p.all_ready([{"errors":[]}]))
        self.assertFalse(p.all_ready([{"errors":[]},{"errors":["locked"]}]))
        self.assertFalse(p.all_ready([]))
if __name__=="__main__":unittest.main()
