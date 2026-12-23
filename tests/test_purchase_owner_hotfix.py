"""Dependency-free tests of the actual Purchase header builder and numbering.
Run with python tests/test_purchase_owner_hotfix.py. No real DB connection.
"""
import ast
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
BILL = ROOT / "backend/modules/transactions/purchase_bill_v1.py"

def load(name, ns):
    node = next(n for n in ast.parse(BILL.read_text()).body
                if isinstance(n, ast.FunctionDef) and n.name == name)
    node.decorator_list = []
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(BILL), "exec"), ns)
    return ns[name]

class Field:
    def __init__(self, name): self.name = name
    def __eq__(self, value): return lambda r: r.get(self.name) == value
    def __ne__(self, value): return lambda r: r.get(self.name) != value
    def like(self, value): return lambda r: r.get(self.name, "").startswith(value[:-1])

class Query:
    def __init__(self, rows, field): self.rows, self.field = rows, field
    def filter(self, *preds):
        self.rows = [r for r in self.rows if all(p(r) for p in preds)]
        return self
    def all(self): return [(r[self.field.name],) for r in self.rows]
    def first(self): return self.all()[0] if self.rows else None

class Session:
    def __init__(self, rows): self.rows = rows
    def query(self, field): return Query(self.rows, field)

class Tests(unittest.TestCase):
    def setUp(self):
        pt = SimpleNamespace(**{k: Field(k) for k in ["id","client_id","management_client_id","purchase_no"]})
        db = SimpleNamespace(PurchaseTransaction=pt, akun_purchase_setting=lambda *a, **kw: {},
                             lengkapi_akun_purchase=lambda *a: None, purchase_number_reserved=lambda: lambda r: not r.get("released",False))
        self.ns = dict(dbc=db, Decimal=Decimal, date=date, Any=Any, Dict=Dict, List=List,
             Optional=Optional, BillIn=object, or_=lambda *preds: lambda r: any(p(r) for p in preds),
             _duplikat_invoice=lambda *a:False, _period_label=lambda d:"Dec 2026",
             _coa_aktif=lambda *a:{"510006":{"account_name":"Cost","is_active":True},
                                  "210001":{"account_name":"Payables","is_active":True}},
             hitung_baris=lambda *a:{"account_code":"510006","subtotal":Decimal(2000000),
                          "discount":Decimal(0),"tax_amount":Decimal(0),"total":Decimal(2000000)})
        self.build = load("_validasi_dan_susun", self.ns)
        self.number = load("_nomor_berikut", self.ns)
        d = date(2026,12,23)
        self.p = SimpleNamespace(management_client_id="company-rji",vendor_name="TEST",
            invoice_number="BILL-TEST-001",purchase_no="PUR-2026-12-0001", invoice_date=d,
            purchase_date=d,due_date=date(2027,1,22),source_doc_type="Manual",po_number=None,
            currency="IDR",tax_type="non_ppn",tax_inclusive=False,ap_account_code="210001",tax_account_code=None,
            vendor_code=None,source_ref=None,category="Other",description="Test",
            payment_terms="Net 30",notes=None,lines=[SimpleNamespace(description="Test",
            unit_price=2000000,quantity=1,discount_type="percent",discount_value=0,tax_code="non_ppn")])
    def test_header_owner_is_user_company_unchanged(self):
        result = self.build(Session([]), self.p, None, "admin-user")
        self.assertEqual(result["header"]["client_id"], "admin-user")
        self.assertEqual(result["header"]["management_client_id"], "company-rji")
        self.assertEqual(result["header"]["total"], Decimal(2000000))
    def test_edit_preserves_original_owner(self):
        row=dict(id="old",client_id="original-user",management_client_id="company-rji",purchase_no=self.p.purchase_no)
        result=self.build(Session([row]),self.p,"old","original-user")
        self.assertEqual(result["header"]["client_id"],"original-user")
    def test_number_collision_by_user_and_company(self):
        row=dict(id="other",client_id="admin-user",management_client_id="company-other",purchase_no=self.p.purchase_no)
        self.assertIn("errors",self.build(Session([row]),self.p,None,"admin-user"))
        self.assertEqual(self.number(Session([row]),"company-rji",date(2026,12,23),"admin-user"),"PUR-2026-12-0002")
        row.update(client_id="other-user",management_client_id="company-rji")
        self.assertIn("errors",self.build(Session([row]),self.p,None,"admin-user"))
    def test_orm_matches_confirmed_server_constraints(self):
        tree=ast.parse((ROOT/"backend/db_client.py").read_text())
        for name in ("PurchaseSourceRecord","PurchaseTransaction","PurchaseTransactionLine","PurchaseException"):
            cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==name)
            node=next(n for n in cls.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="client_id" for t in n.targets))
            self.assertIn("management_users.id_user", ast.unparse(node))
        for name in ("PurchaseSourceFile","PurchaseSourceRow","PurchaseImportTemplate"):
            cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==name)
            node=next(n for n in cls.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="client_id" for t in n.targets))
            self.assertIn("management_clients.id", ast.unparse(node))

if __name__ == "__main__":
    unittest.main()
