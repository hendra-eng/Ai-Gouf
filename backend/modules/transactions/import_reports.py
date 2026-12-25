"""Laporan keuangan umum -> baris jurnal, untuk Import Center (tanpa database).

  - Buku besar (General Ledger): transaksi dikelompokkan per akun -> baris jurnal dengan akun di tiap baris.
  - Neraca saldo (Trial Balance): saldo akhir per akun -> satu jurnal saldo.
  - Neraca & Laba Rugi: saldo per akun, sisi debit/kredit dari judul kelompoknya (Aset, Kewajiban, Pendapatan, Beban, ...).
  - Rekap harian: kolom tanggal 1..31 per bulan -> satu penjualan per hari.

Hasil tiap laporan adalah tabel biasa (judul kolom + baris), jadi pemetaan, validasi, dan pencocokan akunnya sama dengan
file lain. Baris total tidak pernah diambil.
"""
from __future__ import annotations

import calendar
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

try:
    from . import import_package_policy as k
except ImportError:
    import import_package_policy as k  # type: ignore

p = k.p
Baris = List[Tuple[int, List[str]]]
SELISIH = "Net result of the report"  # akun penyeimbang, dipilih pengguna di Match the accounts
_TOTAL = re.compile(r"^(grand\s+|sub\s*|sub-)?(total|jumlah|subtotal)\b|^(laba|rugi|surplus|defisit)\b|^(net|gross|operating)\s+(profit|income|loss|margin)|^profit\b|^(ebit|ebitda)\b|"
                    r"^income\s+(before|after)|\btotal$|^saldo\s+(awal|akhir)|^(opening|closing|ending|beginning)\s+balance|^(kenaikan|penurunan)\b|^check\b|^balance check", re.I)
_LABA_BERJALAN = re.compile(r"(laba|rugi).*(berjalan|tahun ini)|current\s+(year|period)('s)?\s+(earning|profit|result)|(profit|income)\s+for\s+the\s+(year|period)", re.I)
_KELOMPOK = (  # (pola judul kelompok, sisi normal)
    (re.compile(r"\b(beban|biaya|expenses?|costs?|hpp|harga pokok|cogs|pembelian|purchases)\b", re.I), "D"),
    (re.compile(r"\b(pendapatan|penjualan|revenues?|sales|income|penghasilan)\b", re.I), "C"),
    (re.compile(r"\b(kewajiban|liabilit\w*|utang|hutang|payables?|ekuitas|equity|modal|capital)\b", re.I), "C"),
    (re.compile(r"\b(aset|aktiva|assets?|harta)\b", re.I), "D"),
)
_KODE = re.compile(r"^\d[\d.\-/]{1,24}$|^\d{3,}$")
_AKUN_JUDUL = re.compile(r"^(?:(?:account|akun|kode akun|no\.? akun|nama akun|perkiraan|coa)\s*(?:no\.?|code|name)?\s*[:.]?\s*)?(\d[\d.\-]{2,24})\s*[-–:|]?\s+([^\d\s].*)$", re.I)
_BULAN_NAMA = "|".join(sorted(k._BULAN, key=len, reverse=True))


def _angka(c: Any) -> Optional[Decimal]:
    """Nominal bertanda; None bila bukan angka."""
    if isinstance(c, k.Angka):
        return Decimal(c)
    s = str(c).strip()
    if not s or not re.search(r"\d", s) or re.search(r"[A-Za-z]{4,}", s):
        return None
    minus = s.startswith("(") and s.endswith(")") or s.lstrip("RrpP. ").startswith("-") or s.endswith("-")
    try:
        n = Decimal(k.rapikan_uang(re.sub(r"[()\-]", "", s)) or "0")
    except InvalidOperation:
        return None
    return -n if minus else n


