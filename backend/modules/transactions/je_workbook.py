"""Buku kerja Excel/CSV -> jurnal (hanya logika murni, tanpa database).

Untuk file yang belum punya Import Template. Yang menjadi jurnal hanya sheet buku besar ("GL", "General Ledger", "Jurnal") dan
penyesuaian ("ADJ", "Adjustment"), berapa pun jumlah sheet di file. Kalau tidak ada satu pun yang bernama begitu dan lebih dari satu
sheet berisi jurnal, pengguna memilih sendiri (`PilihSheet`). Sheet COA dan TB dibaca terpisah oleh je_companion.py.

Buku bank satu sisi: tiap transaksi hanya ditulis akun lawannya, lalu satu baris total mutasi bank di akhir bulan. Total itu dibagi lagi
ke tiap transaksinya (lihat `_Susun.bank`), sehingga tanggal dan nominalnya sesuai rekening koran. Saldo bank per bulan tidak berubah.

Baris lainnya disatukan menjadi jurnal dari petunjuk paling kuat ke paling lemah:
  1. nomor voucher / bukti yang seimbang;
  2. blok baris yang dipisah baris kosong, satu tanggal, dan seimbang;
  3. pasangan debit-kredit dengan tanggal, nominal, dan keterangan yang sama. Dipakai untuk buku besar yang menulis semua
     sisi debit di satu blok dan sisi kreditnya di blok lain;
  4. petunjuk yang lebih lemah (tanggal + nominal), ditulis di catatan jurnalnya.
Yang tetap tidak seimbang TIDAK dibuang dan TIDAK ditebak: menjadi baris bermasalah lengkap dengan nomor barisnya.
Selain total mutasi bank tadi, akun dan nominal tiap baris tidak pernah diubah, jadi saldo per akun selalu sama dengan isi file.
"""
from __future__ import annotations

import re
import zipfile
from calendar import monthrange
from collections import Counter, OrderedDict, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from html import unescape
from io import BytesIO
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from . import import_package_policy as k
except ImportError:  # dipanggil langsung oleh test tanpa paket
    import import_package_policy as k  # type: ignore

NOL = Decimal(0)
SEN = Decimal("0.01")
MAKS_BLOK = 200        # blok satu tanggal yang lebih panjang dari ini adalah daftar, bukan satu jurnal
SELISIH_BULAT = Decimal("0.05")

_KUNCI = re.compile(r"voucher|bukti|jurnal|journal|^je(_|$)|referen|^reff?(_|$)|no_ref|dokumen|document|payment_id|transaction_id|^no$|^nomor$")
_BUKAN_KUNCI = re.compile(r"tanggal|date|keterangan|description|nama|name|order|akun|account|type|tipe|jenis|lookup|check|notes?|bantu_di")
_REF = re.compile(r"^(order_id|order_no|no_order|invoice.*|no_invoice|no_faktur)$")
_ADJ = re.compile(r"\badj\b|adjust|penyesuaian|\bajp\b", re.I)
_KATEGORI = (("Tax", r"\b(pajak|tax|pph|ppn|vat)|pph\d"), ("Accrual", r"\bacc?r?u|akru"), ("Depreciation", r"penyusutan|depreciation|amorti[sz]"),
             ("Prepaid", r"prepaid|dibayar di ?muka"), ("Deferred", r"deferred|ditangguhkan"), ("Reclass", r"recl?ass?|reklas"))
# Nama sheet yang isinya jurnal, boleh diikuti bulan / tahun ("GL 2026", "ADJ Nov"). "GL COGS" bukan: itu saringan dari GL.
_AKHIRAN = r"( (\d{1,4}|ytd|jan\w*|feb\w*|mar\w*|apr\w*|mei|may|jun\w*|jul\w*|ag\w*|aug\w*|sep\w*|okt\w*|oct\w*|nov\w*|des\w*|dec\w*))*$"
_SHEET_JURNAL = re.compile(r"^(gl|general ledger|buku besar|jurnal|journal|jurnal umum|general journal|journal entr(y|ies)|jurnal entry|je|"
                           r"adj|ajp|adjustments?|adjusting|adjusting (journal|entr(y|ies))|adjustment journals?|(jurnal )?penyesuaian|journal adjustments?|adj(ustment)? je)" + _AKHIRAN)
MAKS_ISI, MAKS_MB = 150_000, 50   # satu tahun General Ledger dalam satu file
HANYA_GL_ADJ = "Only the GL and ADJ sheets become journals."
DIMENSI = ("branch", "department", "project", "cost_center")


class PilihSheet(ValueError):
    """Tidak ada sheet bernama GL / ADJ dan lebih dari satu sheet berisi jurnal. `sheets` = [{sheet, rows, debit, credit}]."""
    def __init__(self, sheets: List[Dict[str, Any]]):
        super().__init__("This file has no sheet named GL or ADJ. Choose which sheets hold the journals.")
        self.sheets = sheets


def sheet_jurnal(nama: str) -> bool:
    return bool(_SHEET_JURNAL.match(" ".join(re.sub(r"[^0-9a-z]+", " ", str(nama or "").casefold()).split())))


def _norm(v: Any) -> str:
    return " ".join(str(v or "").casefold().split())


def _uang(v: str) -> Decimal:
    s = k.rapikan_uang(v)
    if not s:
        return NOL
    try:
        d = Decimal(str(s))
        return d if d.is_finite() else NOL
    except InvalidOperation:
        raise ValueError(v)


def _nominal_asli(v: str) -> Decimal:
    """Nominal sebelum dibulatkan ke 2 desimal (sel angka Excel), supaya pembulatan tidak membuat jurnal seimbang tampak selisih."""
    if isinstance(v, k.Angka):
        try:
            return Decimal(str(v))
        except InvalidOperation:
            pass
    return _uang(v)


def _tanggal(v: str) -> Optional[date]:
    s = k.rapikan_tanggal(v)
    try:
        return date.fromisoformat(s) if k.TANGGAL.fullmatch(s) else None
    except ValueError:
        return None


