"""Sheet pendamping di buku kerja Journal Entry (hanya logika murni, tanpa database).

GL dan ADJ menjadi jurnal (je_workbook.py). Dua sheet lain dibaca untuk membantu, TIDAK PERNAH menjadi jurnal:
  COA  daftar akun -> akun yang belum ada di aplikasi bisa ditambahkan;
  TB   Trial Balance -> saldo awal (kolom "Beginning Balance") dan saldo akhir bulan untuk mencocokkan hasil upload.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, Iterable, List, Optional, Tuple

NOL = Decimal(0)
SEN = Decimal("0.01")
MAKS_BARIS, MAKS_KOLOM = 5000, 200

_NAMA = {
    "coa": re.compile(r"^(coa|chart of accounts?|daftar akun|bagan akun|kode akun|master (coa|akun))( \d{4})?$"),
    "tb": re.compile(r"^(tb|trial balance|neraca saldo|neraca percobaan)( \d{4})?$"),
}
_KODE = re.compile(r"^((no|nomor|kode|code|number) (akun|account|acct|acc|coa|perkiraan)|(akun|account|acct|acc|coa) (no|nomor|kode|code|number)|coa|kode|code|acc no)$")
_NAMA_AKUN = re.compile(r"^((nama|name) (akun|account|perkiraan)|(akun|account|perkiraan) name|akun|account|nama|name|keterangan|description)$")
_TIPE = re.compile(r"^((account|acc|akun) type|type|tipe( akun)?|jenis( akun)?|klasifikasi|classification|account classification)$")
_KATEGORI = re.compile(r"^((category|kategori)( name| nama)?( ori)?|sub ?(type|tipe|kategori)|group|kelompok|account head)$")
_KELOMPOK_PAJAK = re.compile(r"^(notes? to tax|tax (mapping|notes?)|(mapping|pos|akun) (pajak|tax)|fs (group|mapping)|mapping|lb lpk|lpk lb|lpk|pos laporan( keuangan)?)$")   # dipakai kalau sheet COA tidak punya kolom jenis
_JENIS_POLOS = {"aset": "ASSET", "asset": "ASSET", "assets": "ASSET", "aktiva": "ASSET", "harta": "ASSET", "utang": "LIABILITY", "hutang": "LIABILITY", "kewajiban": "LIABILITY", "liabilitas": "LIABILITY",
                "liability": "LIABILITY", "liabilities": "LIABILITY", "ekuitas": "EQUITY", "equity": "EQUITY", "modal": "EQUITY", "pendapatan": "REVENUE", "revenue": "REVENUE", "income": "REVENUE",
                "beban": "EXPENSE", "biaya": "EXPENSE", "expense": "EXPENSE", "expenses": "EXPENSE", "hpp": "COST OF SALES", "beban pokok penjualan": "COST OF SALES"}
_JUMLAH = re.compile(r"^(total|jumlah|sub ?total|gross|operating profit|net (profit|income|loss)|laba|rugi)\b")
_AWAL = re.compile(r"\b(beginning|opening|saldo awal|awal)\b")
_SALDO = re.compile(r"\b(balance|saldo|closing|ending)\b")
_YTD = re.compile(r"^(ytd|year to date|saldo|balance)( 31 (12|des\w*|dec\w*))? 20\d\d$")   # "YTD 2025" sebelum kolom bulan = saldo akhir tahun lalu
_AKHIR = re.compile(r"\b(saldo akhir|ending|closing)\b")
_D, _K = re.compile(r"^(debit|debet|debits|d|dr)$"), re.compile(r"^(credit|kredit|credits|k|c|cr)$")
_BULAN = [(re.compile(r"\b" + p), i) for i, p in enumerate(("jan", "feb", "mar", "apr", "(mei|may)", "jun", "jul", "(ag|aug)", "sep", "(ok|oct)", "nov", "(des|dec)"), 1)]


def norm(v: Any) -> str:
    teks = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(v or ""))   # "AccountNumber" = "Account Number"
    return " ".join(re.sub(r"[^0-9a-z]+", " ", teks.casefold()).split())


def jenis_sheet(nama: str) -> Optional[str]:
    n = norm(nama)
    return next((k for k, p in _NAMA.items() if p.match(n)), None)


def _kode(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v if v is not None else "").strip()
    return s if s and re.search(r"\d", s) and len(s) <= 50 and not re.search(r"\s{2,}|[a-z]{4}", s, re.I) else ""


def _angka(v: Any) -> Decimal:
    if v is None or isinstance(v, (bool, date)):
        return NOL
    if isinstance(v, (int, float, Decimal)):
        return Decimal(str(v)).quantize(SEN)
    s = re.sub(r"[^\d,.()-]", "", str(v))
    if not re.search(r"\d", s):
        return NOL
    minus = s.startswith("(") or "-" in s
    s = s.strip("()").replace("-", "")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif re.fullmatch(r"\d{1,3}([.,]\d{3})+", s):
        s = re.sub(r"[.,]", "", s)
    else:
        s = s.replace(",", ".")
    try:
        n = Decimal(s).quantize(SEN)
    except ArithmeticError:
        return NOL
    return -n if minus else n


def _periode(teks: str) -> Tuple[Optional[int], Optional[int]]:
    tgl = re.search(r"\b\d{1,2} (0?[1-9]|1[0-2]) (20\d\d)\b", teks)   # "Ending 31/01/2026"
    if tgl:
        return int(tgl.group(2)), int(tgl.group(1))
    th = re.search(r"\b(20\d\d)\b", teks)
    return (int(th.group(1)) if th else None), next((i for p, i in _BULAN if p.search(teks)), None)


def baca_coa(rows: List[Tuple[Any, ...]], tanpa_jenis: bool = False) -> Optional[List[Dict[str, Any]]]:
    """[{code, name, type, category}] atau None bila bukan daftar akun. Tanpa kolom jenis akun, jenisnya dibaca dari nomor akun dan
    ditandai `guessed` (lihat jenis_dari_nomor). `tanpa_jenis` = tetap dikembalikan walau jenisnya belum diketahui (diisi dari judul di TB)."""
    for i, r in enumerate(rows[:20]):
        t = [norm(c) for c in r]
        kode = next((j for j, x in enumerate(t) if _KODE.match(x)), None)
        nama = next((j for j, x in enumerate(t) if j != kode and _NAMA_AKUN.match(x)), None)
        tipe = next((j for j, x in enumerate(t) if _TIPE.match(x)), None)
        kat = next((j for j, x in enumerate(t) if _KATEGORI.match(x)), None)
        tipe = kat if tipe is None else tipe   # ekspor Jurnal.id / Accurate: hanya kategori ("Cash & Bank", "Fixed Assets")
        if None in (kode, nama):
            continue
        tebakan = tipe is None
        if tebakan:
            kat = next((j for j, x in enumerate(t) if _KELOMPOK_PAJAK.match(x)), None)
        ambil = lambda b, j: str(b[j] or "").strip() if j is not None and j < len(b) else ""
        hasil: Dict[str, Dict[str, Any]] = {}
        for b in rows[i + 1:]:
            k = _kode(b[kode]) if kode < len(b) else ""
            if k and ambil(b, nama):
                hasil.setdefault(k.lower(), dict(code=k, name=ambil(b, nama)[:255], type=ambil(b, tipe)[:60], category=ambil(b, kat)[:60]))
        if tebakan and not _jenis_dari_kolom_polos(rows[i + 1:], kode, nama, hasil) and not jenis_dari_nomor(list(hasil.values())):
            if not (tanpa_jenis and hasil):
                continue
            for a in hasil.values():
                a.update(classification=None, guessed=True)
        return list(hasil.values()) or None
    return _coa_tanpa_judul(rows)


def _coa_tanpa_judul(rows: List[Tuple[Any, ...]]) -> Optional[List[Dict[str, Any]]]:
    """Daftar akun tanpa baris judul kolom: kolom pertama yang isinya nomor akun, namanya di kolom sebelahnya. Jenisnya dari nomor akun."""
    for j in range(4):
        hasil: Dict[str, Dict[str, Any]] = {}
        for b in rows:
            k, nama = _kode(b[j]) if j < len(b) else "", b[j + 1] if j + 1 < len(b) else None
            if k and re.fullmatch(r"[\d.\-]{4,}", k) and isinstance(nama, str) and nama.strip():
                hasil.setdefault(k.lower(), dict(code=k, name=" ".join(nama.split())[:255], type="", category=""))
        if len(hasil) >= 20 and jenis_dari_nomor(list(hasil.values())):
            return list(hasil.values())
    return None


def _jenis_dari_kolom_polos(rows: List[Tuple[Any, ...]], kode: int, nama: int, akun: Dict[str, Dict[str, Any]]) -> bool:
    """Kolom jenis akun yang judulnya kosong atau tidak dikenal, tetapi isinya hanya ASET / UTANG / EKUITAS / PENDAPATAN / BEBAN.
    Pendapatan dan beban dirinci lagi dari kelompok dan namanya (bunga, lain-lain, pajak penghasilan)."""
    baris = {_kode(b[kode]).lower(): b for b in reversed(rows) if kode < len(b) and _kode(b[kode]).lower() in akun}
    lebar = max(map(len, baris.values()), default=0)
    for j in range(lebar):
        if j in (kode, nama):
            continue
        isi = {k: _JENIS_POLOS.get(norm(b[j])) for k, b in baris.items() if j < len(b)}
        if sum(v is not None for v in isi.values()) < 0.9 * len(akun) or not {"ASSET", "LIABILITY", "EQUITY"} <= set(isi.values()):
            continue
        for k, a in akun.items():
            klas, teks = isi.get(k), f"{norm(a['category'])} {norm(a['name'])}"
            if klas == "REVENUE" and re.search(r"\bbunga\b|\binterest\b|giro|lain|\bother\b|dividen|kurs", teks):
                klas = "OTHER INCOME"
            elif klas == "EXPENSE":
                klas = ("INCOME TAX" if re.search(r"pajak penghasilan|income tax|pajak tangguhan|deferred tax", teks) else "COST OF SALES" if re.search(r"pokok|cost of (sales|goods|revenue)|\bhpp\b", teks)
                        else "OTHER EXPENSE" if re.search(r"\bbunga\b|\binterest\b|\bkurs\b|non operasional|non operating", teks) else klas)
            a.update(classification=klas, type=str(baris[k][j]).strip() if klas else "")
        return True
    return False


_NOMOR = {"1": "ASSET", "2": "LIABILITY", "3": "EQUITY", "4": "REVENUE", "5": "COST OF SALES", "6": "EXPENSE", "7": "OTHER INCOME", "8": "OTHER EXPENSE", "9": "OTHER EXPENSE"}
_NAMA_MODAL = re.compile(r"\b(modal|equity|ekuitas|laba|saham|di?e?viden|prive)\b")
_NAMA_BEBAN = re.compile(r"\b(expenses?|charges?|beban|biaya|loss|rugi|kerugian)\b")
_NAMA_HASIL = re.compile(r"\b(income|revenue|pendapatan|penghasilan|gain|laba)\b")


def jenis_dari_nomor(akun: List[Dict[str, Any]]) -> bool:
    """Isi `classification` dari angka pertama nomor akun (1 aset, 2 utang, 3 modal, 4 pendapatan, 5 beban pokok, 6 beban, 7-9 lain-lain).
    False kalau nomornya tidak mengikuti susunan itu: aset, utang, modal, dan pendapatan harus ada semua."""
    angka = [next((c for c in a["code"] if c.isdigit()), "") for a in akun]
    # Tanpa kelompok 3: modal dan laba ditulis di antara nomor 2 (mis. 240001 Laba Tahun Lalu).
    modal_di_2 = "3" not in angka and any(x == "2" and _NAMA_MODAL.search(norm(a["name"])) for a, x in zip(akun, angka))
    if not ({"1", "2", "4"} if modal_di_2 else {"1", "2", "3", "4"}) <= set(angka) or sum(x in _NOMOR for x in angka) < 0.9 * len(angka):
        return False
    tanpa_6 = "6" not in angka
    for a, x in zip(akun, angka):
        klas, nama = _NOMOR.get(x), norm(a["name"])
        if modal_di_2:
            if x == "2" and _NAMA_MODAL.search(nama) and not re.search(r"\b(hutang|utang|pinjaman|piutang)\b", nama):
                klas = "EQUITY"
            elif x == "4" and re.search(r"\bbunga\b|\bgiro\b|di?e?viden|\bkurs\b|\blain\b", nama):
                klas = "OTHER INCOME"
            elif x == "5" and tanpa_6 and not re.search(r"pokok|\bhpp\b", nama):
                klas = "OTHER EXPENSE" if re.search(r"\bbunga\b|\bkurs\b", nama) else "INCOME TAX" if re.search(r"pajak penghasilan", nama) else "EXPENSE"
        if x in "789" and klas:   # susunan 7-9 berbeda antar perusahaan: namanya lebih dipercaya
            klas = "OTHER EXPENSE" if _NAMA_BEBAN.search(nama) else "OTHER INCOME" if _NAMA_HASIL.search(nama) else klas
        a.update(classification=klas, guessed=True)
    return True


_JUDUL_TB = (("ASSET", r"(aset|asset|assets|aktiva|harta)\b"), ("LIABILITY", r"(liabilitas|liabilit(y|ies)|kewajiban|utang|hutang)\b"), ("EQUITY", r"(ekuitas|equity|modal)\b"),
             ("COST OF SALES", r"(beban|biaya|harga) pokok|cost of (sales|goods|revenue)|hpp\b"), ("OTHER INCOME", r"(pendapatan|penghasilan) (lain|di ?luar|non)|other (income|revenue)|non operating income"),
             ("OTHER EXPENSE", r"(beban|biaya) (lain|di ?luar|non)|other expenses?|non operating expense"), ("REVENUE", r"(pendapatan|penjualan|revenues?|sales|income)\b"), ("EXPENSE", r"(beban|biaya|expenses?|operating expenses?)\b"))
_GABUNG = re.compile(r"\b(dan|and)\b.*\b(ekuitas|equity|modal)\b")


def judul_kelompok(teks: str) -> Optional[str]:
    """Jenis akun dari judul kelompok di TB: "ASET LANCAR", "LIABILITAS", "BEBAN OPERASIONAL". "LIABILITAS DAN EKUITAS" bukan satu jenis."""
    n = norm(teks)
    return None if not n or len(n) > 45 or _JUMLAH.match(n) or _GABUNG.search(n) else next((k for k, p in _JUDUL_TB if re.match(p, n)), None)


def jenis_dari_judul_tb(akun: List[Dict[str, Any]], tb: Optional[Dict[str, Any]]) -> bool:
    """Isi `classification` dari judul kelompok di sheet TB. Pendapatan dan beban dirinci lagi dari nama akunnya. False kalau TB-nya tidak
    berjudul lengkap atau sebagian besar akun tidak ada di situ."""
    judul = {r["code"].lower(): r["heading"] for r in (tb or {}).get("rows", []) if r.get("heading")}
    isi = {a["code"].lower(): judul_kelompok(judul.get(a["code"].lower(), "")) for a in akun}
    if sum(v is not None for v in isi.values()) < 0.9 * len(akun) or not {"ASSET", "LIABILITY", "EQUITY", "REVENUE", "EXPENSE"} <= set(isi.values()):
        return False
    for a in akun:
        klas, n = isi[a["code"].lower()], norm(a["name"])
        if klas == "REVENUE" and (re.search(r"\bbunga\b|\binterest\b|\bgiro\b|dividen|\bkurs\b", n) or re.fullmatch(r"(pendapatan|penghasilan) (lain( lain)?|lainnya)|other income", n)):
            klas = "OTHER INCOME"
        elif klas == "EXPENSE":
            klas = ("INCOME TAX" if re.search(r"pajak penghasilan|income tax|pajak tangguhan|deferred tax", n) else "OTHER EXPENSE" if re.search(r"\bbunga\b|\binterest\b|\bkurs\b|penghapusan aktiva|loss on disposal", n)
                    or re.fullmatch(r"(biaya|beban) (lain( lain)?|lainnya)|other expenses?", n) else klas)
        a.update(classification=klas, guessed=True, category=a["category"] or (judul[a["code"].lower()] if kepala(klas, judul[a["code"].lower()]) in ("NON-CURRENT ASSET", "NON-CURRENT LIABILITY") else ""))
    return True


def sesuaikan_dengan_tb(akun: List[Dict[str, Any]], tb: Optional[Dict[str, Any]]) -> None:
    """Akun yang di TB ditulis di antara pendapatan / beban lain-lain ikut kelompok itu, walau nomornya 4-6. Hanya untuk jenis tebakan."""
    peta = {a["code"].lower(): a for a in akun if a.get("guessed")}
    kelompok: Dict[int, List[Dict[str, Any]]] = {}
    for r in (tb or {}).get("rows", []):
        if r["code"].lower() in peta:
            kelompok.setdefault(r.get("block", 0), []).append(peta[r["code"].lower()])
    for isi in kelompok.values():
        lain = sum(a["classification"] in ("OTHER INCOME", "OTHER EXPENSE") for a in isi)
        if lain * 2 > len(isi):
            for a in isi:
                a["classification"] = {"REVENUE": "OTHER INCOME", "COST OF SALES": "OTHER EXPENSE", "EXPENSE": "OTHER EXPENSE"}.get(a["classification"], a["classification"])


def baca_tb(rows: List[Tuple[Any, ...]]) -> Optional[Dict[str, Any]]:
    """{opening_label, opening_year, first_month, months: ["2026-01", ...], rows: [{code, name, opening, closing: [..]}]}.
    Nilai dibaca apa adanya (tandanya diartikan oleh `arah`). Satu bulan dengan dua kolom saldo ("Balance" lalu "Balance after
    adjustment") memakai yang paling kanan, yaitu sesudah penyesuaian. Kolom ganda Debit / Kredit menjadi debit - kredit."""
    for i, r in enumerate(rows[:20]):
        t = [norm(c) for c in r]
        kode = next((j for j, x in enumerate(t) if _KODE.match(x)), None)
        if kode is None or not any(_SALDO.search(x) for x in t):
            continue
        # Judul bulan di atas judul kolom ("NOVEMBER 2026" lalu Debit | Credit | Ending) lebih dipercaya daripada tanggal di judul kolomnya.
        atas: List[Tuple[Optional[int], Optional[int], int]] = []   # (tahun, bulan, kolom tempat judulnya ditulis)
        for a in rows[max(0, i - 2):i]:
            p = [(c.year, c.month) if isinstance(c, (date, datetime)) else _periode(norm(c)) if isinstance(c, str) and len(norm(c)) <= 25 else (None, None) for c in a]
            if sum(bool(th and bl) for th, bl in p) >= 2:
                kini: Tuple[Optional[int], Optional[int], int] = (None, None, -1)
                atas = [kini := (*x, j) if x[0] and x[1] else kini for j, x in enumerate(p)]
        nama = next((j for j, x in enumerate(t) if j != kode and _NAMA_AKUN.match(x)), None)
        bawah = [norm(c) for c in (rows[i + 1] if i + 1 < len(rows) else ())]
        bawah += [""] * (len(t) - len(bawah))
        pasangan = any(_D.match(x) for x in bawah)

        def kolom(j: int) -> Tuple[int, Optional[int]]:
            return (j, j + 1) if pasangan and j + 1 < len(t) and not t[j + 1] and _D.match(bawah[j]) and _K.match(bawah[j + 1]) else (j, None)

        def nilai(b: Tuple[Any, ...], k: Tuple[int, Optional[int]]) -> Decimal:
            ambil = lambda j: _angka(b[j]) if j is not None and j < len(b) else NOL
            return ambil(k[0]) - ambil(k[1])

        awal: List[Tuple[int, str]] = []
        judul_bulan: List[Tuple[int, int, int]] = []
        bulan: Dict[Tuple[int, int], int] = {}
        akhir: Optional[int] = None
        tahun_jalan, kelompok = None, None
        for j, x in enumerate(t):
            if not _SALDO.search(x) and not _YTD.match(x):
                continue
            th, bl = _periode(x)
            if j < len(atas) and atas[j][1]:
                # Kolom di bawah satu judul = satu bulan. Judul berikutnya = bulan berikutnya, walau salah satu tulisannya keliru
                # ("SEPTEMBER 2026" di atas kolom 31/08/2026 sesudah Juli = Agustus).
                a_th, a_bl, a_j = atas[j]
                if a_j == kelompok:
                    th, bl = judul_bulan[-1][:2]
                else:
                    lalu = judul_bulan[-1][1] if judul_bulan else None
                    th, bl = next((p for p in ((a_th, a_bl), (th, bl)) if p[1] and (lalu is None or p[1] == lalu % 12 + 1)), (a_th, a_bl))
                    kelompok = a_j
            if _AWAL.search(x) or _YTD.match(x) and not bl:
                if not judul_bulan:
                    awal.append((j, x))
            elif bl:
                tahun_jalan = th or tahun_jalan
                if tahun_jalan:
                    judul_bulan.append((tahun_jalan, bl, j))
            elif _AKHIR.search(x):
                akhir = j
        # Satu dua judul bulan salah ketik tahunnya ("JULI 2024" di tengah 2026): ikut tahun yang terbanyak.
        umum = max({a for a, _, _ in judul_bulan}, key=lambda a: sum(x[0] == a for x in judul_bulan), default=None)
        benar = {b for a, b, _ in judul_bulan if a == umum}
        for a, b, j in judul_bulan:
            bulan[(umum if b not in benar else a, b)] = j
        if not awal and not bulan and akhir is None:
            continue
        urut = sorted(bulan)
        k_awal = kolom(awal[-1][0]) if awal else None
        k_bulan = [kolom(bulan[p]) for p in urut] or ([kolom(akhir)] if akhir is not None else [])
        hasil: Dict[str, Dict[str, Any]] = {}
        judul = ""
        blok = 0   # naik di setiap baris jumlah; akun di antara dua baris jumlah = satu kelompok
        for b in rows[i + 1:]:
            k = _kode(b[kode]) if kode < len(b) else ""
            if not k:
                blok += any(isinstance(x, str) and _JUMLAH.match(norm(x)) for x in b[:8])
                teks = [x for x in b if x not in (None, "")]
                if teks and len({norm(x) for x in teks}) == 1 and isinstance(teks[0], str) and judul_kelompok(teks[0]):
                    judul = " ".join(teks[0].split())[:60]
                continue
            if k.lower() in hasil:
                continue
            hasil[k.lower()] = dict(code=k, block=blok, heading=judul, name=str(b[nama] or "").strip()[:255] if nama is not None and nama < len(b) else "",
                                    opening=float(nilai(b, k_awal)) if k_awal else None, closing=[float(nilai(b, x)) for x in k_bulan])
        if not hasil:
            return None
        return dict(opening_label=str(r[awal[-1][0]]).strip() if awal else None, opening_year=_periode(awal[-1][1])[0] if awal else None,
                    first_month=f"{urut[0][0]}-{urut[0][1]:02d}" if urut else None, months=[f"{a}-{b:02d}" for a, b in urut], rows=list(hasil.values()))
    return None


def baca(raw: bytes) -> Dict[str, Any]:
    """{"coa": {sheet, accounts} | None, "tb": {sheet, ...} | None} dari satu .xlsx. Sheet tersembunyi tidak dibaca."""
    from openpyxl import load_workbook
    hasil: Dict[str, Any] = {"coa": None, "tb": None}
    b = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
    try:
        for ws in b.worksheets:
            j = jenis_sheet(ws.title)
            if j is None or hasil[j] or ws.sheet_state != "visible":
                continue
            ws.reset_dimensions()
            rows = [tuple(r[:MAKS_KOLOM]) for _, r in zip(range(MAKS_BARIS), ws.iter_rows(values_only=True))]
            isi = baca_coa(rows, tanpa_jenis=True) if j == "coa" else baca_tb(rows)
            if isi:
                hasil[j] = {"sheet": ws.title, "accounts": isi} if j == "coa" else {"sheet": ws.title, **isi}
    finally:
        b.close()
    if hasil["coa"] and any("classification" in a and a["classification"] is None for a in hasil["coa"]["accounts"]) and not any(a.get("classification") or a.get("type") for a in hasil["coa"]["accounts"]) \
            and not jenis_dari_judul_tb(hasil["coa"]["accounts"], hasil["tb"]):
        hasil["coa"] = None   # jenis akunnya tidak bisa diketahui dari file ini
    elif hasil["coa"]:
        sesuaikan_dengan_tb(hasil["coa"]["accounts"], hasil["tb"])
    return hasil


# ------------------------------------------------------------------ akun baru dari COA
_KLAS = (("income tax", "INCOME TAX"), ("accumulated depreciation", "ASSET"), ("akumulasi", "ASSET"), ("depreciation amortization", "ASSET"), ("other income", "OTHER INCOME"), ("other revenue", "OTHER INCOME"), ("other expense", "OTHER EXPENSE"),
         ("asset", "ASSET"), ("aset", "ASSET"), ("aktiva", "ASSET"), ("liabilit", "LIABILITY"), ("kewajiban", "LIABILITY"), ("utang", "LIABILITY"), ("hutang", "LIABILITY"),
         ("equity", "EQUITY"), ("share capital", "EQUITY"), ("retained earning", "EQUITY"), ("period earning", "EQUITY"), ("comprehensive", "EQUITY"), ("laba ditahan", "EQUITY"), ("ekuitas", "EQUITY"), ("modal", "EQUITY"), ("cost", "COST OF SALES"), ("cogs", "COST OF SALES"), ("hpp", "COST OF SALES"), ("beban pokok", "COST OF SALES"),
         ("revenue", "REVENUE"), ("income", "REVENUE"), ("pendapatan", "REVENUE"), ("sales", "REVENUE"), ("expense", "EXPENSE"), ("cash", "ASSET"), ("bank", "ASSET"), ("kas", "ASSET"), ("receivable", "ASSET"), ("piutang", "ASSET"), ("inventor", "ASSET"), ("persediaan", "ASSET"),
         ("payable", "LIABILITY"), ("credit card", "LIABILITY"), ("kartu kredit", "LIABILITY"), ("beban", "EXPENSE"), ("biaya", "EXPENSE"))


def klasifikasi(tipe: str) -> Optional[str]:
    t = norm(tipe)
    return next((k for p, k in _KLAS if p in t), None)


def kepala(klas: str, kategori: str) -> Optional[str]:
    k = norm(kategori)
    if klas == "ASSET":
        return "NON-CURRENT ASSET" if re.search(r"fixed|non ?current|tetap|tidak lancar|long term|jangka panjang|accum|akumulasi|depre|penyusutan|tangguhan|deferred", k) else "CURRENT ASSET"
    if klas == "LIABILITY":
        return "NON-CURRENT LIABILITY" if re.search(r"non ?current|long|jangka panjang", k) else "CURRENT LIABILITY"
    return "EQUITY" if klas == "EQUITY" else None


# ------------------------------------------------------------------ saldo awal
NERACA = ("ASSET", "LIABILITY", "EQUITY")
_DEBIT = ("ASSET", "COST OF SALES", "EXPENSE", "OTHER EXPENSE", "INCOME TAX")


def debit_positif(rows: Iterable[Dict[str, Any]], klas: Dict[str, str], ambil) -> bool:
    """True bila SEMUA akun ditulis debit positif (utang bernilai minus). False = tiap akun positif di sisi normalnya."""
    aset = kewajiban = NOL
    for r in rows:
        k, n = klas.get(r["code"].lower()), Decimal(str(ambil(r) or 0))
        if k == "ASSET":
            aset += n
        elif k in ("LIABILITY", "EQUITY"):
            kewajiban += n
    return abs(aset + kewajiban) < abs(aset - kewajiban)


def ke_debit(nilai: Any, klas: str, semua_debit: bool) -> Decimal:
    n = Decimal(str(nilai or 0)).quantize(SEN)
    return n if semua_debit or klas in _DEBIT else -n


def saldo_awal(tb: Dict[str, Any], akun: Dict[str, Dict[str, Any]], laba_berjalan: Iterable[str], laba_ditahan: Optional[str]) -> Dict[str, Any]:
    """Saldo awal siap posting dari kolom Beginning Balance: {lines: [{acc_no, name, net}], moved, difference, unknown}.
    `akun` = kode (huruf kecil) -> {acc_no, name, klas}. net > 0 = debit. Laba tahun berjalan dipindah ke laba ditahan, karena tahun
    bukunya sudah lewat. Kalau neracanya baru seimbang sesudah laba rugi ikut dihitung, laba rugi itu juga dipindah."""
    rows = [r for r in tb["rows"] if r.get("opening")]
    klas = {r["code"].lower(): akun[r["code"].lower()]["klas"] for r in rows if r["code"].lower() in akun}
    unknown = [dict(code=r["code"], name=r["name"], amount=r["opening"]) for r in rows if r["code"].lower() not in klas]
    semua_debit = debit_positif(rows, klas, lambda r: r["opening"])
    net: Dict[str, Decimal] = {}
    nama: Dict[str, str] = {}
    pindah = laba_rugi = NOL
    berjalan = {laba_berjalan} if isinstance(laba_berjalan, str) else set(laba_berjalan or ())
    for r in rows:
        a = akun.get(r["code"].lower())
        if a is None:
            continue
        n = ke_debit(r["opening"], a["klas"], semua_debit)
        if a["klas"] not in NERACA:
            laba_rugi += n
        elif a["acc_no"] in berjalan:
            pindah += n
        else:
            net[a["acc_no"]] = net.get(a["acc_no"], NOL) + n
            nama[a["acc_no"]] = a["name"]
    selisih = sum(net.values(), NOL) + pindah
    if abs(selisih) >= 1 and abs(selisih + laba_rugi) < 1:
        pindah, selisih = pindah + laba_rugi, selisih + laba_rugi
    if laba_ditahan and (pindah or selisih and abs(selisih) < 1):
        net[laba_ditahan] = net.get(laba_ditahan, NOL) + pindah - (selisih if abs(selisih) < 1 else NOL)   # pecahan rupiah hasil pembulatan file
        nama.setdefault(laba_ditahan, next((a["name"] for a in akun.values() if a["acc_no"] == laba_ditahan), ""))
        selisih = NOL if abs(selisih) < 1 else selisih
    return dict(lines=[dict(acc_no=k, name=nama[k], net=float(v)) for k, v in sorted(net.items()) if v], moved=float(-pindah),
                needs_retained=bool(pindah) and not laba_ditahan, difference=float(selisih), unknown=unknown)


# ------------------------------------------------------------------ cocokkan hasil upload dengan TB
def cocokkan_saldo(tb: Dict[str, Any], sampai: date, akun: Dict[str, Dict[str, Any]], saldo: Dict[str, Decimal], abaikan: Iterable[str] = ()) -> Optional[Dict[str, Any]]:
    """Saldo tiap akun di TB vs aplikasi pada akhir bulan `sampai`. `saldo` = acc_no -> debit - kredit (akun laba rugi: tahun berjalan)."""
    bulan = tb.get("months") or []
    kunci = f"{sampai.year}-{sampai.month:02d}"
    if bulan and kunci not in bulan:
        return None
    i = bulan.index(kunci) if bulan else 0
    if not any(len(r["closing"]) > i for r in tb["rows"]):
        return None
    tahun_ini = [j for j, b in enumerate(bulan) if b[:4] == kunci[:4] and j <= i] or [i]
    kenal = {r["code"].lower() for r in tb["rows"]} & set(akun)
    semua_debit = debit_positif(tb["rows"], {k: akun[k]["klas"] for k in kenal}, lambda r: r["closing"][i])
    buang = set(abaikan)
    # Laba tahun lalu yang di file tetap di akun laba berjalan (aplikasi memindahkannya ke laba ditahan saat saldo awal): bukan selisih.
    laba_lalu = sum((ke_debit(r.get("opening"), "EQUITY", semua_debit) for r in tb["rows"] if (akun.get(r["code"].lower()) or {}).get("acc_no") in buang), NOL)

    def bandingkan(jumlah_bulan: bool) -> Tuple[int, List[Dict[str, Any]]]:
        di_file: Dict[str, List[Any]] = {}
        for r in tb["rows"]:
            a = akun.get(r["code"].lower())
            if a is None and any(r["closing"][j] for j in tahun_ini):
                di_file.setdefault(r["code"], [r["code"], r["name"], "", NOL])[3] += Decimal(str(r["closing"][i])).quantize(SEN)
            if a is None or a["acc_no"] in buang:
                continue
            mentah = sum(Decimal(str(r["closing"][j])) for j in tahun_ini) if jumlah_bulan and a["klas"] not in NERACA else r["closing"][i]
            x = di_file.setdefault(a["acc_no"], [r["code"], a["name"], a["klas"], NOL])
            x[3] += ke_debit(mentah, a["klas"], semua_debit)
        for acc, n in saldo.items():
            if acc not in di_file and acc not in buang and abs(n) >= 1:
                a = next((v for v in akun.values() if v["acc_no"] == acc), None)
                di_file[acc] = [acc, a["name"] if a else "", a["klas"] if a else "", NOL]
        beda, sama = [], 0
        for acc, (kode, nama, klas, n) in di_file.items():
            app = Decimal(str(saldo.get(acc, 0))).quantize(SEN)
            if abs(n - app) < 1 or klas == "ASSET" and not semua_debit and app < 0 and abs(n + app) < 1:   # akumulasi penyusutan boleh ditulis positif
                sama += bool(n or app)
                continue
            if klas == "EQUITY" and laba_lalu and abs(app - n - laba_lalu) < 1:
                sama += 1
                continue
            t = 1 if klas in _DEBIT or not klas else -1   # ditampilkan positif di sisi normal akunnya
            beda.append(dict(code=kode, name=nama, file=float(n * t), app=float(app * t), difference=float((app - n) * t)))
        return sama, sorted(beda, key=lambda x: -abs(x["difference"]))

    # Akun laba rugi di TB bisa per bulan atau kumulatif; dipakai cara baca yang paling banyak cocok.
    hasil = bandingkan(True)
    if len(tahun_ini) > 1:
        lain = bandingkan(False)
        hasil = lain if len(lain[1]) < len(hasil[1]) else hasil
    return dict(period=kunci, matched=hasil[0], differences=hasil[1])
