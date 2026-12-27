"""
modules/financial_statements/ringkasan_core.py
================================================
Ringkasan bulanan untuk Overview, Financial Analytics, Budget & Forecast, Liabilities, dan Equity -- dihitung
dari `mapped.Buku`, objek yang SAMA dengan keenam halaman Financial Statements. Jadi angka di halaman-halaman itu
tidak bisa berbeda dari laporan resminya. Murni Python tanpa DB (router: ringkasan_v1.py).

Bentuk hasil mengikuti kontrak lama yang sudah dibaca frontend (`laporan-bulanan` & `kpi-bento`):
    trial_balance_bulanan[kode] = {nama_akun, kategori, sub_kategori, kata_kunci, ember, per_bulan[12]}
    laba_rugi_bulanan, balance_sheet_bulanan, arus_kas_bulanan, meta

Aturan:
    - `total_pendapatan` = seksi Revenue saja, sama dengan baris Revenue di Profit & Loss. Other income masuk
      kelompok "BEBAN" dengan ember "lain" bernilai NEGATIF (mengurangi beban bersih), sehingga
      pendapatan - total beban = Net Profit di Profit & Loss.
    - Laba tahun-tahun lalu yang belum dijurnal ke ekuitas ditambahkan sebagai baris ekuitas hitungan
      (KODE_LABA_LALU), supaya aset = liabilitas + ekuitas + laba berjalan.
    - Bulan sesudah aktivitas terakhir (atau sesudah hari ini) diisi 0; frontend memakai itu untuk menentukan
      "bulan terakhir yang ada datanya".
    - `kata_kunci` adalah teks baku hasil mapping. Frontend mengelompokkan akun dari teks ini, bukan dari nama
      akun klien.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from . import mapped

KODE_LABA_LALU = "RE-PRIOR"
_r = mapped._r

_KATEGORI = {
    "current_assets": "ASET", "non_current_assets": "ASET",
    "current_liabilities": "LIABILITAS", "non_current_liabilities": "LIABILITAS",
    "equity": "EKUITAS", "revenue": "PENDAPATAN",
}
_KATA_KUNCI_PERAN = {
    "cash": "lancar kas", "receivable": "lancar piutang usaha", "inventory": "lancar persediaan",
    "payable": "hutang usaha", "tax_payable": "hutang pajak", "accrued": "akrual",
}
_KATA_KUNCI_EMBER = {
    "cogs": "cogs", "da": "depreciation", "interest": "interest expense", "tax": "income tax",
    "opex": "operating", "lain": "other net",
}
_KATA_KUNCI_EKUITAS = {
    "share_capital": "modal disetor", "additional_paid_in_capital": "paid-in capital",
    "retained_earnings": "saldo laba", "current_year_earnings": "saldo laba",
    "owner_drawings": "dividen", "oci": "komprehensif lain",
}


def ember_beban(info: Dict[str, Any]) -> Optional[str]:
    """Kelompok beban untuk EBITDA/EBIT; None untuk akun pendapatan usaha & akun neraca."""
    seksi = info["section"]
    if seksi == "cost_of_sales":
        return "cogs"
    if seksi == "income_tax":
        return "tax"
    if seksi == "other_income":
        return "lain"
    if seksi in ("operating_expenses", "other_expense"):
        peran = mapped.peran_akun(info)
        if peran in ("da", "interest"):
            return peran
        return "opex" if seksi == "operating_expenses" else "lain"
    return None


_PERAN_KONTROL = {"ar": "receivable", "ap": "payable", "inventory": "inventory"}


def _peran_neraca(kode: str, info: Dict[str, Any], kontrol: Optional[Dict[str, str]]) -> Optional[str]:
    """Peran akun neraca. `kontrol` {kode: ar|ap|inventory|...} = pilihan di Settings > Control Accounts; kalau ada, piutang, utang,
    dan persediaan mengikuti pilihan itu supaya sama dengan halaman AR, AP, dan Inventory, bukan ditebak dari nama akun."""
    peran = mapped.peran_akun(info)
    if kontrol is None or peran == "cash":
        return peran
    return _PERAN_KONTROL.get(kontrol.get(kode, "")) or (None if peran in _PERAN_KONTROL.values() else peran)


def _kata_kunci(info: Dict[str, Any], kode: str = "", kontrol: Optional[Dict[str, str]] = None) -> str:
    seksi = info["section"]
    if seksi == "equity":
        return _KATA_KUNCI_EKUITAS.get(info.get("equity_component") or "", "ekuitas lainnya")
    if seksi == "non_current_assets":
        return "tidak lancar"
    if seksi in ("current_assets", "current_liabilities", "non_current_liabilities"):
        peran = _peran_neraca(kode, info, kontrol)
        if seksi == "current_assets":
            return _KATA_KUNCI_PERAN.get(peran or "", "lancar") if peran in ("cash", "receivable", "inventory") else "lancar"
        panjang = seksi == "non_current_liabilities"
        if peran == "lease":
            return "sewa jangka panjang" if panjang else "sewa"
        if peran == "borrowing":
            return "pinjaman jangka panjang" if panjang else "pinjaman jangka pendek"
        if panjang:
            return "tidak lancar"
        return _KATA_KUNCI_PERAN[peran] if peran in ("payable", "tax_payable", "accrued") else "kewajiban lancar lainnya"
    return _KATA_KUNCI_EMBER.get(ember_beban(info) or "", "pendapatan usaha")


def _akhir(tahun: int, bulan: int) -> date:
    return date(tahun, bulan, calendar.monthrange(tahun, bulan)[1])


def bulan_terakhir(buku: mapped.Buku, tahun: int, hari_ini: date) -> int:
    """Bulan terakhir yang ditampilkan (0 = tahun ini tidak punya apa pun untuk ditampilkan)."""
    batas = 12 if tahun < hari_ini.year else hari_ini.month if tahun == hari_ini.year else 0
    if not batas:
        return 0
    awal, akhir = date(tahun, 1, 1), _akhir(tahun, batas)
    aktif = buku.bulan_terakhir_berjurnal(awal, akhir)
    if aktif:
        return aktif.month
    # Awal tahun berjalan tanpa transaksi: posisi keuangan tahun lalu tetap ditampilkan.
    if tahun == hari_ini.year and buku.awal_pembukuan and buku.awal_pembukuan < awal:
        return batas
    return 0


def _arus_kas(buku: mapped.Buku, tahun: int, n: int) -> Dict[str, Any]:
    """Arus kas metode langsung per bulan; penggolongan akun lawan sama dengan halaman Cash Flow."""
    kas = [k for k, i in buku.akun("BS") if i["cash_flow_category"] == "CASH"]
    awal, akhir = date(tahun, 1, 1), _akhir(tahun, n) if n else None
    nama_akt = {"operating": "operasi", "investing": "investasi", "financing": "pendanaan"}
    rincian: List[Dict[str, List[Dict[str, Any]]]] = [{"operasi": [], "investasi": [], "pendanaan": []} for _ in range(12)]
    total = [{"operasi": 0.0, "investasi": 0.0, "pendanaan": 0.0} for _ in range(12)]
    if akhir:
        himpunan_kas = set(kas)
        for baris in buku.jurnal_arus(awal, akhir, himpunan_kas).values():
            if abs(sum(v for k, _, _, v in baris if k in himpunan_kas)) < 0.005:
                continue
            for kode, tgl, keterangan, v in baris:
                efek = -v
                if kode in himpunan_kas or abs(efek) < 0.005:
                    continue
                akt = nama_akt[mapped._baris_langsung(buku.peta[kode])[0]]
                i = tgl.month - 1
                total[i][akt] += efek
                rincian[i][akt].append({
                    "tanggal": tgl.isoformat(), "keterangan": keterangan,
                    "arah": "masuk" if efek > 0 else "keluar", "nominal": _r(abs(efek)), "akun_lawan": kode,
                })
    per_bulan = []
    for i in range(12):
        if i < n:
            buka = sum(buku.saldo_awal_arus(k, date(tahun, i + 1, 1), _akhir(tahun, i + 1)) for k in kas)
            tutup = sum(buku.saldo(k, _akhir(tahun, i + 1)) for k in kas)
        else:
            buka = tutup = 0.0
        per_bulan.append({
            "bulan": i + 1, "begin_cash": _r(buka), "operating_cf": _r(total[i]["operasi"]),
            "investing_cf": _r(total[i]["investasi"]), "financing_cf": _r(total[i]["pendanaan"]),
            "net_change": _r(tutup - buka), "end_cash": _r(tutup), "rincian": rincian[i],
        })
    return {"saldo_kas_awal_tahun": per_bulan[0]["begin_cash"], "per_bulan": per_bulan, "cash_accounts_mapped": bool(kas)}


def susun_laporan_bulanan(buku: mapped.Buku, tahun: int, hari_ini: Optional[date] = None, kontrol: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    n = bulan_terakhir(buku, tahun, hari_ini or date.today())
    ujung = [_akhir(tahun, b) for b in range(1, 13)]
    sisa = [0.0] * (12 - n)

    tb: Dict[str, Dict[str, Any]] = {}
    pendapatan, beban = [0.0] * n, [0.0] * n
    aset, liab, ekuitas = [0.0] * n, [0.0] * n, [0.0] * n
    for kode, info in buku.akun():
        pl = info["jenis"] == "PL"
        ember = ember_beban(info) if pl else None
        nilai = []
        for i in range(n):
            v = buku.mutasi(kode, buku.awal_pnl(ujung[i]), ujung[i]) if pl else buku.saldo(kode, ujung[i])
            v = mapped.tampil(info, v)
            nilai.append(-v if info["section"] == "other_income" else v)
        if mapped._nol(*nilai):
            continue
        kategori = _KATEGORI.get(info["section"], "BEBAN")
        tujuan = {"ASET": aset, "LIABILITAS": liab, "EKUITAS": ekuitas, "PENDAPATAN": pendapatan, "BEBAN": beban}[kategori]
        for i, v in enumerate(nilai):
            tujuan[i] += v
        tb[kode] = {
            # "Other" berarti akunnya tidak punya sub di COA; None membuat halaman memakai nama akunnya.
            "nama_akun": info["name"], "kategori": kategori, "sub_kategori": None if info["line"] == "Other" else info["line"],
            "kata_kunci": _kata_kunci(info, kode, kontrol), "ember": ember, "per_bulan": [_r(v) for v in nilai] + sisa,
        }

    laba_lalu = [buku.laba_tahun_lalu(ujung[i]) for i in range(n)]
    if not mapped._nol(*laba_lalu):
        tb[KODE_LABA_LALU] = {
            "nama_akun": "Accumulated prior years' profit/(loss)", "kategori": "EKUITAS", "sub_kategori": "Retained Earnings",
            "kata_kunci": "saldo laba", "ember": None, "per_bulan": [_r(v) for v in laba_lalu] + sisa,
        }
        ekuitas = [e + l for e, l in zip(ekuitas, laba_lalu)]

    laba = [p - b for p, b in zip(pendapatan, beban)]
    per_bln = lambda v: [_r(x - (v[i - 1] if i else 0.0)) for i, x in enumerate(v)] + sisa  # noqa: E731
    ytd = lambda v: [_r(x) for x in v] + sisa  # noqa: E731
    total_ekuitas = [e + l for e, l in zip(ekuitas, laba)]
    seimbang = [abs(a - l - e) < 1 for a, l, e in zip(aset, liab, total_ekuitas)]
    arus = _arus_kas(buku, tahun, n)

    peringatan = []
    if n and not all(seimbang):
        peringatan.append("Balance Sheet is not balanced in month: " + ", ".join(str(i + 1) for i, ok in enumerate(seimbang) if not ok))
    if n and not arus["cash_accounts_mapped"]:
        peringatan.append("No account is mapped as cash, so cash figures are zero.")
    return {
        "tahun": tahun, "bulan_terakhir": n,
        "trial_balance_bulanan": tb,
        "laba_rugi_bulanan": {
            "total_pendapatan_ytd": ytd(pendapatan), "total_beban_ytd": ytd(beban), "laba_bersih_ytd": ytd(laba),
            "laba_bersih_bulanan": per_bln(laba), "total_pendapatan_bulanan": per_bln(pendapatan),
        },
        "balance_sheet_bulanan": {
            "total_aset": ytd(aset), "total_liabilitas": ytd(liab), "total_ekuitas": ytd(total_ekuitas),
            "balance": seimbang + [True] * (12 - n),
        },
        "arus_kas_bulanan": arus,
        "meta": {"mesin": "mapped", "peringatan": peringatan},
    }


def _kartu(label: str, kini: float, lalu: Optional[float], pembanding: str, basis: Optional[float] = None, seri: Optional[List[float]] = None) -> Dict[str, Any]:
    """perubahan_persen None = tidak ada angka pembanding (frontend menulis "No comparison")."""
    return {
        "label": label, "nilai": _r(kini), "satuan": "rupiah", "pembanding": pembanding,
        "perubahan_persen": round((kini - lalu) / abs(lalu) * 100, 1) if lalu is not None and abs(lalu) >= 0.005 else None,
        "margin_persen": round(kini / basis * 100, 1) if basis is not None and abs(basis) >= 0.005 else None,
        "sparkline": [_r(v) for v in (seri or [])[-8:]] or [0.0],
    }


def _tahun_lalu(t: date) -> date:
    """Tanggal yang sama setahun sebelumnya; akhir bulan tetap akhir bulan."""
    akhir = calendar.monthrange(t.year, t.month)[1]
    akhir_lalu = calendar.monthrange(t.year - 1, t.month)[1]
    return date(t.year - 1, t.month, akhir_lalu if t.day == akhir else min(t.day, akhir_lalu))


def susun_kpi(buku: mapped.Buku, tahun: Optional[int] = None, cabang: Optional[str] = None, hari_ini: Optional[date] = None,
              kontrol: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """8 kartu KPI Overview.
        Laba rugi  : 1 Januari s.d. `sampai` (YTD), sama dengan Profit & Loss "Year to Date", dibanding tanggal yang sama tahun lalu.
        Neraca     : saldo per `sampai`, sama dengan Balance Sheet, dibanding akhir bulan sebelumnya.
    `sampai` = akhir bulan terakhir yang ada datanya, tidak melewati hari ini. `cabang` hanya menyaring kartu laba rugi --
    saldo neraca tidak dicatat per cabang."""
    hari_ini = hari_ini or date.today()
    tahun = tahun or hari_ini.year
    n = bulan_terakhir(buku, tahun, hari_ini)
    segmen = ("branch", cabang) if cabang else None
    akun = buku.akun()
    sampai = min(_akhir(tahun, n), hari_ini) if n else None
    ujung = [_akhir(tahun, b) for b in range(1, n)] + [sampai] if n else []

    def laba_rugi(pilih) -> Tuple[float, Optional[float], List[float]]:
        """(YTD, YTD tahun lalu, per bulan)."""
        if not n:
            return 0.0, None, []
        kode = [k for k, i in akun if i["jenis"] == "PL" and pilih(i)]
        jumlah = lambda a, z: sum(-buku.mutasi(k, a, z, segmen) for k in kode)  # noqa: E731
        return jumlah(date(tahun, 1, 1), sampai), jumlah(date(tahun - 1, 1, 1), _tahun_lalu(sampai)), [jumlah(z.replace(day=1), z) for z in ujung]

    def saldo(kode, tampil) -> Tuple[float, Optional[float], List[float]]:
        if not n:
            return 0.0, None, []
        per = lambda t: sum(tampil(i, buku.saldo(k, t)) for k, i in kode)  # noqa: E731
        seri = [per(z) for z in ujung]
        return seri[-1], per(sampai.replace(day=1) - timedelta(days=1)), seri

    def peran(section: str, nama: str):
        return saldo([(k, i) for k, i in akun if i["section"] == section and _peran_neraca(k, i, kontrol) == nama], mapped.tampil)

    revenue = laba_rugi(lambda i: i["section"] == "revenue")
    gross = laba_rugi(lambda i: i["section"] in ("revenue", "cost_of_sales"))
    ebitda = laba_rugi(lambda i: i["section"] == "revenue" or ember_beban(i) in ("cogs", "opex"))
    laba = laba_rugi(lambda i: True)
    kas = saldo([(k, i) for k, i in akun if i["cash_flow_category"] == "CASH"], lambda _i, v: v)
    pl = lambda label, x, basis=None: _kartu(label, x[0], x[1], "last_year", basis, x[2])  # noqa: E731
    bs = lambda label, x: _kartu(label, x[0], x[1], "last_month_end", None, x[2])  # noqa: E731

    peringatan = []
    if segmen and n:
        cakupan = mapped.cakupan_segmen(buku, date(tahun, 1, 1), sampai, "branch")
        if not cakupan["complete"]:
            peringatan.append("Some transactions have no branch, so the profit cards for this branch are incomplete.")
    return {
        "tahun": tahun, "bulan_sampai": n, "sampai": sampai.isoformat() if sampai else None,
        "kartu": [
            pl("Total Revenue", revenue), pl("Net Profit", laba, revenue[0]), pl("Gross Profit", gross, revenue[0]),
            bs("Cash & Bank", kas), bs("Accounts Receivable", peran("current_assets", "receivable")),
            bs("Accounts Payable", peran("current_liabilities", "payable")), pl("EBITDA", ebitda, revenue[0]),
            bs("Tax Payable", peran("current_liabilities", "tax_payable")),
        ],
        "meta": {"mesin": "mapped", "peringatan": peringatan},
    }


def _skor(nilai: Optional[float], target: float) -> Optional[int]:
    """0-100: 100 kalau nilai mencapai target. None kalau rasionya tidak bisa dihitung."""
    return None if nilai is None else max(0, min(100, round(nilai / target * 100)))


def susun_angka_klien(buku: mapped.Buku, hari_ini: Optional[date] = None, kontrol: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Angka utama 1 klien untuk halaman Clients, sama dengan kartu Overview. Skor hanya dari rasio yang bisa dihitung:
    current ratio (target 2), margin laba bersih (15%), kas dibanding beban bulanan (3 bulan), modal dibanding utang (1x)."""
    hari_ini = hari_ini or date.today()
    tahun = hari_ini.year
    kpi = susun_kpi(buku, tahun, None, hari_ini, kontrol)
    n = kpi["bulan_sampai"]
    if not n:
        return {"has_data": False}
    kartu = {k["label"]: k for k in kpi["kartu"]}
    nilai = lambda nama: float(kartu[nama]["nilai"] or 0)  # noqa: E731
    lap = susun_laporan_bulanan(buku, tahun, hari_ini, kontrol)
    tb, bs, pl = lap["trial_balance_bulanan"], lap["balance_sheet_bulanan"], lap["laba_rugi_bulanan"]
    i = n - 1
    grup = lambda kategori, lancar: sum(a["per_bulan"][i] for a in tb.values() if a["kategori"] == kategori and (  # noqa: E731
        not any(x in a["kata_kunci"] for x in ("tidak lancar", "jangka panjang"))) == lancar)
    aset_lancar, utang_lancar = grup("ASET", True), grup("LIABILITAS", True)
    utang, modal = bs["total_liabilitas"][i], bs["total_ekuitas"][i]
    pendapatan, laba, kas = nilai("Total Revenue"), nilai("Net Profit"), nilai("Cash & Bank")
    beban_bulanan = (pl["total_beban_ytd"][i] or 0) / n
    skor = {
        "liquidity": _skor(aset_lancar / utang_lancar if utang_lancar > 0 else None, 2),
        "profitability": _skor(laba / pendapatan if pendapatan > 0 else None, .15),
        "cash_flow": _skor(kas / beban_bulanan if beban_bulanan > 0 else None, 3),
        "solvency": _skor(modal / utang if utang > 0 else None, 1),
    }
    ada = [v for v in skor.values() if v is not None]
    bulanan = pl["total_pendapatan_bulanan"]
    lalu = bulanan[i - 1] if i else 0
    return {
        "has_data": True, "as_of": kpi["sampai"], "revenue": pendapatan, "net_profit": laba, "cash": kas,
        "ar": nilai("Accounts Receivable"), "ap": nilai("Accounts Payable"), "gross_margin": round(nilai("Gross Profit") / pendapatan * 100, 1) if pendapatan else 0.0,
        "revenue_change": round((bulanan[i] - lalu) / abs(lalu) * 100, 1) if lalu else None, "trend": bulanan[max(0, n - 8):n],
        "scores": {**skor, "overall": round(sum(ada) / len(ada)) if ada else None},
    }
