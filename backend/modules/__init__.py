"""
modules/__init__.py
====================
Package untuk modul-modul tambahan AI Gouf Consulting

Modul yang tersedia:
- logging_config: Logging terstruktur
- auth: Login & Role-Based Access Control (RBAC)               [BARU]
- accounting_export: Jurnal Umum, Buku Besar, Neraca Saldo        [BARU]
- history: Riwayat perubahan / audit trail                       [BARU]
- pph_badan: Perhitungan PPh Badan Pasal 17 + fasilitas Pasal 31E [BARU]
"""

__version__ = "1.1.0"
__author__ = "AI Gouf Consulting"

# Import utama untuk kemudahan akses
from .logging_config import setup_logging, get_logger, log_info, log_warning, log_error

# ---- Modul baru ----
# Catatan: auth.py sudah ditulis ulang untuk FastAPI (JWT), bukan lagi
# st.session_state. Fungsi UI Streamlit lama (require_login, is_logged_in,
# logout, render_user_badge_sidebar, dst) SUDAH TIDAK ADA -- diganti
# get_current_user/require_level/require_roles (dependency FastAPI).
from .auth import (
    authenticate, hash_password, verify_password, role_label, role_level,
    buat_token, decode_token, get_current_user, require_level, require_roles,
    ROLES,
)
from .accounting_export import (
    generate_jurnal_umum, generate_buku_besar, generate_neraca_saldo,
    cek_neraca_saldo_balance, export_paket_akuntansi_lengkap,
    # [BARU] Export 18-sheet lengkap (COA, Buku Bantu, Trial Balance/Laba
    # Rugi/Balance Sheet Bulanan, PPh Badan, Lampiran SPT rinci, GL,
    # Neraca Saldo Awal, Ringkasan) -- lihat main.py endpoint POST
    # /api/client/{client_id}/export-18-sheet.
    export_18_sheet_lengkap, generate_neraca_saldo_awal_virtual, get_tren_saldo_per_bulan,
)
from .history import catat_riwayat, ambil_riwayat, bandingkan_perubahan
from .laporan_keuangan import (
    generate_5_laporan_keuangan, peta_akun_dari_coa, hitung_saldo_per_akun,
    susun_neraca, susun_laba_rugi, susun_perubahan_ekuitas,
    susun_arus_kas_sederhana, susun_calk_otomatis,
    susun_lampiran_spt_bs, susun_lampiran_spt_pnl, susun_lampiran_spt_ekuitas,
    susun_lampiran_spt_lengkap, susun_laporan_bulanan_setahun,
    # [BARU] Versi RINCI per kode akun (dipakai export 18-sheet, beda
    # dengan versi total-per-kategori di atas) + jadwal penyusutan 12
    # bulan untuk sheet "Buku Bantu Aktiva Tetap".
    susun_lampiran_spt_bs_rinci, susun_lampiran_spt_pnl_rinci,
    susun_lampiran_spt_ekuitas_rinci, susun_lampiran_spt_lengkap_rinci,
    susun_jadwal_penyusutan_bulanan,
)
# [BARU] PPh Badan Pasal 31E + jembatan rekonsiliasi fiskal dari Aset Tetap.
# Diimpor sebagai submodul (bukan fungsi satu-satu) karena main.py memanggilnya
# lewat "pph_badan.hitung_pph_pasal_31e(...)" / "fiscal_reconciliation.ringkas_..."
# -- bukan "from modules import hitung_pph_pasal_31e".
from . import pph_badan

# Daftar semua yang diekspor
__all__ = [
    'setup_logging',
    'get_logger',
    'log_info',
    'log_warning',
    'log_error',
    'authenticate',
    'hash_password',
    'verify_password',
    'role_label',
    'role_level',
    'buat_token',
    'decode_token',
    'get_current_user',
    'require_level',
    'require_roles',
    'ROLES',
    'generate_jurnal_umum',
    'generate_buku_besar',
    'generate_neraca_saldo',
    'cek_neraca_saldo_balance',
    'export_paket_akuntansi_lengkap',
    'export_18_sheet_lengkap',
    'generate_neraca_saldo_awal_virtual',
    'get_tren_saldo_per_bulan',
    'catat_riwayat',
    'ambil_riwayat',
    'bandingkan_perubahan',
    'generate_5_laporan_keuangan',
    'peta_akun_dari_coa',
    'hitung_saldo_per_akun',
    'susun_neraca',
    'susun_laba_rugi',
    'susun_perubahan_ekuitas',
    'susun_arus_kas_sederhana',
    'susun_calk_otomatis',
    'susun_lampiran_spt_bs',
    'susun_lampiran_spt_pnl',
    'susun_lampiran_spt_ekuitas',
    'susun_lampiran_spt_lengkap',
    'susun_laporan_bulanan_setahun',
    'susun_lampiran_spt_bs_rinci',
    'susun_lampiran_spt_pnl_rinci',
    'susun_lampiran_spt_ekuitas_rinci',
    'susun_lampiran_spt_lengkap_rinci',
    'susun_jadwal_penyusutan_bulanan',
    'pph_badan',
]