def periode_teks(teks: str) -> Optional[date]:
    """Tanggal akhir periode yang tertulis di judul laporan: 'Per 31 Desember 2025', 'Januari - Maret 2026', '2026-08', '2025'."""
    t = " ".join(str(teks).split())
    ada = []
    for m in re.finditer(rf"\b(\d{{1,2}})[ /.\-]+({_BULAN_NAMA}|\d{{1,2}})[ /.\-,]+(\d{{4}})\b", t, re.I):
        v = k.rapikan_tanggal(" ".join(m.groups()))
        if k.TANGGAL.fullmatch(v):
            ada.append(date.fromisoformat(v))
    for m in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", t):
        try:
            ada.append(date(*map(int, m.groups())))
        except ValueError:
            pass
    if ada:
        return max(ada)
    for m in re.finditer(rf"\b({_BULAN_NAMA})[\s'’\-/.]*(\d{{4}}|\d{{2}})\b", t, re.I):
        y = int(m[2]) + (2000 if len(m[2]) == 2 else 0)
        b = k._BULAN[m[1].lower()]
        ada.append(date(y, b, calendar.monthrange(y, b)[1]))
    for m in re.finditer(r"(?<!\d)(20\d{2})[-_ ]?(0[1-9]|1[0-2])(?!\d)", t):
        ada.append(date(int(m[1]), int(m[2]), calendar.monthrange(int(m[1]), int(m[2]))[1]))
    if ada:
        return max(ada)
    m = re.findall(r"(?<!\d)(20\d{2})(?!\d)", t)
    return date(int(max(m)), 12, 31) if m else None


def _tabel(sh: Dict[str, Any], i: int, label: str, headers: List[str], isi: List[Tuple[int, List[Any]]], catatan: str, **kw) -> Dict[str, Any]:
    rows = [dict(row=n, cells=[c if isinstance(c, str) else k._sel(c) for c in r]) for n, r in isi]
    module = kw.pop("module", "journal-entry")
    return dict(id=f"{i}:{label.lower().replace(' ', '-')}", sheet=sh["name"], module=module, split=label, reason=None, header_row=None, headers=headers, rows=rows,
                kosong=k._kolom_kosong(headers, rows), sig=k.sidik([label, *headers]), mapping=k.cocokkan(module, headers, k._kolom_kosong(headers, rows)), csv=False,
                note=catatan, **{**dict(report=True), **kw})


# ------------------------------------------------------------------ buku besar
def buku_besar(sh: Dict[str, Any], i: int) -> Optional[Dict[str, Any]]:
    rows: Baris = sh["rows"]
    for j, (_, sel) in enumerate(rows[:60]):
        judul = k._judul(sel)
        m = k.cocokkan("journal-entry", judul)
        if "date" not in m or "debit" not in m or "credit" not in m or m.get("account") and p.norm(m["account"]) not in ("no",):
            continue
        idx = {f: judul.index(h) for f, h in m.items() if f in ("date", "debit", "credit", "description", "reference", "party")}
        akun, isi = None, []
        for a in range(max(0, j - 4), j):  # akun pertama bisa tertulis tepat di atas judul kolom
            akun = _judul_akun(rows[a][1]) or akun
        jumlah_akun = 1 if akun else 0
        for n, r in rows[j + 1:]:
            r = r + [""] * (len(judul) - len(r))
            baru = _judul_akun(r)
            if baru:
                akun, jumlah_akun = baru, jumlah_akun + 1
                continue
            tgl = k.rapikan_tanggal(r[idx["date"]])
            d, c = _angka(r[idx["debit"]]) or Decimal(0), _angka(r[idx["credit"]]) or Decimal(0)
            ket = r[idx["description"]] if "description" in idx else ""
            if not k.TANGGAL.fullmatch(tgl) or not akun or (not d and not c) or _TOTAL.search(ket.strip()):
                continue
            if d < 0 or c < 0:
                d, c = max(d, Decimal(0)) + max(-c, Decimal(0)), max(c, Decimal(0)) + max(-d, Decimal(0))
            ref = r[idx["reference"]] if "reference" in idx else ""
            isi.append((n, [tgl, ref or f"GL-{tgl.replace('-', '')}", akun[0], akun[1], ket, r[idx["party"]] if "party" in idx else "", d, c]))
        if jumlah_akun >= 2 and len(isi) >= 2:
            return _tabel(sh, i, "General ledger", ["Date", "Reference", "Account", "Account name", "Description", "Party", "Debit", "Credit"], isi,
                          f"General ledger with {jumlah_akun} accounts. Lines with the same reference become one journal.", report=False)
        return None
    return None


