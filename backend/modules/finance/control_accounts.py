"""
modules/finance/control_accounts.py
=====================================
Akun buku besar yang harus sama dengan halaman AR, AP, Fixed Assets, dan Inventory ("akun kontrol").

    pilihan tersimpan (management_control_accounts)  -> dipakai apa adanya
    belum pernah disimpan                            -> aplikasi memakai USULAN dan menandainya `confirmed = False`

Usulan diambil dari: akun yang sudah dipakai modulnya (Account Mapping, kategori aset / persediaan), standard code COA,
lalu nama akun. Akun yang dipakai dokumennya sendiri (invoice, bill) selalu ikut diperiksa oleh control_check.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from sqlalchemy import text

import db_client as dbc

PERAN = ("ar", "ap", "fa_cost", "fa_accum", "inventory")
PERAN_MODUL = {"ar": ("ar",), "ap": ("ap",), "fixed_assets": ("fa_cost", "fa_accum"), "inventory": ("inventory",)}
_KLAS_PERAN = {"ar": "ASSET", "ap": "LIABILITY", "fa_cost": "ASSET", "fa_accum": "ASSET", "inventory": "ASSET"}

# Awalan standard code -> peran. Yang paling panjang menang; None = sengaja bukan akun kontrol.
_STD = {
    "std_asset_current_receivable_trade": "ar", "std_asset_current_receivable_allowance": "ar",
    "std_liability_current_payable_trade": "ap", "std_asset_current_inventory": "inventory",
}
_BUKAN_USAHA = re.compile(r"shareholder|pemegang saham|employee|karyawan|pegawai|director|direksi|related part|berelasi|afiliasi|affiliat|"
                          r"\btax|pajak|\bppn\b|\bpph\b|\bvat\b|dividen|salary|gaji|bpjs|accru|akrual|interest|bunga|loan|pinjaman|bank|"
                          r"lain|other|advance|uang muka|prepaid|deposit", re.I)
_NAMA = {
    "ar": re.compile(r"receivable|piutang", re.I),
    "ap": re.compile(r"(account|trade|vendor|supplier)s? payable|payables? to (vendor|supplier)|(utang|hutang) (usaha|dagang|vendor|supplier|pemasok)", re.I),
    "inventory": re.compile(r"inventor|persediaan|\bstock\b|\bstok\b", re.I),
    "fa_accum": re.compile(r"accum\w* deprec|akumulasi penyusutan|akum\w*\.? (peny|aktiva tetap|aset tetap|fixed asset)", re.I),
}
# Standard code yang terlalu umum untuk menentukan peran: nama akunnya masih dibaca.
_UMUM = re.compile(r"std_(asset|liability)_current(_other|_(receivable|payable)(_other)?)?")
# Standard code khusus industri, mis. ind_i_inventory_food_beverage (restoran), ind_g_inventory_merchandise, ind_i_receivable_guest_ota.
_STD_INDUSTRI = re.compile(r"ind_[a-z]+_(inventory|receivable)(_|$)")
_ASET_TETAP = re.compile(r"fixed asset|aset tetap|aktiva tetap|property,? plant|equipment|peralatan|kendaraan|vehicle|building|bangunan|machinery|mesin|"
                         r"furniture|inventaris|computer|komputer|\bland\b|\btanah\b", re.I)


def usul(akun: Dict[str, Any]) -> Optional[str]:
    """Peran yang masuk akal untuk 1 akun COA, atau None. Murni Python."""
    klas = (akun.get("account_classification") or "").strip().upper()
    nama, kelompok = akun.get("account_name") or "", f"{akun.get('account_head') or ''} {akun.get('account_sub') or ''}"
    std = (akun.get("standard_account_code") or "").strip().lower()
    if klas not in ("ASSET", "LIABILITY"):
        return None
    if klas == "ASSET" and _NAMA["fa_accum"].search(nama):
        return None if re.search(r"amorti|intangible|tak berwujud", nama, re.I) else "fa_accum"
    cocok = [k for k in _STD if std == k or std.startswith(k + "_")]
    if cocok:
        return _STD[max(cocok, key=len)]
    industri = _STD_INDUSTRI.match(std)
    if klas == "ASSET" and industri:
        return "inventory" if industri[1] == "inventory" else "ar"
    if klas == "ASSET":
        if re.match(r"std_asset_non_?current_(ppe|property|fixed|tangible)", std):
            return "fa_accum" if re.search(r"accum|deprec", std) else "fa_cost"
        if std and not _UMUM.fullmatch(std):  # sudah menyebut jenisnya (kas, pajak, piutang karyawan, ...): jangan ditebak dari nama
            return None
        if _NAMA["inventory"].search(nama) and not _ASET_TETAP.search(kelompok):
            return "inventory"
        if _NAMA["ar"].search(nama) and not _BUKAN_USAHA.search(nama):
            return "ar"
        if _ASET_TETAP.search(kelompok) or (_ASET_TETAP.search(nama) and not re.search(r"current asset|aset lancar|aktiva lancar", kelompok, re.I)):
            return "fa_cost"
        return None
    if std and not _UMUM.fullmatch(std):
        return None
    return "ap" if _NAMA["ap"].search(nama) and not re.search(r"\btax|pajak|shareholder|related", nama, re.I) else None


def akun_neraca(session, kid: str) -> List[Dict[str, Any]]:
    C = dbc.ManagementClientCoa
    return [{"id": str(a.id), "account_code": a.acc_no, "source_acc_no": a.source_acc_no, "account_name": a.account_name,
             "account_classification": a.account_classification, "account_head": a.account_head, "account_sub": a.account_sub,
             "standard_account_code": a.standard_account_code}
            for a in session.query(C).filter(C.client_id == kid, C.deleted_at.is_(None), C.is_active.is_(True),
                                             C.account_classification.in_(("ASSET", "LIABILITY"))).order_by(C.acc_no).all()]


def _dipakai_modul(session, kid: str) -> Dict[str, str]:
    """{coa_id: peran} dari Account Mapping dan kategori aset / persediaan yang sudah diatur."""
    hasil: Dict[str, str] = {}
    for sql in (
        "SELECT asset_coa_id::text, 'fa_cost' FROM asset_fixed_asset_categories WHERE client_id = :c AND deleted_at IS NULL",
        "SELECT accum_coa_id::text, 'fa_accum' FROM asset_fixed_asset_categories WHERE client_id = :c AND deleted_at IS NULL",
        "SELECT inventory_coa_id::text, 'inventory' FROM asset_inventory_categories WHERE client_id = :c AND deleted_at IS NULL",
        "SELECT coa_id::text, CASE mapping_key WHEN 'account_receivable' THEN 'ar' WHEN 'account_payable' THEN 'ap' WHEN 'fixed_asset' THEN 'fa_cost' "
        "WHEN 'accumulated_depreciation' THEN 'fa_accum' ELSE 'inventory' END FROM management_setting_account_mappings WHERE client_id = :c "
        "AND mapping_key IN ('account_receivable','account_payable','fixed_asset','accumulated_depreciation','inventory','inventory_general')",
    ):
        for coa, peran in session.execute(text(sql), {"c": kid}).all():
            if coa:
                hasil.setdefault(coa, peran)
    return hasil


def baca(session, kid: str) -> Dict[str, Any]:
    """{'accounts': [akun + role + suggested], 'confirmed': {...} | None}. `role` = yang dipakai aplikasi sekarang."""
    setup = session.execute(text("SELECT confirmed_at, confirmed_by_name FROM management_control_account_setup WHERE client_id = :c"), {"c": kid}).first()
    simpan = {r[0]: r[1] for r in session.execute(text(
        "SELECT account_code, role FROM management_control_accounts WHERE client_id = :c"), {"c": kid}).all()}
    modul = _dipakai_modul(session, kid)
    akun = akun_neraca(session, kid)
    for a in akun:
        peran = modul.get(a["id"])
        a["suggested"] = peran if peran and _KLAS_PERAN[peran] == a["account_classification"] else usul(a)
        a["role"] = simpan.get(a["account_code"]) if setup else a["suggested"]
    return {"accounts": akun, "confirmed": {"at": setup[0], "by": setup[1]} if setup else None}


def simpan(session, kid: str, peran: Dict[str, Optional[str]], user: Dict[str, Any]) -> None:
    from ..transactions import bank_cash_helpers as bc
    ada = {a["account_code"]: a for a in akun_neraca(session, kid)}
    for kode, p in peran.items():
        if p is None:
            continue
        if kode not in ada:
            raise bc._Gagal(f"Account {kode} is not an active asset or liability account.")
        if p not in PERAN or _KLAS_PERAN[p] != ada[kode]["account_classification"]:
            raise bc._Gagal(f"{ada[kode]['account_name']} cannot be used here because it is a {ada[kode]['account_classification'].lower()} account.")
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"control-accounts:{kid}"})
    session.execute(text("DELETE FROM management_control_accounts WHERE client_id = :c"), {"c": kid})
    baris = [{"c": kid, "k": k, "r": p, "u": user.get("id")} for k, p in peran.items() if p]
    if baris:
        session.execute(text("INSERT INTO management_control_accounts (client_id, account_code, role, created_by) VALUES (:c, :k, :r, :u)"), baris)
    session.execute(text("INSERT INTO management_control_account_setup (client_id, confirmed_by, confirmed_by_name) VALUES (:c, :u, :n) "
                         "ON CONFLICT (client_id) DO UPDATE SET confirmed_at = now(), confirmed_by = EXCLUDED.confirmed_by, confirmed_by_name = EXCLUDED.confirmed_by_name"),
                    {"c": kid, "u": user.get("id"), "n": bc._nama(user)})


def peta(session, kid: str) -> Dict[str, Any]:
    """{'roles': {peran: {kode: nama}}, 'confirmed': bool}: yang dibutuhkan pemeriksaan."""
    d = baca(session, kid)
    roles: Dict[str, Dict[str, str]] = {p: {} for p in PERAN}
    for a in d["accounts"]:
        if a["role"]:
            roles[a["role"]][a["account_code"]] = a["account_name"]
    return {"roles": roles, "confirmed": d["confirmed"] is not None}
