"""
modules/transactions/newer_version.py
=====================================
Upload ulang di Journal Entry, Sales, dan Purchase: versi baru menggantikan versi lama yang belum di-post.

    - Versi baru yang selengkap atau lebih lengkap menggantikan: baris Source Data lama dan draft-nya dihapus (soft delete), versi baru masuk.
    - Versi baru yang lebih kosong dilewati, yang tersimpan tetap dipakai (aturannya di modules/data_versions.py).
    - Yang sudah approved atau posted tidak pernah diganti di sini: angkanya sudah masuk laporan, jadi harus dikoreksi orang.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import func

import db_client as dbc
from ..data_versions import lebih_sedikit

UTAMA = ("date", "party", "total")
JARAK_HARI = 62                      # nomor yang sama dengan tanggal lebih jauh dari ini dianggap nomor yang dipakai lagi
BISA_DIGANTI = ("draft", "pending", "exception", "rejected")


@dataclass
class Rencana:
    lewati: Dict[int, str] = field(default_factory=dict)                 # {urutan: keep | same}
    ganti: Dict[int, List[Tuple[str, Optional[str]]]] = field(default_factory=dict)    # {urutan: [(id baris Source Data, id draft)]}

    @property
    def disimpan(self) -> int:
        return sum(1 for v in self.lewati.values() if v == "keep")


def _sumber(modul: str) -> Tuple[Any, Any, Any, Any, Any]:
    """(file, baris, dokumen, kolom pihak, syarat penghubung baris -> dokumen)."""
    if modul == "sales":
        F, R, D = dbc.SalesSourceFile, dbc.SalesSourceRow, dbc.SalesInvoice
        return F, R, D, R.nama_customer, (D.source_row_id == R.id) & D.deleted_at.is_(None)
    if modul == "purchase":
        F, R, D = dbc.PurchaseSourceFile, dbc.PurchaseSourceRow, dbc.PurchaseTransaction
        return F, R, D, R.nama_vendor, (D.id == R.transaction_id) & D.deleted_at.is_(None)
    F, R, D = dbc.JournalEntrySourceFile, dbc.JournalEntrySourceRow, dbc.JournalEntryDraft
    return F, R, D, R.description, D.id == R.draft_id


def _status(modul: str) -> Any:
    return dbc.SalesInvoice.posting_status if modul == "sales" else _sumber(modul)[2].status


def _isi(tgl: Any, pihak: Any, total: Any) -> Dict[str, Any]:
    n = round(float(total or 0), 2)
    return {"date": tgl, "party": str(pihak or "").strip() or None, "total": n or None}


def pilih(lama: List[Dict[str, Any]], baru: Dict[str, Any]) -> Optional[str]:
    """Nasib satu transaksi baru terhadap versi-versi lamanya yang masih bisa diganti: keep, same, atau replace. Murni Python."""
    if any(lebih_sedikit(x, baru, UTAMA) or (x["valid"] and not baru["valid"]) for x in lama):
        return "keep"
    if any(all(x[k] == baru[k] for k in (*UTAMA, "valid")) for x in lama):
        return "same" if not baru["valid"] else "replace"
    return "replace"


def rencana(modul: str, company: str, baru: List[Dict[str, Any]]) -> Rencana:
    """baru = [{no, date, party, total, valid}]. Nomor yang muncul lebih dari sekali di file dibiarkan ke pemeriksaan yang sudah ada."""
    hasil, jumlah = Rencana(), Counter(b["no"] for b in baru if b["no"])
    dicari = {b["no"] for b in baru if b["no"] and jumlah[b["no"]] == 1}
    if not dicari:
        return hasil
    F, R, D, pihak, hubung = _sumber(modul)
    no_dok = D.invoice_no if modul == "sales" else D.purchase_no
    lama: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    terkunci: Set[str] = set()
    with dbc.SessionLocal() as s:
        semua = sorted(dicari)
        for i in range(0, len(semua), 1000):
            potong = semua[i:i + 1000]
            for r in s.query(R.id, R.no_invoice, R.tanggal, pihak.label("pihak"), R.total, R.is_valid, D.id.label("dok"), _status(modul).label("status")).join(F, F.id == R.source_file_id).outerjoin(D, hubung).filter(
                    F.management_client_id == company, F.deleted_at.is_(None), R.deleted_at.is_(None), R.no_invoice.in_(potong)).all():
                lama[r.no_invoice].append({**_isi(r.tanggal, r.pihak, r.total), "valid": bool(r.is_valid), "row": str(r.id), "doc": str(r.dok) if r.dok else None})
                if r.dok and (r.status or "").lower() not in BISA_DIGANTI:
                    terkunci.add(r.no_invoice)
            # Dokumen bernomor sama yang tidak berasal dari Source Data (diketik, atau file sumbernya sudah dihapus) tidak diganti.
            asal = {x["doc"] for l in lama.values() for x in l}
            terkunci |= {no for i_, no in s.query(D.id, no_dok).filter(D.management_client_id == company, D.deleted_at.is_(None), no_dok.in_(potong)).all() if str(i_) not in asal}
    for n, b in enumerate(baru):
        if b["no"] not in dicari or b["no"] in terkunci:
            continue
        isi = {**_isi(b["date"], b["party"], b["total"]), "valid": b["valid"]}
        dekat = [x for x in lama.get(b["no"], ()) if x["date"] is None or b["date"] is None or abs((x["date"] - b["date"]).days) <= JARAK_HARI]
        if not dekat:
            continue
        t = pilih(dekat, isi)
        if t == "replace":
            hasil.ganti[n] = [(x["row"], x["doc"]) for x in dekat]
        else:
            hasil.lewati[n] = t
    return hasil


def terapkan(modul: str, ganti: List[Tuple[str, Optional[str]]], user_id: Optional[str], nama: Optional[str], file_baru: Optional[str] = None) -> int:
    """Hapus (soft delete) versi lama sesudah versi barunya tersimpan. Status draft diperiksa lagi: yang sudah diproses orang tidak disentuh.
    Mengembalikan jumlah versi lama yang diganti. file_baru = file yang membawa versi barunya: kalau barisnya gagal tersimpan, tidak ada yang dihapus."""
    if not ganti:
        return 0
    F, R, D, _, _ = _sumber(modul)
    waktu, n, berkas = datetime.now(timezone.utc), 0, set()
    with dbc.SessionLocal() as s:
        if file_baru and s.query(R.id).filter(R.source_file_id == file_baru, R.deleted_at.is_(None)).first() is None:
            return 0
        for i in range(0, len(ganti), 1000):
            potong = dict(ganti[i:i + 1000])
            dok = {str(d.id): d for d in s.query(D).filter(D.id.in_([x for x in potong.values() if x])).with_for_update().all()} if any(potong.values()) else {}
            for r in s.query(R).filter(R.id.in_(list(potong)), R.deleted_at.is_(None)).all():
                d = dok.get(potong[str(r.id)] or "")
                if d is not None and d.deleted_at is None:
                    if (getattr(d, "posting_status" if modul == "sales" else "status") or "").lower() not in BISA_DIGANTI:
                        continue
                    d.deleted_at, d.deleted_by = waktu, user_id
                    if modul == "sales":         # nomor invoice unik termasuk yang sudah dihapus: nomornya dilepas untuk versi baru
                        d.invoice_no = f"{d.invoice_no[:80]} (replaced {str(d.id)[:8]})"
                    elif modul == "journal-entry":
                        dbc._log_je(s, d, "Deleted", f"Journal {d.je_number} replaced by a newer version from an uploaded file.", nama, user_id)
                r.deleted_at, r.deleted_by = waktu, user_id
                berkas.add(r.source_file_id)
                n += 1
        s.flush()
        # Angka di daftar file: hanya baris yang masih berlaku. File yang seluruh isinya sudah diganti tidak lagi ditampilkan.
        for f in s.query(F).filter(F.id.in_(list(berkas))).all():
            total, sah = s.query(func.count(R.id), func.count(R.id).filter(R.is_valid.is_(True))).filter(R.source_file_id == f.id, R.deleted_at.is_(None)).one()
            f.rows_detected, f.rows_valid, f.rows_invalid = total, sah, total - sah
            for kolom, asal in (("dpp_total", "dpp"), ("ppn_total", "ppn"), ("grand_total", "total"), ("debit_total", "debit_total"), ("credit_total", "credit_total")):
                if hasattr(F, kolom) and hasattr(R, asal):
                    setattr(f, kolom, s.query(func.coalesce(func.sum(getattr(R, asal)), 0)).filter(R.source_file_id == f.id, R.deleted_at.is_(None)).scalar())
            if not total:
                f.deleted_at, f.deleted_by = waktu, user_id
        s.commit()
    return n


def catatan(diganti: int, disimpan: int) -> str:
    """Kalimat tambahan di pesan upload."""
    return ((f" {diganti:,} older version{'' if diganti == 1 else 's'} replaced." if diganti else "")
            + (f" {disimpan:,} not replaced, because the data already in the app is more complete." if disimpan else ""))