def _judul_akun(r: List[str]) -> Optional[Tuple[str, str]]:
    isi = [str(c).strip() for c in r if str(c).strip()]
    if not isi or len(isi) > 5:
        return None
    gab = " ".join(isi[:3])
    m = _AKUN_JUDUL.match(gab)
    if m and not k.TANGGAL.fullmatch(k.rapikan_tanggal(isi[0])) and not re.match(r"\d{4}-\d{2}-\d{2}", gab):
        nama = re.split(r"\s{2,}|\s+(?:saldo|balance)\b", m[2], flags=re.I)[0].strip()
        return m[1], re.sub(r"\s+-?[\d.,]+$", "", nama)
    if re.match(r"^(account|akun|nama akun|perkiraan)\s*:", isi[0], re.I) and len(isi[0].split(":", 1)[1].strip() or (isi[1] if len(isi) > 1 else "")) > 2:
        nama = isi[0].split(":", 1)[1].strip() or isi[1]
        return nama, nama
    return None


# ------------------------------------------------------------------ neraca saldo
def _judul_dua_baris(rows: Baris, j: int) -> List[str]:
    """'Saldo Awal | | Mutasi | ' di atas 'Debit | Kredit | Debit | Kredit' -> 'Saldo Awal Debit', ..."""
    bawah = rows[j][1]
    atas = rows[j - 1][1] if j else []
    hasil, kelompok = [], ""
    for i in range(max(len(bawah), len(atas))):
        a = atas[i].strip() if i < len(atas) else ""
        kelompok = a or kelompok
        hasil.append(" ".join(x for x in (kelompok, bawah[i].strip() if i < len(bawah) else "") if x))
    return hasil


def neraca_saldo(sh: Dict[str, Any], i: int, tgl: Optional[date], petunjuk: bool) -> Optional[Dict[str, Any]]:
    rows: Baris = sh["rows"]
    for j, (_, sel) in enumerate(rows[:k.HEADER_SCAN]):
        n = [p.norm(c) for c in sel]
        dbt = [x for x, c in enumerate(n) if c in ("debit", "debet", "dr", "d")]
        krd = [x for x, c in enumerate(n) if c in ("credit", "kredit", "cr", "k", "c")]
        if not dbt or len(dbt) != len(krd):
            # judul satu baris: "Saldo Akhir Debit", "Closing Credit"
            dbt = [x for x, c in enumerate(n) if re.search(r"(debit|debet)$", c)]
            krd = [x for x, c in enumerate(n) if re.search(r"(credit|kredit)$", c)]
            if not dbt or len(dbt) != len(krd):
                continue
        lengkap = [p.norm(c) for c in _judul_dua_baris(rows, j)] if len(dbt) > 1 or j else n
        if any(c in ("date", "tanggal", "tgl") for c in n + lengkap):
            return None
        pilih = next((x for x in range(len(dbt)) if re.search(r"akhir|ending|closing|adjusted|disesuaikan", lengkap[dbt[x]] if dbt[x] < len(lengkap) else "")), len(dbt) - 1)
        kd, kk = dbt[pilih], krd[pilih]
        kiri = min(dbt[0], krd[0])
        isi = []
        for no, r in rows[j + 1:]:
            r = r + [""] * (max(kd, kk) + 1 - len(r))
            teks = [c.strip() for c in r[:kiri] if c.strip()]
            d, c = _angka(r[kd]) or Decimal(0), _angka(r[kk]) or Decimal(0)
            if not teks or (not d and not c) or any(_TOTAL.search(x) and not _LABA_BERJALAN.search(x) for x in teks):
                continue
            kode = next((x for x in teks if _KODE.match(x)), None)
            nama = next((x for x in teks if x != kode and re.search(r"[A-Za-z]", x)), "")
            if not kode:
                m = _AKUN_JUDUL.match(nama)
                kode, nama = (m[1], m[2]) if m else (nama, nama)
            if not kode:
                continue
            bersih = d - c
            isi.append((no, _baris_saldo("TB", tgl, kode, nama, bersih)))
        if len(isi) >= 3 and (petunjuk or sum(bool(_KODE.match(x[1][2])) for x in isi) >= len(isi) / 2):
            return _tabel(sh, i, "Trial balance", KEPALA_SALDO, isi, "Ending balances become one journal.")
        return None
    return None