# ------------------------------------------------------------------ sheet -> baris
def _baris_sheet(b: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[int]]:
    """Baris bernilai satu sheet + nomor baris yang berisi angka tetapi bukan jurnal (tanpa akun, tanggal, dan keterangan)."""
    kol = {h: i for i, h in enumerate(b["headers"])}
    m = b["mapping"]
    ambil = lambda sel, f: sel[kol[m[f]]] if f in m else ""
    kunci = [h for h in b["headers"] if h not in b["kosong"] and h != m.get("account") and _KUNCI.search(n := k.p.norm(h)) and not _BUKAN_KUNCI.search(n)]
    ref = next((h for h in b["headers"] if h not in b["kosong"] and _REF.match(k.p.norm(h))), None)
    bln = next((h for h in b["headers"] if h not in b["kosong"] and k.p.norm(h) in ("month", "bulan", "bln")), None)
    bank = next((h for h in b["headers"] if h not in b["kosong"] and k.p.norm(h) in ("bank", "rekening", "bank_account", "akun_bank", "nama_bank", "p_cash_bank", "cash_bank", "kas_bank", "petty_cash_bank", "book", "buku", "nama_buku")), None)
    if bln is None:
        bln = _kolom_bulan(b, kol)
    nama_akun = m.get("account_name") or next((h for h in b["headers"] if h not in b["kosong"] and h != m.get("account") and k.p.norm(h) in ("ket_coa", "keterangan_coa", "nama_coa", "ket_akun")), None)
    out, asing = [], []
    blok = bagian = 0
    judul = ""
    lama = None
    for r in b["rows"]:
        sel = r["cells"]
        if lama is not None and r["row"] != lama + 1:
            blok += 1
        lama = r["row"]
        galat = []
        nilai = {}
        for sisi in ("debit", "credit"):
            try:
                nilai[sisi], nilai[sisi + "_asli"] = _uang(ambil(sel, sisi)), _nominal_asli(ambil(sel, sisi))
            except ValueError as e:
                nilai[sisi] = nilai[sisi + "_asli"] = NOL
                galat.append(f'"{e}" is not a number')
        akun, tgl, ket, pihak = str(ambil(sel, "account")).strip(), _tanggal(ambil(sel, "date")), str(ambil(sel, "description")).strip(), str(ambil(sel, "party")).strip()
        rekap = bool(_REKAP.match(_norm(ket)))
        if rekap and tgl is None:   # baris jumlah di buku besar cetakan; isinya sudah ada di baris-baris di atasnya
            continue
        if not nilai["debit"] and not nilai["credit"] and not galat:
            teks = [str(c) for c in sel if c and not isinstance(c, k.Angka)]
            if not akun and len(teks) == 1 or akun and tgl is None and len([c for c in sel if c]) == 1:
                judul = (teks or [akun])[0].strip()  # "BANK BCA - JOURNAL": bagian baru
                bagian += 1
                blok += 1
            continue
        if not akun and tgl is None and not ket:
            asing.append(r["row"])  # total / hitungan bantu di bawah tabel
            continue
        if rekap:   # transaksi asli yang keterangannya "SUB TOTAL": pakai teks lain di baris itu
            lain = [str(sel[i]).strip() for h, i in kol.items() if h.startswith("Column ") and i < len(sel) and not isinstance(sel[i], k.Angka)]
            ket = max((x for x in lain if len(x) > 6), key=len, default="")
        # Nominal minus = sisi sebaliknya.
        d, c, da, ca = nilai["debit"], nilai["credit"], nilai["debit_asli"], nilai["credit_asli"]
        if d < 0:
            c, ca, d, da = c - d, ca - da, NOL, NOL
        if c < 0:
            d, da, c, ca = d - c, da - ca, NOL, NOL
        out.append(dict(row=r["row"], bank=_norm(sel[kol[bank]]) if bank else "", date=tgl, account=akun, name=str(sel[kol[nama_akun]]).strip() if nama_akun and nama_akun != m.get("account") else "",
                        desc=ket, party=pihak, debit=d, credit=c, da=da, ca=ca, blok=blok, bagian=bagian, judul=judul, galat=galat,
                        bulan=str(sel[kol[bln]]).strip() if bln else "-",
                        ref=str(sel[kol[ref]]).strip() if ref else "", kunci={h: str(sel[kol[h]]).strip() for h in kunci},
                        dim={x: str(ambil(sel, x)).strip()[:150] for x in DIMENSI if ambil(sel, x)}))
    for a, r in zip(out, out[1:]):  # tanggal kosong pada baris lanjutan blok yang sama
        if r["date"] is None and a["blok"] == r["blok"]:
            r["date"] = a["date"]
    _tanggal_dari_bulan(out)
    # Kode akun yang diketik sebagai angka: 0.11004101 = 000.11004101. Hanya kalau tulisan lainnya jauh lebih sering, namanya sama, dan hanya satu.
    sering = Counter((r["account"], _norm(r["name"])) for r in out if re.fullmatch(r"\d+\.\d+", r["account"]))
    if len(sering) > 1:
        nilai_kode: Dict[Any, List[Any]] = defaultdict(list)
        for (kd, nm), n in sering.items():
            nilai_kode[(Decimal(kd), nm)].append((n, kd))
        benar = {(kd, nm): max(v)[1] for (x, nm), v in nilai_kode.items() if len(v) == 2 and max(v)[0] >= 10 * min(v)[0] for _, kd in v if kd != max(v)[1]}
        for r in out:
            if baru := benar.get((r["account"], _norm(r["name"]))):
                r["kode_salah"], r["account"] = r["account"], baru
    # Tahun salah ketik: hampir semua baris bertahun sama, dan bulan di tanggalnya cocok dengan kolom Month.
    tahun = Counter(r["date"].year for r in out if r["date"]).most_common(1)
    if tahun and tahun[0][1] >= 0.85 * len(out):
        for r in out:
            if r["date"] and r["date"].year != tahun[0][0] and r["bulan"].split(".")[0].lstrip("0") == str(r["date"].month):
                try:
                    r["tahun_salah"], r["date"] = r["date"], r["date"].replace(year=tahun[0][0])
                except ValueError:
                    pass
    # Kolom Month terisi hampir di semua baris: baris yang kosong biasanya sengaja dikeluarkan (rumus Trial Balance di file menjumlah per bulan).
    if sum(bool(r["bulan"]) for r in out) < 0.8 * len(out):
        for r in out:
            r["bulan"] = "-"
    return out, asing


