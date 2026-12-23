"""Dependency-free regression tests for the patched functions (isolated API/ORM stubs).
For production acceptance, still run real API + browser tests against a test company.
"""
import ast
import os
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parents[1]

def load_function(file, name, ns):
    tree = ast.parse((ROOT / file).read_text())
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    node.decorator_list = []
    exec(compile(ast.Module(body=[node], type_ignores=[]), file, "exec"), ns)
    return ns[name]

class HttpError(Exception):
    def __init__(self, status, message):
        self.status_code = status
        super().__init__(message)

class Session:
    def __init__(self, rows=()):
        self.rows = rows
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def query(self, *args): return self
    def filter(self, *args): return self
    def order_by(self, *args): return self
    def all(self): return self.rows
    def close(self): pass
    def get(self, *args): return SimpleNamespace(created_by="creator")

class Field:
    def is_(self, value): return self
    def desc(self): return self

class Tests(unittest.TestCase):
    def test_form_options_contract(self):
        fields = {k: Field() for k in ("vendor_name","vendor_code","payment_terms","category","purchase_date","management_client_id","deleted_at")}
        session = Session([
            ("PT Vendor", "V01", "Net 30", "Other", date(2026,12,23)),
            ("PT VENDOR", "V01", "Net 30", "Other", date(2026,12,22)),
        ])
        db = SimpleNamespace(SessionLocal=lambda: session, PurchaseTransaction=SimpleNamespace(**fields),
            akun_purchase_setting=lambda *a,**kw: {"ap":{"account_code":"210001","account_name":"AP"}, "line":None})
        ns = dict(dbc=db, date=date, Optional=Optional, Dict=Dict, Any=Any, Query=lambda x:x, Depends=lambda x:x,
                  get_current_user_v1=None, require_company=lambda *a: 5, HTTPException=HttpError, sukses=lambda **kw:kw["data"],
                  gagal=lambda **kw: self.fail(str(kw)), logger=SimpleNamespace(exception=lambda *a:None),
                  _nomor_berikut=lambda *a:"PUR-TEST", _coa_aktif=lambda *a:{
                    "210001":{"acc_no":"210001","account_name":"AP","account_classification":"Liability","is_active":True},
                    "999":{"acc_no":"999","account_name":"Inactive","account_classification":None,"is_active":False}})
        form = load_function("backend/modules/transactions/purchase_bill_v1.py","form_options",ns)
        data = form("test-company", date(2026,12,23), {})
        self.assertEqual(data["defaults"]["ap"], "210001")
        self.assertEqual(data["accounts"], [{"code":"210001","name":"AP","classification":"Liability"}])
        self.assertEqual(data["vendors"][0]["bills"],2)
        self.assertEqual(data["vendors"][0]["last_date"],"2026-12-23")

    def test_sales_workflow_and_self_approval_policy(self):
        db = SimpleNamespace(SessionLocal=lambda:Session(), SalesInvoice=object)
        ns = dict(dbc=db, _sales_access=lambda *a:None, role_level=lambda role:int(role), HTTPException=HttpError,
                  FINAL_SALES={"posted","partial","paid"}, allow_self=lambda *a:False)
        transition=load_function("backend/modules/transactions/sales_v1.py","_sales_transition",ns)
        row={"id":"invoice","management_client_id":"test-company","posting_status":"Draft"}
        creator={"id":"creator","role":"5"}
        reviewer={"id":"reviewer","role":"4"}
        transition(row,"Review",creator)
        with self.assertRaisesRegex(HttpError,"Submit the draft"):
            transition(row,"Approved",reviewer)
        row["posting_status"]="Review"
        with self.assertRaisesRegex(HttpError,"different user"):
            transition(row,"Approved",creator)
        transition(row,"Approved",reviewer)
        ns["allow_self"]=lambda *a:True
        transition(row,"Approved",creator)
        with self.assertRaisesRegex(HttpError,"Approve the invoice"):
            transition(row,"Posted",reviewer)
        row["posting_status"]="Approved"
        transition(row,"Posted",reviewer)

    def test_sales_serializer_uses_gl_amounts_and_existing_reference(self):
        ns=dict(os=os, Dict=Dict, Any=Any, CRUD_FIELDS_SALES_INVOICE=[],
                _sales_row_ke_dict=lambda obj, fields: {})
        load_function("backend/db_client.py","_asumsi_ppn_11_bila_kosong",ns)
        load_function("backend/db_client.py","pecah_dpp_ppn_sales",ns)
        serialize=load_function("backend/db_client.py","_sales_invoice_ke_dict",ns)
        obj=SimpleNamespace(gross_amount=10000000,dpp=10000000,ppn=0,outstanding_amount=10000000,
                            posting_status="Posted",is_opening_balance=False,invoice_no="INV/2026/0001")
        posted=serialize(obj)
        self.assertEqual((posted["journal_dpp"],posted["journal_ppn"]),(10000000,0))
        self.assertEqual(posted["journal_no"],"SJ-INV/2026/0001")
        obj.posting_status="Draft"
        self.assertIsNone(serialize(obj)["journal_no"])

if __name__ == "__main__":
    unittest.main()
