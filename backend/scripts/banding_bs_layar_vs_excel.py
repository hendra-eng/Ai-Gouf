r"""
scripts/banding_bs_layar_vs_excel.py
====================================
Membandingkan Balance Sheet di LAYAR dengan Balance Sheet di EXCEL untuk 1 klien, per akhir bulan.
HANYA MEMBACA -- tidak mengubah data.

Dua jalur yang dibandingkan (memanggil fungsi aslinya, bukan salinan):
  LAYAR : fs_store.buat_buku -> mapped.susun_neraca        (FS mapping per klien, jurnal TANPA penutup tahun)
  EXCEL : trial_balance_core.susun_trial_balance           (grup dari klasifikasi COA, jurnal DENGAN penutup,
          = sheet TB yang dirujuk sheet BS Excel)           semua status Journal Preview)

Yang dilaporkan:
  1. Total Aset / Liabilitas / Ekuitas per akhir bulan di kedua jalur + selisihnya.
  2. Akun yang digolongkan BERBEDA oleh kedua jalur (penyebab utama selisih; mis. akun COA ber-classification
     LIABILITY tapi di-override FS mapping ke Non-current Assets).
  3. Peringatan konfigurasi (mis. FS_TERMASUK_BELUM_POSTED=false membuat layar hanya membaca jurnal POSTED
     sedangkan Excel selalu membaca semua status).

Cara pakai:
    cd backend
    python scripts/banding_bs_layar_vs_excel.py "NAMA KLIEN"            # tahun & bulan = terakhir yang punya data
    python scripts/banding_bs_layar_vs_excel.py <uuid> 2026 10          # tahun 2026, Jan..Okt
Kode keluar: 0 = semua bulan cocok & tidak ada akun beda golongan; 2 = ada perbedaan.
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from dotenv import load_dotenv
    load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

TOLERANSI = 1.0  # rupiah; sama dengan ambang "balanced" di susun_neraca


def kelas_layar(info: Dict[str, Any]) -> str:
    from modules.financial_statements import mapped
    if info["jenis"] != "BS":
        return "PNL"
    if info["section"] in mapped.SEKSI_ASET:
        return "ASSET"
    if info["section"] in mapped.SEKSI_LIABILITAS:
        return "LIABILITY"
    return "EQUITY"


def hitung_layar(buku, tahun: int, bulan_akhir: int) -> List[Dict[str, float]]:
    """Total per akhir bulan dari mesin layar (mapped.susun_neraca)."""
    from modules.financial_statements import mapped
    from modules.financial_statements import trial_balance_core as tbc
    hasil = []
    for bln in range(1, bulan_akhir + 1):
        t = mapped.susun_neraca(buku, tbc.akhir_bulan(tahun, bln), None, True)["totals"]
        hasil.append({"aset": t["assets"], "liabilitas": t["liabilities"], "ekuitas": t["equity"]})
    return hasil


def hitung_excel(baris_excel, coa, tahun: int, bulan_akhir: int):
    """Total per akhir bulan dari mesin TB yang dirujuk sheet BS Excel. Ekuitas = grup EQUITY + laba tahun lalu
    yang belum ditutup + laba berjalan kumulatif (persis rumus total_le di trial_balance_core)."""
    from modules.financial_statements import trial_balance_core as tbc
    tb = tbc.susun_trial_balance(baris_excel, coa, tahun, bulan_akhir, "non_zero")
    grup = {g["key"]: g for g in tb["groups"]}
    lalu = tb["carry_forward"]["prior_year_profit"]
    hasil = []
    for i in range(bulan_akhir):
        aset = grup["ASSET"]["total"]["months"][i]["balance"] if "ASSET" in grup else 0.0
        liab = grup["LIABILITY"]["total"]["months"][i]["balance"] if "LIABILITY" in grup else 0.0
        eq = grup["EQUITY"]["total"]["months"][i]["balance"] if "EQUITY" in grup else 0.0
        hasil.append({"aset": aset, "liabilitas": liab, "ekuitas": eq + lalu + tb["current_year_profit"]["cumulative"][i]})
    return hasil, tb


def akun_beda_golongan(buku, tb) -> List[Dict[str, Any]]:
    """Akun yang kelasnya (ASSET/LIABILITY/EQUITY/PNL) di layar != di TB Excel."""
    hasil = []
    for g in tb["groups"]:
        for a in g["accounts"]:
            kode = a["account_code"]
            info = buku.peta.get(kode)
            if info is None:
                hasil.append({"kode": kode, "nama": a["account_name"], "layar": "(tidak ada)", "excel": _kelas_tb(a), "saldo_ytd": a["ytd"]})
                continue
            kl, ke = kelas_layar(info), _kelas_tb(a)
            if kl != ke:
                hasil.append({"kode": kode, "nama": a["account_name"], "layar": kl, "excel": ke, "saldo_ytd": a["ytd"]})
    return hasil


def _kelas_tb(a: Dict[str, Any]) -> str:
    return a["group"] if a["tipe"] == "neraca" else "PNL"


def bandingkan(baris_layar, baris_excel, peta, coa, tahun: int, bulan_akhir: int) -> Dict[str, Any]:
    """Murni fungsi (tanpa DB) supaya bisa dites. baris_layar = jurnal TANPA penutup (cara layar membaca),
    baris_excel = jurnal DENGAN penutup (cara TB/GL membaca)."""
    from modules.financial_statements import mapped
    buku = mapped.Buku(baris_layar, peta)
    layar = hitung_layar(buku, tahun, bulan_akhir)
    excel, tb = hitung_excel(baris_excel, coa, tahun, bulan_akhir)
    bulan = []
    for i in range(bulan_akhir):
        sel = {k: round(layar[i][k] - excel[i][k], 2) for k in ("aset", "liabilitas", "ekuitas")}
        bulan.append({"bulan": i + 1, "layar": layar[i], "excel": excel[i], "selisih": sel,
                      "cocok": all(abs(v) < TOLERANSI for v in sel.values())})
    beda = akun_beda_golongan(buku, tb)
    return {"bulan": bulan, "akun_beda_golongan": beda,
            "semua_cocok": all(b["cocok"] for b in bulan) and not beda,
            "excel_seimbang": tb["balance_check"]["balance_sheet_balanced"]}


def _fmt(v: float) -> str:
    return f"{v:,.0f}"


def cetak(hasil: Dict[str, Any], tahun: int) -> None:
    print(f"{'Bulan':<7}{'':<2}{'Aset (layar)':>18}{'Aset (Excel)':>18}{'Selisih':>14} | {'Liab (layar)':>16}{'Liab (Excel)':>16}{'Selisih':>12} | {'Ekuitas (layar)':>17}{'Ekuitas (Excel)':>17}{'Selisih':>12}")
    for b in hasil["bulan"]:
        l, x, s = b["layar"], b["excel"], b["selisih"]
        tanda = "OK" if b["cocok"] else "!!"
        print(f"{tahun}-{b['bulan']:02d} {tanda:<2}{_fmt(l['aset']):>18}{_fmt(x['aset']):>18}{_fmt(s['aset']):>14} | "
              f"{_fmt(l['liabilitas']):>16}{_fmt(x['liabilitas']):>16}{_fmt(s['liabilitas']):>12} | "
              f"{_fmt(l['ekuitas']):>17}{_fmt(x['ekuitas']):>17}{_fmt(s['ekuitas']):>12}")
    beda = hasil["akun_beda_golongan"]
    print(f"\nAkun yang digolongkan berbeda: {len(beda)}")
    for a in beda:
        print(f"   {a['kode']:<12} {str(a['nama'])[:44]:<44} layar={a['layar']:<10} excel={a['excel']:<10} saldo_ytd={_fmt(a['saldo_ytd'])}")
    if not hasil["excel_seimbang"]:
        print("\n!! Sheet TB/BS Excel sendiri TIDAK seimbang (CONTROL != 0) pada bulan terakhir.")


def _cari_klien(arg: str):
    import db_client as dbc
    s = dbc.SessionLocal()
    try:
        try:
            q = s.query(dbc.Client).filter(dbc.Client.id == str(uuid.UUID(arg)))
        except ValueError:
            q = s.query(dbc.Client).filter(dbc.Client.nama.ilike(f"%{arg}%"))
        return [(c.id, c.nama) for c in q.all()]
    finally:
        s.close()


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    import db_client as dbc
    from modules.financial_statements import fs_store
    from modules.financial_statements import trial_balance_core as tbc
    from modules.financial_statements.sumber_jurnal import termasuk_belum_posted

    daftar = _cari_klien(sys.argv[1])
    if len(daftar) != 1:
        print(f"Klien cocok: {len(daftar)}. Sebutkan nama/UUID yang tepat 1 klien.")
        for kid, nama in daftar:
            print(f"   - {nama}  id={kid}")
        return 1
    kid, nama = daftar[0]

    semua = dbc.ambil_baris_jurnal_posted_transaksi(management_client_id=kid, termasuk_belum_posted=True, termasuk_penutup=True)
    tgl = [b["tanggal"] for b in semua if b.get("tanggal")]
    if not tgl:
        print("Klien ini belum punya jurnal.")
        return 1
    tahun = int(sys.argv[2]) if len(sys.argv) > 2 else max(tgl).year
    bulan_akhir = int(sys.argv[3]) if len(sys.argv) > 3 else max(t.month for t in tgl if t.year == tahun)

    print(f"Klien: {nama} ({kid}) | tahun {tahun}, Jan..bulan {bulan_akhir}\n")
    if not termasuk_belum_posted():
        print("!! FS_TERMASUK_BELUM_POSTED=false: LAYAR hanya membaca jurnal POSTED, EXCEL tetap membaca semua status.\n"
              "   Selisih di bawah bisa sepenuhnya berasal dari jurnal draft/pending/approved.\n")

    baris_excel = dbc.ambil_baris_jurnal_posted_transaksi(
        management_client_id=kid, sampai_tanggal=tbc.akhir_bulan(tahun, bulan_akhir), termasuk_belum_posted=True, termasuk_penutup=True)
    baris_layar = dbc.ambil_baris_jurnal_posted_transaksi(
        management_client_id=kid, termasuk_belum_posted=termasuk_belum_posted(), termasuk_penutup=False)
    peta = fs_store.peta_akun_klien(kid)
    coa = dbc.list_management_client_coa(kid)

    hasil = bandingkan(baris_layar, baris_excel, peta, coa, tahun, bulan_akhir)
    cetak(hasil, tahun)
    print("\nKESIMPULAN:", "kedua jalur cocok." if hasil["semua_cocok"] else "ADA PERBEDAAN -- lihat bulan bertanda !! dan daftar akun di atas.")
    return 0 if hasil["semua_cocok"] else 2


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