def _tanggal_dari_bulan(out: List[Dict[str, Any]]) -> None:
    """Baris tanpa tanggal yang kolom Month-nya terisi: dipakai akhir bulan itu. Hanya kalau baris lain di sheet ini satu tahun yang sama."""
    tahun = Counter(r["date"].year for r in out if r["date"])
    if not tahun or tahun.most_common(1)[0][1] < 0.98 * sum(tahun.values()):
        return
    th = tahun.most_common(1)[0][0]
    for r in out:
        if r["date"] is None and r["account"] and re.fullmatch(r"0?[1-9]|1[0-2]", r["bulan"]):
            r["date"] = r["tanggal_bulan"] = date(th, int(r["bulan"]), monthrange(th, int(r["bulan"]))[1])


def _akun_dari_isi(b: Dict[str, Any], m: Dict[str, str]) -> Dict[str, str]:
    """Kolom nomor akun yang judulnya tidak jelas ("NO" lalu "DESC"): dikenali dari isinya. Nomornya berpola 11.01.00.01 / 1-1001, berulang,
    dan kolom sebelahnya selalu berisi nama yang sama untuk nomor yang sama."""
    kol = {h: i for i, h in enumerate(b["headers"])}
    baris = [r["cells"] for r in b["rows"] if r["cells"][kol[m["debit"]]] or r["cells"][kol[m["credit"]]]]
    for h, i in kol.items():
        if h in b["kosong"] or h in (m["debit"], m["credit"], m["date"]) or i + 1 >= len(b["headers"]):
            continue
        isi = [(c[i], _norm(c[i + 1])) for c in baris if c[i]]
        if len(isi) < 20 or len(isi) < 0.8 * len(baris) or sum(bool(re.fullmatch(r"\d[\d]*([.\-][\dA-Za-z]+)+", x)) for x, _ in isi) < 0.95 * len(isi):
            continue
        nama = Counter(isi)
        if len({x for x, _ in nama}) > 0.5 * len(isi) or sum(max(n for (y, _), n in nama.items() if y == x) for x in {x for x, _ in nama}) < 0.9 * len(isi):
            continue
        return {**{f: x for f, x in m.items() if x not in (h, b["headers"][i + 1])}, "account": h, "account_name": b["headers"][i + 1]}
    return m


def _kolom_bulan(b: Dict[str, Any], kol: Dict[str, int]) -> Optional[str]:
    """Kolom bulan yang judulnya kosong: isinya hanya 1-12 dan cocok dengan bulan di kolom tanggal hampir di semua baris."""
    if "date" not in b["mapping"]:
        return None
    for h in b["headers"]:
        if h in b["kosong"] or not re.fullmatch(r"Column \d+", h):
            continue
        isi = [(str(r["cells"][kol[h]]).strip(), _tanggal(r["cells"][kol[b["mapping"]["date"]]])) for r in b["rows"]]
        isi = [(x, t) for x, t in isi if x and t]
        if len(isi) >= 20 and all(re.fullmatch(r"0?[1-9]|1[0-2]", x) for x, _ in isi) and sum(int(x) == t.month for x, t in isi) >= 0.95 * len(isi) and len({x for x, _ in isi}) > 1:
            return h
    return None


def _satu_nominal(b: Dict[str, Any]) -> Dict[str, Any]:
    """Sheet dengan satu kolom nominal + tanda D/K, atau akun debit & akun kredit dalam satu baris, dibuka menjadi kolom debit & kredit."""
    m, kol = b["mapping"], {h: i for i, h in enumerate(b["headers"])}
    if {"debit_account", "credit_account", "amount"} <= set(m) and "account" not in m:
        baris = []
        for n, r in enumerate(b["rows"]):
            sel = r["cells"]
            for sisi in ("debit", "credit"):
                baris.append(dict(row=r["row"], cells=[*sel, sel[kol[m[f"{sisi}_account"]]], *(sel[kol[m["amount"]]] if s == sisi else "" for s in ("debit", "credit")), f"#{r['row']}"]))
        h = ["Account (side)", "Debit (side)", "Credit (side)", "Voucher row"]
    elif {"dc", "amount"} <= set(m) and not {"debit", "credit"} <= set(m):
        baris = []
        for r in b["rows"]:
            sel, tanda = r["cells"], _norm(r["cells"][kol[m["dc"]]])[:1]
            baris.append(dict(row=r["row"], cells=[*sel, sel[kol[m["account"]]] if "account" in m else "", sel[kol[m["amount"]]] if tanda == "d" else "", sel[kol[m["amount"]]] if tanda in ("k", "c") else "", ""]))
        h = ["Account (side)", "Debit (side)", "Credit (side)", "Voucher row"]
    else:
        return b
    peta = {f: x for f, x in m.items() if f not in ("amount", "dc", "debit_account", "credit_account")}
    kosong = b["kosong"] | ({"Voucher row"} if not baris or not baris[0]["cells"][-1] else frozenset())
    return {**b, "headers": [*b["headers"], *h], "rows": baris, "kosong": kosong, "mapping": {**peta, "account": h[0], "debit": h[1], "credit": h[2]}}


# ------------------------------------------------------------------ baris -> jurnal
def _selisih(rs: List[Dict[str, Any]]) -> Decimal:
    return sum((r["da"] - r["ca"] for r in rs), NOL)


def _imbang(rs: List[Dict[str, Any]]) -> bool:
    return len(rs) > 1 and abs(_selisih(rs)) < SEN and any(r["debit"] for r in rs)


def _pindah_sendiri(rs: List[Dict[str, Any]]) -> bool:
    """Satu voucher yang semua barisnya berisi debit = kredit di akun yang sama, mis. barang pindah gudang."""
    return len({r["account"] for r in rs}) == 1 and all(r["debit"] and r["debit"] == r["credit"] and r["date"] and not r["galat"] for r in rs)


def _kelompok(rs, kunci: Callable) -> "OrderedDict[Any, List[Dict[str, Any]]]":
    g: "OrderedDict[Any, List[Dict[str, Any]]]" = OrderedDict()
    for r in rs:
        x = kunci(r)
        if x is not None:
            g.setdefault(x, []).append(r)
    return g


_REKAP = re.compile(r"(sub ?total|total|jumlah|opening balance|ending balance|saldo (awal|akhir))( transactions?| transaksi)?$")
_MUTASI = re.compile(r"\bmu[tr]asi\b", re.I)          # "Mutasi Transaksi Petty Cash - Omah": baris total di akhir buku kas / bank (juga salah ketik "murasi")
_BUKU_KAS = re.compile(r"\b(bank|kas|cash|pett?y)\b", re.I)


