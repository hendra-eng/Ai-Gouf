"""Local regression tests: actual Pydantic schema/math, SQL predicate, report engine.
No production connection. Full API/browser acceptance is in BATCH02_POINTS_1_3.md.
"""
import ast
import os
import sqlite3
import unittest
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional
from unittest.mock import patch
from pydantic import BaseModel, Field, model_validator, ValidationError
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import importlib.util

def load_module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "backend/modules/financial_statements" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod

mapped, sumber_jurnal = load_module("mapped"), load_module("sumber_jurnal")

def extract(path, names, ns):
    tree = ast.parse((ROOT / path).read_text())
    nodes = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), path, "exec"), ns)
    return ns

ns = extract("backend/modules/transactions/purchase_bill_v1.py", {"BillLineIn", "BillIn", "_d", "_q", "hitung_baris"},
    dict(BaseModel=BaseModel, Field=Field, model_validator=model_validator, date=date, Decimal=Decimal, ROUND_HALF_UP=ROUND_HALF_UP,
         Any=Any, Dict=Dict, Optional=Optional, List=List, _DUA=Decimal(".01"),
         TARIF_PAJAK={"ppn_11": Decimal(".11"), "ppn_12": Decimal(".12"), "non_ppn": Decimal(0)}))
Line, Bill, calc = ns["BillLineIn"], ns["BillIn"], ns["hitung_baris"]

