"""
modules/finance/receivables_payables_v1.py
==========================================
Accounts Receivable  -> /api/v1/finance/receivables/...  (piutang usaha atas invoice Sales)
Accounts Payable     -> /api/v1/finance/payables/...     (hutang dagang atas Purchase)

Kedua menu memakai logika yang sama, dibedakan lewat konfigurasi `Sisi`:

    AR: dokumen = financial_transaction_sales_invoices posting_status 'Posted'
        nilai = gross_amount, akun = akun piutang invoice (SalesAccountMapping,
        fallback default akun sales klien), pihak = customer_name.
    AP: dokumen = financial_transaction_purchase_transactions status 'posted'
        nilai = accounts_payable (fallback total), akun = ap_account_code
        (db_client.akun_posting_purchase), pihak = vendor_name.

TIDAK ADA tabel buku pembantu terpisah. Saldo per dokumen dihitung dari:
    total dokumen
  - pelunasan lewat transaksi Cash & Bank (baris sales_invoice / purchase),
    termasuk yang dibuat dari Record Receipt / Record Payment di sini
  - pelunasan di luar Cash & Bank (AR: sisa Sales.paid_amount yang tidak
    berasal dari Cash & Bank, mis. penjualan tunai saat import; AP:
    payment_status 'paid' yang ditandai manual) -- dianggap lunas di tanggal
    dokumen.
Setiap pelunasan punya tanggal (tx_date, dan reversal_date kalau dibalik),
jadi saldo, aging, dan statement bisa dihitung "per tanggal" (as_of).

Record Receipt / Record Payment = transaksi Cash & Bank source 'ar' / 'ap'
(migrations/37-add_ar_ap_settlement_columns.py menambah payment_method,
reference_date, currency). Validasi baris, jurnal, pelunasan invoice, kunci
periode, dan GL/FS (sumber "cash_bank") memakai jalur yang sama dengan
modules/transactions/bank_cash_willi.py:
    Save Draft  -> status draft (Supervisor+)
    Submit      -> Manager+: langsung posted; Supervisor: approved (menunggu
                   Post oleh Manager di sini atau di Cash & Bank Journal Preview)
    Reverse     -> jurnal pembalik RV-<no> + pelunasan dibatalkan (Manager+)

Aging berdasarkan JATUH TEMPO (due_date; kalau kosong = tanggal dokumen +
angka hari di termin pembayaran, mis. "Net 30"; tanpa termin = tanggal dokumen).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func

import db_client as dbc
from ..api_response import sukses
from ..auth import core as auth
from ..auth.v1 import get_current_user_v1
from ..financial_statements import dimensi
from ..logging_config import get_module_logger
from ..management.clients_v1 import _require_level_v1
from ..transactions import bank_cash_willi as bc  # [DIUBAH] bank_cash_v1 di merge = versi Hendra; helper Willi ada di bank_cash_willi

logger = get_module_logger("finance_receivables_payables_v1")

LEVEL_INPUT = bc.LEVEL_INPUT   # Supervisor+: draft, ubah, hapus, submit (-> approved)
LEVEL_POST = bc.LEVEL_POST     # Manager+: submit langsung posted, post, reverse
NOL = bc.NOL
TOL = bc.TOLERANSI

TX, TL, SI, PT, MU = bc.TX, bc.TL, bc.SI, bc.PT, bc.MU

METODE_BAYAR = ("bank_transfer", "cash", "cheque", "giro", "virtual_account", "credit_card", "other")
BUCKETS = ("current", "1_30", "31_60", "61_90", "91_plus")
_Gagal = bc._Gagal


@dataclass(frozen=True)
class Sisi:
    kode: str          # ar / ap
    arah: str          # receipt / payment
    line_type: str     # sales_invoice / purchase
    kolom: str         # kolom FK di transaction_lines
    awalan: str        # RCV / PAY
    dokumen: str       # invoice / bill (untuk pesan)
    pihak: str         # customer / vendor
    aksi: str          # Receipt / Payment


AR = Sisi("ar", "receipt", "sales_invoice", "sales_invoice_id", "RCV", "invoice", "customer", "Receipt")
AP = Sisi("ap", "payment", "purchase", "purchase_transaction_id", "PAY", "bill", "vendor", "Payment")


# ============================================================
# BUKU PEMBANTU (dihitung dari dokumen + pelunasan)
# ============================================================

@dataclass
class Pelunasan:
    tanggal: date
    nilai: Decimal
    tx_id: str
    tx_number: str
    status: str
    reversal_date: Optional[date]
    journal_voucher_no: Optional[str] = None
    reversal_voucher_no: Optional[str] = None
    item_id: Optional[str] = None            # pasangan dari jurnal: id baris lawannya (journal_items)
    manual: bool = False
    tanggal_asal: Optional[date] = None


@dataclass
class Dok:
    id: str
    no: str
    ref_no: Optional[str]
    pihak: str
    npwp: Optional[str]
    tanggal: date
    jatuh_tempo: date
    tempo_perkiraan: bool
    total: Decimal
    akun_kode: str
    akun_nama: str
    keterangan: Optional[str]
    journal_voucher_no: Optional[str] = None
    is_opening_balance: bool = False
    lain: Decimal = NOL                      # lunas di luar Cash & Bank (dianggap di tanggal dokumen)
    pelunasan: List[Pelunasan] = field(default_factory=list)
    adjustments: List[Tuple[date, Decimal, str, str]] = field(default_factory=list)
    pending: Decimal = NOL                   # alokasi draft/approved (belum mengubah saldo)
    fx: Optional[Tuple[str, Decimal, Decimal]] = None      # (mata uang, kurs pencatatan, total valas) kalau dokumen valas
    asing: Dict[str, Decimal] = field(default_factory=dict)  # alokasi valas {'posted', 'pending'}
    sumber: str = ""                         # '' = invoice / bill; 'journal_entry' / 'cash_bank' / 'opening' = journal_items
    sumber_id: str = ""
    kredit: bool = False                     # pembayaran dari jurnal: total & sisa negatif (mengurangi saldo pihak)
    asal: Optional[str] = None               # tagihan saldo awal: 'file' / 'ledger' / 'journal' (finance_opening_items.source)
    tinjau: Optional[str] = None
    tanggal_kira: bool = False
    kosong: Tuple[str, ...] = ()             # isian saldo awal yang belum ada di file: number, date, amount (tampil "-")

    def dibayar(self, per: date) -> Decimal:
        n = self.lain if self.tanggal <= per else NOL
        for p in self.pelunasan:
            if p.tanggal <= per:
                n += p.nilai
            if p.reversal_date and p.reversal_date <= per:
                n -= p.nilai
        return n

    def effective_total(self, per: date) -> Decimal:
        return self.total + sum((n for day,n,_,_ in self.adjustments if day<=per),NOL)

    def sisa(self, per: date) -> Decimal:
        if self.tanggal > per:
            return NOL
        s = self.effective_total(per) - self.dibayar(per)
        if self.kredit:
            return s if s < -TOL else NOL
        return s if s > TOL else NOL

    def telat(self, per: date) -> int:
        if self.sumber and self.tempo_perkiraan:      # jurnal tidak punya jatuh tempo: umurnya tidak diketahui, jangan ditebak
            return 0
        return (per - self.jatuh_tempo).days

    def bayar_terakhir(self, per: date) -> Optional[date]:
        t = [p.tanggal for p in self.pelunasan if p.tanggal <= per and not (p.reversal_date and p.reversal_date <= per)]
        return max(t) if t else None


def _bucket(hari: int) -> str:
    if hari <= 0:
        return "current"
    if hari <= 30:
        return "1_30"
    if hari <= 60:
        return "31_60"
    if hari <= 90:
        return "61_90"
    return "91_plus"


def _status(d: Dok, per: date) -> str:
    if d.kredit:
        return "unapplied" if d.sisa(per) else "applied"
    if "amount" in d.kosong:                 # nilainya belum diketahui, jadi belum bisa disebut lunas
        return "open"
    if d.sisa(per) <= NOL:
        return "paid"
    if d.telat(per) > 0:
        return "overdue"
    return "partial" if d.dibayar(per) > TOL else "open"


def _hari_termin(teks: Optional[str]) -> Optional[int]:
    s = (teks or "").strip().lower()
    if not s:
        return None
    if s in ("cod", "cash", "tunai", "cbd", "due on receipt"):
        return 0
    m = re.search(r"(\d{1,3})", s)
    return int(m.group(1)) if m else None


def _jatuh_tempo(tgl: date, due: Optional[date], termin: Optional[str]) -> Tuple[date, bool]:
    if due:
        return due, False
    hari = _hari_termin(termin)
    return (tgl + timedelta(days=hari) if hari else tgl), True


def _norm_pihak(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (s or "").strip()).upper()


def _muat_pelunasan(session, kid: str, sisi: Sisi, docs: Dict[str, Dok], kecuali_tx: Optional[str]) -> None:
    kolom = getattr(TL, sisi.kolom)
    q = session.query(kolom, TX.id, TX.tx_number, TX.status, TX.direction, TX.tx_date, TX.reversal_date,
                      func.sum(TL.debit), func.sum(TL.credit)).join(TX, TX.id == TL.transaction_id).filter(
        TX.client_id == kid, TX.deleted_at.is_(None), kolom.isnot(None),
        TX.status.in_(("draft", "approved", "posted", "reversed")),
    ).group_by(kolom, TX.id, TX.tx_number, TX.status, TX.direction, TX.tx_date, TX.reversal_date)
    rows = q.all()
    ids = {str(row[1]) for row in rows if row[3] in ("posted", "reversed")}
    V = dbc.JournalVoucher
    vouchers = {(str(v.source_id), v.event): v.voucher_no for v in session.query(V).filter(
        V.company_id == kid, V.source_kind == "cash_bank", V.source_id.in_(ids)
    ).all()} if ids else {}
    for doc_id, tx_id, nomor, status, arah, tgl, tgl_balik, deb, kre in rows:
        d = docs.get(str(doc_id))
        if d is None:
            continue
        nilai = bc._dec(kre) - bc._dec(deb) if arah == "receipt" else bc._dec(deb) - bc._dec(kre)
        if status in ("draft", "approved"):
            if str(tx_id) != (kecuali_tx or ""):
                d.pending += nilai
            continue
        d.pelunasan.append(Pelunasan(tgl, nilai, str(tx_id), nomor, status, tgl_balik if status == "reversed" else None,
                                     vouchers.get((str(tx_id), "original")), vouchers.get((str(tx_id), "reversal"))))


def _muat_valas(session, kid: str, sisi: Sisi, docs: Dict[str, Dok], fx_per_dok: Dict[str, Any],
                kecuali_tx: Optional[str]) -> None:
    """Isi info valas dokumen (mata uang, kurs pencatatan, nominal valas yang sudah/sedang dilunasi).
    Saldo & aging tetap IDR; ini hanya informasi tambahan untuk tampilan."""
    ada = [i for i, fx in fx_per_dok.items() if fx is not None and i in docs]
    if not ada:
        return
    alok = bc._alokasi_asing(session, kid, sisi.kolom, ada, kecuali_tx)
    for i in ada:
        docs[i].fx = fx_per_dok[i]
        docs[i].asing = alok.get(i, {})


def _muat_dokumen(session, kid: str, sisi: Sisi, kecuali_tx: Optional[str] = None) -> List[Dok]:
    hasil: Dict[str, Dok] = {}
    if sisi.kode == "ar":
        rows = session.query(SI).filter(
            SI.management_client_id == kid, SI.deleted_at.is_(None), func.lower(SI.posting_status).in_(("posted","partial","paid")),
        ).all()
        mapping = {}
        if rows:
            for m in session.query(dbc.SalesAccountMapping).filter(
                dbc.SalesAccountMapping.invoice_id.in_([r.id for r in rows]), dbc.SalesAccountMapping.deleted_at.is_(None),
            ).all():
                if m.piutang_account_code:
                    mapping[str(m.invoice_id)] = (m.piutang_account_code, m.piutang_account_name or "")
        cache: Dict[Any, Any] = {}
        for r in rows:
            akun = mapping.get(str(r.id))
            if akun is None:
                kunci = (r.management_client_id, (r.cabang or "").upper())
                if kunci not in cache:
                    cache[kunci] = dbc.akun_default_sales(r.management_client_id, r.cabang, session=session) or {}
                a = cache[kunci].get("piutang") or dbc._AKUN_DEFAULT_SALES["piutang"]
                akun = (a[0], a[1] or "")
            tempo, kira = _jatuh_tempo(r.invoice_date, r.due_date, r.term_of_payment)
            hasil[str(r.id)] = Dok(
                id=str(r.id), no=r.invoice_no, ref_no=None, pihak=_norm_pihak(r.customer_name) or "(NO NAME)",
                npwp=r.customer_npwp, tanggal=r.invoice_date, jatuh_tempo=tempo, tempo_perkiraan=kira,
                total=bc._dec(r.gross_amount), akun_kode=akun[0], akun_nama=akun[1], keterangan=r.description,
                journal_voucher_no=r.journal_voucher_no, is_opening_balance=bool(r.is_opening_balance),
            )
        _muat_pelunasan(session, kid, sisi, hasil, kecuali_tx)
        _muat_valas(session, kid, sisi, hasil, {str(r.id): bc._fx_sales(r) for r in rows}, kecuali_tx)
        paid = {str(r.id): bc._dec(r.paid_amount) for r in rows}
        for d in hasil.values():
            via_kas = sum((p.nilai for p in d.pelunasan if p.status == "posted"), NOL)
            lain = paid[d.id] - via_kas
            d.lain = min(lain, d.total) if lain > TOL else NOL
    else:
        rows = session.query(PT).filter(
            PT.management_client_id == kid, PT.deleted_at.is_(None), func.lower(PT.status) == "posted",
            func.coalesce(func.lower(PT.payment_status),"")!="non_cash",
        ).all()
        status_bayar = {}
        bayar_awal: Dict[str, Decimal] = {}     # dokumen saldo awal: bagian bill yang sudah dibayar sebelum cut-off
        for r in rows:
            tgl = r.invoice_date or r.purchase_date
            tempo, kira = _jatuh_tempo(tgl, r.due_date, r.payment_terms)
            kode, nama = dbc.akun_posting_purchase(r)["ap"]
            hasil[str(r.id)] = Dok(
                id=str(r.id), no=r.invoice_number or r.purchase_no, ref_no=r.purchase_no,
                pihak=_norm_pihak(r.vendor_name) or "(NO NAME)", npwp=r.vendor_code, tanggal=tgl, jatuh_tempo=tempo,
                tempo_perkiraan=kira, total=bc._dec(r.accounts_payable if r.accounts_payable is not None else r.total),
                akun_kode=kode, akun_nama=nama or "", keterangan=r.description,
                journal_voucher_no=r.journal_voucher_no, is_opening_balance=bool(r.is_opening_balance),
            )
            status_bayar[str(r.id)] = (r.payment_status or "").lower()
            # Bill saldo awal (COA > Opening Balance > Import Opening AP): accounts_payable = SISA per cut-off, total = nilai
            # bill awal. Tampilkan seperti invoice AR: total = nilai awal, selisihnya = sudah dibayar (lunas di luar
            # Cash & Bank, di tanggal dokumen) -- bill lunas tetap terlihat sebagai riwayat, saldo/aging tidak berubah.
            if getattr(r, "is_opening_balance", False) and r.total is not None and r.accounts_payable is not None:
                awal = bc._dec(r.total) - bc._dec(r.accounts_payable)
                if awal > TOL:
                    hasil[str(r.id)].total = bc._dec(r.total)
                    bayar_awal[str(r.id)] = awal
        _muat_pelunasan(session, kid, sisi, hasil, kecuali_tx)
        _muat_valas(session, kid, sisi, hasil, {str(r.id): bc._fx_purchase(r) for r in rows}, kecuali_tx)
        for d in hasil.values():
            via_kas = sum((p.nilai for p in d.pelunasan if p.status == "posted"), NOL)
            if status_bayar[d.id] == "paid" and via_kas < d.total - TOL:
                d.lain = d.total - via_kas
            if bayar_awal.get(d.id, NOL) > d.lain:
                d.lain = min(bayar_awal[d.id], d.total)
    from . import journal_items
    sebut = journal_items.alias(session, kid, sisi.kode)    # nama yang sudah digabung orang di halaman AR / AP
    for d in hasil.values():
        d.pihak = sebut.get(d.pihak, d.pihak)
    from ..transactions.settlement_balances import history
    for ident,events in history(session,kid,"sales" if sisi.kode=="ar" else "purchase",list(hasil)).items():
        if ident in hasil:hasil[ident].adjustments=events
    return sorted(hasil.values(), key=lambda d: (d.tanggal, d.no))


def muat_lengkap(session, kid: str, sisi: Sisi, docs: Optional[List[Dok]] = None) -> List[Dok]:
    """Invoice / bill DAN tagihan yang dicatat lewat jurnal. Dipakai tampilan; Record Receipt / Payment, Settlement, dan FX tetap
    memakai _muat_dokumen, karena jurnal tidak bisa dilunasi dari sana."""
    from . import journal_items as ji
    # `ingat` hanya dipasang permintaan yang cuma membaca (nav-badges): daftar yang sama tidak dihitung dua kali.
    ingat = session.info.get("ingat_tagihan") if docs is None else None
    if ingat is not None:
        if (kid, sisi.kode) not in ingat:
            ingat[(kid, sisi.kode)] = muat_lengkap(session, kid, sisi, _muat_dokumen(session, kid, sisi))
        return ingat[(kid, sisi.kode)]
    docs = _muat_dokumen(session, kid, sisi) if docs is None else docs
    jurnal = ji.ke_dokumen(ji.muat(session, kid, sisi.kode, {d.pihak for d in docs}, {d.akun_kode for d in docs}))
    return sorted([*docs, *jurnal], key=lambda d: (d.tanggal, d.no)) if jurnal else docs


# ============================================================
# SERIALISASI
# ============================================================

def _dok_dict(d: Dok, per: date) -> Dict[str, Any]:
    sisa = d.sisa(per)
    hari = d.telat(per)
    return {
        "id": d.id, "no": d.no, "ref_no": d.ref_no, "source": d.sumber or "document", "source_id": d.sumber_id or d.id,
        "no_due_date": bool(d.sumber and d.tempo_perkiraan),
        "journal_voucher_no": d.journal_voucher_no, "is_opening_balance": d.is_opening_balance, "party": d.pihak, "party_tax_id": d.npwp,
        "date": d.tanggal, "due_date": d.jatuh_tempo, "due_date_estimated": d.tempo_perkiraan,
        "original_total": bc._f(d.total), "adjustment": bc._f(d.effective_total(per)-d.total), "total": bc._f(d.effective_total(per)), "paid": bc._f(d.dibayar(per) if d.kredit else min(d.dibayar(per), d.effective_total(per))), "outstanding": bc._f(sisa),
        "in_process": bc._f(d.pending), "available": 0.0 if d.sumber else bc._f(max(sisa - d.pending, NOL)),
        "days_overdue": max(hari, 0) if sisa > 0 else 0, "bucket": _bucket(hari) if sisa > 0 else None,
        "status": _status(d, per), "account_code": d.akun_kode, "account_name": d.akun_nama,
        "description": d.keterangan, "last_payment_date": d.bayar_terakhir(per),
        **({"origin": d.asal, "review": d.tinjau, "date_estimated": d.tanggal_kira, "missing": list(d.kosong)} if d.asal else {}),
        **({"matches": [{"id": p.item_id, "no": p.tx_number, "journal_voucher_no": p.journal_voucher_no, "date": p.tanggal_asal,
                         "amount": bc._f(abs(p.nilai)), "manual": p.manual} for p in d.pelunasan if p.tanggal <= per]} if d.sumber else {}),
        **bc._info_fx_dict(d.fx, d.asing, d.effective_total(per), d.dibayar(per), d.pending),
    }


def _ember_kosong() -> Dict[str, Decimal]:
    return {b: NOL for b in BUCKETS}


def _rekap_pihak(docs: List[Dok], per: date, termasuk_nol: bool, dengan_detail: bool) -> Dict[str, Any]:
    pihak: Dict[str, Dict[str, Any]] = {}
    for d in docs:
        if d.tanggal > per:
            continue
        p = pihak.setdefault(d.pihak, {"party": d.pihak, "party_tax_id": d.npwp, "buckets": _ember_kosong(),
                                        "total": NOL, "unapplied": NOL, "invoice_count": 0, "open_count": 0, "invoices": []})
        p["party_tax_id"] = p["party_tax_id"] or d.npwp
        sisa = d.sisa(per)
        if d.kredit:
            p["unapplied"] += sisa
            p["total"] += sisa
            if sisa and dengan_detail:
                p["invoices"].append(_dok_dict(d, per))
            continue
        p["invoice_count"] += 1
        if sisa <= 0:
            continue
        p["buckets"][_bucket(d.telat(per))] += sisa
        p["total"] += sisa
        p["open_count"] += 1
        if dengan_detail:
            p["invoices"].append(_dok_dict(d, per))
    baris = [p for p in pihak.values() if termasuk_nol or p["total"] or p["unapplied"]]
    baris.sort(key=lambda p: (-p["total"], p["party"]))
    total = _ember_kosong()
    for p in baris:
        for b in BUCKETS:
            total[b] += p["buckets"][b]
    for p in baris:
        p["buckets"] = {b: bc._f(v) for b, v in p["buckets"].items()}
        p["total"], p["unapplied"] = bc._f(p["total"]), bc._f(p["unapplied"])
    lebih = sum((Decimal(str(p["unapplied"])) for p in baris), NOL)
    return {
        "as_of": per, "rows": baris,
        "totals": {"buckets": {b: bc._f(v) for b, v in total.items()}, "unapplied": bc._f(lebih), "total": bc._f(sum(total.values(), NOL) + lebih)},
    }


def _settle_dict(session, tx: Any, baris: Optional[List[Any]] = None, sisi: Optional[Sisi] = None) -> Dict[str, Any]:
    d = bc._tx_dict(session, tx, baris)
    alokasi = [l for l in d["lines"] if l["line_type"] in ("sales_invoice", "purchase")]
    lain = [l for l in d["lines"] if l["line_type"] == "account" and not l.get("is_adjustment")
            and not l.get("is_fx_difference")]
    selisih_kurs = [l for l in d["lines"] if l.get("is_fx_difference")]
    d.update({
        "payment_method": tx.payment_method, "reference_date": tx.reference_date, "currency": tx.currency or "IDR",
        "allocated": bc._f(sum(l["amount"] for l in alokasi)), "unapplied": bc._f(sum(l["amount"] for l in lain)),
        "fx_difference": bc._f(sum(l["credit"] - l["debit"] for l in selisih_kurs)) if selisih_kurs else 0.0,
        "editable": bool(sisi and tx.source == sisi.kode and tx.status in ("draft", "approved")),
    })
    return d


# ============================================================
# UTIL
# ============================================================

def _hari_ini() -> date:
    return date.today()


def _akhir_bulan_lalu(per: date) -> date:
    return per.replace(day=1) - timedelta(days=1)


def _geser_bulan(tgl: date, n: int) -> date:
    """Tanggal 1 bulan ke-n dari bulan `tgl` (n negatif = mundur)."""
    m = tgl.year * 12 + tgl.month - 1 + n
    return date(m // 12, m % 12 + 1, 1)


def _total_sisa(docs: List[Dok], per: date) -> Decimal:
    return sum((d.sisa(per) for d in docs), NOL)


def _total_telat(docs: List[Dok], per: date) -> Decimal:
    return sum((d.sisa(per) for d in docs if d.telat(per) > 0), NOL)


def _jumlah_pihak(docs: List[Dok], per: date) -> int:
    saldo: Dict[str, Decimal] = {}
    for d in docs:
        saldo[d.pihak] = saldo.get(d.pihak, NOL) + d.sisa(per)
    return sum(1 for v in saldo.values() if abs(v) > TOL)


def _terkumpul(docs: List[Dok], awal: date, akhir: date) -> Decimal:
    """Pelunasan bersih lewat Cash & Bank di [awal, akhir] (pembalik mengurangi di tanggal pembaliknya)."""
    n = NOL
    for d in docs:
        if d.sumber:      # dari jurnal: pembayarannya sendiri, di tanggal jurnalnya
            if d.kredit and awal <= d.tanggal <= akhir:
                n -= d.total
            continue
        for p in d.pelunasan:
            if awal <= p.tanggal <= akhir:
                n += p.nilai
            if p.reversal_date and awal <= p.reversal_date <= akhir:
                n -= p.nilai
    return n


def _rata_hari_tagih(docs: List[Dok], awal: date, akhir: date) -> Optional[float]:
    """Rata-rata (tertimbang nominal) hari dari tanggal dokumen ke tanggal pelunasan, untuk pelunasan
    di [awal, akhir] yang tidak dibalik."""
    bobot, total = NOL, NOL
    for d in docs:
        for p in d.pelunasan:
            if awal <= p.tanggal <= akhir and p.status == "posted" and p.nilai > 0:
                bobot += p.nilai * (p.tanggal - d.tanggal).days
                total += p.nilai
    return round(float(bobot / total), 1) if total > 0 else None


def _wajib_level(user: Dict[str, Any], minimal: int, aksi: str) -> None:
    if auth.role_level(user.get("role")) < minimal:
        raise _Gagal(f"Your role cannot {aksi}.", kode="FORBIDDEN", status_code=403)


def _nomor_berikut(session, kid: str, sisi: Sisi, tgl: date) -> str:
    awalan = f"{sisi.awalan}/{tgl:%Y}/"
    nomor = [n for (n,) in session.query(TX.tx_number).filter(TX.client_id == kid, TX.tx_number.like(f"{awalan}%")).all()]
    urut = max((int(n.rsplit("/", 1)[1]) for n in nomor if n.rsplit("/", 1)[1].isdigit()), default=0)
    return f"{awalan}{urut + 1:04d}"


def _ambil_settle(session, kid: str, sisi: Sisi, tx_id: Any, harus_milik: bool = True) -> Any:
    tx = bc._ambil_tx(session, kid, tx_id)
    if harus_milik and tx.source != sisi.kode:
        raise _Gagal(f"{tx.tx_number} was created in Cash & Bank; manage it there.", kode="CONFLICT", status_code=409)
    return tx


def _post(session, kid: str, tx: Any, user: Dict[str, Any]) -> None:
    waktu = bc._sekarang()
    bc._akun_kas(session, kid, tx.bank_coa_id)
    if not tx.approved_at:
        tx.approved_at, tx.approved_by, tx.approved_by_name = waktu, user.get("id"), bc._nama(user)
    tx.status, tx.posted_at, tx.posted_by, tx.posted_by_name = "posted", waktu, user.get("id"), bc._nama(user)
    session.flush()
    bc._terapkan_pelunasan(session, kid, tx, +1)
    session.flush()


def _submit(session, kid: str, tx: Any, user: Dict[str, Any]) -> str:
    """Manager+: langsung posted. Supervisor: approved (menunggu Post)."""
    if auth.role_level(user.get("role")) >= LEVEL_POST:
        _post(session, kid, tx, user)
        return "posted"
    if tx.status == "draft":
        tx.status, tx.approved_at, tx.approved_by, tx.approved_by_name = "approved", bc._sekarang(), user.get("id"), bc._nama(user)
    return "approved"


# ============================================================
# REQUEST
# ============================================================

class AlokasiIn(BaseModel):
    invoice_id: UUID
    # IDR. Untuk dokumen valas boleh dikosongkan kalau fx_amount diisi (nilai tercatat dihitung server).
    amount: Optional[float] = Field(None, gt=0)
    # Dokumen VALAS: nominal valas yang dilunasi + kurs pelunasan (IDR per 1 unit). fx_rate kosong -> pakai
    # `fx_rate` di level request, lalu kurs master pada tanggal transaksi.
    fx_amount: Optional[float] = Field(None, gt=0)
    fx_rate: Optional[float] = Field(None, gt=0)

    @model_validator(mode="after")
    def _nominal_wajib(self):
        if self.amount is None and self.fx_amount is None:
            raise ValueError("Enter the amount (IDR) or the foreign amount.")
        return self


class SettlementRequest(dimensi.DimensiIn):
    client_id: UUID
    number: Optional[str] = Field(None, max_length=50)
    tx_date: date
    party: str = Field(..., min_length=1, max_length=255)
    bank_coa_id: UUID
    payment_method: str = Field("bank_transfer", max_length=30)
    currency: str = Field("IDR", max_length=10)   # IDR atau mata uang dokumen valas yang dilunasi
    fx_rate: Optional[float] = Field(None, gt=0)  # kurs pelunasan default untuk semua alokasi valas
    reference: Optional[str] = Field(None, max_length=255)
    reference_date: Optional[date] = None
    notes: Optional[str] = Field(None, max_length=500)
    allocations: List[AlokasiIn] = Field(default_factory=list, max_length=500)
    unapplied_amount: float = Field(0, ge=0)
    unapplied_coa_id: Optional[UUID] = None
    # Nominal yang BENAR-BENAR masuk/keluar di bank. Kosong = sama dengan total alokasi (+ unapplied).
    # Kalau beda <= batas per match (Settings), selisihnya ditutup lewat `adjustment` (biaya admin/diskon/pembulatan).
    received_amount: Optional[float] = Field(None, gt=0)
    adjustment: Optional[bc.AdjustmentIn] = None
    submit: bool = False


class KlienRequest(BaseModel):
    client_id: UUID


class BalikRequest(BaseModel):
    client_id: UUID
    reversal_date: Optional[date] = None
    reason: str = Field(..., min_length=3, max_length=2000)


# ============================================================
# ROUTER
# ============================================================

def _buat_router(sisi: Sisi, prefix: str, tag: str) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])
    D = sisi.dokumen
    P = sisi.pihak

    @router.get("/overview", summary=f"Ringkasan {tag}: KPI, aging, top {P} overdue, tren bulanan")
    def overview(client_id: UUID = Query(...), as_of: Optional[date] = Query(None),
                 months: int = Query(6, ge=3, le=12, description="Jumlah bulan tren"),
                 _u: Dict[str, Any] = Depends(get_current_user_v1)):
        kid = str(client_id)
        from ..transactions.je_controls import company_access
        company_access(_u,kid)

        def aksi(session):
            per = as_of or _hari_ini()
            lalu = _akhir_bulan_lalu(per)
            docs = muat_lengkap(session, kid, sisi)
            awal_bulan = per.replace(day=1)
            awal_bulan_lalu = lalu.replace(day=1)

            ember = {b: {"amount": NOL, "count": 0} for b in BUCKETS}
            telat_pihak: Dict[str, Dict[str, Any]] = {}
            for d in docs:
                s = d.sisa(per)
                if s <= 0:
                    continue
                b = _bucket(d.telat(per))
                ember[b]["amount"] += s
                ember[b]["count"] += 1
                if d.telat(per) > 0:
                    t = telat_pihak.setdefault(d.pihak, {"party": d.pihak, "amount": NOL, "count": 0, "max_days": 0})
                    t["amount"] += s
                    t["count"] += 1
                    t["max_days"] = max(t["max_days"], d.telat(per))
            top = sorted(telat_pihak.values(), key=lambda t: -t["amount"])
            tren = []
            for i in range(1 - months, 1):
                awal = _geser_bulan(per, i)
                akhir = min(_geser_bulan(per, i + 1) - timedelta(days=1), per)
                tren.append({
                    "month": f"{awal:%Y-%m}",
                    "invoiced": bc._f(sum((d.total for d in docs if not d.kredit and awal <= d.tanggal <= akhir), NOL)),
                    "collected": bc._f(_terkumpul(docs, awal, akhir)),
                    "balance": bc._f(_total_sisa(docs, akhir)),
                })
            draft = session.query(TX.status, func.count(), func.sum(TX.amount)).filter(
                TX.client_id == kid, TX.deleted_at.is_(None), TX.source == sisi.kode, TX.status.in_(("draft", "approved")),
            ).group_by(TX.status).all()
            return {
                "as_of": per, "previous_as_of": lalu,
                "kpi": {
                    "total_outstanding": bc._f(_total_sisa(docs, per)), "total_outstanding_prev": bc._f(_total_sisa(docs, lalu)),
                    "overdue": bc._f(_total_telat(docs, per)), "overdue_prev": bc._f(_total_telat(docs, lalu)),
                    "collected_month": bc._f(_terkumpul(docs, awal_bulan, per)),
                    "collected_prev_month": bc._f(_terkumpul(docs, awal_bulan_lalu, lalu)),
                    "avg_days_to_settle": _rata_hari_tagih(docs, awal_bulan, per),
                    "avg_days_to_settle_prev": _rata_hari_tagih(docs, awal_bulan_lalu, lalu),
                    "parties_with_balance": _jumlah_pihak(docs, per), "parties_with_balance_prev": _jumlah_pihak(docs, lalu),
                    "open_count": sum(1 for d in docs if d.sisa(per) > 0),
                    "unapplied": bc._f(sum((d.sisa(per) for d in docs if d.kredit), NOL)),
                    "unapplied_count": sum(1 for d in docs if d.kredit and d.sisa(per)),
                    "no_due_date_count": sum(1 for d in docs if d.sumber and not d.kredit and d.tempo_perkiraan and d.sisa(per) > 0),
                    "overdue_count": sum(1 for d in docs if d.sisa(per) > 0 and d.telat(per) > 0),
                },
                "aging": [{"bucket": b, "amount": bc._f(ember[b]["amount"]), "count": ember[b]["count"]} for b in BUCKETS],
                "top_overdue": [{"party": t["party"], "amount": bc._f(t["amount"]), "count": t["count"],
                                 "max_days": t["max_days"], "bucket": _bucket(t["max_days"])} for t in top[:5]],
                "trend": tren,
                "pending": {st: {"count": n, "amount": bc._f(a)} for st, n, a in draft},
            }
        return bc._respon(aksi)

    @router.get("/ledger-check", summary=f"Cocokkan total {tag} dengan akun kontrol di buku besar (Balance Sheet)")
    def cocokkan_buku_besar(client_id: UUID = Query(...), as_of: Optional[date] = Query(None),
                            detail: bool = Query(False, description="Sertakan dokumen / jurnal penyebab selisih"),
                            _u: Dict[str, Any] = Depends(get_current_user_v1)):
        kid = str(client_id)
        from ..transactions.je_controls import company_access
        from . import control_check
        company_access(_u, kid)
        return bc._respon(lambda session: control_check.periksa(
            session, kid, sisi.kode, muat_lengkap(session, kid, sisi), as_of or _hari_ini(), detail))

    @router.get("/invoices", summary=f"Daftar {D} posted + saldo, aging & status per tanggal (as_of)")
    def daftar_dokumen(
        client_id: UUID = Query(...),
        as_of: Optional[date] = Query(None),
        party: Optional[str] = Query(None),
        only_open: bool = Query(False),
        include_journals: bool = Query(False, description="Sertakan tagihan & pembayaran yang dicatat lewat jurnal (tidak bisa dilunasi dari sini)"),
        exclude_settlement: Optional[UUID] = Query(None, description="Abaikan alokasi pending transaksi ini (form edit)"),
        _u: Dict[str, Any] = Depends(get_current_user_v1),
    ):
        kid = str(client_id)
        from ..transactions.je_controls import company_access
        company_access(_u,kid)

        def aksi(session):
            per = as_of or _hari_ini()
            docs = _muat_dokumen(session, kid, sisi, str(exclude_settlement) if exclude_settlement else None)
            if include_journals:
                docs = muat_lengkap(session, kid, sisi, docs)
            target = _norm_pihak(party) if party else None
            hasil = []
            for d in docs:
                if d.tanggal > per or (target and d.pihak != target):
                    continue
                if not d.sisa(per) and "amount" not in d.kosong and (only_open or d.kredit):    # pembayaran jurnal yang sudah terpasang tampil di tagihannya
                    continue
                hasil.append(_dok_dict(d, per))
            hasil.sort(key=lambda r: (r["date"], r["no"]), reverse=True)
            return hasil
        return bc._respon(aksi)

    @router.get("/aging", summary=f"Aging per {P} per tanggal (as_of) berdasarkan jatuh tempo")
    def aging(client_id: UUID = Query(...), as_of: Optional[date] = Query(None),
              include_zero: bool = Query(False), include_details: bool = Query(False),
              _u: Dict[str, Any] = Depends(get_current_user_v1)):
        kid = str(client_id)
        from ..transactions.je_controls import company_access
        company_access(_u,kid)

        def aksi(session):
            per = as_of or _hari_ini()
            return _rekap_pihak(muat_lengkap(session, kid, sisi), per, include_zero, include_details)
        return bc._respon(aksi)

    @router.get("/parties", summary=f"Daftar {P} (dari {D} posted) + saldo hari ini")
    def daftar_pihak(client_id: UUID = Query(...), _u: Dict[str, Any] = Depends(get_current_user_v1)):
        kid = str(client_id)
        from ..transactions.je_controls import company_access
        company_access(_u,kid)

        def aksi(session):
            per = _hari_ini()
            hasil: Dict[str, Dict[str, Any]] = {}
            for d in muat_lengkap(session, kid, sisi):
                p = hasil.setdefault(d.pihak, {"name": d.pihak, "tax_id": d.npwp, "invoice_count": 0,
                                               "open_count": 0, "outstanding": NOL, "overdue": NOL})
                p["tax_id"] = p["tax_id"] or d.npwp
                p["invoice_count"] += 0 if d.kredit else 1
                s = d.sisa(per)
                if s < 0:
                    p["outstanding"] += s
                if s > 0:
                    p["open_count"] += 1
                    p["outstanding"] += s
                    if d.telat(per) > 0:
                        p["overdue"] += s
            for p in hasil.values():
                p["outstanding"], p["overdue"] = bc._f(p["outstanding"]), bc._f(p["overdue"])
            return sorted(hasil.values(), key=lambda p: p["name"])
        return bc._respon(aksi)

    @router.get("/statement", summary=f"Statement 1 {P}: saldo awal, {D} & pelunasan dalam periode, saldo akhir")
    def statement(client_id: UUID = Query(...), party: str = Query(..., min_length=1),
                  date_from: date = Query(...), date_to: date = Query(...),
                  _u: Dict[str, Any] = Depends(get_current_user_v1)):
        kid = str(client_id)
        from ..transactions.je_controls import company_access
        company_access(_u,kid)

        def aksi(session):
            if date_to < date_from:
                raise _Gagal("The end date cannot be earlier than the start date.")
            target = _norm_pihak(party)
            docs = [d for d in muat_lengkap(session, kid, sisi) if d.pihak == target]
            sebelum = date_from - timedelta(days=1)
            awal = _total_sisa(docs, sebelum)
            baris: List[Dict[str, Any]] = []
            # Corrections are native JE records, not synthesized voucher numbers.
            from ..transactions.settlement_models import SettlementEvent
            event_ids = {ident for d in docs for day, _, ident, _ in d.adjustments if date_from <= day <= date_to}
            events = session.query(SettlementEvent).filter(
                SettlementEvent.client_id == kid, SettlementEvent.id.in_(event_ids)
            ).all() if event_ids else []
            je_ids = {str(j) for e in events for j in (e.journal_id, e.reversal_journal_id) if j}
            V = dbc.JournalVoucher
            je_vouchers = {str(v.source_id): v.voucher_no for v in session.query(V).filter(
                V.company_id == kid, V.source_kind == "journal_entry", V.event == "original", V.source_id.in_(je_ids)
            ).all()} if je_ids else {}
            correction_vouchers = {(str(e.id), rev): je_vouchers.get(str(j)) for e in events
                                   for rev, j in ((False, e.journal_id), (True, e.reversal_journal_id)) if j}
            for d in docs:
                if d.sumber and d.kredit:
                    if date_from <= d.tanggal <= date_to:
                        baris.append({"date": d.tanggal, "type": "settlement", "number": d.no, "journal_voucher_no": d.journal_voucher_no,
                                      "description": d.keterangan or sisi.aksi, "due_date": None, "charge": NOL, "settlement": -d.total})
                    continue
                if date_from <= d.tanggal <= date_to:
                    baris.append({"date": d.tanggal, "type": D, "number": d.no, "journal_voucher_no": d.journal_voucher_no,
                                  "is_opening_balance": d.is_opening_balance, "description": d.keterangan or "",
                                  "due_date": None if d.sumber and d.tempo_perkiraan else d.jatuh_tempo, "charge": d.total, "settlement": NOL})
                    if d.lain > 0:
                        baris.append({"date": d.tanggal, "type": "settled_outside", "number": d.no,
                                      "description": f"Settled outside Cash & Bank ({d.no})", "due_date": None,
                                      "charge": NOL, "settlement": d.lain})
                for p in ([] if d.sumber else d.pelunasan):   # pembayaran jurnal sudah ditulis sebagai barisnya sendiri
                    if date_from <= p.tanggal <= date_to:
                        baris.append({"date": p.tanggal, "type": "settlement", "number": p.tx_number, "journal_voucher_no": p.journal_voucher_no,
                                      "description": f"{sisi.aksi} for {d.no}", "due_date": None,
                                      "charge": NOL, "settlement": p.nilai})
                    if p.reversal_date and date_from <= p.reversal_date <= date_to:
                        baris.append({"date": p.reversal_date, "type": "reversal", "number": f"RV-{p.tx_number}", "journal_voucher_no": p.reversal_voucher_no,
                                      "description": f"Reversal of {p.tx_number} ({d.no})", "due_date": None,
                                      "charge": p.nilai, "settlement": NOL})
                for day,delta,ident,kind in d.adjustments:
                    if date_from<=day<=date_to:
                        baris.append({"date":day,"type":"settlement_adjustment","number":"V6-"+ident[:8], "journal_voucher_no":correction_vouchers.get((ident,kind=="reversal")),
                                      "description":kind.replace("_"," ")+" · "+d.no,"due_date":None,
                                      "charge":max(delta,NOL),"settlement":max(-delta,NOL)})
            urutan = {D: 0, "settled_outside": 1, "settlement": 2, "reversal": 3, "settlement_adjustment":4}
            baris.sort(key=lambda b: (b["date"], urutan[b["type"]], b["number"]))
            saldo = awal
            for b in baris:
                saldo += b["charge"] - b["settlement"]
                b["balance"] = bc._f(saldo)
                b["charge"], b["settlement"] = bc._f(b["charge"]), bc._f(b["settlement"])
            npwp = next((d.npwp for d in docs if d.npwp), None)
            rekap = _rekap_pihak(docs, date_to, True, True)
            return {
                "party": target, "party_tax_id": npwp, "date_from": date_from, "date_to": date_to,
                "opening_balance": bc._f(awal), "closing_balance": bc._f(saldo),
                "total_charges": bc._f(sum((Decimal(str(b["charge"])) for b in baris), NOL)),
                "total_settlements": bc._f(sum((Decimal(str(b["settlement"])) for b in baris), NOL)),
                "lines": baris,
                "aging": rekap["totals"]["buckets"],
                "open_invoices": rekap["rows"][0]["invoices"] if rekap["rows"] else [],
            }
        return bc._respon(aksi)

    # ---------------- Record Receipt / Payment ----------------

    @router.get("/settlements/next-number", summary=f"Nomor {sisi.aksi} berikutnya ({sisi.awalan}/YYYY/####)")
    def nomor_berikut(client_id: UUID = Query(...), date_: Optional[date] = Query(None, alias="date"),
                      _u: Dict[str, Any] = Depends(get_current_user_v1)):
        kid = str(client_id)
        from ..transactions.je_controls import company_access
        company_access(_u,kid)
        return bc._respon(lambda s: {"number": _nomor_berikut(s, kid, sisi, date_ or _hari_ini())})

    @router.get("/settlements", summary=f"Semua pelunasan {D} (Record {sisi.aksi} + Cash & Bank)")
    def daftar_settlement(
        client_id: UUID = Query(...),
        status: Optional[str] = Query(None, description="draft/approved/posted/reversed, boleh dipisah koma"),
        date_from: Optional[date] = Query(None),
        date_to: Optional[date] = Query(None),
        _u: Dict[str, Any] = Depends(get_current_user_v1),
    ):
        kid = str(client_id)
        from ..transactions.je_controls import company_access
        company_access(_u,kid)

        def aksi(session):
            kolom = getattr(TL, sisi.kolom)
            ada_alokasi = session.query(TL.transaction_id).filter(kolom.isnot(None))
            q = session.query(TX).filter(
                TX.client_id == kid, TX.deleted_at.is_(None), TX.direction == sisi.arah,
                (TX.source == sisi.kode) | TX.id.in_(ada_alokasi),
            )
            if status:
                q = q.filter(TX.status.in_([s.strip() for s in status.split(",") if s.strip()]))
            if date_from:
                q = q.filter(TX.tx_date >= date_from)
            if date_to:
                q = q.filter(TX.tx_date <= date_to)
            txs = q.order_by(TX.tx_date.desc(), TX.tx_number.desc()).all()
            if not txs:
                return []
            baris: Dict[str, List[Any]] = {}
            for b in session.query(TL).filter(TL.transaction_id.in_([t.id for t in txs])).order_by(TL.line_no).all():
                baris.setdefault(b.transaction_id, []).append(b)
            return [_settle_dict(session, t, baris.get(t.id, []), sisi) for t in txs]
        return bc._respon(aksi)

    @router.get("/settlements/{tx_id}", summary=f"Detail 1 {sisi.aksi} + jurnalnya")
    def detail_settlement(tx_id: UUID, client_id: UUID = Query(...), _u: Dict[str, Any] = Depends(get_current_user_v1)):
        kid = str(client_id)
        from ..transactions.je_controls import company_access
        company_access(_u,kid)
        return bc._respon(lambda s: _settle_dict(s, _ambil_settle(s, kid, sisi, tx_id, harus_milik=False), sisi=sisi))

    def _isi(session, kid: str, payload: SettlementRequest, user: Dict[str, Any], tx: Any = None) -> Tuple[Any, str]:
        mu_req = payload.currency.strip().upper() or "IDR"
        metode = payload.payment_method.strip().lower()
        if metode not in METODE_BAYAR:
            raise _Gagal(f"Unknown payment method '{payload.payment_method}'.")
        if not payload.allocations and payload.unapplied_amount <= 0:
            raise _Gagal(f"Allocate the {sisi.aksi.lower()} to at least one {D}, or enter an unapplied amount.")
        pihak = _norm_pihak(payload.party)
        ids = [str(a.invoice_id) for a in payload.allocations]
        if len(set(ids)) != len(ids):
            raise _Gagal(f"Each {D} can only be allocated once per {sisi.aksi.lower()}.")
        docs = {d.id: d for d in _muat_dokumen(session, kid, sisi, tx.id if tx is not None else None)}
        for i in ids:
            d = docs.get(i)
            if d is None:
                raise _Gagal(f"The selected {D} is not posted or does not belong to this client.", kode="NOT_FOUND", status_code=404)
            if d.pihak != pihak:
                raise _Gagal(f"{D.capitalize()} {d.no} belongs to {d.pihak}, not {pihak}.")
        for a in payload.allocations:
            d = docs[str(a.invoice_id)]
            if d.fx is None and mu_req != "IDR":
                raise _Gagal(f"{D.capitalize()} {d.no} is in IDR; it cannot be settled in {mu_req}.")
            if d.fx is not None and mu_req != d.fx[0]:
                raise _Gagal(f"{D.capitalize()} {d.no} is in {d.fx[0]}; set the currency to {d.fx[0]}.")
        baris_in = [bc.BarisIn(type=sisi.line_type, invoice_id=a.invoice_id, amount=a.amount, fx_amount=a.fx_amount,
                               fx_rate=a.fx_rate if a.fx_rate is not None else payload.fx_rate)
                    for a in payload.allocations]
        if payload.unapplied_amount > 0:
            if not payload.unapplied_coa_id:
                raise _Gagal("Choose the account for the unapplied amount (e.g. customer deposits / vendor advances).")
            akun = bc._akun(session, kid, str(payload.unapplied_coa_id))
            if bc._jenis_kas(akun):
                raise _Gagal("The unapplied amount cannot be posted to a cash or bank account.")
            if (akun.account_classification or "").upper() != ("LIABILITY" if sisi.kode=="ar" else "ASSET"):
                raise _Gagal("Choose a customer deposit liability or vendor advance asset account.")
            baris_in.append(bc.BarisIn(type="account", coa_id=payload.unapplied_coa_id, amount=payload.unapplied_amount,
                                       description=f"Unapplied {sisi.aksi.lower()} - {pihak}"))
        akun_bank = bc._akun_kas(session, kid, str(payload.bank_coa_id))
        baris, nominal, jenis, _ = bc._susun_baris(session, kid, sisi.arah, baris_in, kecuali_tx=tx.id if tx is not None else None,
                                                   tgl=payload.tx_date)
        if payload.received_amount is not None:
            nominal_bank = bc._dec(payload.received_amount)
            baris = bc._tambah_adjustment(session, kid, sisi.arah, baris, nominal, nominal_bank, payload.adjustment, jenis)
            nominal = nominal_bank
        elif payload.adjustment is not None:
            raise _Gagal(f"Enter the amount actually {'received' if sisi.kode == 'ar' else 'paid'} to use an adjustment.")

        nomor = (payload.number or "").strip() or None
        if tx is None or (nomor and nomor != tx.tx_number):
            nomor = nomor or _nomor_berikut(session, kid, sisi, payload.tx_date)
            bentrok = session.query(TX.id).filter(TX.client_id == kid, TX.tx_number == nomor).first()
            if bentrok:
                raise _Gagal(f"Number {nomor} is already used. Choose another number.", kode="CONFLICT", status_code=409)
        catatan = (payload.notes or "").strip() or None
        nilai = dict(
            tx_date=payload.tx_date, bank_coa_id=akun_bank.id, bank_account_code=akun_bank.acc_no,
            bank_account_name=akun_bank.account_name, amount=nominal, kind=jenis,
            category=bc.KATEGORI_INVOICE[sisi.arah] if jenis == "invoice" else "Advance", counterparty=pihak,
            description=catatan or f"{sisi.aksi} {('from' if sisi.kode == 'ar' else 'to')} {pihak}",
            reference=(payload.reference or "").strip() or None, reference_date=payload.reference_date,
            payment_method=metode, currency=bc.mata_uang_transaksi(session, baris),
            **dimensi.dari_payload(payload),
        )
        if tx is None:
            tx = TX(client_id=kid, tx_number=nomor, direction=sisi.arah, source=sisi.kode, status="draft",
                    created_by=user.get("id"), created_by_name=bc._nama(user), **nilai)
            session.add(tx)
        else:
            if nomor:
                tx.tx_number = nomor
            for k, v in nilai.items():
                setattr(tx, k, v)
            # Diubah -> kembali draft (approval sebelumnya untuk isi yang lama).
            tx.status, tx.approved_at, tx.approved_by, tx.approved_by_name = "draft", None, None, None
            tx.edited_at, tx.edited_by = bc._sekarang(), user.get("id")
        session.flush()
        bc._tulis_baris(session, tx, baris)
        hasil = "draft"
        if payload.submit:
            hasil = _submit(session, kid, tx, user)
        return tx, hasil

    def _pesan(nomor: str, hasil: str) -> str:
        return {
            "draft": f"{nomor} saved as draft.",
            "approved": f"{nomor} submitted — awaiting posting by a Manager.",
            "posted": f"{nomor} posted to the ledger.",
        }[hasil]

    @router.post("/settlements", summary=f"Record {sisi.aksi}: simpan draft / submit (Supervisor+; posting langsung Manager+)")
    def buat_settlement(payload: SettlementRequest, current_user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_INPUT))):
        kid = str(payload.client_id)
        from ..transactions.je_controls import company_access
        company_access(current_user,kid)

        def aksi(session):
            bc._wajib_klien(kid)
            bc._kunci_klien(session, kid)
            tx, hasil = _isi(session, kid, payload, current_user)
            from ..transactions import duplicate_guard as ganda
            ganda.periksa_tersimpan(session, kid, "bank-cash", tx.id)
            return {"settlement": _settle_dict(session, tx, sisi=sisi), "result": hasil}
        try:
            data = bc._jalankan(aksi)
        except _Gagal as e:
            return bc._respon_gagal(e)
        return sukses(data=data, message=_pesan(data["settlement"]["tx_number"], data["result"]), status_code=201)

    @router.put("/settlements/{tx_id}", summary=f"Ubah {sisi.aksi} draft/approved (kembali draft kecuali submit)")
    def ubah_settlement(tx_id: UUID, payload: SettlementRequest,
                        current_user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_INPUT))):
        kid = str(payload.client_id)
        from ..transactions.je_controls import company_access
        company_access(current_user,kid)

        def aksi(session):
            bc._kunci_klien(session, kid)
            tx = _ambil_settle(session, kid, sisi, tx_id)
            if tx.status not in ("draft", "approved"):
                raise _Gagal(f"{tx.tx_number} is {tx.status}; reverse it instead of editing.", kode="CONFLICT", status_code=409)
            tx, hasil = _isi(session, kid, payload, current_user, tx)
            return {"settlement": _settle_dict(session, tx, sisi=sisi), "result": hasil}
        try:
            data = bc._jalankan(aksi)
        except _Gagal as e:
            return bc._respon_gagal(e)
        return sukses(data=data, message=_pesan(data["settlement"]["tx_number"], data["result"]))

    @router.post("/settlements/{tx_id}/submit", summary=f"Submit {sisi.aksi} draft/approved (Manager+ -> posted)")
    def submit_settlement(tx_id: UUID, payload: KlienRequest,
                          current_user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_INPUT))):
        kid = str(payload.client_id)
        from ..transactions.je_controls import company_access
        company_access(current_user,kid)

        def aksi(session):
            bc._kunci_klien(session, kid)
            tx = _ambil_settle(session, kid, sisi, tx_id, harus_milik=False)
            if tx.status not in ("draft", "approved"):
                raise _Gagal(f"{tx.tx_number} is already {tx.status}.", kode="CONFLICT", status_code=409)
            if tx.status == "approved":
                _wajib_level(current_user, LEVEL_POST, "post transactions (Manager or above)")
            hasil = _submit(session, kid, tx, current_user)
            return {"settlement": _settle_dict(session, tx, sisi=sisi), "result": hasil}
        try:
            data = bc._jalankan(aksi)
        except _Gagal as e:
            return bc._respon_gagal(e)
        return sukses(data=data, message=_pesan(data["settlement"]["tx_number"], data["result"]))

    @router.delete("/settlements/{tx_id}", summary=f"Hapus {sisi.aksi} draft/approved")
    def hapus_settlement(tx_id: UUID, client_id: UUID = Query(...),
                         current_user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_INPUT))):
        kid = str(client_id)
        from ..transactions.je_controls import company_access
        company_access(current_user,kid)

        def aksi(session):
            tx = _ambil_settle(session, kid, sisi, tx_id)
            if tx.status not in ("draft", "approved"):
                raise _Gagal(f"{tx.tx_number} is {tx.status}; reverse it instead of deleting.", kode="CONFLICT", status_code=409)
            tx.deleted_at, tx.deleted_by = bc._sekarang(), current_user.get("id")
            return {"id": tx.id}
        return bc._respon(aksi, f"{sisi.aksi} deleted.")

    @router.post("/settlements/{tx_id}/reverse", summary=f"Balik {sisi.aksi} posted: jurnal pembalik + pelunasan dibatalkan (Manager+)")
    def balik_settlement(tx_id: UUID, payload: BalikRequest,
                         current_user: Dict[str, Any] = Depends(_require_level_v1(LEVEL_POST))):
        kid = str(payload.client_id)
        from ..transactions.je_controls import company_access
        company_access(current_user,kid)

        def aksi(session):
            bc._kunci_klien(session, kid)
            tx = _ambil_settle(session, kid, sisi, tx_id, harus_milik=False)
            if tx.status != "posted":
                raise _Gagal(f"Only posted transactions can be reversed ({tx.tx_number} is {tx.status}).", kode="CONFLICT", status_code=409)
            tanggal = payload.reversal_date or _hari_ini()
            if tanggal < tx.tx_date:
                raise _Gagal("The reversal date cannot be earlier than the transaction date.")
            waktu = bc._sekarang()
            tx.status, tx.reversal_date, tx.reversal_reason = "reversed", tanggal, payload.reason.strip()
            tx.reversed_at, tx.reversed_by, tx.reversed_by_name = waktu, current_user.get("id"), bc._nama(current_user)
            tx.edited_at, tx.edited_by = waktu, current_user.get("id")
            session.flush()
            bc._terapkan_pelunasan(session, kid, tx, -1)
            if tx.mutation_id:
                m = session.get(MU, tx.mutation_id)
                if m is not None and m.transaction_id == tx.id:
                    m.status, m.transaction_id = "unmatched", None
                    m.edited_at, m.edited_by = waktu, current_user.get("id")
            session.flush()
            return _settle_dict(session, tx, sisi=sisi)
        return bc._respon(aksi, f"{sisi.aksi} reversed.")

    return router


router_ar = _buat_router(AR, "/api/v1/finance/receivables", "finance-receivables-v1")
router_ap = _buat_router(AP, "/api/v1/finance/payables", "finance-payables-v1")