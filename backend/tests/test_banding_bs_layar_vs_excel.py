"""Tes scripts/banding_bs_layar_vs_excel.py: fungsi `bandingkan` memakai mesin layar & mesin TB asli, tanpa DB."""

import os
import sys
from datetime import date
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite://")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from modules.financial_statements import mapped  # noqa: E402
import banding_bs_layar_vs_excel as bd  # noqa: E402


def _coa(no, nama, klas, head=None, normal=None, sub=None):
    return {"id": f"id-{no}", "acc_no": no, "account_name": nama, "account_classification": klas, "account_head": head,
            "account_sub": sub, "normal_balance": normal, "is_active": True, "standard_account_code": None}


def _b(tgl, kode, d=0.0, k=0.0, sumber="journal_entry", nomor="J"):
    return {"sumber": sumber, "jurnal_id": f"{sumber}:{nomor}:{tgl}", "nomor": nomor, "tanggal": tgl, "account_code": kode,
            "account_name": kode, "debit": d, "kredit": k, "status": "posted", "segmen": {}}


COA = [
    _coa("1-1000", "Kas", "ASSET", "CURRENT ASSET", "DEBIT"),
    _coa("1-2000", "Tanah", "ASSET", "NON-CURRENT ASSET", "DEBIT"),
    _coa("2-1000", "Utang Usaha", "LIABILITY", "CURRENT LIABILITY", "CREDIT"),
    _coa("3-1000", "Modal", "EQUITY", "EQUITY", "CREDIT"),
    _coa("3-2000", "Retained Earnings", "EQUITY", "EQUITY", "CREDIT"),
    _coa("4-1000", "Pendapatan", "REVENUE", None, "CREDIT"),
    _coa("6-1000", "Beban", "EXPENSE", None, "DEBIT"),
]

# Tahun lalu: modal 1000, laba 2025 = 500 yang SUDAH ditutup (jurnal penutup 31 Des 2025).
HARIAN = [
    _b(date(2025, 1, 5), "1-1000", d=1000), _b(date(2025, 1, 5), "3-1000", k=1000),
    _b(date(2025, 6, 10), "1-1000", d=500, nomor="S1"), _b(date(2025, 6, 10), "4-1000", k=500, nomor="S1"),
    _b(date(2026, 1, 15), "1-1000", d=300, nomor="S2"), _b(date(2026, 1, 15), "4-1000", k=300, nomor="S2"),
    _b(date(2026, 2, 10), "6-1000", d=100, nomor="E1"), _b(date(2026, 2, 10), "1-1000", k=100, nomor="E1"),
    _b(date(2026, 3, 1), "1-2000", d=200, nomor="A1"), _b(date(2026, 3, 1), "2-1000", k=200, nomor="A1"),
]
PENUTUP_2025 = [
    _b(date(2025, 12, 31), "4-1000", d=500, sumber="year_end_closing", nomor="C1"),
    _b(date(2025, 12, 31), "3-2000", k=500, sumber="year_end_closing", nomor="C1"),
]


def _jalankan(peta):
    return bd.bandingkan(HARIAN, HARIAN + PENUTUP_2025, peta, COA, 2026, 3)


def test_total_cocok_walau_jurnal_penutup_hanya_ikut_di_excel():
    hasil = _jalankan(mapped.susun_peta_akun(COA, {}, []))
    assert hasil["semua_cocok"], hasil
    assert hasil["akun_beda_golongan"] == []
    assert hasil["excel_seimbang"]
    mar = hasil["bulan"][2]
    assert mar["layar"]["aset"] == mar["excel"]["aset"] == 1900
    assert mar["layar"]["liabilitas"] == mar["excel"]["liabilitas"] == 200
    assert mar["layar"]["ekuitas"] == mar["excel"]["ekuitas"] == 1700  # modal 1000 + laba 2025 500 + laba 2026 200


def test_override_fs_mapping_membuat_selisih_dan_akun_terdeteksi():
    # Klien meng-override "Utang Usaha" (classification LIABILITY) ke seksi aset di FS mapping:
    # layar menaruhnya di aset, Excel tetap di liabilitas.
    peta = mapped.susun_peta_akun(COA, {"id-2-1000": {"fs_section": "current_assets"}}, [])
    hasil = _jalankan(peta)
    assert not hasil["semua_cocok"]
    beda = {a["kode"]: a for a in hasil["akun_beda_golongan"]}
    assert set(beda) == {"2-1000"}
    assert beda["2-1000"]["layar"] == "ASSET" and beda["2-1000"]["excel"] == "LIABILITY"
    mar = hasil["bulan"][2]
    assert not mar["cocok"] and mar["selisih"]["liabilitas"] != 0
    assert not hasil["bulan"][0]["selisih"]["aset"]  # Jan: akun itu belum bersaldo


def test_akun_tanpa_coa_dihitung_sama_di_kedua_jalur():
    tambahan = [_b(date(2026, 3, 5), "1-9999", d=50, nomor="X"), _b(date(2026, 3, 5), "3-1000", k=50, nomor="X")]
    peta = mapped.susun_peta_akun(COA, {}, [])
    hasil = bd.bandingkan(HARIAN + tambahan, HARIAN + PENUTUP_2025 + tambahan, peta, COA, 2026, 3)
    assert hasil["semua_cocok"], hasil