class _Susun:
    def __init__(self, rows: List[Dict[str, Any]]):
        self.sisa = rows
        self.jurnal: List[Dict[str, Any]] = []
        self.dobel: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []      # pemindahan antar kas / bank yang ditulis di dua buku

    def simpan(self, kelompok: List[Tuple[List[Dict[str, Any]], str, Optional[str]]]) -> None:
        """kelompok = [(baris, cara, catatan)]"""
        pakai = {id(r) for rs, _, _ in kelompok for r in rs}
        self.sisa = [r for r in self.sisa if id(r) not in pakai]
        self.jurnal += [dict(rows=sorted(rs, key=lambda r: r["row"]), how=cara, note=ct) for rs, cara, ct in kelompok]

    def buku(self) -> None:
        """Satu daftar untuk semua buku kas / bank: baris jumlah per bulan di atas (akun kasnya sendiri, keterangannya = nama buku), lalu tiap
        transaksi satu sisi dengan nama bukunya di kolom Book. Dipakai hanya kalau jumlah tiap buku tiap bulan persis sama dengan baris jumlahnya.
        Tiap transaksi menjadi jurnal sendiri dengan lawan akun buku itu, sehingga saldo semua akun tetap sama dengan file."""
        bulan = lambda r: r["bulan"] if r["bulan"] not in ("", "-") else r["date"] and r["date"].month
        nama = {r["bank"] for r in self.sisa if r["bank"]}
        jumlah = _kelompok(self.sisa, lambda r: _norm(r["desc"]) if not r["bank"] and _norm(r["desc"]) in nama else None)
        akun_buku: Dict[str, Dict[str, Any]] = {}
        for n, tot in jumlah.items():
            isi = [r for r in self.sisa if r["bank"] == n]
            if len({r["account"] for r in tot}) != 1 or any(bool(r["debit"]) == bool(r["credit"]) or r["galat"] or not r["date"] or not r["account"] for r in isi):
                continue
            hitung: Dict[Any, List[Decimal]] = defaultdict(lambda: [NOL, NOL])
            for r in tot:
                hitung[bulan(r)][0] += r["da"]
                hitung[bulan(r)][1] += r["ca"]
            for r in isi:
                hitung[bulan(r)][0] -= r["ca"]
                hitung[bulan(r)][1] -= r["da"]
            if all(abs(x) < 1 for v in hitung.values() for x in v):
                akun_buku[n] = tot[0]
        hasil = []
        for r in self.sisa:
            t = akun_buku.get(r["bank"]) if r["bank"] else None
            if t is not None:
                lawan = dict(r, account=t["account"], name=t["name"], debit=r["credit"], credit=r["debit"], da=r["ca"], ca=r["da"], galat=[])
                hasil.append(([r, lawan], f"From the book of {t['name'] or t['account']}." + (" The file writes this book's own account on this row, so the balance does not change." if r["account"] == t["account"] else "")))
        if not hasil:
            return
        self.sisa = [r for r in self.sisa if (r["bank"] or _norm(r["desc"])) not in akun_buku]
        # Pemindahan antar kas / bank sendiri yang ditulis di kedua buku: terhitung dua kali di Trial Balance file.
        kas, antre = {t["account"] for t in akun_buku.values()}, defaultdict(list)
        for (r, lawan), _ in hasil:
            if r["account"] in kas and r["account"] != lawan["account"]:
                kunci = (bulan(r), abs(r["debit"] - r["credit"]), *((lawan["account"], r["account"]) if r["debit"] else (r["account"], lawan["account"])))   # (.., dari, ke)
                pasangan = next((i for i, x in enumerate(antre[kunci]) if x["bank"] != r["bank"]), None)
                if pasangan is None:
                    antre[kunci].append(r)
                else:
                    self.dobel.append((antre[kunci].pop(pasangan), r))
        self.jurnal += [dict(rows=rs, how="book", note=ct) for rs, ct in hasil]

    def bank(self) -> None:
        """Buku bank / kas kecil satu sisi. Syaratnya ketat supaya buku bank biasa tidak tersentuh: dalam satu bagian, satu bulan, dan satu nilai
        kolom Bank, baris TERAKHIR berakun kas / bank itu, dan nilainya persis menutup jumlah semua baris lain. Akunnya
        dikenali dari nama yang sama dengan kolom Bank, atau dari keterangan "Mutasi ..." pada akun kas / bank (nama buku dan nama akun bisa
        berbeda: "Petty Cash - Kafe Kapu" di akun "Pety Cash - Café Kapu Soemantri"). Tiap baris lain menjadi jurnal sendiri dengan lawan akun itu."""
        hasil = []
        for (_, nama, _), rs in _kelompok(self.sisa, lambda r: (r["bagian"], r["bank"], (r["date"].year, r["date"].month)) if r["bank"] and r["date"] and r["account"] else None).items():
            akhir = rs[-1]
            akun = _norm(akhir["name"])
            kenal = bool(akun) and (nama.startswith(akun) or akun.startswith(nama)) or bool(_MUTASI.search(akhir["desc"]) and _BUKU_KAS.search(akhir["name"]) and _BUKU_KAS.search(nama))
            if len(rs) < 3 or not kenal or any(bool(r["debit"]) == bool(r["credit"]) or r["galat"] for r in rs):
                continue
            # Biasanya satu baris total di akhir. Kadang ada tambahan di bawahnya dengan baris total sendiri: tiap total harus persis menutup baris di atasnya.
            potongan, isi = [], []
            for r in rs:
                if r["account"] != akhir["account"]:
                    isi.append(r)
                elif isi and abs(_selisih([*isi, r])) <= SELISIH_BULAT and (_MUTASI.search(r["desc"]) or r["date"] >= max(x["date"] for x in isi)):
                    potongan.append((r, isi))
                    isi = []
                else:
                    break
            if isi or not potongan or potongan[-1][0] is not akhir:
                continue
            for t, lain in potongan:
                for r in lain:
                    lawan = dict(r, account=t["account"], name=t["name"], debit=r["credit"], credit=r["debit"], da=r["ca"], ca=r["da"], galat=[])
                    hasil.append(([r, lawan], f"The file has one side only. The other side is {t['name']}, from its monthly total on row {t['row']}."))
            self.sisa = [r for r in self.sisa if not any(r is x for x in rs)]
        self.jurnal += [dict(rows=rs, how="bank", note=ct) for rs, ct in hasil]

    def rekap_bank(self) -> None:
        """Buku bank satu sisi yang total bulannya ditulis dalam satu baris berisi debit DAN kredit ("ADJ BANK BNI": masuk 80 jt, keluar 16 jt).
        Dalam satu bagian dan satu nilai kolom Bank, akun total itu hanya muncul di baris totalnya. Dipakai hanya kalau totalnya tiap bulan persis
        menutup transaksinya. Tiap transaksi menjadi jurnal sendiri dengan lawan akun bank itu."""
        hasil, pakai = [], set()
        for (_, nama), rs in _kelompok(self.sisa, lambda r: (r["bagian"], r["bank"]) if r["bank"] and r["date"] and r["account"] else None).items():
            akun = [r for r in rs if (n := _norm(r["name"])) and (nama.startswith(n) or n.startswith(nama))]
            kode = Counter(r["account"] for r in akun).most_common(1)
            tot = [r for r in rs if kode and r["account"] == kode[0][0]]
            if not any(r["debit"] and r["credit"] for r in tot):
                continue
            bulan = lambda r: r["bulan"].lstrip("0") if r["bulan"] not in ("", "-") else str(r["date"].month)
            per: Dict[str, List[List[Dict[str, Any]]]] = defaultdict(lambda: [[], []])
            for r in rs:
                per[bulan(r)][0 if r["account"] == kode[0][0] else 1].append(r)
            for t, isi in per.values():
                if len(t) != 1 or not isi or any(bool(r["debit"]) == bool(r["credit"]) or r["galat"] for r in isi):
                    continue
                t = t[0]
                if max(abs(t["da"] - sum((r["ca"] for r in isi), NOL)), abs(t["ca"] - sum((r["da"] for r in isi), NOL))) >= SELISIH_BULAT:
                    continue
                pakai |= {id(t), *map(id, isi)}
                for r in isi:
                    lawan = dict(r, account=t["account"], name=t["name"], debit=r["credit"], credit=r["debit"], da=r["ca"], ca=r["da"], galat=[])
                    hasil.append(([r, lawan], f"The file has one side only. The other side is {t['name']}, from its monthly total on row {t['row']}."))
        self.sisa = [r for r in self.sisa if id(r) not in pakai]
        self.jurnal += [dict(rows=rs, how="bank", note=ct) for rs, ct in hasil]

    def nomor(self) -> None:
        judul = OrderedDict((h, None) for r in self.sisa for h in r["kunci"])
        nilai = []
        for h in judul:
            g = [rs for rs in _kelompok(self.sisa, lambda r: r["kunci"].get(h) or None).values()]
            baik = [rs for rs in g if _imbang(rs)]
            # Kolom "No" biasanya nomor urut baris; baru dianggap nomor jurnal bila hampir semua kelompoknya seimbang.
            if g and len(baik) >= 0.8 * len(g):
                nilai.append((k.p.norm(h) not in ("no", "nomor"), sum(map(len, baik)), h))
        for _, _, h in sorted(nilai, key=lambda x: (-x[0], -x[1])):
            hasil = []
            for v, rs in _kelompok(self.sisa, lambda r: r["kunci"].get(h) or None).items():
                if _pindah_sendiri(rs):
                    hasil.append((rs, "number", "Moved within the same account (for example between two stores), so the balance does not change."))
                if not _imbang(rs):
                    continue
                hari = _kelompok(rs, lambda r: r["date"])
                for r in rs:
                    r["nomor"] = v
                if len(hari) > 1 and None not in hari and all(_imbang(x) for x in hari.values()):
                    hasil += [(x, "number", None) for x in hari.values()]
                else:
                    hasil.append((rs, "number", "The lines have different dates; the last date is used." if len(hari) > 1 else None))
            self.simpan(hasil)

    def blok(self) -> None:
        hasil = []
        semua = []
        for rs in _kelompok(self.sisa, lambda r: r["blok"]).values():
            # Baris tanpa bulan di ujung blok adalah jurnal tersendiri (biasanya sengaja dikeluarkan dari Trial Balance di file).
            ujung = next((i for i, r in enumerate(rs) if not r["bulan"]), 0)
            belah = [rs[:ujung], rs[ujung:]] if ujung and not any(r["bulan"] for r in rs[ujung:]) else [rs]
            semua += belah if all(_imbang(x) for x in belah) else [rs]
        for rs in semua:
            if len({r["date"] for r in rs}) == 1 and len(rs) <= MAKS_BLOK and _imbang(rs):
                # Blok tidak dipecah walau ada baris tanpa akun: setelah diperbaiki di file, isinya harus tetap satu jurnal yang sama.
                hasil.append((rs, "block", None))
        self.simpan(hasil)

    def pasang(self, kunci: Callable, catatan: Optional[str] = None, tunggal: bool = False) -> None:
        hasil = []
        for rs in _kelompok([r for r in self.sisa if r["date"] and bool(r["debit"]) != bool(r["credit"])], kunci).values():
            d, c = [r for r in rs if r["debit"]], [r for r in rs if r["credit"]]
            if tunggal and (len(d) != 1 or len(c) != 1):
                continue
            for x in d:
                y = next((y for y in c if y["account"] != x["account"]), None)
                if y is None:
                    continue
                c.remove(y)
                hasil.append(([x, y], "pair", catatan))
        self.simpan(hasil)

    def gabung(self, kunci: Callable, catatan: Optional[str] = None) -> None:
        self.simpan([(rs, "group", catatan) for rs in _kelompok([r for r in self.sisa if r["date"]], kunci).values() if _imbang(rs) and len(rs) <= MAKS_BLOK])


