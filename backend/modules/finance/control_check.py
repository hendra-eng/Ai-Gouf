"""
modules/finance/control_check.py
==================================
Mencocokkan buku pembantu AR / AP (dihitung dari invoice / bill + pelunasan) dengan akun piutang / utang usaha di
buku besar, yaitu angka yang tampil di Balance Sheet. Hanya membaca; tidak ada yang diubah.

    difference = saldo buku besar - saldo buku pembantu

Akun yang diperiksa: pilihan di Settings > Control Accounts (control_accounts.py) + akun yang dipakai dokumennya sendiri.

`status`:
    not_set      belum ada akun yang dipilih / diusulkan
    empty        akunnya ada, tetapi saldo dan rinciannya sama-sama nol
    matched      saldo buku besar = jumlah rincian
    no_details   buku besar bersaldo, tetapi rinciannya kosong atau semuanya tanpa nama
    difference   keduanya ada dan jumlahnya berbeda
`confirmed` = False berarti akunnya masih usulan aplikasi, belum disetujui orang.

Rincian memasangkan setiap dokumen dengan jurnalnya; jumlah semua selisih per baris = `difference`.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import text

import db_client as dbc
from ..financial_statements import gl_ledger, mapped
from . import control_accounts

NOL = Decimal("0")
BATAS = Decimal("1")      # di bawah Rp 1 dianggap cocok
MAKS_BARIS = 100
_TANDA = {"ar": 1, "ap": -1}
_DOKUMEN = {"ar": "sales", "ap": "purchase"}
Kunci = Tuple[str, str]
PEMBUKA: Kunci = ("opening", "")


def akun_kontrol(pilihan: Dict[str, str], docs: List[Any]) -> List[Dict[str, str]]:
    akun = dict(pilihan)
    for d in docs:
        if d.akun_kode:
            akun.setdefault(d.akun_kode, d.akun_nama)
    return [{"code": k, "name": v} for k, v in sorted(akun.items())]


def _dari_buku_permanen(session, kid: str, per: date, kode: Set[str]) -> Optional[Dict[Kunci, Dict[str, Any]]]:
    """gl_entries (cepat). None = belum terpasang / belum terisi / masih ada antrean, pakai jurnal dari modul."""
    if not gl_ledger.siap():
        return None
    st = gl_ledger.status_klien(session, kid)
    if not st or st["backfilled_at"] is None or gl_ledger._antrean(session, kid):
        return None
    rows = session.execute(text(
        "SELECT e.source_kind, e.source_id::text, sum(e.debit - e.credit), min(e.entry_date), min(e.document_no), min(e.party), min(e.description) "
        f"FROM gl_entries e WHERE e.client_id = :c AND e.entry_date <= :t AND e.account_code = ANY(:k) AND {gl_ledger._BERLAKU} "
        "GROUP BY 1, 2"), {"c": kid, "t": per, "k": sorted(kode)}).all()
    return {(r[0], r[1]): {"net": Decimal(r[2]), "date": r[3], "document_no": r[4], "party": r[5], "description": r[6]} for r in rows}


def _dari_modul(session, kid: str, per: date, kode: Set[str]) -> Dict[Kunci, Dict[str, Any]]:
    hasil: Dict[Kunci, Dict[str, Any]] = {}
    for b in dbc.ambil_baris_jurnal_posted_transaksi(management_client_id=kid, sampai_tanggal=per, termasuk_penutup=True, session_override=session):
        if str(b.get("account_code") or "").strip() not in kode:
            continue
        h = hasil.setdefault(gl_ledger.dokumen_dari_kunci(b["jurnal_id"]), {
            "net": NOL, "date": b["tanggal"], "document_no": b.get("nomor"), "party": b.get("pihak"), "description": b.get("keterangan")})
        h["net"] += gl_ledger._uang(b.get("debit")) - gl_ledger._uang(b.get("kredit"))
    return hasil


def _asal_jurnal(session, ids: List[str]) -> Dict[str, Tuple[str, Optional[str]]]:
    if not ids:
        return {}
    J = dbc.JournalEntryDraft
    return {str(i): (a or "", r) for i, a, r in session.query(J.id, J.source_type, J.source_reference).filter(J.id.in_(ids)).all()}


def pasangkan(docs: List[Any], per: date, sisi: str, jurnal: Dict[Kunci, Dict[str, Any]], asal: Dict[str, Tuple[str, Optional[str]]],
              asal_pembuka: str) -> List[Dict[str, Any]]:
    """Murni Python: baris yang nilainya berbeda antara buku besar dan buku pembantu, terbesar dulu."""
    tanda, jenis_dok = _TANDA[sisi], _DOKUMEN[sisi]
    besar: Dict[Kunci, Decimal] = defaultdict(lambda: NOL)
    bantu: Dict[Kunci, Decimal] = defaultdict(lambda: NOL)
    info: Dict[Kunci, Dict[str, Any]] = {}
    alasan: Dict[Kunci, str] = {}

    for (jenis, sid), j in jurnal.items():
        kunci: Kunci = (jenis, sid)
        sumber, rujukan = asal.get(sid, ("", None)) if jenis == "journal_entry" else ("", None)
        if sumber == "Settlement" and rujukan:
            kunci = ("settlement", str(rujukan))
        elif sumber == asal_pembuka:
            kunci = PEMBUKA
        elif jenis == "journal_entry":
            alasan[kunci] = "fx_revaluation" if "reval" in sumber.lower() else "direct_journal"
        besar[kunci] += j["net"] * tanda
        info.setdefault(kunci, j)

    for d in docs:
        if d.sumber:     # baris jurnal yang tampil sebagai tagihan / pembayaran: pasangannya jurnal itu sendiri
            kunci = PEMBUKA if d.is_opening_balance else (d.sumber, d.sumber_id)     # tagihan saldo awal: pasangannya jurnal Opening Balance
            info.setdefault(kunci, {"date": d.tanggal, "document_no": d.no, "party": d.pihak, "description": d.keterangan})
            if d.tanggal <= per:
                bantu[kunci] += d.total
            continue
        kunci = PEMBUKA if d.is_opening_balance else (jenis_dok, d.id)
        info.setdefault(kunci, {"date": d.tanggal, "document_no": d.no, "party": d.pihak, "description": d.keterangan})
        if d.tanggal > per:
            alasan.setdefault(kunci, "date_differs")
            continue
        bantu[kunci] += d.total - d.lain
        if d.lain:
            alasan.setdefault(kunci, "settled_without_cash")
        for p in d.pelunasan:
            k = ("cash_bank", p.tx_id)
            info.setdefault(k, {"date": p.tanggal, "document_no": p.tx_number, "party": d.pihak, "description": None})
            bantu[k] -= (p.nilai if p.tanggal <= per else NOL) - (p.nilai if p.reversal_date and p.reversal_date <= per else NOL)
        for tgl, n, ident, _ in d.adjustments:
            if tgl <= per:
                bantu[("settlement", ident)] += n
                info.setdefault(("settlement", ident), {"date": tgl, "document_no": d.no, "party": d.pihak, "description": None})
        # Buku pembantu menampilkan 0 untuk dokumen yang dibayar lebih; kelebihannya tetap ada di buku besar.
        lebih = d.sisa(per) - (d.effective_total(per) - d.dibayar(per))
        if lebih:
            k = ("overpaid", d.id)
            bantu[k] += lebih
            info[k] = {"date": d.tanggal, "document_no": d.no, "party": d.pihak, "description": d.keterangan}
            alasan[k] = "overpaid"

    hasil = []
    for k in set(besar) | set(bantu):
        selisih = besar[k] - bantu[k]
        if abs(selisih) < Decimal("0.01"):
            continue
        sebab = alasan.get(k)
        if sebab is None:
            if k == PEMBUKA:
                sebab = "opening_balance"
            elif k[0] == "cash_bank":
                sebab = "amount_differs" if bantu[k] else "not_linked"
            elif k[0] in (jenis_dok, "settlement"):
                sebab = "amount_differs" if besar[k] and bantu[k] else "date_differs"
            else:
                sebab = "other_module"
        i = info.get(k, {})
        hasil.append({
            "source_kind": k[0], "source_id": k[1], "reason": sebab, "date": i["date"].isoformat() if i.get("date") else None,
            "document_no": None if k == PEMBUKA else i.get("document_no"), "party": None if k == PEMBUKA else i.get("party"),
            "description": None if k == PEMBUKA else i.get("description"),
            "ledger": float(besar[k]), "subledger": float(bantu[k]), "difference": float(selisih),
        })
    return sorted(hasil, key=lambda b: (-abs(b["difference"]), b["date"] or "", b["source_id"]))


def tentukan_status(besar: Decimal, bantu: Decimal, ada_akun: bool, ada_rincian: bool) -> str:
    if not ada_akun:
        return "not_set"
    if abs(besar) < BATAS and abs(bantu) < BATAS:
        return "matched" if ada_rincian else "empty"
    if not ada_rincian:
        return "no_details"
    return "matched" if abs(besar - bantu) < BATAS else "difference"


def _saldo_akun(kid: str, akun: List[Dict[str, Any]], per: date, tanda: int) -> Decimal:
    from ..financial_statements import fs_store
    buku = fs_store.buat_buku(kid, pakai_cache=True)
    for a in akun:
        a["balance"] = round(buku.saldo(a["code"], per) * tanda, 2) + 0.0
    return Decimal(str(round(sum(a["balance"] for a in akun), 2)))


def _hasil(per: date, besar: Decimal, bantu: Decimal, akun: List[Dict[str, Any]], ada_rincian: bool, confirmed: bool) -> Dict[str, Any]:
    st = tentukan_status(besar, bantu, bool(akun), ada_rincian)
    return {"as_of": per, "ledger": float(besar), "subledger": float(bantu), "difference": float(besar - bantu), "status": st,
            "matched": st in ("matched", "empty"), "confirmed": confirmed, "accounts": akun}


def _saldo_awal_tanpa_rincian(session, kid: str, sisi: str, docs: List[Any], akun: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Saldo awal akun yang belum dijelaskan invoice / bill satu per satu, atau None. Klien yang mengimpor dokumennya lewat Opening
    Balance di Chart of Accounts tidak diperiksa di sini (selisihnya sudah dijaga di sana)."""
    from ..financial_statements import fs_store
    if any(d.is_opening_balance and not d.sumber for d in docs):
        return None
    OB = dbc.ManagementClientCoaOpeningBalance
    r = session.query(OB.as_of_date).filter(OB.client_id == kid, OB.deleted_at.is_(None), OB.posted_at.isnot(None)).order_by(OB.as_of_date).first()
    if r is None:
        return None
    buku = fs_store.buat_buku(kid, pakai_cache=True)
    besar = Decimal(str(round(sum(buku.saldo(a["code"], r[0]) for a in akun) * _TANDA[sisi], 2)))
    rincian = sum((d.total for d in docs if d.is_opening_balance), NOL)
    return {"date": r[0], "ledger": float(besar), "difference": float(besar - rincian)} if abs(besar - rincian) >= BATAS else None


