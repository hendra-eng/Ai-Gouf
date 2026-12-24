"""
modules/financial_statements/dimensi.py
=========================================
Dimensi segmen: cabang, departemen, proyek, cost center (migration 83).

Tiga lapis, dari yang paling dekat ke dokumen:
    1. Kolom di dokumen sumber (Purchase, Cash & Bank, Other: header; Journal Entry: per baris; Sales: cabang & project;
       Fixed Assets & Inventory: disalin ke jurnal saat di-post).
    2. `warisi`: pelunasan yang cabangnya kosong mengikuti invoice / bill yang dilunasi, kalau semuanya sama.
    3. `gl_dimension_tags`: penandaan setelah posting. Dokumen posted tidak boleh diedit, jadi penandaan disimpan
       terpisah (hanya bertambah, dengan nama pengguna) dan dipasang di atas hasil derivasi jurnal. Uang, akun, dan
       tanggal tidak tersentuh.

Ejaan: `management_client_dimensions` menyimpan ejaan baku per klien. Hook before_flush merapikan nilai baru ("jakarta "
-> "Jakarta") di jalur mana pun nilainya masuk (formulir, import, aturan otomatis), jadi laporan tidak terpecah.
"""

from __future__ import annotations

import time
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple
from uuid import uuid4

from pydantic import BaseModel, Field
from sqlalchemy import text

import db_client as dbc

JENIS: List[Tuple[str, str]] = [("branch", "Branch"), ("department", "Department"), ("project", "Project"), ("cost_center", "Cost center")]
KUNCI = tuple(k for k, _ in JENIS)
_PEMBALIK = "reversal:"


class DimensiIn(BaseModel):
    """Isian dimensi yang dipakai bersama oleh formulir Purchase, Cash & Bank, AR/AP. Field yang tidak dikirim tidak diubah."""
    branch: Optional[str] = Field(None, max_length=150)
    department: Optional[str] = Field(None, max_length=150)
    project: Optional[str] = Field(None, max_length=150)
    cost_center: Optional[str] = Field(None, max_length=150)


def dari_payload(payload: BaseModel) -> Dict[str, Optional[str]]:
    return {k: rapi(getattr(payload, k)) for k in KUNCI if k in payload.model_fields_set}


def rapi(v: Any) -> Optional[str]:
    return " ".join(str(v).split()) or None if v is not None else None


_siap = {"ya": False, "cek": 0.0}


def siap(session) -> bool:
    if _siap["ya"]:
        return True
    if dbc.engine.dialect.name != "postgresql" or (_siap["cek"] and time.monotonic() - _siap["cek"] < 60):
        return False
    ada = bool(session.execute(text("SELECT to_regclass('gl_dimension_tags') IS NOT NULL AND to_regclass('management_client_dimensions') IS NOT NULL")).scalar())
    _siap.update(ya=ada, cek=time.monotonic())
    return ada


# ============================================================
# DAFTAR & EJAAN
# ============================================================

def daftar(session, client_id: str) -> List[Dict[str, Any]]:
    # Cabang & project invoice Sales ditulis lewat jalur massal sendiri; yang belum terdaftar tetap ditawarkan.
    rows = session.execute(text("""
        SELECT dimension, name, is_active FROM management_client_dimensions WHERE client_id = :c
        UNION ALL
        SELECT dimension, min(name), true FROM (
            SELECT DISTINCT 'branch' AS dimension, left(btrim(cabang), 150) AS name FROM financial_transaction_sales_invoices WHERE management_client_id = :c AND deleted_at IS NULL
            UNION SELECT DISTINCT 'project', left(btrim(project_name), 150) FROM financial_transaction_sales_invoices WHERE management_client_id = :c AND deleted_at IS NULL) s
         WHERE name <> '' AND NOT EXISTS (SELECT 1 FROM management_client_dimensions d WHERE d.client_id = :c AND d.dimension = s.dimension AND lower(d.name) = lower(s.name))
         GROUP BY dimension, lower(name)
         ORDER BY 2"""), {"c": client_id}).all() if siap(session) else []
    per: Dict[str, List[Dict[str, Any]]] = {k: [] for k in KUNCI}
    for dim, nama, aktif in rows:
        per[dim].append({"name": nama, "is_active": aktif})
    return [{"key": k, "label": label, "values": per[k]} for k, label in JENIS]


