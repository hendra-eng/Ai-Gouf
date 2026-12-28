"""
modules/finance/ledger_items.py
=================================
Membaca BUKU BESAR per akun (Excel dengan kolom tanggal, nomor, akun, debit, kredit) dan menyusun rincian AR / AP darinya. Murni Python,
tanpa database.

Klien sering tidak punya daftar invoice yang belum lunas, tetapi punya buku besar Hutang Usaha / Piutang Usaha. Dari buku besar itu tiap
tagihan dipasangkan dengan pembayarannya sampai tanggal saldo awal; yang tersisa adalah tagihan yang belum lunas. Urutannya:
    1. nomor tagihan yang disebut di keterangan pembayaran, atau di kolom acuannya
    2. nilai yang persis sama dan hanya ada satu calon (beberapa pembayaran untuk nomor yang sama dijumlahkan dulu)
    3. satu pembayaran yang persis sama dengan jumlah beberapa tagihan bertanggal berdekatan
Tidak ada yang ditebak: baris yang tidak punya pasangan tetap menjadi rincian dan ditandai untuk diperiksa, sehingga jumlah semua
rincian selalu sama dengan saldo buku besarnya.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from itertools import combinations
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from ..assets_and_equity import asset_list as al
from ..data_versions import kosong, lebih_sedikit, pilih_versi
from ..transactions.je_companion import _angka, norm
from .journal_items import kunci_nomor, nomor_disebut

NOL = Decimal("0")
MAKS_BARIS = 300_000
JEDA_AKHIR = 62        # buku besar yang berhenti lebih dari ini sebelum saldo awal tidak bisa menjelaskan saldo awalnya
_DOK = r"(invoice|voucher|transaksi|transaction|jurnal|journal|bukti|dokumen|document|faktur|bill|entry)"
_KOLOM: Tuple[Tuple[str, "re.Pattern[str]"], ...] = (
    ("date", re.compile(rf"(tanggal|tgl|date)( {_DOK})?|({_DOK}|posting) date")),
    ("debit", re.compile(r"(debit|debet|dr)( idr| rp| amount)?|total debit")),
    ("credit", re.compile(r"(kredit|credit|cr)( idr| rp| amount)?|total (kredit|credit)")),
    ("code", re.compile(r"(no|nomor|kode|code) (account|akun|coa|rekening)|(account|akun|coa) (no|number|code|kode)")),
    ("number", re.compile(rf"(no|nomor|number) {_DOK}( {_DOK})?|{_DOK} (no|number|id)|nomor|number")),
    ("number", re.compile(rf"{_DOK}|ref|reference")),
    ("desc", re.compile(r"deskripsi|keterangan|description|line description|memo|uraian|narration")),
    ("party", re.compile(r"(nama )?(pelang+an|pemasok|customer|supplier|vendor|kontak|contact|client)( name)?")),
    ("ref", re.compile(rf"(kode|no|nomor) (desc|deskripsi|acuan|referensi|ref|tagihan|faktur asal)|(applied|related) (to|invoice|bill)|{_DOK} ref(erence)?|(ref|reference)( no| number)?")),
    ("mark", re.compile(r"mapping( hutang| piutang| utang)?|status( bayar| pembayaran| hutang| piutang)?|payment status")),
)


@dataclass
class Baris:
    row: int
    tanggal: date
    nomor: str
    kode: str
    ket: str
    debit: Decimal
    kredit: Decimal
    pihak: str = ""
    acuan: str = ""
    tanda: str = ""


def _teks(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return " ".join(str(v if v is not None else "").split())


def _judul(rows: List[Tuple[Any, ...]]) -> Optional[Tuple[int, Dict[str, int]]]:
    terbaik = None
    for i, r in enumerate(rows[:al.BARIS_JUDUL]):
        k = al._kolom(r, _KOLOM)
        if {"date", "debit", "credit"} <= set(k) and ("number" in k or "desc" in k) and (terbaik is None or len(k) > len(terbaik[1])):
            terbaik = (i, k)
    return terbaik


def digit(kode: Any) -> str:
    return re.sub(r"\D", "", str(kode or ""))


def baca_buku(raw: bytes, akun: Iterable[str], buka: Any = None, kolom: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """[{sheet, lines: {kode digit: [Baris]}, saldo_awal}] dari setiap sheet yang berbentuk buku besar dan memuat salah satu `akun` (kode digit).
    `kolom` = {sheet, header_row, columns} kalau susunannya ditentukan dari luar (bantuan AI)."""
    cari: Set[str] = {digit(a) for a in akun} - {""}
    b = buka or al._buka(raw)
    hasil: List[Dict[str, Any]] = []
    try:
        for ws in b.worksheets:
            if ws.sheet_state != "visible" or not hasattr(ws, "iter_rows") or (kolom and ws.title != kolom["sheet"]):
                continue
            ws.reset_dimensions()
            it = ws.iter_rows(values_only=True)
            awal = [tuple(r[:al.MAKS_KOLOM]) for _, r in zip(range(al.BARIS_JUDUL), it)]
            ketemu = (kolom["header_row"], kolom["columns"]) if kolom else _judul(awal)
            if ketemu is None:
                continue
            ij, k = ketemu
            # Buku besar satu akun sering hanya menulis kodenya di nama sheet atau di atas tabel.
            satu = "" if "code" in k else next((d for t in [ws.title, *(str(c) for r in awal[:ij] for c in r if c is not None)] for d in (digit(m) for m in re.findall(r"\d[\d.\- ]{2,}\d", t)) if d in cari), "")
            if "code" not in k and not satu:
                continue
            ambil = lambda r, n: r[k[n]] if n in k and k[n] < len(r) else None  # noqa: E731
            lines: Dict[str, List[Baris]] = defaultdict(list)
            def baris():  # noqa: E306
                yield from awal[ij + 1:]
                for _, r in zip(range(MAKS_BARIS), it):
                    yield r
            for no, r in enumerate(baris(), ij + 2):
                kode = satu or digit(_teks(ambil(r, "code")))
                if kode not in cari:
                    continue
                d, c = _angka(ambil(r, "debit")), _angka(ambil(r, "credit"))
                tgl = al.tanggal(ambil(r, "date"))
                if tgl is None or d == c:
                    continue
                lines[kode].append(Baris(no, tgl, _teks(ambil(r, "number"))[:200], kode, _teks(ambil(r, "desc"))[:1000], d, c, _teks(ambil(r, "party"))[:200],
                                         _teks(ambil(r, "ref"))[:200], _teks(ambil(r, "mark"))[:60]))
            if lines:
                hasil.append({"sheet": ws.title, "lines": dict(lines)})
    finally:
        if buka is None:
            b.close()
    return hasil


def saldo(baris: Iterable[Baris], sampai: date, tanda: int) -> Decimal:
    return sum(((b.debit - b.kredit) * tanda for b in baris if b.tanggal <= sampai), NOL)


# ============================================================
# TAGIHAN DAN PEMBAYARAN
# ============================================================

_AWALAN = re.compile(r"^\s*(purchase|sales|bank|receive|journal|expense|credit|debit|faktur|cash)?\s*(invoice|payment|return|entry|order|withdrawal|deposit|memo|pembelian|penjualan)?\s*#\s*", re.I)
_BAYAR = re.compile(r"payment|pembayaran|withdrawal|return|retur", re.I)
_NAMA = re.compile(r"\b(?:vendor|supplier|pemasok|customer|pelanggan)\s*:\s*([^.;|]{2,80})", re.I)


def bersih(nomor: str) -> str:
    """"Purchase Invoice #002/P/KB/I/24 | 09/01/2024" -> "002/P/KB/I/24"."""
    return _AWALAN.sub("", nomor.split(" | ")[0]).strip()


def nama_di(ket: str) -> str:
    m = _NAMA.search(ket)
    return " ".join(m.group(1).split()).strip(" -,") if m else ""


@dataclass
class Tagihan:
    nomor: str
    tanggal: date
    kode: str
    nilai: Decimal
    row: int
    ket: str
    pihak: str
    sisa: Decimal = NOL


@dataclass
class Hasil:
    items: List[Dict[str, Any]] = field(default_factory=list)
    tagihan: int = 0
    lunas: int = 0
    cara: Counter = field(default_factory=Counter)


def _acuan(b: Baris) -> List[str]:
    """Kunci nomor tagihan yang disebut sebuah pembayaran. "Kredit Memo #10007. Faktur Pembelian #AP08-103" melunasi AP08-103: nomor memonya
    hanya dipakai kalau tidak ada nomor lain."""
    utama = re.sub(r"(?:kredit|credit|debit)\s+memo\s*#\s*[^\s.;]+", " ", b.ket, flags=re.I)
    acuan = kunci_nomor(bersih(b.acuan))
    kunci = nomor_disebut(utama)
    kunci += [acuan] if acuan and acuan not in kunci else []
    return kunci + [k for k in nomor_disebut(b.ket) if k not in kunci]


def _kombinasi(target: Decimal, calon: List[Tagihan]) -> Optional[List[Tagihan]]:
    """Satu-satunya gabungan 2-6 tagihan yang jumlahnya persis `target`, atau None (tidak ada, atau lebih dari satu kemungkinan)."""
    if not 2 <= len(calon) <= 16 or sum(t.sisa for t in calon) < target:
        return None
    ketemu = None
    for n in range(2, min(6, len(calon)) + 1):
        for g in combinations(calon, n):
            if sum(t.sisa for t in g) == target:
                if ketemu is not None:
                    return None
                ketemu = list(g)
    return ketemu


def susun(baris: Iterable[Baris], sampai: date, tanda: int) -> Hasil:
    """Tagihan yang belum lunas dan pembayaran tanpa tagihan per `sampai`. Jumlah semua item = saldo buku besar pada tanggal itu."""
    h = Hasil()
    baris = list(baris)
    masuk = sorted((b for b in baris if b.tanggal <= sampai), key=lambda b: (b.tanggal, b.row))
    # Tagihan yang dibayar SESUDAH saldo awal pasti masih terbuka pada saldo awal, jadi tidak boleh ditutup hanya karena nilainya sama.
    # Nomor yang dipakai lagi tahun berikutnya (AP2/82) tidak ikut: pembayaran itu untuk tagihan yang baru.
    nanti = [b for b in baris if b.tanggal > sampai]
    dibayar_nanti = {k for b in nanti if (b.debit - b.kredit) * tanda < 0 for k in _acuan(b)} - {kunci_nomor(bersih(b.nomor)) for b in nanti if (b.debit - b.kredit) * tanda > 0}
    unit: Dict[Tuple[str, date, str], Tagihan] = {}
    bayar: List[Tuple[Baris, Decimal]] = []
    for b in masuk:
        n = (b.debit - b.kredit) * tanda
        if n < 0:
            bayar.append((b, -n))
            continue
        nomor = bersih(b.nomor) or f"{b.tanggal:%d%m%Y}-{b.row}"
        k = (kunci_nomor(nomor) or nomor, b.tanggal, b.kode)
        t = unit.get(k)
        if t is None:
            unit[k] = Tagihan(nomor[:100], b.tanggal, b.kode, n, b.row, b.ket, b.pihak or nama_di(b.ket), n)
        else:
            t.nilai += n
            t.sisa += n
            t.pihak = t.pihak or b.pihak or nama_di(b.ket)
    semua = list(unit.values())
    per_nomor: Dict[str, List[Tagihan]] = defaultdict(list)
    for (k, _, _), t in unit.items():
        per_nomor[k].append(t)

    lepas: List[Tuple[Baris, Decimal, bool]] = []          # (pembayaran, sisanya, tagihannya dikenal)
    for b, n in bayar:
        kunci = _acuan(b)
        sendiri = kunci_nomor(bersih(b.nomor))             # koreksi yang memakai nomor tagihannya sendiri; nomor angka saja bisa milik dokumen lain
        if not kunci and sendiri and not sendiri.isdigit() and not _BAYAR.search(b.nomor):
            kunci = [sendiri]
        kenal = False
        for k in kunci:
            for t in sorted((t for t in per_nomor.get(k, ()) if t.kode == b.kode and t.tanggal <= b.tanggal + timedelta(days=31)), key=lambda t: (abs((b.tanggal - t.tanggal).days), t.row)):
                kenal = True
                p = min(n, t.sisa)
                if p > 0:
                    t.sisa -= p
                    n -= p
                    t.pihak = t.pihak or b.pihak or nama_di(b.ket)
                    h.cara["number"] += 1
        if n:
            lepas.append((b, n, kenal))

    # Beberapa pembayaran untuk satu nomor dicocokkan bersama dulu: tagihannya sering dicatat dengan nomor lain, tetapi jumlahnya sama.
    def acuan_dari(b: Baris) -> str:
        a = bersih(b.acuan)
        if not (a and len(a) <= 40 and kunci_nomor(a)):
            a = next((x.strip() for x in re.findall(r"#\s*([^#;.\s]{2,40})", b.ket)), "")
        return a if kunci_nomor(a) else ""

    def tutup(kode: str, tgl: date, n: Decimal) -> bool:
        calon = [t for t in terbuka.get((kode, n), ()) if t.sisa == n]
        if len(calon) > 1:
            calon = [t for t in calon if t.tanggal == tgl]
        if len(calon) == 1:
            calon[0].sisa = NOL
            h.cara["amount"] += 1
            return True
        g = _kombinasi(n, [t for t in boleh if t.sisa and t.kode == kode and abs((t.tanggal - tgl).days) <= 3])
        for t in g or ():
            t.sisa = NOL
        h.cara["group"] += 1 if g else 0
        return bool(g)

    terbuka: Dict[Tuple[str, Decimal], List[Tagihan]] = defaultdict(list)
    boleh = [t for t in semua if (kunci_nomor(t.nomor) or t.nomor) not in dibayar_nanti]
    for t in boleh:
        if t.sisa:
            terbuka[(t.kode, t.sisa)].append(t)
    kelompok: Dict[Tuple[str, str], List[Tuple[Baris, Decimal, bool]]] = defaultdict(list)
    for x in lepas:
        a = kunci_nomor(acuan_dari(x[0]))
        kelompok[(x[0].kode, a or f"baris {x[0].row}")].append(x)
    for (kode, _), isi in kelompok.items():
        if tutup(kode, isi[-1][0].tanggal, sum((n for _, n, _ in isi), NOL)):
            continue
        for b, n, kenal in isi:
            if len(isi) > 1 and tutup(kode, b.tanggal, n):
                continue
            h.items.append({"row": b.row, "party": b.pihak or nama_di(b.ket), "number": (acuan_dari(b) or bersih(b.nomor) or f"{b.tanggal:%d%m%Y}-{b.row}")[:100], "date": b.tanggal, "amount": -n,
                            "account": b.kode, "notes": b.ket[:500], "review": "overpaid" if kenal else "no_bill"})
    for t in semua:
        if t.sisa:
            h.items.append({"row": t.row, "party": t.pihak, "number": t.nomor, "date": t.tanggal, "amount": t.sisa, "account": t.kode, "notes": t.ket[:500],
                            "review": "old" if (sampai - t.tanggal).days > 365 else None})
    # Nomor, tanggal, dan nama yang sama ditulis satu baris saja.
    satu: Dict[Tuple[str, date, str], Dict[str, Any]] = {}
    for i in h.items:
        k = (i["number"].upper(), i["date"], i["party"].upper())
        if k in satu:
            satu[k]["amount"] += i["amount"]
        else:
            satu[k] = i
    h.items = [i for i in satu.values() if i["amount"]]
    h.tagihan, h.lunas = len(semua), sum(1 for t in semua if not t.sisa)
    h.items.sort(key=lambda i: (i["date"], i["row"]))
    return h


def pilih_sheet(sheets: List[Dict[str, Any]], akun: Dict[str, str], buku: Dict[str, Decimal], sampai: date, tanda: int) -> Optional[Dict[str, Any]]:
    """Sheet yang saldonya paling dekat dengan pembukuan per `sampai` (workbook sering menyimpan beberapa salinan buku besar yang sama).
    `akun` = {kode digit: kode akun aplikasi}, `buku` = {kode akun aplikasi: saldo}."""
    calon = []
    for s in sheets:
        baris = [b for k, l in s["lines"].items() if k in akun for b in l]
        lama = [b for b in baris if b.tanggal <= sampai]
        if not lama:
            continue
        kode = {akun[b.kode] for b in lama}
        s_file, s_buku = saldo(lama, sampai, tanda), sum((buku.get(k, NOL) for k in kode), NOL)
        calon.append({"sheet": s["sheet"], "baris": baris, "saldo": s_file, "ledger": s_buku, "accounts": sorted(kode), "terakhir": max(b.tanggal for b in lama)})
    calon = [c for c in calon if (sampai - c["terakhir"]).days <= JEDA_AKHIR] or calon
    return min(calon, key=lambda c: (abs(c["saldo"] - c["ledger"]), -len(c["baris"]))) if calon else None


# ============================================================
# DARI JURNAL: INVOICE LAMA YANG DISEBUT PEMBAYARANNYA
# ============================================================

_SEBUT = re.compile(r"#\s*([^#;\n|]{2,60})")
_LAWAN = {"ar": re.compile(r"purchase|pembelian|vendor|memo", re.I), "ap": re.compile(r"sales|penjualan|customer|memo", re.I)}
_ROMAWI = {r: i for i, r in enumerate(("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"), 1)}


def perkiraan_tanggal(nomor: str, bayar: date, sampai: date) -> Optional[date]:
    """Akhir bulan invoice yang terbaca dari nomornya ("INV/WS399/XII/2025", "AP 12-216"), atau None kalau bukan tagihan sebelum saldo awal
    atau tidak bisa dipastikan."""
    bagian = re.findall(r"[A-Z]+|\d+", nomor.upper())
    bulan = next((_ROMAWI[b] for b in reversed(bagian) if b in _ROMAWI), None)
    tahun = next((int(b) for b in bagian if re.fullmatch(r"20[0-4]\d", b)), None)
    if tahun is None and bulan and re.search(r"[/-]\s*[IVX]+\s*[/-]\s*(\d\d)$", nomor.upper()):
        tahun = 2000 + int(nomor[-2:])
    if tahun is None:
        m = re.match(r"\s*[A-Za-z]{1,5}[ /-]?0?(1[0-2]|[1-9])\s?[-/]\s?\d", nomor)
        if not m:
            return None
        bulan = int(m.group(1))
        tahun = bayar.year - (1 if bulan > bayar.month else 0)
    if tahun > sampai.year:
        return None
    akhir = al.akhir_bulan(tahun, bulan) if bulan else min(date(tahun, 12, 31), sampai)
    if (akhir.year, akhir.month) > (sampai.year, sampai.month):
        return None
    return min(akhir, sampai)


def dari_jurnal(items: Iterable[Any], sampai: date, sisi: str) -> Dict[str, Any]:
    """Invoice sebelum saldo awal yang tidak punya baris sendiri, tetapi nomornya disebut pembayaran di jurnal sesudahnya. Nilainya = jumlah
    pembayaran itu, jadi ini batas bawah: invoice yang belum pernah dibayar tidak terlihat dari jurnal."""
    items = list(items)
    dikenal = {k for i in items if i.nilai > 0 for k in (kunci_nomor(n) for n in (i.ref or "").split(", ")) if k}
    ketemu: Dict[str, Dict[str, Any]] = {}
    ragu = 0
    for i in items:
        if i.nilai >= 0 or not i.sisa or i.tanggal <= sampai or i.tanpa_otomatis or i.pilihan:
            continue
        calon: Dict[str, Tuple[str, date]] = {}
        ket = i.keterangan or ""
        for m in _SEBUT.finditer(ket):
            # Dua kata sebelum "#" menyebut jenis dokumennya: "Credit Memo #10087 Sales Invoice #INV/1" di akun hutang bukan tagihan vendor.
            if _LAWAN[sisi].search(" ".join(re.findall(r"[A-Za-z]+", ket[:m.start()][-30:])[-2:])):
                continue
            isi = m.group(1)
            nomor = re.split(r"[.,]\s|\s-\s|\smemo\b", isi, maxsplit=1, flags=re.I)[0].strip(" .,")
            k = kunci_nomor(nomor)
            tgl = perkiraan_tanggal(nomor, i.tanggal, sampai) if k and k not in dikenal else None
            if tgl:
                calon[k] = (nomor, tgl)
        if len(calon) != 1:                       # beberapa invoice dalam satu pembayaran: pembagiannya tidak diketahui
            ragu += 1 if calon else 0
            continue
        (k, (nomor, tgl)), = calon.items()
        r = ketemu.setdefault(k, {"row": len(ketemu) + 1, "party": "", "number": nomor[:100], "date": tgl, "amount": NOL, "account": i.akun_kode, "notes": "Taken from its payment in the journals. The date is estimated from the number.",
                                  "review": None, "estimated": True})
        r["amount"] += i.sisa
        r["party"] = r["party"] or ("" if i.pihak.startswith("(") else i.pihak)
    return {"items": sorted(ketemu.values(), key=lambda r: (r["date"], r["number"])), "unclear": ragu}


# ============================================================
# MENGGANTI TANPA DOBEL
# ============================================================

ASAL = {"journal": 1, "ledger": 2, "file": 3}      # makin besar makin bisa dipercaya


def _padat(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


UTAMA = ("number", "date", "amount")


def isi_tersimpan(a: Dict[str, Any]) -> Dict[str, Any]:
    """Isi tagihan yang tersimpan, dengan None untuk yang kosong di file asalnya (kolom missing)."""
    kurang = a.get("missing") or ()
    return {"number": None if "number" in kurang else a["document_no"], "date": None if "date" in kurang else a["document_date"], "amount": None if "amount" in kurang else Decimal(a["amount"]),
            "party": a["party"], "due_date": a["due_date"]}


def rencana(ada: List[Dict[str, Any]], baru: List[Dict[str, Any]], asal: str, lengkap: bool, jawab: Optional[Dict[int, Optional[str]]] = None) -> List[Dict[str, Any]]:
    """Cocokkan item baru dengan yang sudah tersimpan. Mengisi `action` tiap item baru (new, update, same, keep, ask), `target` = id yang
    diganti, dan `source` = asal data yang dipakai; mengembalikan item lama yang tidak dipakai lagi (hanya kalau daftar barunya lengkap).
    Untuk update, isi item baru sudah digabung dengan yang tersimpan: data yang lebih lengkap menang (data_versions).

    ada   {id, party, document_no, document_date, due_date, amount, source, date_estimated, missing, ...}
    jawab {indeks item baru: id lama yang ternyata sama | None kalau memang berbeda} untuk item yang tadinya "ask"."""
    from .journal_items import mirip
    jawab = jawab or {}
    tingkat = ASAL[asal]
    simpan = {a["id"]: isi_tersimpan(a) for a in ada}
    sandi = lambda nomor: kunci_nomor(nomor or "") or _padat(nomor or "")  # noqa: E731
    per_nomor: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for a in ada:
        if sandi(simpan[a["id"]]["number"]):
            per_nomor[sandi(simpan[a["id"]]["number"])].append(a)
    per_id = {a["id"]: a for a in ada}
    dipakai: Set[str] = set()
    sama_isi = lambda x, y: x is not None and x == y  # noqa: E731
    jarak = lambda x, y: abs((x - y).days) if x and y else 0  # noqa: E731

    def pihak_cocok(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
        x, y, s = a["party"], b["party"], simpan[a["id"]]
        # Nama yang dibaca aplikasi dari teks keterangan belum tentu nama vendornya: nilai atau tanggal yang sama sudah cukup.
        if (a["source"] != "file" or asal != "file") and (sama_isi(s["amount"], b["amount"]) or sama_isi(s["date"], b["date"])):
            return True
        return not x or not y or norm(x) == norm(y) or mirip(x, y)

    def terapkan(b: Dict[str, Any], a: Dict[str, Any]) -> None:
        dipakai.add(a["id"])
        b["target"] = a["id"]
        s = simpan[a["id"]]
        kuat = tingkat >= ASAL.get(a["source"], 3)
        # Tanggal perkiraan aplikasi tidak membuat data lama dianggap lebih lengkap, tetapi tetap dipakai kalau file barunya tidak punya tanggal.
        nilai_lama = {**s, "date": None if a.get("date_estimated") and not b.get("estimated") else s["date"]}
        # Data lama yang lebih bisa dipercaya tidak diganti, hanya dilengkapi.
        kalah = not kuat or lebih_sedikit(nilai_lama, b, UTAMA)
        if kalah:
            isi, _ = pilih_versi(s, {k: b.get(k) if kosong(s[k]) else None for k in s}, UTAMA, ("party", "due_date"))
            berubah = any(kosong(s[k]) and not kosong(isi[k]) for k in UTAMA)
            b["action"] = "update" if berubah else "keep"
            if berubah:
                b.update(isi, source=a["source"], review=a.get("review"), estimated=bool(a.get("date_estimated")) and s["date"] is not None)
                b["account"], b["party"] = a.get("account_code") or b.get("account"), isi["party"] or ""
            return
        isi, _ = pilih_versi(nilai_lama, b, UTAMA, ("party", "due_date"))
        if isi["date"] is None and s["date"]:
            isi["date"], b["estimated"] = s["date"], True
        b.update(isi, party=isi["party"] or "", source=asal)
        sama = (s["number"] and norm(s["number"]), s["amount"], s["date"], a["due_date"], norm(a["party"]), a["source"]) == (isi["number"] and norm(isi["number"]), isi["amount"], isi["date"], isi["due_date"], norm(isi["party"]), asal)
        b["action"] = "same" if sama else "update"

    # Yang tepat sama lebih dulu, supaya tidak direbut calon yang hanya mirip.
    urut = sorted(range(len(baru)), key=lambda i: 0 if any(norm(a["party"]) == norm(baru[i]["party"]) and simpan[a["id"]]["date"] == baru[i]["date"] for a in per_nomor.get(sandi(baru[i]["number"]), ())) else 1)
    for i in urut:
        b = baru[i]
        b["action"], b["target"], b["maybe"], b["source"] = "new", None, None, asal
        if i in jawab:
            if jawab[i] in per_id and jawab[i] not in dipakai:
                terapkan(b, per_id[jawab[i]])
            continue
        calon = [a for a in per_nomor.get(sandi(b["number"]), ()) if a["id"] not in dipakai and (simpan[a["id"]]["amount"] is None or b["amount"] is None or (simpan[a["id"]]["amount"] > 0) == (b["amount"] > 0))
                 and pihak_cocok(a, b) and (a["date_estimated"] or b.get("estimated") or jarak(simpan[a["id"]]["date"], b["date"]) <= 200)]
        if calon:
            terapkan(b, min(calon, key=lambda a: (norm(a["party"]) != norm(b["party"]), simpan[a["id"]]["amount"] != b["amount"], jarak(simpan[a["id"]]["date"], b["date"]))))
    # Salah satunya tanpa nomor: nama dan nilainya sama, tanggalnya tidak bertentangan, dan pasangannya hanya satu.
    def senada(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
        s = simpan[a["id"]]
        return (a["id"] not in dipakai and bool(b["party"]) and norm(a["party"]) == norm(b["party"]) and sama_isi(s["amount"], b["amount"])
                and (s["date"] is None or b["date"] is None or s["date"] == b["date"]) and not (s["number"] and b["number"]))
    for i, b in enumerate(baru):
        if b["action"] == "new" and i not in jawab and (not b["number"] or any("number" in (a.get("missing") or ()) for a in ada)):
            calon = [a for a in ada if senada(a, b)]
            if len(calon) == 1 or (calon and not b["number"] and all(isi_tersimpan(c) == isi_tersimpan(calon[0]) for c in calon)):
                terapkan(b, calon[0])
    # Nomor yang tidak persis sama, tetapi nilainya sama dan nomornya mirip: tanyakan.
    sisa: Dict[Decimal, List[Dict[str, Any]]] = defaultdict(list)
    for a in ada:
        if a["id"] not in dipakai and simpan[a["id"]]["amount"] is not None and simpan[a["id"]]["number"]:
            sisa[Decimal(a["amount"])].append(a)
    from difflib import SequenceMatcher
    for i, b in enumerate(baru):
        if b["action"] != "new" or i in jawab or not b["number"]:
            continue
        for a in sisa.get(b["amount"], ()):
            # Sumber yang sama menulis nomor dengan cara yang sama: nomor yang berbeda memang tagihan yang berbeda.
            if a["id"] not in dipakai and a["source"] != asal and (a["source"] != "file" or not a["party"] or not b["party"] or norm(a["party"]) == norm(b["party"])) and SequenceMatcher(None, _padat(a["document_no"]), _padat(b["number"])).ratio() >= 0.7:
                b["action"], b["maybe"] = "ask", {"id": a["id"], "number": a["document_no"], "date": a["document_date"], "party": a["party"]}
                dipakai.add(a["id"])
                break
    return [a for a in ada if a["id"] not in dipakai and ASAL.get(a["source"], 3) <= tingkat] if lengkap else []


def usul_nilai_sama(bayar: List[Any], tagihan: List[Any]) -> Dict[str, Any]:
    """{id pembayaran: tagihan terbuka yang nilai dan namanya sama}. Tagihan yang dibuat sebelum pembayarannya didahulukan, dan satu tagihan
    hanya diusulkan untuk satu pembayaran. Tagihan yang baru dibuat lebih dari sebulan sesudah pembayarannya tidak diusulkan."""
    per_nilai: Dict[Tuple[str, Decimal], List[Any]] = defaultdict(list)
    for t in tagihan:
        if t.sisa:
            per_nilai[(t.pihak, t.sisa)].append(t)
    calon = [(b, t) for b in bayar for t in per_nilai.get((b.pihak, b.sisa), ()) if t.tanggal <= b.tanggal + timedelta(days=31)]
    # Tagihan yang sudah ada saat dibayar, lalu jarak terdekat; yang dibuat sesudahnya hanya kalau tidak ada pilihan lain.
    calon.sort(key=lambda x: (x[1].tanggal > x[0].tanggal, abs((x[0].tanggal - x[1].tanggal).days), x[0].tanggal, x[0].id, x[1].id))
    hasil, terpakai = {}, set()
    for b, t in calon:
        if b.id not in hasil and t.id not in terpakai:
            hasil[b.id] = t
            terpakai.add(t.id)
    return hasil


# ============================================================
# FILE DIBANDINGKAN DENGAN JURNAL DI APLIKASI
# ============================================================

def beda_baris(file: List[Tuple[str, date, Decimal, str, str]], buku: List[Tuple[str, date, Decimal, str, str]]) -> Tuple[List[Any], List[Any]]:
    """(hanya di file, hanya di jurnal). Tiap baris = (kode akun, tanggal, nilai bertanda, nomor, keterangan). Dipasangkan per akun dan nilai:
    tanggal yang sama dulu, lalu bulan yang sama, lalu tanggal berapa pun."""
    kiri, kanan = list(file), list(buku)
    n = lambda x: round(x[2])  # noqa: E731 -- pembulatan sen antar program tidak dianggap beda
    for kunci in (lambda x: (x[0], n(x), x[1]), lambda x: (x[0], n(x), x[1].year, x[1].month), lambda x: (x[0], n(x))):
        stok = Counter(kunci(x) for x in kanan)
        tinggal = []
        for x in kiri:
            k = kunci(x)
            if stok[k]:
                stok[k] -= 1
            else:
                tinggal.append(x)
        lama, kiri, sisa = Counter(kunci(x) for x in kanan), tinggal, []
        pakai = lama - stok
        for x in kanan:
            k = kunci(x)
            if pakai[k]:
                pakai[k] -= 1
            else:
                sisa.append(x)
        kanan = sisa
    besar = lambda x: -abs(x[2])  # noqa: E731
    return sorted(kiri, key=besar), sorted(kanan, key=besar)