def periksa(session, kid: str, sisi: str, docs: List[Any], per: date, rinci: bool = False, pilihan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    from ..management.opening_balance_v1 import SOURCE_TYPE_JURNAL
    from .journal_items import TANPA_NAMA
    pilihan = pilihan or control_accounts.peta(session, kid)
    akun = akun_kontrol(pilihan["roles"][sisi], docs)
    besar = _saldo_akun(kid, akun, per, _TANDA[sisi])
    aktif = [d for d in docs if d.tanggal <= per]
    bantu = sum((d.sisa(per) for d in aktif), NOL)
    tanpa_nama = [d for d in aktif if d.sumber and d.pihak == TANPA_NAMA]
    hasil = _hasil(per, besar, bantu, akun, len(aktif) > len(tanpa_nama), pilihan["confirmed"])
    hasil["unnamed_lines"] = sum(1 for d in tanpa_nama if d.sisa(per))   # yang sudah lunas terpasang tidak perlu dinamai
    hasil["unnamed_amount"] = float(sum((d.sisa(per) for d in tanpa_nama), NOL))
    hasil["journal_lines"] = sum(1 for d in aktif if d.sumber)
    hasil["opening_missing"] = _saldo_awal_tanpa_rincian(session, kid, sisi, docs, akun)
    if rinci:
        kode = {a["code"] for a in akun}
        jurnal = _dari_buku_permanen(session, kid, per, kode) if kode else {}
        if jurnal is None:
            jurnal = _dari_modul(session, kid, per, kode)
        asal = _asal_jurnal(session, [i for k, i in jurnal if k == "journal_entry"])
        baris = pasangkan(docs, per, sisi, jurnal, asal, SOURCE_TYPE_JURNAL)
        hasil.update(items=baris[:MAKS_BARIS], item_count=len(baris),
                     items_total=round(sum(b["difference"] for b in baris), 2))
    return hasil


# ============================================================
# FIXED ASSETS & INVENTORY
# ============================================================

def buang_yang_sama(kiri: List[Dict[str, Any]], kanan: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Murni Python: pasangkan nominal yang sama (tanggal terdekat dulu), kembalikan yang tersisa di kedua sisi, terbesar dulu."""
    sisa = list(kanan)
    tinggal = []
    for k in sorted(kiri, key=lambda x: (x["date"] or "", x["document_no"] or "")):
        calon = [r for r in sisa if abs(r["amount"] - k["amount"]) < 1 and (r["part"] == k["part"])]
        if not calon:
            tinggal.append(k)
            continue
        sisa.remove(min(calon, key=lambda r: abs((date.fromisoformat(r["date"]) - date.fromisoformat(k["date"])).days) if r["date"] and k["date"] else 9999))
    besar = lambda x: (-abs(x["amount"]), x["date"] or "")  # noqa: E731
    return sorted(tinggal, key=besar), sorted(sisa, key=besar)


def _baris_buku(session, kid: str, per: date, kode: Set[str], tanda: int, part: str, kecuali: str) -> List[Dict[str, Any]]:
    """Dokumen di buku besar pada akun itu yang BUKAN berasal dari modulnya sendiri."""
    if not kode:
        return []
    jurnal = _dari_buku_permanen(session, kid, per, kode)
    if jurnal is None:
        jurnal = _dari_modul(session, kid, per, kode)
    return [{"part": part, "source_kind": k, "source_id": i, "date": j["date"].isoformat() if j["date"] else None, "document_no": j["document_no"],
             "description": j["description"] or j["party"], "amount": float(j["net"] * tanda)}
            for (k, i), j in jurnal.items() if k != kecuali and abs(j["net"]) >= Decimal("0.01")]


def _bagian(kid: str, per: date, daftar: Dict[str, str], tanda: int, key: str, label: str, bantu: Decimal) -> Dict[str, Any]:
    akun = [{"code": k, "name": v} for k, v in sorted(daftar.items())]
    besar = _saldo_akun(kid, akun, per, tanda)
    return {"key": key, "label": label, "ledger": float(besar), "subledger": float(bantu), "difference": float(besar - bantu), "accounts": akun}


def periksa_aset(session, kid: str, per: date, rinci: bool = False, pilihan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Register aset (biaya & akumulasi) vs akun aset tetap & akumulasi penyusutan."""
    from ..assets_and_equity import fixed_assets_v1 as fa
    pilihan = pilihan or control_accounts.peta(session, kid)
    buku = fa._muat(session, kid)
    ada = [a for a in buku.aset if a.ada(per) and not a.dilepas(per)]
    biaya = sum((a.biaya(per) for a in ada), NOL)
    akum = sum((a.akumulasi(per) for a in ada), NOL)
    bagian = [_bagian(kid, per, pilihan["roles"]["fa_cost"], 1, "cost", "Asset cost", biaya),
              _bagian(kid, per, pilihan["roles"]["fa_accum"], -1, "accum", "Accumulated depreciation", akum)]
    besar = Decimal(str(bagian[0]["ledger"])) - Decimal(str(bagian[1]["ledger"]))
    hasil = _hasil(per, besar, biaya - akum, bagian[0]["accounts"] + bagian[1]["accounts"], bool(ada), pilihan["confirmed"])
    # Biaya dan akumulasi bisa salah dengan selisih yang saling menutup, jadi keduanya harus cocok sendiri-sendiri.
    if hasil["status"] in ("matched", "empty") and any(abs(b["difference"]) >= 1 for b in bagian):
        hasil["status"], hasil["matched"] = ("difference" if ada else "no_details"), False
    hasil["parts"] = bagian
    if rinci:
        kiri = _baris_buku(session, kid, per, set(pilihan["roles"]["fa_cost"]), 1, "cost", "fixed_asset") \
            + _baris_buku(session, kid, per, set(pilihan["roles"]["fa_accum"]), -1, "accum", "fixed_asset")
        kanan = []
        for a in ada:
            tgl = a.row.purchase_date.isoformat() if a.row.purchase_date else None
            dasar = {"source_kind": "asset", "source_id": a.id, "date": tgl, "document_no": a.row.asset_code, "description": a.row.name}
            if not any(j.jenis == "acquisition" and j.efektif(per) for j in a.jurnal) and a.row.cost:
                kanan.append({**dasar, "part": "cost", "amount": float(a.row.cost)})
            if a.akumulasi_awal(per):
                kanan.append({**dasar, "part": "accum", "amount": float(a.akumulasi_awal(per))})
        _isi_rincian(hasil, kiri, kanan)
    return hasil


def periksa_stok(session, kid: str, per: date, rinci: bool = False, pilihan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Nilai kartu stok vs akun persediaan."""
    from ..assets_and_equity import inventory_v1 as inv
    pilihan = pilihan or control_accounts.peta(session, kid)
    mvs = inv._muat_mv(session, kid, per)
    nilai = sum((m.vin - m.vout for m in mvs), NOL)
    bagian = _bagian(kid, per, pilihan["roles"]["inventory"], 1, "stock", "Stock value", nilai)
    hasil = _hasil(per, Decimal(str(bagian["ledger"])), nilai, bagian["accounts"], bool(mvs), pilihan["confirmed"])
    hasil["parts"] = [bagian]
    if rinci:
        kiri = _baris_buku(session, kid, per, set(pilihan["roles"]["inventory"]), 1, "stock", "inventory")
        per_dok: Dict[str, Decimal] = defaultdict(lambda: NOL)
        for m in mvs:
            per_dok[m.doc_id] += m.vin - m.vout
        DOC = dbc.InventoryDocument
        dok = {d.id: d for d in session.query(DOC).filter(DOC.client_id == kid).all()}
        kanan, dari_beli = [], {}
        for i, n in per_dok.items():
            d = dok.get(i)
            if d is None or d.journal_id or abs(n) < Decimal("0.01"):   # dokumen yang punya jurnal sendiri sudah sama dengan buku besar
                continue
            if d.source_type == "purchase" and d.source_id:             # penerimaan barang dari Purchase: pasangannya pasti
                dari_beli[str(d.source_id)] = dari_beli.get(str(d.source_id), NOL) + n
                continue
            kanan.append({"part": "stock", "source_kind": "inventory", "source_id": i, "date": d.doc_date.isoformat(), "document_no": d.doc_no,
                          "description": d.notes or d.doc_type.capitalize(), "amount": float(n)})
        sisa = []
        for b in kiri:
            n = dari_beli.pop(b["source_id"], None) if b["source_kind"] == "purchase" else None
            if n is not None:
                b = {**b, "amount": round(b["amount"] - float(n), 2)}
            if abs(b["amount"]) >= 0.01:
                sisa.append(b)
        for sid, n in dari_beli.items():
            kanan.append({"part": "stock", "source_kind": "purchase", "source_id": sid, "date": None, "document_no": None,
                          "description": "Goods received, but its purchase is not in the inventory account", "amount": float(n)})
        _isi_rincian(hasil, sisa, kanan)
    return hasil


def _isi_rincian(hasil: Dict[str, Any], kiri: List[Dict[str, Any]], kanan: List[Dict[str, Any]]) -> None:
    a, b = buang_yang_sama(kiri, kanan)
    hasil.update(ledger_only=a[:MAKS_BARIS], ledger_only_count=len(a), register_only=b[:MAKS_BARIS], register_only_count=len(b))


# ============================================================
# SEMUA MODUL
# ============================================================

MODUL = {
    "ar": ("Accounts Receivable", "/accounts-receivable"), "ap": ("Accounts Payable", "/accounts-payable"),
    "fixed_assets": ("Fixed Assets", "/assets"), "inventory": ("Inventory", "/inventory"),
}


def semua(session, kid: str, per: date) -> List[Dict[str, Any]]:
    """Ringkasan keempat modul, untuk Trial Balance dan badge menu samping."""
    from . import receivables_payables_v1 as rp
    pilihan = control_accounts.peta(session, kid)
    hasil = []
    for kunci, (label, href) in MODUL.items():
        if kunci in _TANDA:
            c = periksa(session, kid, kunci, rp.muat_lengkap(session, kid, rp.AR if kunci == "ar" else rp.AP), per, pilihan=pilihan)
        else:
            c = (periksa_aset if kunci == "fixed_assets" else periksa_stok)(session, kid, per, pilihan=pilihan)
        hasil.append({"module": kunci, "label": label, "href": href,
                      **{k: c[k] for k in ("status", "matched", "confirmed", "ledger", "subledger", "difference")}, "unnamed_lines": c.get("unnamed_lines", 0)})
    return hasil