def ejaan_baku(session, client_id: str, nilai: Dict[str, Optional[str]], nama_user: Optional[str] = None) -> Dict[str, Optional[str]]:
    """Ganti tiap nilai dengan ejaan yang sudah terdaftar; nilai baru didaftarkan."""
    hasil = {k: rapi(v) for k, v in nilai.items()}
    isi = {k: v for k, v in hasil.items() if v}
    if not isi or not siap(session):
        return hasil
    with session.no_autoflush:
        cari = text("SELECT name FROM management_client_dimensions WHERE client_id = :c AND dimension = :d AND lower(name) = lower(:n)")
        for k, v in isi.items():
            p = {"c": client_id, "d": k, "n": v[:150]}
            ada = session.execute(cari, p).scalar()
            if ada is None:
                kolom = {"branch": "cabang", "project": "project_name"}.get(k)
                dari_sales = session.execute(text(f"SELECT btrim({kolom}) FROM financial_transaction_sales_invoices WHERE management_client_id = :c AND deleted_at IS NULL "
                                                  f"AND lower(btrim({kolom})) = lower(:n) LIMIT 1"), {"c": client_id, "n": v[:150]}).scalar() if kolom else None
                session.execute(text("INSERT INTO management_client_dimensions (client_id, dimension, name, created_by_name) VALUES (:c, :d, :n, :u) "
                                     "ON CONFLICT (client_id, dimension, lower(name)) DO NOTHING"), {**p, "n": rapi(dari_sales) or v[:150], "u": nama_user})
                ada = session.execute(cari, p).scalar()
            hasil[k] = ada or v
    return hasil


def atur_nilai(session, client_id: str, dimensi: str, nama: str, aktif: bool, nama_user: str) -> None:
    session.execute(text("INSERT INTO management_client_dimensions (client_id, dimension, name, is_active, created_by_name) VALUES (:c, :d, :n, :a, :u) "
                         "ON CONFLICT (client_id, dimension, lower(name)) DO UPDATE SET is_active = EXCLUDED.is_active"),
                    {"c": client_id, "d": dimensi, "n": rapi(nama), "a": aktif, "u": nama_user})


def _kolom_dimensi(obj: Any) -> Optional[Tuple[str, ...]]:
    if isinstance(obj, (dbc.PurchaseTransaction, dbc.BankCashTransaction, dbc.JournalEntryDraftLine, dbc.OtherTransaction)):
        return KUNCI
    if isinstance(obj, dbc.InventoryWarehouse):
        return ("branch",)
    if isinstance(obj, dbc.FixedAsset):
        return ("branch", "department")
    return None


def _klien_objek(session, obj: Any) -> Optional[str]:
    if isinstance(obj, dbc.PurchaseTransaction):
        return obj.management_client_id
    if isinstance(obj, dbc.JournalEntryDraftLine):
        with session.no_autoflush:
            d = session.get(dbc.JournalEntryDraft, obj.draft_id) if obj.draft_id else None
        return d.management_client_id if d is not None else None
    return obj.client_id


def rapikan_sebelum_flush(session) -> None:
    """Hook SessionLocal before_flush (db_client): hanya objek yang dimensinya baru diisi / diubah."""
    from sqlalchemy import inspect
    cache: Dict[Tuple[str, str, str], Optional[str]] = {}
    for obj in [*session.new, *session.dirty]:
        kolom = _kolom_dimensi(obj)
        if not kolom:
            continue
        baru = obj in session.new
        riwayat = inspect(obj).attrs
        ubah = {k: getattr(obj, k) for k in kolom if (baru or riwayat[k].history.has_changes()) and getattr(obj, k) is not None}
        if not ubah:
            continue
        klien = _klien_objek(session, obj)
        for k, v in ubah.items():
            v = rapi(v)
            if v and klien:
                kunci = (str(klien), k, v.lower())
                if kunci not in cache:
                    cache[kunci] = ejaan_baku(session, str(klien), {k: v}, getattr(obj, "created_by_name", None))[k]
                v = cache[kunci]
            if v != getattr(obj, k):
                setattr(obj, k, v)


