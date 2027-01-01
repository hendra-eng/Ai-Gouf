"""Pengaman data ganda untuk semua halaman transaksi: upload file maupun input manual.

Pemakaian:
  - upload   : `sudah_ada(session, company, daftar Dok)` -> {urutan: dokumen lama}; pemanggil membuang yang sudah ada, dan
               menolak seluruh file (409, kode DUPLICATE_DATA) bila tidak ada yang baru.
  - manual   : `tolak_bila_ganda(company, dok)` sebelum menyimpan, atau `periksa_tersimpan(session, company, module, id)` di dalam
               transaksi database setelah dokumennya ditulis (error = semuanya dibatalkan).
Dokumen yang sudah dihapus, ditolak, dibatalkan, atau dibalik tidak dihitung, jadi datanya boleh dimasukkan lagi.
Aturan pencocokannya ada di duplicate_policy.py.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from hashlib import sha256
from typing import Any, Dict, Iterable, List, Optional, Set

from fastapi import Form
from sqlalchemy import Text, cast, func, or_, text

import db_client as dbc
from ..api_response import gagal
from .bank_cash_helpers import _Gagal, _jenis_kas
from . import journal_versions as jv
from .duplicate_policy import KODE, PESAN, Dok, baris, catatan_sebagian, cocokkan, kalimat, nomor, uang  # noqa: F401

_MATI = ("rejected", "reversed", "void", "voided", "cancelled", "canceled", "deleted", "ditolak", "dibatalkan")
_SUMBER_LAIN = ("opening balance", "year-end closing", "fxrevaluation", "settlement")
LABEL = {"sales": "Sales invoice", "purchase": "Purchase", "bank-cash": "Cash & Bank transaction", "journal-entry": "Journal Entry", "other": "Other transaction"}


class DataGanda(_Gagal):
    """Turunan error Cash & Bank, jadi halaman yang memakai helper itu langsung menampilkannya. Sisanya lewat handler di main.py."""
    def __init__(self, pesan: str):
        super().__init__(pesan, kode=KODE, status_code=409)
        self.pesan = pesan


def respon(pesan: str):
    return gagal(message=pesan, errors={"code": KODE}, status_code=409)


@contextmanager
def kunci(company: Any, urusan: str = "input"):
    """Dua permintaan yang sama persis (klik dua kali, dua tab) dikerjakan bergantian, supaya yang kedua melihat hasil yang pertama."""
    with dbc.SessionLocal() as s:
        s.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"gouf-dup:{urusan}:{company}"})
        yield


def unggah_bergantian(management_client_id: str = Form(...)):
    """Dependency endpoint upload: file yang sama dikirim dua kali bersamaan tidak lolos dua-duanya."""
    with kunci(management_client_id, "upload"):
        yield


# ------------------------------------------------------------------ dokumen yang sudah ada
def kelas_akun(session, company: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    C = dbc.ManagementClientCoa
    for a in session.query(C).filter(C.client_id == company, C.deleted_at.is_(None)).all():
        k = ((a.account_classification or "").upper(), (a.standard_account_code or "").lower(), bool(_jenis_kas(a)))
        for kode in (a.source_acc_no, a.acc_no):  # acc_no menang
            if kode:
                out[str(kode).strip().casefold()] = k
    return out


def _refs(*nilai: Any) -> frozenset:
    return frozenset(x for x in map(nomor, nilai) if x)


def dok_penjualan(no: Any, tgl: Optional[date], pihak: Any, dpp: Any, ppn: Any, uraian: Any = None, **lain) -> Dok:
    d, p = uang(dpp), uang(ppn)
    return Dok("sales", lain.pop("label", f"{LABEL['sales']} {no}"), tgl, str(no or ""), lain.pop("refs", _refs(no)), str(pihak or "").strip(" -"), str(uraian or ""),
               sig=frozenset({("dpp", d), ("ppn", p)}), effects=frozenset(x for x in (("revenue", d), ("receivable", d + p)) if x[1]), **lain)


def dok_pembelian(no: Any, tgl: Optional[date], pihak: Any, total: Any, pajak: Any, no_invoice: Any = None, uraian: Any = None, **lain) -> Dok:
    t, p = uang(total), uang(pajak)
    return Dok("purchase", lain.pop("label", f"{LABEL['purchase']} {no}"), tgl, str(no or ""), _refs(no_invoice), str(pihak or "").strip(" -"), str(uraian or ""),
               sig=frozenset({("total", t), ("tax", p)}), effects=frozenset(x for x in (("expense", t - p), ("payable", t)) if x[1]), **lain)


def dok_jurnal(no: Any, tgl: Optional[date], uraian: Any, lines: Iterable[Dict[str, Any]], kelas: Dict[str, Any], ref: Any = None, module: str = "journal-entry", **lain) -> Dok:
    lines = list(lines)
    sig, dampak = baris([(l.get("account_code"), l.get("debit"), l.get("credit")) for l in lines], kelas)
    return Dok(module, lain.pop("label", f"{LABEL[module]} {no}"), tgl, str(no or ""), _refs(ref), lain.pop("party", ""), str(uraian or ""),
               more=" ".join(sorted({str(l.get("description") or "").strip() for l in lines} - {""})), sig=sig, effects=dampak, **lain)


def _potong(ids: List[Any], n: int = 1000):
    return (ids[i:i + n] for i in range(0, len(ids), n))


def _baris_per(session, L, kolom, ids, *syarat) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for bagian in _potong(ids):
        for i, akun, d, k, ket in session.query(kolom, L.account_code, L.debit, L.credit, L.description).filter(kolom.in_(bagian), *syarat).all():
            out.setdefault(str(i), []).append(dict(account_code=akun, debit=d, credit=k, description=ket))
    return out


def muat(session, company: str, hari: Set[date], kelas: Dict[str, Any], staging: bool = True) -> List[Dok]:
    """Semua dokumen yang masih berlaku pada tanggal-tanggal itu, dari semua halaman + Source Data yang belum dijadikan transaksi."""
    hari = {h for h in hari if h is not None}
    if not hari:
        return []
    a, z = min(hari), max(hari)
    hidup = lambda k: func.lower(func.coalesce(func.trim(k), "")).notin_(_MATI)
    ok = lambda t: t in hari
    out: List[Dok] = []

    J, JL = dbc.JournalEntryDraft, dbc.JournalEntryDraftLine
    js = [x for x in session.query(J.id, J.je_number, J.entry_date, J.description, J.source_type, J.source_reference).filter(
        J.management_client_id == company, J.deleted_at.is_(None), J.reversal_of.is_(None), J.entry_date.between(a, z), hidup(J.status)).all()
        if ok(x.entry_date) and (x.source_type or "").strip().lower() not in _SUMBER_LAIN]
    lines = _baris_per(session, JL, JL.draft_id, [x.id for x in js], JL.deleted_at.is_(None))
    out += [dok_jurnal(x.je_number, x.entry_date, x.description, lines.get(str(x.id), []), kelas, x.source_reference, id=str(x.id), source=x.source_type or "") for x in js]

    S = dbc.SalesInvoice
    out += [dok_penjualan(x.invoice_no, x.invoice_date, x.customer_name, x.dpp, x.ppn, x.description, id=str(x.id)) for x in session.query(
        S.id, S.invoice_no, S.invoice_date, S.customer_name, S.dpp, S.ppn, S.description).filter(
        S.management_client_id == company, S.deleted_at.is_(None), S.is_opening_balance.is_(False), S.invoice_date.between(a, z), hidup(S.posting_status)).all() if ok(x.invoice_date)]

    P = dbc.PurchaseTransaction
    out += [dok_pembelian(x.purchase_no, x.purchase_date, x.vendor_name, x.total, x.tax_amount, x.invoice_number, x.description, id=str(x.id)) for x in session.query(
        P.id, P.purchase_no, P.purchase_date, P.vendor_name, P.total, P.tax_amount, P.invoice_number, P.description).filter(
        P.management_client_id == company, P.deleted_at.is_(None), P.is_opening_balance.is_(False), P.purchase_date.between(a, z), hidup(P.status)).all() if ok(x.purchase_date)]

    B, BL = dbc.BankCashTransaction, dbc.BankCashTransactionLine
    bs = [x for x in session.query(B.id, B.tx_number, B.tx_date, B.direction, B.bank_account_code, B.amount, B.counterparty, B.description, B.reference, B.source).filter(
        B.client_id == company, B.deleted_at.is_(None), B.tx_date.between(a, z), hidup(B.status)).all() if ok(x.tx_date)]
    lines = _baris_per(session, BL, BL.transaction_id, [x.id for x in bs])
    for x in bs:
        masuk = x.direction == "receipt"
        kas = dict(account_code=x.bank_account_code, debit=x.amount if masuk else 0, credit=0 if masuk else x.amount)
        out.append(dok_jurnal(x.tx_number, x.tx_date, x.description, [kas, *lines.get(str(x.id), [])], kelas, x.reference, "bank-cash", party=x.counterparty or "", id=str(x.id), source=x.source or ""))

    O, OL = dbc.OtherTransaction, dbc.OtherTransactionLine
    os_ = [x for x in session.query(O.id, O.journal_no, O.journal_date, O.counterparty, O.description, O.reference_no).filter(
        O.client_id == company, O.deleted_at.is_(None), O.journal_date.between(a, z), hidup(O.status)).all() if ok(x.journal_date)]
    lines = _baris_per(session, OL, OL.journal_id, [x.id for x in os_])
    out += [dok_jurnal(x.journal_no, x.journal_date, x.description, lines.get(str(x.id), []), kelas, x.reference_no, "other", party=x.counterparty or "", id=str(x.id)) for x in os_]

    if staging:  # sudah di-upload, belum dijadikan transaksi
        F, R = dbc.SalesSourceFile, dbc.SalesSourceRow
        jadi = session.query(S.source_row_id).filter(S.source_row_id == R.id, S.deleted_at.is_(None)).exists()
        out += [dok_penjualan(x.no_invoice, x.tanggal, x.nama_customer, x.dpp, x.ppn, label=f"{x.no_invoice} in Sales Source Data, file {x.file_name}", source="staging") for x in session.query(
            R.no_invoice, R.tanggal, R.nama_customer, R.dpp, R.ppn, F.file_name).join(F, F.id == R.source_file_id).filter(
            F.management_client_id == company, F.deleted_at.is_(None), R.deleted_at.is_(None), R.is_valid.is_(True), R.tanggal.between(a, z), ~jadi).all() if ok(x.tanggal)]
        F, R = dbc.PurchaseSourceFile, dbc.PurchaseSourceRow
        out += [dok_pembelian(x.no_invoice, x.tanggal, x.nama_vendor, x.total, x.ppn, x.faktur, x.uraian, label=f"{x.no_invoice} in Purchase Source Data, file {x.file_name}", source="staging") for x in session.query(
            R.no_invoice, R.tanggal, R.nama_vendor, R.total, R.ppn, R.payload["header"]["invoice_number"].astext.label("faktur"), R.payload["header"]["description"].astext.label("uraian"), F.file_name).join(
            F, F.id == R.source_file_id).filter(F.management_client_id == company, F.deleted_at.is_(None), R.deleted_at.is_(None), R.is_valid.is_(True),
            R.is_duplicate_candidate.is_(False), R.transaction_id.is_(None), R.tanggal.between(a, z)).all() if ok(x.tanggal)]
        F, R = dbc.JournalEntrySourceFile, dbc.JournalEntrySourceRow
        out += [dok_jurnal(x.je_number, x.tanggal, x.description, (x.payload or {}).get("lines") or [], kelas, (x.payload or {}).get("reference"),
                           label=f"{x.je_number} in Journal Entry Source Data, file {x.file_name}", source="staging") for x in session.query(
            R.je_number, R.tanggal, R.description, R.payload, F.file_name).join(F, F.id == R.source_file_id).filter(
            F.management_client_id == company, F.deleted_at.is_(None), R.deleted_at.is_(None), R.is_valid.is_(True), R.draft_id.is_(None), R.tanggal.between(a, z)).all() if ok(x.tanggal)]
    return out


def jurnal_tersimpan(session, company: str, hari: Iterable[Any], hanya_luar: bool = False) -> List[jv.Jurnal]:
    """Jurnal di halaman Journal Entry pada bulan-bulan itu, untuk mengenali versi yang berubah (journal_versions).
    hanya_luar = hanya yang tidak berasal dari Source Data: diketik, atau dari Import Center dan halaman lain."""
    bulan = {(h.year, h.month) for h in hari if h is not None}
    if not bulan:
        return []
    J, JL, R = dbc.JournalEntryDraft, dbc.JournalEntryDraftLine, dbc.JournalEntrySourceRow
    a, z = date(*min(bulan), 1), max(bulan)
    q = session.query(J.id, J.je_number, J.entry_date, J.source_type, J.source_reference, J.status).filter(
        J.management_client_id == company, J.deleted_at.is_(None), J.reversal_of.is_(None), J.entry_date >= a,
        J.entry_date < (date(z[0] + 1, 1, 1) if z[1] == 12 else date(z[0], z[1] + 1, 1)))
    F = dbc.JournalEntrySourceFile
    dari_file = {i for (i,) in session.query(R.draft_id).join(F, F.id == R.source_file_id).filter(
        F.management_client_id == company, R.deleted_at.is_(None), R.draft_id.isnot(None)).all()} if hanya_luar else set()
    js = [x for x in q.all() if x.id not in dari_file and (x.entry_date.year, x.entry_date.month) in bulan and (x.source_type or "").strip().lower() not in _SUMBER_LAIN and (x.status or "").lower() not in _MATI]
    lines = _baris_per(session, JL, JL.draft_id, [x.id for x in js], JL.deleted_at.is_(None))
    return [jv.buat(x, x.entry_date, lines.get(str(x.id), []), lambda l: str(l.get("account_code") or "").strip().lower(), voucher=x.source_reference if nomor(x.source_reference) else "",
                    berkas="app", nomor=x.je_number or "", terkunci=(x.status or "").lower() not in ("draft", "pending", "exception"), disunting=True, luar=True) for x in js]


# ------------------------------------------------------------------ pemeriksaan
def sudah_ada(session, company: str, baru: List[Dok], kelas: Optional[Dict[str, Any]] = None) -> Dict[int, Dok]:
    kelas = kelas if kelas is not None else kelas_akun(session, company)
    return cocokkan(baru, muat(session, company, {d.date for d in baru}, kelas))


def saring_unggahan(company: str, baru: List[Dok]) -> Dict[int, Dok]:
    if not baru or not company:
        return {}
    with dbc.SessionLocal() as s:
        return sudah_ada(s, str(company), baru)


def tolak_bila_ganda(company: Any, dok: Dok) -> None:
    """Input manual yang belum ditulis ke database."""
    if not company:
        return
    with dbc.SessionLocal() as s:
        ada = sudah_ada(s, str(company), [dok])
    if ada:
        raise DataGanda(kalimat([ada[0]]))


def periksa_tersimpan(session, company: Any, module: str, ident: Any, sekelompok: Iterable[str] = ()) -> None:
    """Dokumen `ident` baru saja ditulis di transaksi `session`; dibandingkan dengan semua dokumen lain di tanggal yang sama.
    sekelompok = id dokumen dari file yang sama: baris kembar dalam satu file memang transaksi terpisah."""
    M, kolom = {"sales": (dbc.SalesInvoice, "invoice_date"), "purchase": (dbc.PurchaseTransaction, "purchase_date"), "bank-cash": (dbc.BankCashTransaction, "tx_date"),
                "journal-entry": (dbc.JournalEntryDraft, "entry_date"), "other": (dbc.OtherTransaction, "journal_date")}[module]
    session.flush()
    tgl = session.query(getattr(M, kolom)).filter(M.id == str(ident)).scalar()
    if tgl is None:
        return
    semua = muat(session, str(company), {tgl}, kelas_akun(session, str(company)))
    ini = next((d for d in semua if d.id == str(ident) and d.module == module), None)
    if ini is None:
        return
    if module == "sales":  # no. invoice bawaan form selalu baru, jadi tidak membuktikan transaksinya berbeda
        ini.refs = frozenset()
    # Baris rekening koran yang kembar memang transaksi berbeda (rekening korannya sendiri sudah dicek per baris).
    sekelompok = {str(i) for i in sekelompok}
    lain = [d for d in semua if d is not ini and d.id not in sekelompok and not (ini.source == d.source == "bank_feed")]
    ada = cocokkan([ini], lain)
    if ada:
        raise DataGanda(kalimat([ada[0]]))


def kembar(session, Model, label: str, nama: str, **sama_dengan: Any) -> None:
    """Data selain jurnal (aset, dokumen stok, setoran pajak, ...): ditolak bila semua kolom ini sama dengan baris yang masih berlaku."""
    q = session.query(getattr(Model, nama))
    for kolom, nilai in sama_dengan.items():
        c = getattr(Model, kolom)
        if isinstance(nilai, str) and kolom not in ("client_id",) and not kolom.endswith("_id"):
            q = q.filter(func.lower(func.trim(func.coalesce(c, ""))) == nilai.strip().lower())
        elif nilai is None:
            q = q.filter(or_(c.is_(None), cast(c, Text) == ""))
        else:
            q = q.filter(c == nilai)
    if hasattr(Model, "deleted_at"):
        q = q.filter(Model.deleted_at.is_(None))
    if hasattr(Model, "status"):
        q = q.filter(func.lower(func.coalesce(Model.status, "")).notin_(_MATI))
    ada = q.first()
    if ada is not None:
        raise DataGanda(f"{PESAN} Same as {label} {ada[0]}. If this is a different record, change its reference or description.")


def lampiran_sama(isi: bytes, lama: Iterable[bytes]) -> bool:
    h = sha256(isi).digest()
    return any(sha256(bytes(x or b"")).digest() == h for x in lama)