KEPALA_SALDO = ["Date", "Reference", "Account", "Account name", "Description", "Debit", "Credit"]


def _baris_saldo(awalan: str, tgl: Optional[date], kode: str, nama: str, bersih: Decimal) -> List[Any]:
    t = tgl.isoformat() if tgl else ""
    return [t, f"{awalan}-{t[:4]}{t[5:7] or '000000'}", kode, nama, nama or kode, max(bersih, Decimal(0)), max(-bersih, Decimal(0))]


# ------------------------------------------------------------------ neraca / laba rugi
def laporan_saldo(sh: Dict[str, Any], i: int, tgl: Optional[date], ada_laba_rugi: bool = False) -> Optional[Dict[str, Any]]:
    rows: Baris = sh["rows"]
    if len(rows) < 4:
        return None
    lebar = max(len(r) for _, r in rows)
    banyak = [sum(_angka(r[x]) is not None for _, r in rows if x < len(r)) for x in range(lebar)]
    # Laporan pendek: rincian dan subtotal di kolom berbeda, jadi kolom rincian bisa hanya berisi satu atau dua angka.
    kolom = [x for x in range(lebar) if banyak[x]] if sum(banyak) >= 3 else []
    # Kolom kode akun ikut terbaca angka; kolom nominal ada di kanan nama.
    kolom_teks = [x for x in range(lebar) if sum(bool(re.search(r"[A-Za-z]{3}", r[x])) for _, r in rows if x < len(r)) >= 3]
    if not kolom_teks:
        return None
    kiri = kolom_teks[0]
    kolom = [x for x in kolom if x > kiri]
    if not kolom:
        return None
    # Judul kolom periode: bulan / tahun / tanggal di atas kolom nominal.
    periode: Dict[int, Optional[date]] = {}
    lewati = set()
    for x in kolom:
        for _, r in rows[:k.HEADER_SCAN]:
            c = r[x].strip() if x < len(r) else ""
            if not c:
                continue
            if re.search(r"total|jumlah|%|persen|selisih|varian|change|budget|anggaran|ytd", c, re.I):
                lewati.add(x)
                break
            if isinstance(c, k.Angka) and not re.fullmatch(r"20\d{2}", c):
                break
            b = k._BULAN.get(p.norm(c))
            t = periode_teks(c) or (date(tgl.year, b, calendar.monthrange(tgl.year, b)[1]) if b and tgl else None)
            if t:
                periode[x] = t
                break
    kolom = [x for x in kolom if x not in lewati] or kolom[:1]
    bulanan = {periode[x].strftime("%Y-%m"): x for x in kolom if x in periode}
    if len(bulanan) >= 2 and len({m[:4] for m in bulanan}) == 1:
        pakai = [(x, periode[x]) for x in kolom if x in periode]
    elif len(bulanan) >= 2:  # perbandingan antar tahun: hanya yang terbaru
        x = max((x for x in kolom if x in periode), key=lambda x: periode[x])
        pakai = [(x, periode[x])]
    else:
        # Nominal rincian dan subtotal sering beda kolom: ambil kolom terisi pertama di tiap baris.
        pakai = [(None, next(iter(periode.values()), tgl))]
    isi, sisi, jenis, dalam = [], None, set(), {}
    for no, r in rows:
        teks = [c.strip() for c in r[:kolom[0]] if c.strip()]
        nama = next((c for c in teks if re.search(r"[A-Za-z]{2}", c)), "")
        if not nama:
            continue
        nilai = [(x, _angka(r[x]) if x < len(r) else None) for x in kolom]
        kode = next((c for c in teks if _KODE.match(c)), None)
        punya = any(v for _, v in nilai)
        if _TOTAL.search(nama) and not (_LABA_BERJALAN.search(nama) and "D" in jenis | {sisi} and dalam.get("neraca")):
            continue
        if not kode and not punya:
            for pola, s in _KELOMPOK:
                if pola.search(nama):
                    sisi = s
                    dalam["neraca" if pola is _KELOMPOK[2][0] or pola is _KELOMPOK[3][0] else "laba"] = True
                    break
            continue
        if not punya:
            continue
        if sisi is None:
            s = next((s for pola, s in _KELOMPOK if pola.search(nama)), None)
            if s is None:
                continue
        else:
            s = sisi
        if _LABA_BERJALAN.search(nama) and ada_laba_rugi:
            continue  # sudah terbentuk dari sheet Laba Rugi di file yang sama
        jenis.add(s)
        if not kode:
            m = _AKUN_JUDUL.match(nama)
            kode, nama = (m[1], m[2]) if m else (nama, nama)
        for x, t in pakai:
            v = next((v for _, v in nilai if v), None) if x is None else next((v for y, v in nilai if y == x), None)
            if v:
                isi.append((no, _baris_saldo("BAL", t, kode, nama, v if s == "D" else -v)))
    if len(isi) < 2 or len(jenis) < 2:
        return None
    return _tabel(sh, i, "Balance sheet" if dalam.get("neraca") else "Profit and loss", KEPALA_SALDO, isi, "Account balances become one journal per period.")