# ============================================================
# WARISAN DARI DOKUMEN YANG DILUNASI
# ============================================================

def dari_dokumen(session, sales_ids: Iterable[Any], purchase_ids: Iterable[Any]) -> Dict[str, str]:
    """Dimensi yang SAMA di semua invoice & bill itu. Beda atau ada yang kosong -> tidak ditebak."""
    dok: List[Dict[str, Optional[str]]] = []
    sales_ids, purchase_ids = {str(i) for i in sales_ids if i}, {str(i) for i in purchase_ids if i}
    if sales_ids:
        S = dbc.SalesInvoice
        dok += [{"branch": rapi(b), "project": rapi(p)} for b, p in session.query(S.cabang, S.project_name).filter(S.id.in_(sales_ids)).all()]
    if purchase_ids:
        P = dbc.PurchaseTransaction
        dok += [{k: rapi(v) for k, v in zip(KUNCI, r)} for r in session.query(*(getattr(P, k) for k in KUNCI)).filter(P.id.in_(purchase_ids)).all()]
    hasil = {}
    for k in KUNCI:
        nilai = {(d.get(k) or "").lower() for d in dok}
        if len(nilai) == 1 and "" not in nilai:
            hasil[k] = dok[0][k]
    return hasil


def warisi(session, tx: Any, baris: Iterable[Dict[str, Any]]) -> None:
    """Isi dimensi kosong transaksi Cash & Bank dari invoice / bill yang dilunasi."""
    if all(getattr(tx, k) for k in KUNCI):
        return
    baris = list(baris)
    for k, v in dari_dokumen(session, (b.get("sales_invoice_id") for b in baris), (b.get("purchase_transaction_id") for b in baris)).items():
        if not getattr(tx, k):
            setattr(tx, k, v)


# ============================================================
# PENANDAAN SETELAH POSTING
# ============================================================

def _kunci_baris(detail_line_id: Any) -> str:
    k = str(detail_line_id)
    return k[len(_PEMBALIK):] if k.startswith(_PEMBALIK) else k


def tanda_berlaku(session, client_id: str, dokumen: Optional[Iterable[str]] = None) -> Dict[Tuple[str, str], Dict[str, Optional[str]]]:
    """{(id dokumen, kunci baris): {dimensi: nilai}}."""
    if not siap(session):
        return {}
    syarat, p = "", {"c": client_id}
    if dokumen is not None:
        syarat, p["ids"] = " AND source_id = ANY(CAST(:ids AS uuid[]))", sorted({str(i) for i in dokumen})
        if not p["ids"]:
            return {}
    hasil: Dict[Tuple[str, str], Dict[str, Optional[str]]] = {}
    for sid, lk, dim, nilai in session.execute(text(
            "SELECT DISTINCT ON (source_id, line_key, dimension) source_id, line_key, dimension, value FROM gl_dimension_tags "
            f"WHERE client_id = :c{syarat} ORDER BY source_id, line_key, dimension, id DESC"), p):
        hasil.setdefault((str(sid), lk), {})[dim] = nilai
    return hasil


def pasang_tanda(session, client_id: str, baris: List[Dict[str, Any]], hanya: Optional[Dict[str, Any]] = None) -> None:
    tanda = tanda_berlaku(session, client_id, None if hanya is None else [i for ids in hanya.values() for i in ids])
    if not tanda:
        return
    for b in baris:
        t = tanda.get((b["jurnal_id"].partition(":")[2], _kunci_baris(b["detail_line_id"])))
        if t:
            b["segmen"] = {**(b.get("segmen") or {}), **t}


