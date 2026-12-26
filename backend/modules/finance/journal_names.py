"""
modules/finance/journal_names.py
==================================
Melengkapi nama vendor / customer pada jurnal yang SUDAH diposting, dengan membaca ulang file Excel aslinya.

Upload lama menggabungkan kolom Supplier/Customer ke keterangan, jadi namanya tidak tersimpan sendiri. File aslinya ada di
Documents. File itu dibaca lagi dengan pembaca yang sama, lalu setiap jurnal dikenali dari sidik isinya (`fingerprint`),
bukan dari nomor barisnya. Nama ditulis ke finance_journal_items; jurnal, nilai, dan nomornya tidak disentuh.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, text

import db_client as dbc
from .. import document_files
from ..logging_config import get_module_logger
from . import control_accounts, journal_items as ji

logger = get_module_logger("finance_journal_names")

R, F = dbc.JournalEntrySourceRow, dbc.JournalEntrySourceFile
D, L = dbc.JournalEntryDraft, dbc.JournalEntryDraftLine


def _baris_tanpa_nama(session, kid: str) -> List[Any]:
    """Baris jurnal hasil import di akun AR / AP yang belum punya nama: (id baris, id draft, id file, sidik)."""
    roles = control_accounts.peta(session, kid)["roles"]
    akun = list({**roles["ar"], **roles["ap"]})
    if not akun:
        return []
    punya = {k[1] for k, v in ji._tambahan(session, kid).items() if k[0] == ji.JE and v[2]}
    return [r for r in session.query(L.id, L.draft_id, R.source_file_id, R.payload["fingerprint"].astext).join(D, D.id == L.draft_id).join(R, R.draft_id == D.id).filter(
        D.management_client_id == kid, func.lower(D.status) == "posted", D.deleted_at.is_(None), L.deleted_at.is_(None), L.account_code.in_(akun),
        func.coalesce(L.party, "") == "", R.deleted_at.is_(None)).all() if str(r[0]) not in punya]


def _lokasi(session, kid: str, nama_file: str) -> Optional[Path]:
    """File asli di Documents dengan nama itu (yang terbaru)."""
    X = dbc.DocumentRow
    for d in session.query(X).filter(X.client_id == kid, X.name == (nama_file or "")[:200], X.file_path.isnot(None)).order_by(X.created_at.desc()).all():
        p = Path(d.file_path)
        if p.is_file() and document_files.BASE_DIR.resolve() in p.resolve().parents:
            return p
    return None


def daftar_file(session, kid: str) -> List[Dict[str, Any]]:
    per_file: Dict[str, int] = defaultdict(int)
    for _, _, f, _ in _baris_tanpa_nama(session, kid):
        per_file[str(f)] += 1
    if not per_file:
        return []
    return [{"id": str(f.id), "file_name": f.file_name, "uploaded_at": f.uploaded_at, "lines": per_file[str(f.id)], "available": _lokasi(session, kid, f.file_name) is not None}
            for f in session.query(F).filter(F.id.in_(list(per_file))).order_by(F.uploaded_at).all()]


def nama_per_baris(baris_file: List[Dict[str, Any]], baris_draft: List[Tuple[str, str, Decimal, Decimal]]) -> Dict[str, str]:
    """{id baris draft: nama}. Murni Python. baris_draft = [(id, kode akun, debit, kredit)] berurutan. Baris dipasangkan dari urutan dan
    nominalnya; kode akun boleh berbeda karena bisa sudah dicocokkan ke COA. Kalau nominalnya tidak sama lagi, dilewati."""
    def nominal(d: Any, k: Any) -> Tuple[Decimal, Decimal]:
        return Decimal(str(d or 0)).quantize(Decimal("0.01")), Decimal(str(k or 0)).quantize(Decimal("0.01"))
    f = [(nominal(l.get("debit"), l.get("credit")), ji.norm(l.get("party"))) for l in baris_file]
    b = [(i, nominal(d, k)) for i, _, d, k in baris_draft]
    if [x[0] for x in f] == [x[1] for x in b]:
        return {i: nama for (i, _), (_, nama) in zip(b, f) if nama}
    # Jurnalnya pernah diedit: pakai hanya nominal yang menunjuk ke tepat satu nama.
    per_nominal: Dict[Any, set] = defaultdict(set)
    for n, nama in f:
        per_nominal[n].add(nama)
    return {i: next(iter(per_nominal[n])) for i, n in b if len(per_nominal.get(n, ())) == 1 and next(iter(per_nominal[n]))}


def terapkan(session, kid: str, konten: bytes, nama_file: str, user: Dict[str, Any], file_id: Optional[str] = None) -> Dict[str, int]:
    from ..transactions import bank_cash_helpers as bc
    from ..transactions.journal_entry_import_v1 import _baca_otomatis
    target = [r for r in _baris_tanpa_nama(session, kid) if file_id is None or str(r[2]) == file_id]
    if not target:
        return {"lines": 0, "filled": 0}
    per_sidik = {g["fingerprint"]: g for g in _baca_otomatis(konten, nama_file)["groups"]}
    butuh = {str(r[0]) for r in target}
    draft_sidik = {str(r[1]): r[3] for r in target if r[3]}
    baris: Dict[str, List[Any]] = defaultdict(list)
    ids = list(draft_sidik)
    for i in range(0, len(ids), 1000):
        for l in session.query(L).filter(L.draft_id.in_(ids[i:i + 1000]), L.deleted_at.is_(None)).order_by(L.draft_id, L.line_no).all():
            baris[str(l.draft_id)].append((str(l.id), l.account_code, l.debit, l.credit))
    isi = []
    for did, sidik in draft_sidik.items():
        g = per_sidik.get(sidik)
        if g:
            isi += [{"l": i, "c": kid, "p": nama[:200], "u": user.get("id"), "n": bc._nama(user)}
                    for i, nama in nama_per_baris(g["lines"], baris[did]).items() if i in butuh]
    if isi:
        session.execute(text(
            "INSERT INTO finance_journal_items (source_kind, line_id, client_id, party, edited_by, edited_by_name) VALUES ('journal_entry', :l, :c, :p, :u, :n) "
            "ON CONFLICT (source_kind, line_id) DO UPDATE SET party = EXCLUDED.party, edited_at = now(), edited_by = EXCLUDED.edited_by, "
            "edited_by_name = EXCLUDED.edited_by_name WHERE coalesce(finance_journal_items.party, '') = ''"), isi)
    return {"lines": len(target), "filled": len(isi)}


def baca_semua_file(session, kid: str, user: Dict[str, Any]) -> Dict[str, Any]:
    hasil: Dict[str, Any] = {"lines": 0, "filled": 0, "missing_files": [], "failed_files": []}
    for f in daftar_file(session, kid):
        hasil["lines"] += f["lines"]
        p = _lokasi(session, kid, f["file_name"])
        if p is None:
            hasil["missing_files"].append(f["file_name"])
            continue
        try:
            hasil["filled"] += terapkan(session, kid, p.read_bytes(), f["file_name"], user, f["id"])["filled"]
        except Exception as e:  # noqa: BLE001  satu file rusak tidak menghentikan file lain
            logger.warning("Nama dari file %s tidak bisa dibaca: %s", f["file_name"], e)
            hasil["failed_files"].append(f["file_name"])
    return hasil