def gabungkan(bagian: List[Dict[str, Any]]) -> None:
    """Neraca dan Laba Rugi di file yang sama menjadi satu jurnal per tanggal. Selisihnya (laba bersih bila hanya ada Laba Rugi)
    menjadi satu baris dengan akun SELISIH, sehingga pengguna sendiri yang memilih akunnya."""
    if not bagian:
        return
    utama, *lain = bagian
    for b in lain:
        utama["rows"] += b["rows"]
        utama["split"] = "Balance sheet and profit and loss"
        b.update(module=None, reason=f"Combined with sheet {utama['sheet']}.", rows=[])
    urut: Dict[str, List[Dict[str, Any]]] = {}
    for r in utama["rows"]:
        urut.setdefault(r["cells"][1], []).append(r)
    utama["rows"] = []
    for ref, rows in urut.items():
        n = sum((Decimal(r["cells"][5] or 0) - Decimal(r["cells"][6] or 0) for r in rows), Decimal(0))
        if n:
            rows.append(dict(row=rows[-1]["row"], cells=[k._sel(c) for c in [rows[0]["cells"][0], ref, SELISIH, SELISIH, SELISIH, max(-n, Decimal(0)), max(n, Decimal(0))]]))
        utama["rows"] += rows


# ------------------------------------------------------------------ rekap harian
def rekap_harian(sh: Dict[str, Any], i: int, tgl: Optional[date]) -> Optional[Dict[str, Any]]:
    """Satu sheet satu bulan, kolom = tanggal 1..31. Nilai harian diambil dari baris total; bila tidak ada, dari jumlah semua baris."""
    rows: Baris = sh["rows"]
    bulan = periode_teks(sh["name"]) or next((t for t in (periode_teks(" ".join(r)) for _, r in rows[:6]) if t and t.day >= 28), None)
    if not bulan:
        b = k._BULAN.get(p.norm(sh["name"]).split("_")[0])
        bulan = date(tgl.year, b, 1) if b and tgl else None
    if not bulan:
        return None
    for j, (_, r) in enumerate(rows[:k.HEADER_SCAN]):
        hari = {int(float(c)): x for x, c in enumerate(r) if re.fullmatch(r"\d{1,2}(\.0)?", c.strip()) and 1 <= int(float(c)) <= 31}
        if len(hari) < 25 or 1 not in hari:
            continue
        total, jumlah, baris_total = {}, {}, None
        for no, s in rows[j + 1:]:
            nama = next((c for c in s[:hari[1]] if re.search(r"[A-Za-z]{2}", c)), "")
            nilai = {h: _angka(s[x]) or Decimal(0) for h, x in hari.items() if x < len(s)}
            if not any(nilai.values()):
                continue
            if re.search(r"\btotal\b|\bjumlah\b|pendapatan bersih|net sales|omzet|omset", nama, re.I):
                total, baris_total = nilai, nama
            elif not baris_total:
                for h, v in nilai.items():
                    jumlah[h] = jumlah.get(h, Decimal(0)) + v
        pakai = total or jumlah
        isi = []
        for h, v in sorted(pakai.items()):
            try:
                t = date(bulan.year, bulan.month, h)
            except ValueError:
                continue
            if v > 0:
                isi.append((rows[j][0], [t.isoformat(), f"SI-{t:%Y%m%d}-{p.norm(sh['name'])[:12].upper()}", "Cash Sales", f"Sales {t:%d %b %Y}", v]))
        if isi:
            return _tabel(sh, i, "Daily sales", ["Date", "Reference", "Customer", "Description", "Amount"], isi, f"One sale per day, taken from {'the row ' + baris_total if baris_total else 'the sum of all rows'}.", module="sales", report=False)
        return None
    return None