def susun(rows: List[Dict[str, Any]], dobel: Optional[List[Any]] = None) -> List[Dict[str, Any]]:
    """Baris satu sheet -> [{rows, how, note}]. how "open" = tidak ketemu pasangannya."""
    s = _Susun(rows)
    n = lambda r: abs(r["debit"] - r["credit"])
    ket, pihak = lambda r: _norm(r["desc"]), lambda r: _norm(r["party"])
    s.buku()
    if dobel is not None:
        dobel += s.dobel
    s.bank()
    s.rekap_bank()
    s.nomor()
    s.blok()
    bagian = lambda f: (lambda r: None if (x := f(r)) is None else (r["bagian"], x))
    if_ref = lambda r: _norm(r["ref"]) or None
    for w in (bagian, lambda f: f):  # dalam bagian yang sama dulu, baru lintas bagian
        s.pasang(w(lambda r: (r["date"], n(r), ket(r), pihak(r), if_ref(r))))
        s.pasang(w(lambda r: (r["date"], n(r), if_ref(r)) if if_ref(r) else None))
        s.pasang(w(lambda r: (r["date"], n(r), pihak(r)) if pihak(r) else None))
        s.pasang(w(lambda r: (r["date"], n(r), ket(r)) if ket(r) else None))
        s.gabung(w(lambda r: (r["date"], ket(r), pihak(r), if_ref(r))))
        s.gabung(w(lambda r: (r["date"], if_ref(r)) if if_ref(r) else None))
    lemah = "Matched by date and amount only. Check the accounts."
    for w in (bagian, lambda f: f):
        s.pasang(w(lambda r: (r["date"], n(r))), lemah)
    bulan = lambda r: (r["date"].year, r["date"].month)
    beda = "Debit and credit have different dates in the file; the last date is used."
    s.pasang(lambda r: (bulan(r), n(r), pihak(r), if_ref(r)) if pihak(r) or if_ref(r) else None, beda, tunggal=True)
    s.pasang(lambda r: (bulan(r), n(r)), beda, tunggal=True)
    s.gabung(lambda r: (r["blok"], bulan(r)), beda)
    s.gabung(lambda r: (r["bagian"], r["date"]), "These lines only balance together as one day. Check the accounts.")
    s.gabung(lambda r: r["date"], "These lines only balance together as one day. Check the accounts.")
    # Sisanya bermasalah: dikelompokkan menurut nomor / blok / tanggal supaya mudah dicari di file.
    for rs in _kelompok(s.sisa, lambda r: (next((v for v in r["kunci"].values() if v), ""), r["blok"], r["date"])).values():
        s.jurnal.append(dict(rows=rs, how="open", note=None))
    return s.jurnal