class Regression(unittest.TestCase):
    def test_legacy_and_new_tax_payload(self):
        for field in ("tax_type", "tax_code"):
            for code, tax in (("non_ppn",0),("ppn_11",220000),("ppn_12",240000)):
                line = Line(description="Project service", quantity=1, unit_price=2000000, **{field:code})
                r = calc(line, False)
                self.assertEqual(r["tax_amount"], tax)
                self.assertEqual(r["total"], 2000000+tax)
                self.assertEqual(r["input_unit_price"], 2000000)
        with self.assertRaises(ValidationError):
            Line(tax_code="ppn_11", tax_type="non_ppn")
        with self.assertRaises(ValidationError):
            Line(tax_type="not-a-tax")
        with self.assertRaises(ValidationError):
            Line(discount_value=-5)

    def test_header_tax_fallback_and_mixed_lines(self):
        p = Bill(management_client_id="test",purchase_no="PUR-01",purchase_date=date(2026,12,23),
                 vendor_name="Vendor", tax_type="non_ppn", lines=[
                    dict(description="A",quantity=1,unit_price=2000000),
                    dict(description="B",quantity=1,unit_price=100000,tax_type="ppn_12")])
        self.assertEqual([l.tax_code for l in p.lines],["non_ppn","ppn_12"])
        self.assertEqual(sum(calc(l,False)["tax_amount"] for l in p.lines),12000)

    def test_inclusive_discount_roundtrip(self):
        for mode,value in (("percent",10),("amount",111111),("amount",0)):
            r=calc(Line(quantity=3,unit_price=111111.11,discount_type=mode,discount_value=value,tax_code="ppn_11"),True)
            self.assertEqual(r["total"],r["subtotal"]-r["discount"]+r["tax_amount"])
            self.assertEqual(r["input_unit_price"],Decimal("111111.11"))
            self.assertEqual(r["discount_type"],mode)
            self.assertEqual(r["discount_value"],value)
        # inclusive gross 0.05 / 1.11 rounds DPP .05; tax must be residual .00, not .01.
        self.assertEqual(calc(Line(quantity=1,unit_price=.05,tax_code="ppn_11"),True)["total"],Decimal(".05"))

    def test_deleted_draft_number_only(self):
        src=(ROOT/"backend/migrations/79-purchase-draft-number-and-input-price.py").read_text()
        predicate=src.split("WHERE NOT (")[1].split('"""')[0]
        sql="NOT ("+predicate
        conn=sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE p (client_id TEXT, purchase_no TEXT, deleted_at TEXT, status TEXT NOT NULL, posted_at TEXT, posting_date TEXT, journal_entry_id TEXT, approved_at TEXT, is_opening_balance BOOLEAN NOT NULL DEFAULT FALSE)")
        conn.execute("CREATE UNIQUE INDEX uq ON p(client_id,purchase_no) WHERE "+sql)
        conn.execute("INSERT INTO p(client_id,purchase_no,status,deleted_at) VALUES ('a','1','draft','yes')")
        conn.execute("INSERT INTO p(client_id,purchase_no,status) VALUES ('a','1','draft')")
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO p(client_id,purchase_no,status) VALUES ('a','1','draft')")
        for num,status,posted,approved,opening in (("2","posted","yes",None,False),("3","rejected",None,None,False),("4","draft",None,"yes",False),("5","draft",None,None,True)):
            conn.execute("INSERT INTO p(client_id,purchase_no,status,deleted_at,posted_at,approved_at,is_opening_balance) VALUES ('a',?,?,'yes',?,?,?)",(num,status,posted,approved,opening))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO p(client_id,purchase_no,status) VALUES ('a',?,'draft')",(num,))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM p WHERE purchase_no='1'").fetchone()[0],2)
        conn.close()

    def test_report_scope_actual_and_cutoff(self):
        with patch.dict(os.environ,{"FS_TERMASUK_BELUM_POSTED":"true"}):
            self.assertFalse(sumber_jurnal.termasuk_belum_posted())
        d=date(2026,12,23)
        # Recreate the test accounts with standard classifications and cash flow mappings.
        def a(code,klass,head,sub,std):
            return dict(id=code,acc_no=code,account_name=code,account_classification=klass,account_head=head,account_sub=sub,standard_account_code=std,is_active=True)
        coa=[a("120001","ASSET","CURRENT ASSET","CASH & CASH EQUIVALENTS","std_asset_current_cash"),
             a("130001","ASSET","CURRENT ASSET","TRADE RECEIVABLES","std_asset_current_receivable_trade"),
             a("140004","ASSET","CURRENT ASSET","OTHER RECEIVABLES","std_asset_current_receivable"),
             a("210001","LIABILITY","CURRENT LIABILITY","TRADE PAYABLES","std_liability_current_payable_trade"),
             a("220002","LIABILITY","CURRENT LIABILITY","ACCRUED EXPENSES","std_liability_current_accrued"),
             a("310001","EQUITY","EQUITY","SHARE CAPITAL","std_equity_share_capital"),
             a("410001","REVENUE","OPERATING REVENUE","SALES REVENUE","std_revenue_operating_sales"),
             a("510006","COST OF SALES","COST OF REVENUE","OTHER COST OF SALES","std_cost_of_sales_other"),
             a("620006","EXPENSE","OPERATING EXPENSE","UTILITIES","std_expense_operating_utilities")]
        mapping={ "120001":{"cash_flow_category":"CASH"},
                  "310001":{"cash_flow_category":"FINANCING","cash_flow_line":"Capital contribution","equity_component":"share_capital"}}
        peta=mapped.susun_peta_akun(coa,mapping,[])
        rows=[]
        def j(no,status,lines,day=d):
            rows.extend(dict(jurnal_id=no,nomor=no,tanggal=day,account_code=c,account_name=c,debit=dr,kredit=cr,status=status,sumber="journal_entry",keterangan=no,pihak=None) for c,dr,cr in lines)
        j("CAP","posted",[("120001",100000000,0),("310001",0,100000000)])
        j("SALE","posted",[("130001",10000000,0),("410001",0,10000000)])
        j("BILL","posted",[("510006",2000000,0),("140004",220000,0),("210001",0,2220000)])
        j("DRAFT","draft",[("510006",2000000,0),("140004",220000,0),("210001",0,2220000)])
        j("RECEIPT","posted",[("120001",10000000,0),("130001",0,10000000)])
        j("PAY","posted",[("210001",2220000,0),("120001",0,2220000)])
        j("ACCRUAL","posted",[("620006",1500000,0),("220002",0,1500000)])
        j("FUTURE","posted",[("120001",1000,0),("410001",0,1000)],date(2026,12,24))
        def source(**kw):
            self.assertFalse(kw["termasuk_belum_posted"])
            return [r for r in rows if r["status"]=="posted"]
        fs=extract("backend/modules/financial_statements/fs_store.py",{"_bangun_buku","buat_buku"},
            dict(date=date,Optional=Optional,mapped=mapped,dbc=SimpleNamespace(ambil_baris_jurnal_posted_transaksi=source),
                 peta_akun_klien=lambda c:peta,termasuk_belum_posted=sumber_jurnal.termasuk_belum_posted))
        book=fs["buat_buku"]("RJI")
        bs=mapped.susun_neraca(book,d)
        pl=mapped.susun_laba_rugi(book,date(2026,1,1),d)
        self.assertEqual(bs["totals"]["assets"],108000000)
        self.assertEqual(bs["totals"]["liabilities"],1500000)
        self.assertEqual(bs["totals"]["equity"],106500000)
        self.assertEqual(pl["summary"]["net_profit"]["amount"],6500000)
        cf=mapped.susun_arus_kas_langsung(book,date(2026,1,1),d)
        self.assertEqual(cf["operating"]["total"],7780000)
        self.assertEqual(cf["financing"]["total"],100000000)
        self.assertEqual(cf["ending_cash"],107780000)

    def test_je_state_is_initialized_before_render_derivations(self):
        s=(ROOT/"src/app/transactions/journal-entry/transactions/page.tsx").read_text()
        self.assertLess(s.index("const [checkedIds, setCheckedIds]"),s.index("const checkedRows ="))
        self.assertEqual(s.count("const [checkedIds, setCheckedIds]"),1)
        self.assertTrue((ROOT/"src/app/transactions/journal-entry/transactions/error.tsx").exists())

if __name__ == "__main__":
    unittest.main()
