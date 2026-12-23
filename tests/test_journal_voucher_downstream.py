"""Offline smoke test: real AP/AR balance and serialization functions, with no database."""
import ast
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional, Dict, List, Tuple

source = Path(__file__).resolve().parents[1] / "backend/modules/finance/receivables_payables_v1.py"
tree = ast.parse(source.read_text(encoding="utf-8"))
names = {"Pelunasan", "Dok", "_bucket", "_status", "_dok_dict"}
selected = [node for node in tree.body if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in names]
NOL = Decimal("0")
TOL = Decimal("0.01")
bc = SimpleNamespace(_f=float, _info_fx_dict=lambda *args: {})
exec(compile(ast.Module(body=selected, type_ignores=[]), str(source), "exec"))
doc = Dok(id="document", no="INV-001", ref_no=None, pihak="Customer", npwp=None,
          tanggal=date(2026, 12, 1), jatuh_tempo=date(2026, 12, 31),
          tempo_perkiraan=False, total=Decimal("100"), akun_kode="130001",
          akun_nama="Receivable", keterangan=None, journal_voucher_no="V1")
doc.pelunasan.append(Pelunasan(date(2026, 12, 2), Decimal("60"), "cash", "RC-001", "reversed", date(2026, 12, 3), "V2", "V3"))
assert doc.sisa(date(2026, 12, 2)) == Decimal("40")
assert doc.sisa(date(2026, 12, 3)) == Decimal("100")
assert _dok_dict(doc, date(2026, 12, 2))["journal_voucher_no"] == "V1"
assert _dok_dict(doc, date(2026, 12, 2))["outstanding"] == 40
assert doc.pelunasan[0].reversal_voucher_no == "V3"
doc.is_opening_balance = True
doc.journal_voucher_no = None
out = _dok_dict(doc, date(2026, 12, 3))
assert out["is_opening_balance"] is True and out["journal_voucher_no"] is None
assert out["outstanding"] == 100
print("AP/AR offline smoke test passed")
