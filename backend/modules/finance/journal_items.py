"""
modules/finance/journal_items.py
==================================
Rincian AR / AP yang berasal dari JURNAL, bukan dari Sales / Purchase.

Banyak perusahaan memasukkan seluruh transaksinya lewat Journal Entry. Utang dan piutangnya ada di Trial Balance, tetapi
tidak punya invoice / bill. Modul ini membaca baris jurnal posted di akun kontrol AR / AP dan menyajikannya sebagai
dokumen per vendor / customer. HANYA MEMBACA jurnal: tidak ada Purchase / Sales yang dibuat, jadi tidak ada yang tercatat dua kali.

    AP: baris kredit = tagihan, baris debit = pembayaran.   AR: sebaliknya.

Pembayaran dipasangkan dengan tagihan pihak yang sama, berurutan:
    1. pilihan orang (finance_journal_items.match_line_id)
    2. nominal yang sama persis
    3. tagihan paling lama dulu
Pembayaran yang belum punya tagihan tetap dihitung sebagai pengurang, jadi jumlah semua baris = saldo akun di Trial Balance.
Pasangan berlaku sejak tanggal yang lebih akhir di antara keduanya, sehingga saldo per tanggal mana pun tetap benar.

Yang TIDAK dibaca di sini karena sudah diwakili dokumennya sendiri: Opening Balance (Import Opening AR / AP), Settlement,
Revaluation, Year-End Closing.
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Any, Deque, Dict, Iterable, List, Optional, Set, Tuple

from sqlalchemy import func, text

import db_client as dbc
from . import control_accounts

NOL = Decimal("0")
TANPA_NAMA = "(NO NAME)"
JENIS_DILEWATI = ("opening balance", "settlement", "revaluation", "year-end closing")
JE, CB = "journal_entry", "cash_bank"


@dataclass
class Item:
    """1 baris jurnal di akun kontrol. `nilai` > 0 menambah saldo (tagihan), < 0 mengurangi (pembayaran)."""
    kind: str
    id: str                      # id baris jurnal
    doc_id: str
    no: str
    voucher: Optional[str]
    tanggal: date
    pihak: str
    nilai: Decimal
    akun_kode: str
    akun_nama: str
    keterangan: Optional[str]
    tempo: Optional[date] = None
    pilihan: Optional[str] = None        # id tagihan yang dipilih orang
    tanpa_otomatis: bool = False
    pasangan: List[Tuple["Item", Decimal, date, bool]] = field(default_factory=list)   # (lawan, nilai, berlaku sejak, pilihan orang)

    @property
    def sisa(self) -> Decimal:
        return abs(self.nilai) - sum((n for _, n, _, _ in self.pasangan), NOL)


def pasangkan(items: Iterable[Item]) -> None:
    """Isi `pasangan` semua item. Murni Python; hasilnya sama untuk urutan masukan apa pun."""
    per_pihak: Dict[str, List[Item]] = defaultdict(list)
    for i in items:
        i.pasangan = []
        per_pihak[i.pihak].append(i)

    def ikat(bayar: Item, tagih: Item, manual: bool) -> None:
        n = min(bayar.sisa, tagih.sisa)
        if n > 0:
            sejak = max(bayar.tanggal, tagih.tanggal)
            bayar.pasangan.append((tagih, n, sejak, manual))
            tagih.pasangan.append((bayar, n, sejak, manual))

    for pihak, daftar in per_pihak.items():
        urut = sorted(daftar, key=lambda i: (i.tanggal, i.no, i.id))
        tagihan, bayar = [i for i in urut if i.nilai > 0], [i for i in urut if i.nilai < 0]
        per_id = {t.id: t for t in tagihan}
        for b in bayar:
            if b.pilihan in per_id:
                ikat(b, per_id[b.pilihan], True)
        if pihak == TANPA_NAMA:       # tanpa nama tidak ada dasar untuk memasangkan
            continue
        bebas = [b for b in bayar if not b.tanpa_otomatis]
        # Nilai yang persis sama lebih dulu, tagihan paling lama didahulukan. Dikelompokkan per nilai supaya pihak dengan
        # ribuan tagihan dan pembayaran tetap cepat.
        terbuka: Dict[Decimal, Deque[Item]] = defaultdict(deque)
        for t in tagihan:
            if t.sisa:
                terbuka[t.sisa].append(t)
        for b in bebas:
            if b.sisa and terbuka.get(b.sisa):
                ikat(b, terbuka[b.sisa].popleft(), False)
        antre = deque(t for t in tagihan if t.sisa)
        for b in bebas:
            while antre and b.sisa:
                ikat(b, antre[0], False)
                if not antre[0].sisa:
                    antre.popleft()


# ============================================================
# NAMA
# ============================================================

def norm(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().upper())


_BADAN = re.compile(r"\b(PT|CV|UD|TBK|PERSERO|LTD|PTE|INC|CO|BPK|IBU|BAPAK|SDR|PAK|BU|MR|MRS|MS)\b\.?")


def _padat(nama: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", _BADAN.sub(" ", nama.upper()))


def mirip(a: str, b: str) -> bool:
    x, y = _padat(a), _padat(b)
    if not x or not y:
        return False
    if x == y:
        return True
    pendek, panjang = sorted((x, y), key=len)
    if len(pendek) >= 6 and pendek in panjang:
        return True
    awal = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), len(pendek))
    return awal >= 9 or (len(pendek) >= 8 and SequenceMatcher(None, x, y).ratio() >= 0.88)


def usul_gabung(nama: Dict[str, int], beda: Set[Tuple[str, str]]) -> List[Dict[str, Any]]:
    """Pasangan nama yang sepertinya pihak yang sama. `nama` = {nama: jumlah baris}. Nama yang lebih sering dipakai diusulkan."""
    urut = sorted(n for n in nama if n != TANPA_NAMA)
    hasil = []
    for i, a in enumerate(urut):
        for b in urut[i + 1:]:
            if (a, b) in beda or not mirip(a, b):
                continue
            utama = max((a, b), key=lambda n: (nama[n], -len(n), n))
            hasil.append({"names": [a, b], "suggested": utama})
    return hasil


def alias(session, kid: str, sisi: str) -> Dict[str, str]:
    return {r[0]: r[1] for r in session.execute(text(
        "SELECT alias, party FROM finance_party_aliases WHERE client_id = :c AND side = :s"), {"c": kid, "s": sisi}).all()}


# ============================================================
# BACA DARI DATABASE
# ============================================================

def _tambahan(session, kid: str) -> Dict[Tuple[str, str], Any]:
    return {(r[0], r[1]): r for r in session.execute(text(
        "SELECT source_kind, line_id::text, party, due_date, match_line_id::text, no_auto_match FROM finance_journal_items WHERE client_id = :c"),
        {"c": kid}).all()}


def muat(session, kid: str, sisi: str, pihak_dokumen: Set[str], kode_dokumen: Iterable[str] = ()) -> List[Item]:
    """Semua baris jurnal posted di akun kontrol `sisi`, sudah dipasangkan. `pihak_dokumen` = pihak yang punya invoice / bill:
    transaksi Cash & Bank mereka yang belum ditautkan tetap dilaporkan sebagai selisih, supaya ditautkan ke invoice-nya."""
    akun = {**{k: "" for k in kode_dokumen if k}, **control_accounts.peta(session, kid)["roles"][sisi]}
    if not akun:
        return []
    tanda = 1 if sisi == "ar" else -1
    lain, sebut = _tambahan(session, kid), alias(session, kid, sisi)

    def buat(kind: str, line: Any, doc_id: str, no: str, voucher: Optional[str], tgl: date, pihak: Optional[str], ket: Optional[str]) -> Optional[Item]:
        n = (Decimal(line.debit or 0) - Decimal(line.credit or 0)) * tanda
        if not n:
            return None
        t = lain.get((kind, str(line.id)))
        nama = norm((t[2] if t else None) or pihak) or TANPA_NAMA
        return Item(kind, str(line.id), str(doc_id), no, voucher, tgl, sebut.get(nama, nama), n, line.account_code, akun.get(line.account_code) or line.account_name or "",
                    ket, t[3] if t else None, t[4] if t else None, bool(t and t[5]))

    D, L = dbc.JournalEntryDraft, dbc.JournalEntryDraftLine
    hasil: List[Item] = []
    # Hanya kolom yang dipakai (bukan objek ORM): perusahaan dengan puluhan ribu jurnal dibaca jauh lebih cepat.
    for b in session.query(L.id, L.debit, L.credit, L.account_code, L.account_name, L.party, L.description, D.id.label("draft_id"), D.je_number, D.journal_voucher_no,
                           D.entry_date, D.description.label("draft_description")).join(L, L.draft_id == D.id).filter(
        D.management_client_id == kid, func.lower(D.status) == "posted", D.deleted_at.is_(None), L.deleted_at.is_(None),
        L.account_code.in_(list(akun)), func.lower(func.coalesce(D.source_type, "")).notin_(JENIS_DILEWATI),
    ).all():
        i = buat(JE, b, b.draft_id, b.je_number, b.journal_voucher_no, b.entry_date, b.party, b.description or b.draft_description)
        if i:
            hasil.append(i)

    # Pembayaran yang dicatat di Cash & Bank langsung ke akun kontrol, untuk pihak yang tagihannya memang dari jurnal.
    pihak_jurnal = {i.pihak for i in hasil} - set(pihak_dokumen) - {TANPA_NAMA}
    if pihak_jurnal:
        TX, TL = dbc.BankCashTransaction, dbc.BankCashTransactionLine
        for t, l in session.query(TX, TL).join(TL, TL.transaction_id == TX.id).filter(
            TX.client_id == kid, TX.deleted_at.is_(None), TX.status == "posted", TL.line_type == "account", TL.account_code.in_(list(akun)),
            TL.is_adjustment.is_(False), TL.is_fx_difference.is_(False),
        ).all():
            i = buat(CB, l, t.id, t.tx_number, t.journal_voucher_no, t.tx_date, t.counterparty, l.description or t.description)
            if i and i.pihak in pihak_jurnal:
                hasil.append(i)
    pasangkan(hasil)
    return sorted(hasil, key=lambda i: (i.tanggal, i.no, i.id))


def ke_dokumen(items: List[Item]) -> List[Any]:
    """Item -> Dok (receivables_payables_v1), supaya ikut tampil di daftar, aging, dan statement yang sama."""
    from . import receivables_payables_v1 as rp
    hasil = []
    for i in items:
        kredit = i.nilai < 0
        s = -1 if kredit else 1
        hasil.append(rp.Dok(
            id=i.id, no=i.no, ref_no=None, pihak=i.pihak, npwp=None, tanggal=i.tanggal, jatuh_tempo=i.tempo or i.tanggal,
            tempo_perkiraan=i.tempo is None, total=i.nilai, akun_kode=i.akun_kode, akun_nama=i.akun_nama, keterangan=i.keterangan,
            journal_voucher_no=i.voucher, sumber=i.kind, sumber_id=i.doc_id, kredit=kredit,
            pelunasan=[rp.Pelunasan(tanggal=sejak, nilai=n * s, tx_id=lawan.doc_id, tx_number=lawan.no, status="posted", reversal_date=None,
                                    journal_voucher_no=lawan.voucher, item_id=lawan.id, manual=manual, tanggal_asal=lawan.tanggal)
                       for lawan, n, sejak, manual in i.pasangan],
        ))
    return hasil