class TandaDitolak(Exception):
    pass


def tandai(session, client_id: str, dimensi: str, nilai: Optional[str], baris: List[Dict[str, Any]], alasan: Optional[str], user: Dict[str, Any]) -> Dict[str, Any]:
    """`baris` = baris jurnal posted (bentuk ambil_baris_jurnal_*) yang dimensinya ditetapkan menjadi `nilai`. Tidak commit.
    Semua atau tidak sama sekali: satu baris di periode terkunci membatalkan seluruh permintaan."""
    from . import gl_ledger
    nama = user.get("nama") or user.get("username")
    nilai = ejaan_baku(session, client_id, {dimensi: nilai}, nama)[dimensi]
    terkunci = gl_ledger.pemeriksa_kunci(session, client_id)
    kunci = sorted({b["tanggal"] for b in baris if terkunci(b["tanggal"])})
    if kunci:
        n = sum(1 for b in baris if terkunci(b["tanggal"]))
        raise TandaDitolak(f"{n} of the selected lines are in a locked period ({kunci[0]:%d %b %Y} to {kunci[-1]:%d %b %Y}). "
                           "Remove them from the selection, or reopen the period first.")
    batch, tulis, sudah = str(uuid4()), [], set()
    for b in baris:
        kind, sid = gl_ledger.dokumen_dari_kunci(b["jurnal_id"])
        lk, lama = _kunci_baris(b["detail_line_id"]), rapi((b.get("segmen") or {}).get(dimensi))
        if (sid, lk) in sudah or lama == nilai:
            continue
        sudah.add((sid, lk))
        tulis.append({"c": client_id, "k": kind, "s": sid, "l": lk, "d": dimensi, "v": nilai, "o": lama, "b": batch, "r": rapi(alasan),
                      "u": user.get("id") or None, "n": nama})
    if tulis:
        session.execute(text("INSERT INTO gl_dimension_tags (client_id, source_kind, source_id, line_key, dimension, value, old_value, batch_id, reason, created_by, created_by_name) "
                             "VALUES (:c, :k, :s, :l, :d, :v, :o, CAST(:b AS uuid), :r, CAST(:u AS uuid), :n)"), tulis)
    return {"batch_id": batch if tulis else None, "changed": len(tulis), "unchanged": len(baris) - len(tulis), "value": nilai}


def riwayat(session, client_id: str, batas: int = 30) -> List[Dict[str, Any]]:
    """Penandaan terakhir, satu baris per penyimpanan."""
    if not siap(session):
        return []
    return [{**r, "created_at": r["created_at"].isoformat()} for r in session.execute(text(
        "SELECT CAST(batch_id AS text) AS batch_id, dimension, value, count(*) AS lines, count(DISTINCT source_id) AS documents, max(reason) AS reason, "
        "max(created_by_name) AS by_name, max(created_at) AS created_at FROM gl_dimension_tags WHERE client_id = :c "
        "GROUP BY batch_id, dimension, value ORDER BY max(id) DESC LIMIT :n"), {"c": client_id, "n": batas}).mappings()]


def baris_laba_rugi(client_id: str, peta: Dict[str, Dict[str, Any]], dari: date, sampai: date) -> List[Dict[str, Any]]:
    """Baris jurnal posted akun laba rugi pada periode itu, untuk halaman penandaan."""
    from . import mapped
    pl = {k for k, i in peta.items() if i["jenis"] == "PL"}
    hasil = []
    for b in dbc.ambil_baris_jurnal_posted_transaksi(management_client_id=client_id, sampai_tanggal=sampai, ringkas=True, dari_tanggal=dari):
        kode = str(b.get("account_code") or "").strip()
        info = peta.get(kode) or mapped.info_akun_luar_coa(kode, b.get("account_name"))
        if (kode in pl or info["jenis"] == "PL") and b["tanggal"] >= dari:
            hasil.append({**b, "_info": info})
    return hasil