def _rentang(nomor: List[int]) -> str:
    out, a = [], None
    urut = sorted(set(nomor))
    for i, x in enumerate(urut):
        a = x if a is None else a
        if i + 1 == len(urut) or urut[i + 1] != x + 1:
            out.append(str(a) if a == x else f"{a}-{x}")
            a = None
    return ", ".join(out[:12]) + (f" and {len(out) - 12} more" if len(out) > 12 else "")


_LABA_BERJALAN = re.compile(r"(profit|laba) ?(&|/|and|dan)? ?(loss|rugi)?.*(current|berjalan)|current (year|period) earnings?|(ikhtisar|summary of) (laba|profit)", re.I)
_PENUTUP = re.compile(r"\bpost p ?/ ?l\b|\bclosing (entry|entries|journal|p ?/? ?l)\b|(jurnal|ayat) penutup|tutup buku", re.I)


def _penutup(rs: List[Dict[str, Any]]) -> bool:
    """Jurnal penutup: laba bulan itu dipindah ke akun laba berjalan. Aplikasi menghitung laba berjalan sendiri, jadi jurnal ini akan membuat
    laba terhitung dua kali. Keterangannya harus menyebut penutupan DAN salah satu akunnya akun laba berjalan."""
    return len(rs) <= 60 and any(_LABA_BERJALAN.search(r["name"]) for r in rs) and all(_PENUTUP.search(r["desc"]) for r in rs)


def _jadi(j: Dict[str, Any], sheet: str, adj_sheet: bool) -> Dict[str, Any]:
    rs = j["rows"]
    baris = [dict(r, d=r["da"].quantize(SEN), c=r["ca"].quantize(SEN)) for r in rs]
    beda = sum((r["d"] - r["c"] for r in baris), NOL)
    d0 = sum((r["d"] for r in baris), NOL)
    bulat = j["how"] == "open" and len(rs) > 1 and 0 < abs(beda) < 1 and d0 >= 1000 and d0 - beda and all(r["account"] and r["date"] and not r["galat"] and bool(r["debit"]) != bool(r["credit"]) for r in rs) and any(r["c"] for r in baris)
    if beda and (abs(beda) <= SELISIH_BULAT and _imbang(rs) or bulat):  # sisa pembulatan masuk ke baris terbesar
        x = max(baris, key=lambda r: r["d"] + r["c"])
        if x["d"]:
            x["d"] -= beda
        else:
            x["c"] += beda
    if any(r["d"] and r["c"] for r in baris) and j["how"] != "open" and (_pindah_sendiri(rs) or not all(r["d"] and r["c"] for r in baris)):
        # Baris berisi debit dan kredit sekaligus di jurnal yang seimbang: dua baris, nilainya tetap.
        baris = [x for r in baris for x in ([dict(r, c=NOL), dict(r, d=NOL)] if r["d"] and r["c"] else [r])]
    d, c = sum((r["d"] for r in baris), NOL), sum((r["c"] for r in baris), NOL)
    tgl = [r["date"] for r in rs if r["date"]]
    galat = list(OrderedDict.fromkeys(f"Row {r['row']}: {g}." for r in rs for g in r["galat"]))
    if len(tgl) < len(rs):
        galat.append(f"No date on row {_rentang([r['row'] for r in rs if not r['date']])}.")
    if any(not r["account"] for r in rs):
        galat.append(f"No account code on row {_rentang([r['row'] for r in rs if not r['account']])}.")
    if any(r["d"] and r["c"] for r in baris):
        galat.append(f"Debit and credit are both filled on row {_rentang([r['row'] for r in baris if r['d'] and r['c']])}.")
    if d != c or not d:
        galat.append(f"Not balanced (Debit {d:,.2f}, Credit {c:,.2f}). Check row {_rentang([r['row'] for r in rs])} on sheet {sheet}.")
    utama = max(rs, key=lambda r: len(r["desc"])) if not rs[0]["desc"] else rs[0]
    uraian = list(OrderedDict.fromkeys(x for x in (utama["desc"].strip(" -"), utama["party"]) if x))
    pihak = {_norm(r["party"]) for r in rs if r["party"]}
    if len(pihak) > 1:  # jurnal gabungan beberapa pihak: judul bagian lebih menjelaskan daripada satu nama
        uraian = [x for x in (utama["desc"].strip(" -"), f"{len(pihak)} parties") if x]
    judul = " ".join(rs[0]["judul"].split())
    adj = adj_sheet or bool(_ADJ.search(judul))
    teks = f"{judul} {' '.join(r['desc'] for r in rs[:4])}"
    nomor = list(OrderedDict.fromkeys(v for r in rs for v in [r.get("nomor") or next((v for h, v in r["kunci"].items() if v and k.p.norm(h) not in ("no", "nomor")), "")] if v and not v.startswith("#")))
    ref = list(OrderedDict.fromkeys(r["ref"] for r in rs if r["ref"]))
    catatan = [f"Sheet {sheet}, row {_rentang([r['row'] for r in rs])}", *([f"Voucher {', '.join(nomor[:3])}"] if nomor else []), *([f"Ref {', '.join(ref[:3])}"] if ref else []), *([j["note"]] if j["note"] else []),
               *([f"Debit and credit differ by {abs(beda):.2f} in the file; the largest line was rounded."] if bulat else []),
               *([f"No date in the file on row {_rentang([r['row'] for r in rs if r.get('tanggal_bulan')])}; the end of its month is used."] if any(r.get("tanggal_bulan") for r in rs) else []),
               *(f"The file writes account {r['kode_salah']} on row {r['row']}; {r['account']} is used." for r in rs if r.get("kode_salah")),
               *(f"The file has {r['tahun_salah']:%d %b %Y} on row {r['row']}. The Month column and the other rows say {r['date']:%Y}, so {r['date']:%Y} is used." for r in rs if r.get("tahun_salah"))]
    return dict(
        je_number="", auto_number=True, entry_date=max(tgl) if tgl else None, description=" - ".join(uraian)[:500] or judul or sheet, source_type="Import",
        reference=(nomor or [None])[0], is_adjustment=adj, adjustment_category=next((x for x, pola in _KATEGORI if re.search(pola, teks, re.I)), "Other") if adj else None,
        lines=[dict(account_code=r["account"], account_name=r["name"] or None, description=" - ".join(OrderedDict.fromkeys(x for x in (r["desc"].strip(" -"), r["party"]) if x)) or None,
                    debit=float(r["d"]), credit=float(r["c"]), **({"party": r["party"][:200]} if r["party"] else {}), cost_center=r["dim"].get("cost_center"), **{x: r["dim"][x] for x in ("branch", "department", "project") if x in r["dim"]}) for r in baris],
        total_debit=float(d), total_credit=float(c), balanced=not galat, errors=galat, month_blank=_rentang([r["row"] for r in rs if not r["bulan"]]) or None, notes=" | ".join(catatan), sheet=sheet, first_row=rs[0]["row"], how=j["how"],
        **({"closing_entry": True} if _penutup(rs) else {}))