def baca_laporan(sheets: List[Dict[str, Any]], bagian: List[Dict[str, Any]], filename: str) -> List[Dict[str, Any]]:
    """Ganti bagian yang belum dikenali sebagai transaksi dengan pembacaan laporannya."""
    dari_nama = periode_teks(re.sub(r"[_]+", " ", filename))
    lama = {b["id"].split(":")[0]: b for b in bagian if ":" not in b["id"]}
    laporan: Dict[str, Dict[str, Any]] = {}
    pl = {str(i) for i, sh in enumerate(sheets) if re.search(r"laba|rugi|profit|loss|income statement|^pl$|p&l", sh["name"], re.I)}
    for i, sh in enumerate(sheets):
        b = lama.get(str(i))
        if not b or not sh["rows"] or sh["error"] or p.norm(sh["name"]) in k._RUJUKAN:
            continue
        lengkap = b["module"] and not k.kolom_kurang(b["module"], b["mapping"])
        if lengkap:
            continue
        judul = " ".join(" ".join(r) for _, r in sh["rows"][:8])
        tgl = periode_teks(judul) or periode_teks(sh["name"]) or dari_nama
        saldo = bool(re.search(r"neraca saldo|trial balance|\btb\b", f"{sh['name']} {judul}", re.I))
        hasil = buku_besar(sh, i) or rekap_harian(sh, i, tgl or dari_nama) or neraca_saldo(sh, i, tgl, saldo)
        if not hasil and (k._LAPORAN.search(p.norm(sh["name"])) or re.search(r"laba rugi|profit (and|&) loss|income statement|neraca|balance sheet|posisi keuangan|financial position", judul, re.I)):
            hasil = laporan_saldo(sh, i, tgl, bool(pl - {str(i)}))
        if hasil:
            laporan[str(i)] = hasil
    gabungkan([b for b in laporan.values() if b["split"] in ("Balance sheet", "Profit and loss")])
    hasil_akhir = [laporan.get(b["id"], b) for b in bagian]
    # Total laporan akan menggandakan transaksi yang ada di file yang sama.
    if any(b["module"] and not b.get("report") for b in hasil_akhir):
        for b in hasil_akhir:
            if b.get("report"):
                b["reason"], b["module"] = "Report totals. Left out because this file also has transactions.", None
    return hasil_akhir