def sidik(groups: List[Dict[str, Any]]) -> None:
    """Tanda isi jurnal (tidak bergantung nomor baris), untuk mengenali jurnal yang sama pada file berikutnya. Jurnal kembar dalam satu file dibedakan urutannya."""
    ke: Counter = Counter()
    for g in groups:
        isi = "|".join(sorted(f"{l['account_code'].casefold()};{l['debit']:.2f};{l['credit']:.2f};{_norm(l['description'])}" for l in g["lines"]))
        dasar = f"{g['entry_date']}|{_norm(g['reference'])}|{isi}"
        ke[dasar] += 1
        g["fingerprint"] = sha256(f"{dasar}|{ke[dasar]}".encode()).hexdigest()[:32]


# ------------------------------------------------------------------ satu file
def _calon(raw: bytes, filename: str, hanya: Optional[Callable[[str], bool]]) -> Tuple[List[Tuple[Dict[str, Any], List[Dict[str, Any]], List[int]]], List[Dict[str, Any]]]:
    """(sheet yang berisi jurnal, ringkasan semua sheet)."""
    calon, ringkas = [], []
    sheets = k.baca_file(raw, filename, MAKS_ISI, MAKS_MB, hanya)
    dilewati = {x["name"] for x in sheets if hanya and not x["csv"] and not x["hidden"] and not hanya(x["name"])}
    sembunyi = {x["name"] for x in sheets if x["hidden"]}
    for b in k.kenali(sheets):
        info = dict(sheet=b["sheet"], used=False, rows=0, journals=0, problems=0, debit=0.0, credit=0.0, reason=None)
        tersembunyi = str(b["reason"] or "").startswith("Hidden")
        if b["rows"] and not tersembunyi and b["module"] != "journal-entry":  # nama sheet "Bank"/"Kas" pun bisa berisi jurnal
            m = k.cocokkan("journal-entry", b["headers"], b["kosong"])
            if "account" not in m and {"date", "debit", "credit"} <= set(m):
                m = _akun_dari_isi(b, m)
            if {"date", "account", "debit", "credit"} <= set(m):
                b = {**b, "mapping": m, "module": "journal-entry"}
        b = _satu_nominal(b) if b["rows"] and b["module"] == "journal-entry" else b
        if b["module"] == "journal-entry" and {"date", "account", "debit", "credit"} <= set(b["mapping"]) and not tersembunyi:
            rows, asing = _baris_sheet(b)
            if rows:
                calon.append((info, rows, asing))
        elif b["reason"] and not tersembunyi or b["module"]:
            info["reason"] = "No date, account, debit and credit columns, so there are no journals on this sheet."
        else:
            info["reason"] = "Hidden sheet, left out." if tersembunyi else "No journals on this sheet."
        if b["sheet"] in dilewati:
            info["reason"] = HANYA_GL_ADJ
        elif b["sheet"] in sembunyi and hanya:   # isinya memang tidak dibaca
            info["reason"] = "Hidden sheet, left out."
        ringkas.append(info)
    return calon, ringkas


_TAHUN = re.compile(r"(?<!\d)20\d\d(?!\d)")


def nama_sheet(raw: bytes) -> List[str]:
    """Nama sheet yang tampak, dibaca cepat dari daftar isi .xlsx tanpa membuka isinya. [] bila bukan .xlsx."""
    try:
        with zipfile.ZipFile(BytesIO(raw)) as z:
            teks = z.read("xl/workbook.xml").decode("utf-8", errors="replace")
    except (zipfile.BadZipFile, KeyError, RuntimeError):
        return []
    tag = re.findall(r"<(?:\w+:)?sheet\s[^>]*>", teks)
    return [unescape(n.group(1)) for t in tag if not re.search(r'state="(hidden|veryHidden)"', t) and (n := re.search(r'\bname="([^"]*)"', t))]


def tahun_sheet(nama: str) -> Optional[int]:
    t = _TAHUN.findall(str(nama))
    return int(t[-1]) if t else None


def _baca_tahun_terbaru(raw: bytes, filename: str) -> Optional[Tuple[Any, Any, int]]:
    """File multi-tahun (GL 2024, GL 2025, GL 2026): hanya tahun terakhir yang berisi. Saldo tahun-tahun sebelumnya sudah masuk lewat saldo awal
    di Trial Balance tahun terakhir; menjurnalkannya lagi membuat semua saldo dobel. None = file ini bukan multi-tahun."""
    nama = [n for n in nama_sheet(raw) if sheet_jurnal(n)]
    tahun = sorted({t for n in nama if (t := tahun_sheet(n))}, reverse=True)
    if len(tahun) < 2:
        return None
    for th in tahun:
        calon, ringkas = _calon(raw, filename, lambda n, th=th: sheet_jurnal(n) and tahun_sheet(n) in (None, th))
        if any(not _ADJ.search(x[0]["sheet"]) for x in calon):
            for x in ringkas:
                if sheet_jurnal(x["sheet"]) and (t := tahun_sheet(x["sheet"])) and t != th and x["reason"] == HANYA_GL_ADJ:
                    x["reason"] = f"{t} is an earlier year. Its balances come in through the opening balance of {th}." if t < th else f"No journals for {t} yet."
            return calon, ringkas, th
    return None


def baca(raw: bytes, filename: str, pilihan: Optional[List[str]] = None) -> Dict[str, Any]:
    """{"groups": [...], "sheets": [{sheet, used, rows, journals, problems, debit, credit, reason}]}. ValueError bila tidak ada jurnal.
    `pilihan` = nama sheet yang dipilih pengguna; menggantikan aturan nama GL / ADJ."""
    # Sheet jurnal saja yang dibuka isinya (buku kerja besar: jauh lebih cepat). Kalau tidak ada yang cocok, semua sheet dibaca.
    dicari = {_norm(x) for x in pilihan or []}
    pilih = (lambda n: _norm(n) in dicari) if pilihan else sheet_jurnal
    terbaru = None if pilihan else _baca_tahun_terbaru(raw, filename)
    calon, ringkas = terbaru[:2] if terbaru else _calon(raw, filename, pilih)
    if not calon and not pilihan:
        calon, ringkas = _calon(raw, filename, None)
    # Hanya sheet jurnal. File CSV, atau file dengan satu sheet berisi jurnal, tidak perlu bernama GL.
    if pilihan:
        boleh = {_norm(x) for x in pilihan}
        dipilih = [x for x in calon if _norm(x[0]["sheet"]) in boleh]
    else:
        dipilih = [x for x in calon if sheet_jurnal(x[0]["sheet"])]
        if not dipilih and len(calon) > 1:
            raise PilihSheet([dict(sheet=i["sheet"], rows=len(rows), debit=float(sum((x["debit"] for x in rows), NOL)), credit=float(sum((x["credit"] for x in rows), NOL)))
                              for i, rows, _ in calon])
        dipilih = dipilih or calon
    for info, rows, _ in calon:
        if not any(info is x[0] for x in dipilih):
            info.update(rows=len(rows), debit=float(sum((x["debit"] for x in rows), NOL)), credit=float(sum((x["credit"] for x in rows), NOL)),
                        reason="Not chosen." if pilihan else HANYA_GL_ADJ)
    calon = dipilih
    # Salinan: daftar yang barisnya sudah ada di sheet lain (mis. "GL COGS" hasil saring dari "GL") tidak boleh masuk dua kali.
    tanda = lambda r: (_norm(r["account"]), r["debit"], r["credit"])
    penuh = [(info, rows) for info, rows, _ in calon if abs(_selisih(rows)) < max(SEN, sum((r["da"] for r in rows), NOL) * Decimal("0.05"))]
    groups: List[Dict[str, Any]] = []
    for info, rows, asing in calon:
        d, c = sum((r["debit"] for r in rows), NOL), sum((r["credit"] for r in rows), NOL)
        info.update(rows=len(rows), debit=float(d), credit=float(c))
        satu_sisi = min(d, c) < max(d, c) * Decimal("0.05")
        salinan = None
        for lain, isi in penuh:
            if lain is info or not satu_sisi and len(isi) <= len(rows):
                continue
            ada, sama = Counter(map(tanda, isi)), 0
            for r in rows:
                x = tanda(r)
                if ada[x] > 0:
                    ada[x] -= 1
                    sama += 1
            if sama >= len(rows) * (0.5 if satu_sisi else 0.95):
                salinan = (lain["sheet"], sama)
        if salinan:
            info["reason"] = f"A list taken from sheet {salinan[0]} ({salinan[1]:,} of {len(rows):,} rows are the same), so it is left out to avoid counting twice."
            continue
        if satu_sisi:
            info["reason"] = f"Only {'debit' if d > c else 'credit'} amounts, no opposite side, so these rows are not journals."
            continue
        adj = bool(_ADJ.search(info["sheet"].replace("_", " ")))
        dobel: List[Any] = []
        hasil = [_jadi(j, info["sheet"], adj) for j in susun(rows, dobel) if any(abs(r["da"]) >= SEN or abs(r["ca"]) >= SEN for r in j["rows"])]   # sisa pecahan sen bukan jurnal
        n_buku = sum(g["how"] == "book" for g in hasil)
        n_bank = sum(g["how"] == "bank" for g in hasil)
        info.update(used=True, journals=len(hasil), problems=sum(bool(g["errors"]) for g in hasil))
        if asing:
            info["reason"] = f"Row {_rentang(asing)} has numbers without an account or date, so it was not read."
        elif n_buku:
            info["reason"] = f"{n_buku:,} transactions from the cash and bank books. Each one is now its own journal, on its own date."
            if dobel:
                contoh = "; ".join(f"rows {a['row']} and {b['row']}" for a, b in dobel[:3])
                info["reason"] += (f" {len(dobel):,} transfers between the company's own accounts, Rp {sum((a['debit'] + a['credit'] for a, _ in dobel), NOL):,.0f} in total, are written in both books ({contoh}). "
                                   "They count twice in the file's Trial Balance, and so do they here. Ask the client before you post.")
        elif n_bank:
            info["reason"] = f"{n_bank:,} bank transactions were written with one side and a monthly total. Each one is now its own journal, on its own date."
        groups += hasil
    if not groups:
        raise ValueError("No journals were found in this file. A sheet needs a date, account code, debit and credit column.")
    urut = {x["sheet"]: i for i, x in enumerate(ringkas)}
    groups.sort(key=lambda g: (g["entry_date"] or date.max, urut[g["sheet"]], g["first_row"]))
    sidik(groups)
    return {"groups": groups, "sheets": ringkas}
