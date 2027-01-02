# db_client.py - Kode database client yang benar
"""
db_client.py
============
Client database untuk menyimpan hasil analisis per client.
"""

import os
import re
import uuid
from datetime import datetime, date, timezone
from decimal import Decimal
from typing import Optional, List, Dict, Any, Iterable, Tuple

import pandas as pd
from sqlalchemy import (
    create_engine, Column, Integer, String, DateTime,
    Text, Boolean, ForeignKey, text, UniqueConstraint, Index, CheckConstraint,
    Numeric, Date, func, JSON, or_, select,
    Computed,  # dipakai financial_transaction_sales_invoices.outstanding_amount (GENERATED ALWAYS AS)
    BigInteger, LargeBinary,  # isi lampiran asset_other_transaction_attachments
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID, JSONB
from sqlalchemy.exc import IntegrityError  # [BARU] dipakai upsert_bank_cash_exception (tabrakan unique index)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, column_property

# ============================================================
# KONFIGURASI DATABASE
# ============================================================

# [FIX] Backend sekarang FastAPI + React (bukan Streamlit lagi), jadi
# konfigurasi cukup dibaca langsung dari environment variable. Nilainya
# datang dari file .env yang di-load oleh load_dotenv() di main.py,
# SEBELUM modul ini di-import -- lihat catatan di main.py.
#
# DATABASE_URL wajib mengarah ke Supabase -- tidak ada fallback ke
# database lain. Kalau tidak di-set, backend gagal start dengan jelas
# (bukan jalan diam-diam pakai config yang salah).
def get_database_url():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "DATABASE_URL tidak diset! Buat file backend/.env (contoh di "
            "backend/.env.example) dan isi DATABASE_URL ke Supabase kamu."
        )
    return url

DATABASE_URL = get_database_url()
Base = declarative_base()

# connect_timeout: percobaan koneksi ke host yang tidak bisa dihubungi
# akan gagal dalam hitungan detik, bukan menggantung tanpa batas. Hanya
# berlaku utk dialect postgresql (opsi ini tidak dikenal oleh driver
# sqlite3, jadi harus dicabang berdasar engine yg akan dibuat).
_connect_args = {"connect_timeout": 5} if DATABASE_URL.startswith("postgresql") else {}

engine = create_engine(
    DATABASE_URL, echo=False, pool_pre_ping=True, pool_recycle=280,
    connect_args=_connect_args,
)
SessionLocal = sessionmaker(bind=engine)


# ------------------------------------------------------------
# Kunci periode (Year-End Closing). Trigger DB (migrations/33-*.py) menolak
# perubahan transaksi POSTED di periode yang sudah ditutup dengan pesan
# berawalan "PERIOD_LOCKED:". Banyak fungsi CRUD di file ini menelan error
# DB (return None -> endpoint menjawab "not found"), jadi pesannya dicatat di
# sini & middleware di main.py mengganti respon request itu jadi 409 yang
# jelas. `WADAH_KUNCI_PERIODE` diisi dict baru per request oleh middleware.
# (Dipulihkan 2026-11-18: sempat hilang di merge hendra; pesan_periode_terkunci
# sendiri didefinisikan lebih bawah -- dipanggil saat runtime, bukan saat import.)
# ------------------------------------------------------------
import contextvars
from sqlalchemy import event as _sa_event

WADAH_KUNCI_PERIODE: "contextvars.ContextVar[Optional[Dict[str, Any]]]" = contextvars.ContextVar("wadah_kunci_periode", default=None)


# ------------------------------------------------------------
# Generasi data (dipakai cache laporan FS: modules/financial_statements/fs_cache.py).
# Naik setiap kali proses ini meng-COMMIT penulisan (INSERT/UPDATE/DELETE/DDL), lewat ORM, bulk query, maupun
# SQL mentah, karena yang dipantau adalah statement di level engine. Penulisan dari proses lain (script impor,
# worker lain) tidak terlihat di sini; itu dibatasi oleh TTL cache (FS_CACHE_DETIK).
# ------------------------------------------------------------
import re as _re_gen
import re as _re
import threading as _threading_gen

_GENERASI_DATA = 0
_KUNCI_GENERASI = _threading_gen.Lock()
_POLA_TULIS = _re_gen.compile(r"^\s*(?:/\*.*?\*/\s*)*(?:insert|update|delete|truncate|copy|merge|alter|drop|create|with|call|do)\b", _re_gen.I | _re_gen.S)


# Rincian AR / AP yang bukan jurnal (nama, pasangan, tagihan saldo awal): buku besar tidak berubah, jadi hitungannya tidak perlu diulang.
_BUKAN_BUKU = _re_gen.compile(r"^\s*(?:insert\s+into|update|delete\s+from)\s+(?:finance_opening_items|finance_journal_items|finance_party_aliases|finance_party_not_same)\b", _re_gen.I)


def generasi_data() -> int:
    return _GENERASI_DATA


def tandai_data_berubah() -> None:
    global _GENERASI_DATA
    with _KUNCI_GENERASI:
        _GENERASI_DATA += 1


@_sa_event.listens_for(engine, "before_cursor_execute")
def _deteksi_penulisan(conn, cursor, statement, parameters, context, executemany):
    if _POLA_TULIS.match(statement or "") and not _BUKAN_BUKU.match(statement):
        conn.info["fs_tulis_belum_commit"] = True


@_sa_event.listens_for(engine, "commit")
def _generasi_saat_commit(conn):
    if conn.info.pop("fs_tulis_belum_commit", False):
        tandai_data_berubah()


@_sa_event.listens_for(engine, "rollback")
def _lupakan_penulisan_batal(conn):
    conn.info.pop("fs_tulis_belum_commit", None)


@_sa_event.listens_for(SessionLocal, "before_commit")
def _catat_buku_besar(session):
    # Dokumen posted yang berubah dicatat ke gl_entries dalam transaksi yang sama (migration 82).
    if engine.dialect.name == "postgresql":
        from modules.financial_statements import gl_ledger
        gl_ledger.proses_sebelum_commit(session)


@_sa_event.listens_for(SessionLocal, "before_flush")
def _rapikan_dimensi(session, flush_context, instances):
    # Ejaan cabang / departemen / proyek / cost center disamakan di semua jalur tulis (migration 83).
    if engine.dialect.name == "postgresql":
        from modules.financial_statements import dimensi
        dimensi.rapikan_sebelum_flush(session)


@_sa_event.listens_for(engine, "handle_error")
def _catat_periode_terkunci(ctx):
    wadah = WADAH_KUNCI_PERIODE.get()
    if wadah is None:
        return
    pesan = pesan_periode_terkunci(ctx.original_exception)
    if pesan:
        wadah["pesan"] = pesan


# ============================================================
# [FIX -- POINT 4] BULK UPSERT HELPER (dialect-aware)
# ============================================================
# Sebelumnya beberapa fungsi simpan_* melakukan 1 SELECT + 1 INSERT/UPDATE
# per baris di dalam loop Python (N+1 pattern) -- untuk COA/jurnal besar
# (ratusan akun x 12 bulan, atau ribuan baris rekening koran) ini jadi
# ratusan/ribuan round-trip ke database per panggilan, walau semuanya
# di-commit dalam 1 transaksi. Helper ini menggantikannya dengan SATU
# statement INSERT ... ON CONFLICT DO UPDATE yang mencakup semua baris
# sekaligus -- didukung native oleh SQLite (3.24+) & PostgreSQL (termasuk
# Supabase, lihat DATABASE_URL di atas), jadi dipilih berdasarkan
# engine.dialect.name supaya jalan di kedua environment (lokal & produksi)
# tanpa cabang kode manual di tiap fungsi pemanggil.
def _bulk_upsert(session, model, rows: List[Dict[str, Any]], index_elements: List[str],
                  update_cols: List[str]) -> int:
    """
    Insert-atau-update banyak baris sekaligus dalam 1 statement.

    model: kelas ORM (mis. RiwayatSaldoBulanan)
    rows: list of dict, tiap dict = 1 baris (harus mencakup semua kolom
          NOT NULL termasuk kolom index_elements)
    index_elements: nama kolom yang membentuk unique constraint (dipakai
          untuk deteksi konflik) -- HARUS sama persis dengan
          UniqueConstraint/PrimaryKey yang ada di model
    update_cols: nama kolom yang di-update kalau baris sudah ada
          (index_elements sendiri tidak perlu disertakan di sini)

    Return: jumlah baris yang diproses (insert atau update).
    """
    if not rows:
        return 0
    dialect = engine.dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        stmt = pg_insert(model.__table__).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=index_elements,
            set_={col: getattr(stmt.excluded, col) for col in update_cols},
        )
        session.execute(stmt)
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert
        stmt = sqlite_insert(model.__table__).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=index_elements,
            set_={col: getattr(stmt.excluded, col) for col in update_cols},
        )
        session.execute(stmt)
    else:
        # Fallback dialect lain yang tidak didukung ON CONFLICT native --
        # tetap benar secara hasil, walau kembali ke pola per-baris lama.
        for row in rows:
            filters = [getattr(model, k) == row[k] for k in index_elements]
            existing = session.query(model).filter(*filters).first()
            if existing:
                for col in update_cols:
                    setattr(existing, col, row[col])
            else:
                session.add(model(**row))
    return len(rows)

# ============================================================
# MODEL DATABASE
# ============================================================

class Client(Base):
    """
    [DIUBAH] Tabel `clients` di Supabase ternyata sudah dibuat manual lebih
    dulu dengan skema data legal perusahaan Indonesia (NIB, status PKP,
    klasifikasi lapangan usaha/KLU, dst) -- BUKAN skema generik lama di
    bawah. Supaya SEMUA fungsi lain di file ini (tambah_client,
    daftar_client, ambil_client, dst) dan semua endpoint di main.py TETAP
    JALAN TANPA DIUBAH, nama atribut Python di sini sengaja DIPERTAHANKAN
    sama seperti sebelumnya (nama, nomor_wa, industry, dst) -- yang
    berubah HANYA nama kolom fisik di database (argumen pertama Column()),
    lewat fitur aliasing bawaan SQLAlchemy.

    Kolom `lokasi` (skema lama) dipetakan ke `kota` (skema baru) sebagai
    padanan paling dekat -- kalau nanti butuh provinsi/kode_pos juga,
    tambahkan atribut baru terpisah (lihat kolom tambahan di bawah).

    Kolom `tipe` (skema lama -- dulu berarti jenis LAYANAN "accounting"
    vs "pajak") SENGAJA TIDAK dipetakan ke `tipe_badan_usaha` (skema baru
    -- berarti bentuk BADAN USAHA "PT"/"CV", konsep yang beda sama
    sekali). Untuk sementara `tipe` tidak lagi tersimpan ke database
    (nilainya cuma default di sisi Python) -- filter dbc.daftar_client(
    tipe=...) jadi tidak actually memfilter apa pun sampai kolom ini
    diputuskan mau diisi dari mana. Kalau nanti dibutuhkan lagi, tambah
    kolom baru khusus (mis. `tipe_layanan`) di tabel `clients`.

    Kolom `status` (skema lama -- berarti status KESEHATAN finansial
    client: Healthy/Stable/Attention Required/Critical, dipakai badge
    warna di halaman Clients) BEDA KONSEP dari `status` di skema baru
    (berarti status AKTIF/tidak-nya kerjasama, nilainya "aktif"). Supaya
    tidak saling menimpa, kolom fisik "status" TIDAK dipetakan ke atribut
    `status` lama -- lihat `status_kerjasama` di bawah untuk versi barunya.
    Atribut `status` (health) untuk sementara TIDAK tersimpan ke database
    (selalu None / fallback "Stable" di frontend) sampai dihitung otomatis
    dari data keuangan asli (health score), sesuai catatan yang sudah ada
    di clientsStore.tsx.
    """
    # [DIUBAH -- migrasi ke management_clients] Tabel `clients` (PK integer)
    # sudah digantikan total oleh `management_clients` (PK uuid), selaras
    # dengan `management_users`. Nama atribut Python di sini DIPERTAHANKAN
    # sama seperti sebelumnya (nama, nomor_wa, industry, dst) lewat
    # aliasing kolom, supaya kode lain (tambah_client, daftar_client,
    # endpoint main.py, dst) tetap jalan -- yang beda cuma nama tabel/
    # kolom fisik dan tipe primary key (uuid, bukan integer lagi). Lihat
    # migration_uuid_client_id.sql untuk migrasi datanya.
    __tablename__ = "management_clients"

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_code = Column(String(50), nullable=True)
    nama = Column("nama_client", String(255), nullable=False)
    lokasi = Column("kota", String(255), nullable=True)
    # [DIUBAH] Tidak lagi kolom fisik di DB -- lihat docstring di atas.
    tipe = "accounting"
    nomor_wa = Column("no_handphone", String(255), nullable=True)
    email = Column(String(255), nullable=True)
    industry = Column(String(255), nullable=True)
    # [DIUBAH] Health status (UI) TIDAK dipetakan ke kolom fisik "status"
    # -- lihat docstring. Tetap ada sebagai atribut Python (selalu None)
    # supaya kode lain yang baca client.status tidak error.
    status = None
    # [DIUBAH] akuntan_penanggung_jawab sekarang uuid, merujuk ke
    # management_users.id (dulu varchar nama bebas).
    assigned_accountant = Column("akuntan_penanggung_jawab", PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    contact_name = Column("nama_pic", String(255), nullable=True)
    npwp = Column(String(20), nullable=True)
    address = Column("alamat", Text, nullable=True)
    dibuat_at = Column("created_at", DateTime(timezone=True), server_default=text("now()"), nullable=True)
    diperbarui_at = Column("edited_at", DateTime(timezone=True), nullable=True)

    # [BARU] Kolom tambahan yang sudah ada di tabel Supabase, belum
    # dipakai UI lama tapi tersedia untuk ditampilkan belakangan.
    nama_panggilan = None  # [DIHAPUS] tidak ada lagi di management_clients
    tipe_badan_usaha = Column(String(255), nullable=True)
    nomor_akta_nib = Column(String(255), nullable=True)
    status_pkp = Column(Boolean, nullable=True)
    klasifikasi_lapangan_usaha = Column(String(255), nullable=True)
    no_telepon = Column(String(255), nullable=True)
    jabatan_pic = Column(String(255), nullable=True)
    provinsi = Column(String(255), nullable=True)
    kode_pos = Column(String(255), nullable=True)
    tahun_buku_mulai = Column(String(10), nullable=True)
    mata_uang_default = Column(String(10), nullable=True)
    # Status AKTIF/tidak-nya kerjasama (skema baru) -- beda dari health
    # status "status" (lama) yang sengaja tidak dipetakan, lihat docstring.
    status_kerjasama = Column("status", String(10), nullable=True)
    tanggal_mulai_kerjasama = Column(DateTime, nullable=True)
    # [DIUBAH] created_by/edited_by/deleted_by sekarang uuid -> management_users
    dibuat_oleh = Column("created_by", PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    diperbarui_oleh = Column("edited_by", PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    # old_client_id (kolom backfill sementara di Supabase playground-hendra)
    # sengaja TIDAK dipetakan -- kolomnya tidak ada di DB playground-willi.
    # [BARU] logo perusahaan (data URL base64, maks ~400KB) untuk kop
    # dokumen cetak -- lihat root/ddl-table & clients_v1.py.
    logo = Column(Text, nullable=True)



# ============================================================
# ACCOUNTING CORE V2 — additive, tidak mengganti tabel legacy
# ============================================================

class StandardAccount(Base):
    """Taxonomy akun universal sistem. Nomor/nama akun client tetap di tabel Coa."""
    __tablename__ = "management_standard_accounts"

    id = Column(Integer, primary_key=True)
    standard_code = Column(String(100), unique=True, nullable=False, index=True)
    standard_name = Column(String(200), nullable=False)
    account_class = Column(String(30), nullable=False)  # ASET/LIABILITAS/EKUITAS/PENDAPATAN/BEBAN
    account_subtype = Column(String(100), nullable=True)
    normal_balance = Column(String(10), nullable=True)
    fs_statement = Column(String(30), nullable=True)  # BALANCE_SHEET / PROFIT_LOSS
    fs_group = Column(String(100), nullable=True)
    fs_line = Column(String(150), nullable=True)
    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)


class AccountRole(Base):
    """Semantic role yang dipakai posting engine, bukan nomor akun hard-coded."""
    __tablename__ = "management_account_roles"

    id = Column(Integer, primary_key=True)
    role_code = Column(String(80), unique=True, nullable=False, index=True)
    role_name = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)
    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)


class CoaStandardMapping(Base):
    """Mapping COA asli client ke StandardAccount."""
    __tablename__ = "management_coa_standard_mapping"
    __table_args__ = (
        UniqueConstraint("client_id", "coa_id", name="uq_coa_standard_mapping_client_coa"),
        Index("idx_coa_standard_mapping_client", "client_id"),
    )

    id = Column(Integer, primary_key=True)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    coa_id = Column(PG_UUID(as_uuid=False), nullable=False)
    standard_account_id = Column(Integer, ForeignKey("management_standard_accounts.id"), nullable=False)
    active = Column(Boolean, default=True, nullable=False)
    effective_from = Column(Date, nullable=True)
    effective_to = Column(Date, nullable=True)
    mapped_by = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)


class CompanyAccountRole(Base):
    """Mapping AccountRole universal ke akun aktual masing-masing company/client."""
    __tablename__ = "management_company_account_roles"
    __table_args__ = (
        UniqueConstraint("client_id", "role_id", name="uq_company_account_role"),
        Index("idx_company_account_roles_client", "client_id"),
    )

    id = Column(Integer, primary_key=True)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    role_id = Column(Integer, ForeignKey("management_account_roles.id"), nullable=False)
    coa_id = Column(PG_UUID(as_uuid=False), nullable=False)
    active = Column(Boolean, default=True, nullable=False)
    effective_from = Column(Date, nullable=True)
    effective_to = Column(Date, nullable=True)
    assigned_by = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)


    # [CATATAN] SENGAJA tidak ada UniqueConstraint di sini -- riwayat
    # boleh berisi banyak baris utk kombinasi (client_id, kode_bank,
    # periode) yang sama (satu per upload/revisi). "Batch aktif" utk
    # kombinasi itu ditentukan lewat query (status == "aktif", diambil
    # yang dibuat_at PALING BARU) di ambil_batch_aktif() di bawah, bukan
    # lewat constraint DB -- karena SATU kombinasi bisa berpindah status
    # aktif berkali-kali seiring waktu (revisi demi revisi).


class AuditLog(Base):
    # [DIUBAH -- migrasi ke management_audit_trails] `audit_log` (lama)
    # digantikan `management_audit_trails`. Struktur beda konsep (dulu
    # per-client: client_id/aksi/detail; sekarang per-user: id_user/ip/
    # action/menu) -- atas permintaan user, client_id DITAMBAHKAN ke
    # management_audit_trails supaya tracking "aksi di client mana"
    # tidak hilang. Nama atribut Python (user, aksi, detail, dibuat_at)
    # dipertahankan lewat aliasing supaya kode lama yang memanggil
    # catat_audit_log(...) tidak perlu diubah semua.
    __tablename__ = "management_audit_trails"

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    id_user = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=False)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    # [DIUBAH] "user" (dulu: nama/username string bebas) TIDAK PUNYA
    # padanan kolom lagi -- management_audit_trails pakai id_user (uuid,
    # FK ke management_users) sebagai identitas pelaku, bukan string
    # nama bebas. Kode lama yang men-set audit.user = "<nama>" perlu
    # diubah kirim id_user (uuid) langsung; atribut ini sengaja
    # dikosongkan (bukan dialiaskan ke kolom lain) supaya tidak
    # tersimpan salah tempat.
    user = None
    aksi = Column("action", String(255), nullable=True)
    menu = Column(String(255), nullable=True)
    ip = Column(String(255), nullable=True)
    # [DIHAPUS] "detail" (JSON bebas) tidak ada kolom padanan di
    # management_audit_trails -- untuk sementara TIDAK tersimpan ke DB
    # (selalu None) sampai diputuskan mau disimpan di kolom mana.
    detail = None
    dibuat_at = Column("timestamp", DateTime, nullable=False, default=datetime.now)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    updated_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)

class User(Base):
    """Menggantikan tabel `users` (lama) -- lihat root/ddl-table untuk DDL
    aslinya. Primary key UUID (`id_user`, default gen_random_uuid() di
    sisi Postgres), bukan lagi integer auto-increment. Tidak ada kolom
    `aktif` boolean lagi -- dipakai pola soft-delete via `deleted_at`
    (NULL = aktif, terisi = nonaktif/dihapus).

    Kolom `username`/`password_hash` SENGAJA ditambahkan ke DDL aslinya
    (tidak ada di draft ddl-table pertama) -- tanpa itu tidak ada cara
    tabel ini dipakai untuk login. Lihat migrations/xxx_management_users_auth.sql.
    """
    __tablename__ = "management_users"

    # PK fisik di DB playground-willi bernama "id_user". (Di Supabase
    # playground-hendra kolom ini sudah di-rename jadi "id" -- kalau DB
    # disatukan ke sana, ganti jadi Column("id", ...) + semua FK
    # "management_users.id_user" -> "management_users.id".)
    id_user = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    username = Column(String(100), nullable=False, unique=True)
    password_hash = Column(String(255), nullable=False)
    nama_user = Column(String(255), nullable=False)
    alamat_user = Column(String(255), nullable=True)
    telp_user = Column(String(255), nullable=True)
    role = Column(String(50), nullable=False)
    access = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    # Kolom fisik di DB playground-willi: updated_at (di Supabase hendra: edited_at).
    updated_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    # [BARU] kolom audit & relasi client tunggal, ditambahkan di migrasi
    # management_users terbaru.
    created_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    # Kolom fisik di DB playground-willi: updated_by (di Supabase hendra: edited_by).
    updated_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    # [BARU -- migrations/26] Settings > User Management. is_active=false -> tidak bisa login.
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    is_member = Column(Boolean, nullable=False, default=False, server_default=text("false"))


# [DIHAPUS] class ManagementClient & ManagementAuditTrail (dari playground-willi)
# duplikat pemetaan ke tabel yang sama dengan Client (di atas) & AuditLog (di
# bawah) -- dikonsolidasikan ke Client/AuditLog karena keduanya jauh lebih
# terintegrasi (dipakai main.py + 16 relationship lain). Fungsi CRUD
# create_management_client/list_management_clients/dst di bawah sekarang
# jalan di atas Client, bukan class terpisah lagi.


# ============================================================
# TRANSACTIONS > SALES -- DDL: root/ddl-table (bagian
# "FITUR TRANSACTIONS > SALES"), lihat komentar panjang di sana untuk
# alasan desain (kenapa 1 tabel invoice dipakai 3 tab sekaligus, kenapa
# tidak ada tabel customer master, dst). client_id di SELURUH tabel di
# bawah reference ke management_users(id_user) -- BUKAN management_clients
# ataupun clients(id) lama -- karena akun client (client_lv_1..9, lihat
# RBAC.md) direpresentasikan sebagai baris management_users itu sendiri.
# ============================================================

class SalesSourceFile(Base):
    """File yang diupload di tab "Source Data" + hasil ekstraksi/mapping AI."""
    __tablename__ = "financial_transaction_sales_source_files"
    __table_args__ = (
        Index("idx_sales_source_files_client", "client_id"),
        Index("idx_sales_source_files_management_client", "management_client_id"),
        Index("idx_sales_source_files_template", "template_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    # [BARU] Klien (perusahaan) yang laporannya sedang diupload -- WAJIB
    # diisi user lewat dropdown saat upload (lihat SALES_IMPORT_TEMPLATES.md
    # di root). BEDA dari client_id di atas (management_users, akun yang
    # login/upload) -- ini dipakai sebagai key pencocokan/pembuatan
    # template di SalesImportTemplate.
    management_client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    file_name = Column(String(255), nullable=False)
    file_type = Column(String(20), nullable=True)
    storage_path = Column(Text, nullable=True)
    period_label = Column(String(50), nullable=True)
    customer_hint = Column(String(255), nullable=True)
    rows_detected = Column(Integer, nullable=False, default=0)
    rows_valid = Column(Integer, nullable=False, default=0)
    rows_invalid = Column(Integer, nullable=False, default=0)
    duplicate_count = Column(Integer, nullable=False, default=0)
    status_ekstraksi = Column(String(20), nullable=False, default="Diproses")
    status_mapping = Column(String(20), nullable=False, default="Diproses")
    confidence_score = Column(Numeric(5, 2), nullable=True)
    dpp_total = Column(Numeric(24, 2), nullable=False, default=0)
    ppn_total = Column(Numeric(24, 2), nullable=False, default=0)
    grand_total = Column(Numeric(24, 2), nullable=False, default=0)
    extraction_duration_ms = Column(Integer, nullable=True)
    ai_model_version = Column(String(50), nullable=True)
    mapping_rules = Column(JSONB, nullable=True)
    # [BARU] Template pola kolom yang dipakai/cocok untuk file ini (lihat
    # SalesImportTemplate di bawah) -- NULL kalau belum ada template yang
    # cocok, atau kalau file jenis ini (mis. PDF) belum didukung
    # pembelajaran pola.
    template_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_sales_import_templates.id"), nullable=True)
    processed_by = Column(String(255), nullable=True)
    uploaded_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    uploaded_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class SalesSourceRow(Base):
    """Baris mentah per file (hasil parsing sebelum jadi invoice resmi)."""
    __tablename__ = "financial_transaction_sales_source_rows"
    __table_args__ = (
        UniqueConstraint("source_file_id", "row_no", name="uq_sales_source_rows_file_row"),
        Index("idx_sales_source_rows_file", "source_file_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    source_file_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_sales_source_files.id", ondelete="CASCADE"), nullable=False)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    row_no = Column(Integer, nullable=False)
    tanggal = Column(Date, nullable=True)
    no_invoice = Column(String(100), nullable=True)
    nama_customer = Column(String(255), nullable=True)
    cabang = Column(String(100), nullable=True)
    dpp = Column(Numeric(24, 2), nullable=False, default=0)
    ppn = Column(Numeric(24, 2), nullable=False, default=0)
    total = Column(Numeric(24, 2), nullable=False, default=0)
    is_valid = Column(Boolean, nullable=False, default=True)
    validation_notes = Column(Text, nullable=True)
    is_duplicate_candidate = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class SalesInvoice(Base):
    """Entitas inti: satu baris = satu invoice/transaksi penjualan. Dipakai
    bersama oleh tab Sales Transaction, Journal Preview, dan Posted."""
    __tablename__ = "financial_transaction_sales_invoices"
    __table_args__ = (
        UniqueConstraint("client_id", "invoice_no", name="uq_sales_invoices_client_no"),
        Index("idx_sales_invoices_client_status", "client_id", "posting_status"),
        Index("idx_sales_invoices_client_date", "client_id", "invoice_date"),
        Index("idx_sales_invoices_client_cabang", "client_id", "cabang"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    # [BARU] Klien (perusahaan, management_clients) pemilik transaksi -- dipakai
    # filter per client di Financial Statements. BEDA dari client_id di atas
    # (management_users, akun yang login). Lihat migrations/14-*.py.
    management_client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True, index=True)
    invoice_no = Column(String(100), nullable=False)
    invoice_date = Column(Date, nullable=False)
    due_date = Column(Date, nullable=True)
    customer_name = Column(String(255), nullable=False)
    customer_npwp = Column(String(30), nullable=True)
    description = Column(Text, nullable=True)
    transaction_type = Column(String(50), nullable=True)
    project_name = Column(String(255), nullable=True)
    sales_person = Column(String(255), nullable=True)
    term_of_payment = Column(String(50), nullable=True)
    # Cabang tempat transaksi terjadi (teks bebas, mis. "Jakarta"). NULL =
    # belum ditentukan. Ditambahkan lewat migrations/add_cabang_to_sales_invoices.py.
    cabang = Column(String(100), nullable=True)
    dpp = Column(Numeric(24, 2), nullable=False, default=0)
    ppn = Column(Numeric(24, 2), nullable=False, default=0)
    pph = Column(Numeric(24, 2), nullable=False, default=0)
    gross_amount = Column(Numeric(24, 2), nullable=False, default=0)
    paid_amount = Column(Numeric(24, 2), nullable=False, default=0)
    outstanding_amount = Column(Numeric(24, 2), Computed("gross_amount - paid_amount", persisted=True))
    # [BARU - migration 57] Mata uang asing. dpp/ppn/gross_amount/paid_amount SELALU dalam IDR (buku besar IDR).
    # currency 'IDR' = invoice biasa (exchange_rate 1, foreign_amount NULL). Invoice valas: foreign_amount =
    # total tagihan dalam mata uang asing, exchange_rate = IDR per 1 unit pada tanggal invoice (kurs pencatatan).
    currency = Column(String(10), nullable=False, default="IDR", server_default=text("'IDR'"))
    exchange_rate = Column(Numeric(24, 6), nullable=False, default=1, server_default=text("1"))
    foreign_amount = Column(Numeric(24, 2), nullable=True)
    tax_invoice_status = Column(String(30), nullable=False, default="Belum Terbit Faktur")
    # [BARU] Dokumen saldo awal dari import Opening AR/AP (migration 46): ikut di
    # AR/AP & pelunasan Cash & Bank, tapi TIDAK dibaca GL & tidak tampil di daftar modul.
    is_opening_balance = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    opening_import_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa_opening_balance_imports.id"), nullable=True)
    posting_status = Column(String(20), nullable=False, default="Draft")
    reconcile_status = Column(String(20), nullable=False, default="Unreconciled")
    journal_sync_status = Column(String(20), nullable=False, default="Pending")
    journal_entry_id = Column(PG_UUID(as_uuid=False), nullable=True)
    source_row_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_sales_source_rows.id"), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class SalesAccountMapping(Base):
    """Pemetaan akun (Piutang/Pendapatan/PPN/PPh) per invoice -- 1:1, tab
    "Accounting Classification" di Journal Preview."""
    __tablename__ = "financial_transaction_sales_account_mappings"

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    invoice_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_sales_invoices.id", ondelete="CASCADE"), nullable=False, unique=True)
    piutang_account_code = Column(String(50), nullable=False)
    piutang_account_name = Column(String(200), nullable=True)
    pendapatan_account_code = Column(String(50), nullable=False)
    pendapatan_account_name = Column(String(200), nullable=True)
    ppn_account_code = Column(String(50), nullable=True)
    ppn_account_name = Column(String(200), nullable=True)
    pph_account_code = Column(String(50), nullable=True)
    pph_account_name = Column(String(200), nullable=True)
    is_ai_suggested = Column(Boolean, nullable=False, default=True)
    ai_confidence = Column(Numeric(5, 2), nullable=True)
    mapped_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    mapped_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class SalesException(Base):
    """Antrean review tab "Exceptions" -- transaksi/baris sumber yang
    perlu ditinjau manusia sebelum lanjut diposting."""
    __tablename__ = "financial_transaction_sales_exceptions"
    __table_args__ = (
        Index("idx_sales_exceptions_client_status", "client_id", "status"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    invoice_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_sales_invoices.id"), nullable=True)
    source_row_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_sales_source_rows.id"), nullable=True)
    exception_type = Column(String(100), nullable=False)
    priority = Column(String(10), nullable=False, default="Medium")
    status = Column(String(20), nullable=False, default="Open")
    ai_confidence = Column(Numeric(5, 2), nullable=True)
    ai_suggestion = Column(Text, nullable=True)
    source_snippet = Column(JSONB, nullable=True)
    assigned_to = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolved_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class SalesActivityLog(Base):
    """Jejak aktivitas khusus modul Sales (mis. "Aktivitas Posting
    Terbaru" di tab Posted) -- levelnya per-invoice/per-jurnal, beda dari
    management_audit_trails yang levelnya per-user/menu."""
    __tablename__ = "financial_transaction_sales_activity_log"
    __table_args__ = (
        Index("idx_sales_activity_log_invoice", "invoice_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    invoice_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_sales_invoices.id"), nullable=True)
    event_type = Column(String(50), nullable=False)
    description = Column(Text, nullable=False)
    reference_no = Column(String(100), nullable=True)
    performed_by = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class SalesImportTemplate(Base):
    """Pola kolom file laporan penjualan (CSV/Excel) yang sudah "dipelajari"
    untuk 1 klien -- dipakai ulang otomatis (tanpa panggil AI lagi) begitu
    file berikutnya dari klien+format yang sama diupload. Lihat
    SALES_IMPORT_TEMPLATES.md di root untuk alur lengkapnya.

    client_id di sini SENGAJA reference ke management_clients (BUKAN
    management_users seperti tabel Sales lain) -- pola kolom laporan
    adalah properti PERUSAHAAN klien itu sendiri, bukan akun yang
    kebetulan login & upload.
    """
    __tablename__ = "financial_transaction_sales_import_templates"
    __table_args__ = (
        UniqueConstraint("client_id", "file_type", "column_signature_hash", name="uq_sales_import_templates_signature"),
        Index("idx_sales_import_templates_client", "client_id"),
        Index("idx_sales_import_templates_client_code", "client_code"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    client_code = Column(String(50), nullable=False)
    file_type = Column(String(20), nullable=False)
    sheet_name = Column(String(255), nullable=True)
    header_row_index = Column(Integer, nullable=False, default=1)
    data_start_row_index = Column(Integer, nullable=False, default=2)
    column_signature_hash = Column(String(64), nullable=False)
    header_columns = Column(JSONB, nullable=False)
    mapping_rules = Column(JSONB, nullable=False)
    detected_by = Column(String(20), nullable=False, default="ai")
    ai_model_version = Column(String(50), nullable=True)
    ai_confidence = Column(Numeric(5, 2), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    usage_count = Column(Integer, nullable=False, default=0)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


# ============================================================
# FITUR TRANSACTIONS > JOURNAL ENTRY (DDL: root/ddl-table bagian "FITUR
# TRANSACTIONS > JOURNAL ENTRY", frontend: src/app/transactions/
# journal-entry/*). Pola sama persis dengan 6 tabel Sales di atas --
# client_id reference ke management_users(id_user), audit columns
# created_at/by, edited_at/by, deleted_at/by.
# ============================================================

class JournalEntrySourceRecord(Base):
    """Registri transaksi dari modul lain (Sales/Purchase/Payroll/Bank/
    Cash/Expense/Inventory/Fixed Assets/Tax/Manual) yang berpotensi/sudah
    dijadikan Journal Entry -- tab "Source Data"."""
    __tablename__ = "financial_transaction_journal_entry_source_records"
    __table_args__ = (
        UniqueConstraint("client_id", "source_code", name="uq_je_source_records_client_code"),
        Index("idx_je_source_records_client_status", "client_id", "mapping_status"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    source_code = Column(String(100), nullable=False)
    source_type = Column(String(20), nullable=False)
    source_date = Column(Date, nullable=True)
    description = Column(Text, nullable=True)
    amount = Column(Numeric(24, 2), nullable=False, default=0)
    currency = Column(String(10), nullable=False, default="IDR")
    related_account_code = Column(String(50), nullable=True)
    related_account_name = Column(String(200), nullable=True)
    party_name = Column(String(255), nullable=True)
    mapping_status = Column(String(20), nullable=False, default="Imported")
    sync_status = Column(String(20), nullable=False, default="Manual")
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class JournalEntryDraft(Base):
    """Entitas inti: header Journal Entry (draft sampai benar-benar
    diposting ke journal_entries native/Accounting Core V2). Dipakai
    bersama oleh tab JE Transaction, Journal Preview, Exceptions (via
    query), dan Posted."""
    __tablename__ = "financial_transaction_journal_entry_drafts"
    __table_args__ = (
        # Nomor jurnal unik PER KLIEN (migration 61). Dulu UNIQUE (client_id, je_number), padahal
        # client_id = id user yang login -> 1 user posting OB-<FY>-HO di 2 klien bentrok (500).
        Index("uq_je_drafts_mclient_number", "management_client_id", "je_number", unique=True,
              postgresql_where=text("deleted_at IS NULL")),
        Index("idx_je_drafts_client_status", "client_id", "status"),
        Index("idx_je_drafts_client_date", "client_id", "entry_date"),
        Index("idx_je_drafts_source_record", "source_record_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    # [BARU] Klien (perusahaan, management_clients) pemilik transaksi -- dipakai
    # filter per client di Financial Statements. BEDA dari client_id di atas
    # (management_users, akun yang login). Lihat migrations/14-*.py.
    management_client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True, index=True)
    je_number = Column(String(100), nullable=False)
    entry_date = Column(Date, nullable=False)
    posting_date = Column(Date, nullable=True)
    period_label = Column(String(50), nullable=False)
    description = Column(Text, nullable=True)
    source_type = Column(String(20), nullable=False, default="Manual")
    source_reference = Column(String(100), nullable=True)
    source_record_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_source_records.id"), nullable=True)
    total_debit = Column(Numeric(24, 2), nullable=False, default=0)
    total_credit = Column(Numeric(24, 2), nullable=False, default=0)
    currency = Column(String(10), nullable=False, default="IDR")
    status = Column(String(20), nullable=False, default="draft")
    created_by_name = Column(String(255), nullable=True)
    reviewed_by_name = Column(String(255), nullable=True)
    approved_by_name = Column(String(255), nullable=True)
    notes = Column(Text, nullable=True)
    journal_entry_id = Column(PG_UUID(as_uuid=False), nullable=True)
    # [BARU] Penanda jurnal penyesuaian (adjusting entry) -- dibaca Reports > Adjustment.
    # source_type = ASAL jurnal, is_adjustment = JENIS jurnal. Lihat migrations/63-*.py.
    is_adjustment = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    # [migration 64] Kategori adjustment (Accrual / Depreciation / Prepaid / Deferred / Reclass / Tax / Other) dan
    # nomor JE asal kalau jurnal ini adalah jurnal pembalik (reversal) otomatis.
    adjustment_category = Column(String(30), nullable=True)
    reversal_of = Column(String(100), nullable=True)
    auto_reverse = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    approved_by_id = Column(PG_UUID(as_uuid=False), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class JeControlSetting(Base):
    __tablename__ = "je_control_settings"
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), primary_key=True)
    allow_self_approval = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime(timezone=True))
    updated_by = Column(PG_UUID(as_uuid=False))


class JeMonthLock(Base):
    __tablename__ = "je_month_locks"
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), primary_key=True)
    month = Column(Date, primary_key=True)
    locked = Column(Boolean, nullable=False, default=True)
    reason = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True))
    updated_by = Column(PG_UUID(as_uuid=False))


class JeControlAudit(Base):
    __tablename__ = "je_control_audit"
    id = Column(PG_UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4()))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    action = Column(String(40), nullable=False)
    detail = Column(Text, nullable=False)
    actor_id = Column(PG_UUID(as_uuid=False))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"))


class JeAttachment(Base):
    __tablename__ = "je_attachments"
    id = Column(PG_UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4()))
    draft_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_drafts.id"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    size = Column(Integer, nullable=False)
    content = Column(LargeBinary, nullable=False)
    created_by = Column(PG_UUID(as_uuid=False))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"))


class JeSchedule(Base):
    __tablename__ = "je_schedules"
    __table_args__ = (UniqueConstraint("source_id", "kind", name="uq_je_schedule_source_kind"),)
    id = Column(PG_UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4()))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False, index=True)
    source_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_drafts.id"), nullable=False)
    kind = Column(String(20), nullable=False)
    name = Column(String(150), nullable=False)
    next_date = Column(Date, nullable=False, index=True)
    end_date = Column(Date, nullable=False)
    day_of_month = Column(Integer, nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    error = Column(Text)
    created_by = Column(PG_UUID(as_uuid=False))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"))


def je_company_lock(session, company):
    if company:
        session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:company, 0))"), {"company": str(company)})


class JournalEntryDraftLine(Base):
    """Baris debit/kredit per draft (tab Journal Preview & detail panel).
    Begitu draft diposting, baris ini DICERMINKAN jadi journal_lines resmi
    (Accounting Core V2), bukan dipindah/dihapus -- draft tetap tersimpan
    sbg riwayat."""
    __tablename__ = "financial_transaction_journal_entry_draft_lines"
    __table_args__ = (
        UniqueConstraint("draft_id", "line_no", name="uq_je_draft_lines_draft_no"),
        Index("idx_je_draft_lines_draft", "draft_id"),
        Index("idx_je_draft_lines_client_account", "client_id", "account_code"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    draft_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_drafts.id", ondelete="CASCADE"), nullable=False)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    line_no = Column(Integer, nullable=False)
    account_code = Column(String(50), nullable=False)
    account_name = Column(String(200), nullable=True)
    description = Column(Text, nullable=True)
    debit = Column(Numeric(24, 2), nullable=False, default=0)
    credit = Column(Numeric(24, 2), nullable=False, default=0)
    party = Column(String(200), nullable=True)  # [migration 87] vendor / customer baris ini
    cost_center = Column(String(100), nullable=True)
    branch = Column(String(150), nullable=True)
    department = Column(String(150), nullable=True)
    project = Column(String(150), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class JournalEntryActivityLog(Base):
    """Jejak aktivitas khusus modul Journal Entry (tab Overview -> "Recent
    Activity"). Sama perannya dgn SalesActivityLog -- append-only."""
    __tablename__ = "financial_transaction_journal_entry_activity_log"
    __table_args__ = (
        Index("idx_je_activity_log_draft", "draft_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    draft_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_drafts.id"), nullable=True)
    je_number = Column(String(100), nullable=True)
    event_type = Column(String(50), nullable=False)
    description = Column(Text, nullable=False)
    status_snapshot = Column(String(20), nullable=True)
    performed_by = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class JournalEntryImportTemplate(Base):
    """Pola kolom file laporan jurnal (CSV/Excel) yang sudah "dipelajari"
    untuk 1 klien -- dipakai ulang otomatis (tanpa mengulang analisis
    manual) begitu file berikutnya dari klien+format yang sama diupload.
    Bentuk & peran PERSIS sama dengan SalesImportTemplate (lihat
    SALES_IMPORT_TEMPLATES.md di root untuk alur lengkapnya), cuma versi
    Journal Entry -- sengaja tabel TERPISAH (bukan dipakai bersama dengan
    financial_transaction_sales_import_templates) supaya pola kolom Sales
    dan Journal Entry tidak saling bentrok/mencemari pencocokan satu sama
    lain walau kebetulan sama-sama milik klien yang sama.

    client_id di sini SENGAJA reference ke management_clients (BUKAN
    management_users seperti 4 tabel Journal Entry lain) -- pola kolom
    laporan adalah properti PERUSAHAAN klien itu sendiri, bukan akun yang
    kebetulan login & upload. Alasan sama persis dengan SalesImportTemplate.
    """
    __tablename__ = "financial_transaction_journal_entry_import_templates"
    __table_args__ = (
        UniqueConstraint("client_id", "file_type", "column_signature_hash", name="uq_je_import_templates_signature"),
        Index("idx_je_import_templates_client", "client_id"),
        Index("idx_je_import_templates_client_code", "client_code"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    client_code = Column(String(50), nullable=False)
    file_type = Column(String(20), nullable=False)
    sheet_name = Column(String(255), nullable=True)
    header_row_index = Column(Integer, nullable=False, default=1)
    data_start_row_index = Column(Integer, nullable=False, default=2)
    column_signature_hash = Column(String(64), nullable=False)
    header_columns = Column(JSONB, nullable=False)
    mapping_rules = Column(JSONB, nullable=False)
    detected_by = Column(String(20), nullable=False, default="ai")
    ai_model_version = Column(String(50), nullable=True)
    ai_confidence = Column(Numeric(5, 2), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    usage_count = Column(Integer, nullable=False, default=0)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


# ============================================================
# FITUR TRANSACTIONS > PURCHASE (DDL: root/ddl-table bagian "FITUR
# TRANSACTIONS > PURCHASE", frontend: src/app/transactions/purchase/*).
# Pola gabungan Sales (entitas inti 1 tabel dipakai lintas-tab) & Journal
# Entry (source record registri + child lines + exceptions bertabel
# sendiri) -- lihat komentar lengkap di kepala bagian DDL-nya.
# ============================================================

class PurchaseSourceRecord(Base):
    """Registri transaksi sumber (PO/Vendor Invoice/Goods Receipt/dst)
    yang berpotensi/sudah dijadikan Purchase Transaction -- tab "Source
    Data"."""
    __tablename__ = "financial_transaction_purchase_source_records"
    __table_args__ = (
        UniqueConstraint("client_id", "source_code", name="uq_purchase_source_records_client_code"),
        Index("idx_purchase_source_records_client_status", "client_id", "status"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    source_code = Column(String(100), nullable=False)
    source_type = Column(String(30), nullable=False)
    vendor_name = Column(String(255), nullable=False)
    vendor_code = Column(String(50), nullable=True)
    source_date = Column(Date, nullable=True)
    invoice_number = Column(String(100), nullable=True)
    po_number = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    amount = Column(Numeric(24, 2), nullable=False, default=0)
    tax_amount = Column(Numeric(24, 2), nullable=False, default=0)
    total_amount = Column(Numeric(24, 2), nullable=False, default=0)
    currency = Column(String(10), nullable=False, default="IDR")
    status = Column(String(20), nullable=False, default="Imported")
    validation_status = Column(String(20), nullable=False, default="Pending Validation")
    period_label = Column(String(50), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class JournalEntrySourceFile(Base):
    """File laporan jurnal (CSV/Excel) yang diupload di tab "Source Data"
    Journal Entry + hasil ekstraksi/pencocokan template -- versi Journal Entry
    dari PurchaseSourceFile (bentuk kolom & alurnya sengaja SAMA). Beda dengan
    JournalEntrySourceRecord (registri transaksi modul lain). Status memakai
    label Inggris langsung (Completed / Processing / Needs Review / Failed)
    karena UI tab Journal Entry hardcode Inggris."""
    __tablename__ = "financial_transaction_journal_entry_source_files"
    __table_args__ = (
        Index("idx_je_source_files_client", "client_id"),
        Index("idx_je_source_files_management_client", "management_client_id"),
        Index("idx_je_source_files_template", "template_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    # Sama seperti Purchase: client_id = company (management_clients) -- BUKAN id user.
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    management_client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    file_name = Column(String(255), nullable=False)
    file_type = Column(String(20), nullable=True)
    period_label = Column(String(50), nullable=True)
    rows_detected = Column(Integer, nullable=False, default=0)   # jumlah journal entry (voucher) terdeteksi
    rows_valid = Column(Integer, nullable=False, default=0)
    rows_invalid = Column(Integer, nullable=False, default=0)
    duplicate_count = Column(Integer, nullable=False, default=0)
    status_ekstraksi = Column(String(20), nullable=False, default="Processing")
    status_mapping = Column(String(20), nullable=False, default="Processing")
    confidence_score = Column(Numeric(5, 2), nullable=True)
    debit_total = Column(Numeric(24, 2), nullable=False, default=0)
    credit_total = Column(Numeric(24, 2), nullable=False, default=0)
    extraction_duration_ms = Column(Integer, nullable=True)
    ai_model_version = Column(String(50), nullable=True)
    mapping_rules = Column(JSONB, nullable=True)
    template_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_import_templates.id"), nullable=True)
    processed_by = Column(String(255), nullable=True)
    uploaded_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    uploaded_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class JournalEntrySourceRow(Base):
    """1 baris = 1 journal entry (1 VOUCHER, multi-baris debit/kredit) hasil
    parsing 1 file -- staging SEBELUM jadi draft JE resmi (tombol "Create
    Journal" = promote). `payload` menyimpan header + semua baris debit/kredit
    supaya promote tidak perlu membaca ulang file."""
    __tablename__ = "financial_transaction_journal_entry_source_rows"
    __table_args__ = (
        UniqueConstraint("source_file_id", "row_no", name="uq_je_source_rows_file_row"),
        Index("idx_je_source_rows_file", "source_file_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    source_file_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_source_files.id", ondelete="CASCADE"), nullable=False)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    row_no = Column(Integer, nullable=False)
    tanggal = Column(Date, nullable=True)
    je_number = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    source_type = Column(String(20), nullable=True)
    line_count = Column(Integer, nullable=False, default=0)
    debit_total = Column(Numeric(24, 2), nullable=False, default=0)
    credit_total = Column(Numeric(24, 2), nullable=False, default=0)
    is_valid = Column(Boolean, nullable=False, default=True)
    validation_notes = Column(Text, nullable=True)
    is_duplicate_candidate = Column(Boolean, nullable=False, default=False)
    payload = Column(JSONB, nullable=True)
    # Terisi saat baris dipromosikan jadi draft JE (penanda "sudah pernah dipromosikan").
    draft_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_drafts.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class JournalEntryCoaAlias(Base):
    """Pemetaan kode akun file import Journal Entry -> akun COA company yang DISIMPAN PERMANEN (nomor 2 pasca tahap 3).
    Dibuat saat user menekan Apply di modal Match Accounts dengan opsi "Remember" aktif. Dipakai otomatis saat upload
    file berikutnya dan saat Re-check / Create Journal. Hanya berlaku untuk kode yang TIDAK valid di COA (kode yang
    belakangan ada di COA mengalahkan alias). Migration: 68-create_journal_entry_coa_aliases.py."""
    __tablename__ = "financial_transaction_journal_entry_coa_aliases"
    __table_args__ = (
        Index("idx_je_coa_alias_client", "management_client_id"),
        Index("uq_je_coa_alias_client_code", "management_client_id", "source_code_key",
              unique=True, postgresql_where=text("deleted_at IS NULL")),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    management_client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    source_code = Column(String(100), nullable=False)        # kode persis seperti di file
    source_code_key = Column(String(100), nullable=False)    # huruf kecil -- kunci pencocokan
    source_name = Column(String(255), nullable=True)         # nama akun di file (info saja)
    target_acc_no = Column(String(50), nullable=False)       # acc_no akun COA tujuan
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class PurchaseSourceFile(Base):
    """File laporan pembelian yang diupload di tab "Source Data" Purchase +
    hasil ekstraksi/pencocokan template -- versi Purchase dari
    SalesSourceFile (bentuk kolom & alurnya sengaja SAMA). Beda dengan
    PurchaseSourceRecord (registri dokumen PO/Invoice/GR)."""
    __tablename__ = "financial_transaction_purchase_source_files"
    __table_args__ = (
        Index("idx_purchase_source_files_client", "client_id"),
        Index("idx_purchase_source_files_management_client", "management_client_id"),
        Index("idx_purchase_source_files_template", "template_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    # Company (management_clients) yang laporannya diupload -- dari dropdown
    # "Switch Company" di header; key pencocokan Purchase Import Template.
    management_client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    file_name = Column(String(255), nullable=False)
    file_type = Column(String(20), nullable=True)
    period_label = Column(String(50), nullable=True)
    vendor_hint = Column(String(255), nullable=True)
    rows_detected = Column(Integer, nullable=False, default=0)
    rows_valid = Column(Integer, nullable=False, default=0)
    rows_invalid = Column(Integer, nullable=False, default=0)
    duplicate_count = Column(Integer, nullable=False, default=0)
    status_ekstraksi = Column(String(20), nullable=False, default="Diproses")
    status_mapping = Column(String(20), nullable=False, default="Diproses")
    confidence_score = Column(Numeric(5, 2), nullable=True)
    dpp_total = Column(Numeric(24, 2), nullable=False, default=0)
    ppn_total = Column(Numeric(24, 2), nullable=False, default=0)
    grand_total = Column(Numeric(24, 2), nullable=False, default=0)
    extraction_duration_ms = Column(Integer, nullable=True)
    ai_model_version = Column(String(50), nullable=True)
    mapping_rules = Column(JSONB, nullable=True)
    template_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_purchase_import_templates.id"), nullable=True)
    processed_by = Column(String(255), nullable=True)
    uploaded_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    uploaded_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class PurchaseSourceRow(Base):
    """1 baris = 1 transaksi pembelian (1 blok di laporan) hasil parsing
    1 file -- staging SEBELUM jadi Purchase Transaction resmi (tombol
    "Buat Transaksi" = promote). `payload` menyimpan header+baris item
    lengkap supaya promote tidak perlu membaca ulang file."""
    __tablename__ = "financial_transaction_purchase_source_rows"
    __table_args__ = (
        UniqueConstraint("source_file_id", "row_no", name="uq_purchase_source_rows_file_row"),
        Index("idx_purchase_source_rows_file", "source_file_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    source_file_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_purchase_source_files.id", ondelete="CASCADE"), nullable=False)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    row_no = Column(Integer, nullable=False)
    tanggal = Column(Date, nullable=True)
    no_invoice = Column(String(100), nullable=True)   # nomor transaksi pembelian (purchase_no)
    nama_vendor = Column(String(255), nullable=True)
    vendor_code = Column(String(50), nullable=True)
    no_po = Column(String(100), nullable=True)
    cabang = Column(String(100), nullable=True)
    dpp = Column(Numeric(24, 2), nullable=False, default=0)
    ppn = Column(Numeric(24, 2), nullable=False, default=0)
    total = Column(Numeric(24, 2), nullable=False, default=0)
    is_valid = Column(Boolean, nullable=False, default=True)
    validation_notes = Column(Text, nullable=True)
    is_duplicate_candidate = Column(Boolean, nullable=False, default=False)
    payload = Column(JSONB, nullable=True)
    # Terisi saat baris dipromosikan jadi Purchase Transaction (penanda "sudah pernah dipromosikan").
    transaction_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_purchase_transactions.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class PurchaseTransaction(Base):
    """Entitas inti: header Purchase Transaction. Dipakai bersama oleh tab
    Purchase Transaction, Purchase Preview, dan Posted."""
    __tablename__ = "financial_transaction_purchase_transactions"
    __table_args__ = (
        Index("uq_purchase_transactions_client_no", "client_id", "purchase_no", unique=True, postgresql_where=text("NOT (deleted_at IS NOT NULL AND status = 'draft' AND posted_at IS NULL AND posting_date IS NULL AND journal_entry_id IS NULL AND approved_at IS NULL AND is_opening_balance IS FALSE)")),
        Index("idx_purchase_transactions_client_status", "client_id", "status"),
        Index("idx_purchase_transactions_client_date", "client_id", "purchase_date"),
        Index("idx_purchase_transactions_client_vendor", "client_id", "vendor_name"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    # [BARU] Klien (perusahaan, management_clients) pemilik transaksi -- dipakai
    # filter per client di Financial Statements. BEDA dari client_id di atas
    # (management_users, akun yang login). Lihat migrations/14-*.py.
    management_client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True, index=True)
    purchase_no = Column(String(100), nullable=False)
    # Boleh NULL: import Excel tanpa tanggal (migrations/purchase/34-allow_null_purchase_date.py).
    # Posting WAJIB punya tanggal (posting_date atau purchase_date).
    purchase_date = Column(Date, nullable=True)
    invoice_date = Column(Date, nullable=True)
    invoice_number = Column(String(100), nullable=True)
    po_number = Column(String(100), nullable=True)
    vendor_name = Column(String(255), nullable=False)
    vendor_code = Column(String(50), nullable=True)
    source_doc_type = Column(String(30), nullable=False, default="Manual")
    source_ref = Column(String(100), nullable=True)
    source_record_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_purchase_source_records.id"), nullable=True)
    description = Column(Text, nullable=True)
    category = Column(String(50), nullable=True)
    subtotal = Column(Numeric(24, 2), nullable=False, default=0)
    discount = Column(Numeric(24, 2), nullable=False, default=0)
    tax_amount = Column(Numeric(24, 2), nullable=False, default=0)
    total = Column(Numeric(24, 2), nullable=False, default=0)
    accounts_payable = Column(Numeric(24, 2), nullable=False, default=0)
    currency = Column(String(10), nullable=False, default="IDR")
    # [BARU - migration 57] Bill valas: baris, subtotal/discount/tax_amount/total/accounts_payable SELALU IDR (GL membaca
    # baris ini). foreign_amount = total bill dalam mata uang asing, exchange_rate = IDR per 1 unit pada tanggal bill.
    # Bill lama ber-currency non-IDR TANPA foreign_amount dianggap nominalnya sudah IDR (tidak dihitung ulang).
    exchange_rate = Column(Numeric(24, 6), nullable=False, default=1, server_default=text("1"))
    foreign_amount = Column(Numeric(24, 2), nullable=True)
    payment_status = Column(String(20), nullable=False, default="unpaid")
    payment_terms = Column(String(50), nullable=True)
    due_date = Column(Date, nullable=True)
    status = Column(String(20), nullable=False, default="draft")
    period_label = Column(String(50), nullable=False)
    created_by_name = Column(String(255), nullable=True)
    approved_by_name = Column(String(255), nullable=True)
    posted_by_name = Column(String(255), nullable=True)
    notes = Column(Text, nullable=True)
    journal_entry_id = Column(PG_UUID(as_uuid=False), nullable=True)
    posting_date = Column(Date, nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)
    # [BARU - migration 18] Akun posting per transaksi (Cr Hutang Usaha, Dr PPN
    # Masukan) -- dari template import / input user. NULL = fallback ke
    # _AKUN_DEFAULT_PURCHASE. approved_at diisi saat status -> 'approved'.
    ap_account_code = Column(String(50), nullable=True)
    ap_account_name = Column(String(255), nullable=True)
    tax_account_code = Column(String(50), nullable=True)
    tax_account_name = Column(String(255), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    tax_type = Column(String(20), nullable=True)  # [BARU] Create Bill: ppn_11/ppn_12/non_ppn (migration 44)
    tax_inclusive = Column(Boolean, nullable=False, default=False)
    # [migration 83] Dimensi seluruh bill; dibaca laporan per segmen.
    branch = Column(String(150), nullable=True)
    department = Column(String(150), nullable=True)
    project = Column(String(150), nullable=True)
    cost_center = Column(String(150), nullable=True)
    # [BARU] Dokumen saldo awal dari import Opening AR/AP (migration 46): ikut di
    # AR/AP & pelunasan Cash & Bank, tapi TIDAK dibaca GL & tidak tampil di daftar modul.
    is_opening_balance = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    opening_import_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa_opening_balance_imports.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class PurchaseTransactionLine(Base):
    """Baris item/jasa per transaksi (tab Purchase Transaction detail
    panel, Purchase Preview line items, Posted detail). Begitu transaksi
    diposting, baris ini DICERMINKAN jadi journal_lines resmi (Accounting
    Core V2), bukan dipindah/dihapus."""
    __tablename__ = "financial_transaction_purchase_transaction_lines"
    __table_args__ = (
        UniqueConstraint("transaction_id", "line_no", name="uq_purchase_transaction_lines_tx_no"),
        Index("idx_purchase_transaction_lines_tx", "transaction_id"),
        Index("idx_purchase_transaction_lines_client_account", "client_id", "account_code"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    transaction_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_purchase_transactions.id", ondelete="CASCADE"), nullable=False)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    line_no = Column(Integer, nullable=False)
    item_code = Column(String(50), nullable=True)
    description = Column(Text, nullable=False)
    quantity = Column(Numeric(18, 4), nullable=False, default=0)
    unit = Column(String(20), nullable=True)
    unit_price = Column(Numeric(24, 2), nullable=False, default=0)
    discount = Column(Numeric(24, 2), nullable=False, default=0)
    tax_rate = Column(Numeric(5, 2), nullable=False, default=0)
    tax_amount = Column(Numeric(24, 2), nullable=False, default=0)
    subtotal = Column(Numeric(24, 2), nullable=False, default=0)
    total = Column(Numeric(24, 2), nullable=False, default=0)
    account_code = Column(String(50), nullable=False)
    account_name = Column(String(200), nullable=True)
    discount_type = Column(String(10), nullable=True)  # [BARU] Create Bill: percent/amount (migration 44)
    discount_value = Column(Numeric(24, 4), nullable=True)
    input_unit_price = Column(Numeric(24, 6), nullable=True)  # original entered price, includes VAT if selected
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class PurchaseException(Base):
    """Antrean review tab "Exceptions" -- transaksi/source record
    pembelian yang perlu ditinjau manusia sebelum lanjut diposting.
    vendor_name/invoice_number/purchase_date/amount/currency adalah
    snapshot (denormalized), bukan join -- lihat catatan di DDL."""
    __tablename__ = "financial_transaction_purchase_exceptions"
    __table_args__ = (
        Index("idx_purchase_exceptions_client_status", "client_id", "status"),
        Index("idx_purchase_exceptions_transaction", "transaction_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    transaction_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_purchase_transactions.id"), nullable=True)
    source_record_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_purchase_source_records.id"), nullable=True)
    exception_type = Column(String(100), nullable=False)
    severity = Column(String(10), nullable=False, default="Medium")
    status = Column(String(30), nullable=False, default="Open")
    vendor_name = Column(String(255), nullable=True)
    invoice_number = Column(String(100), nullable=True)
    purchase_date = Column(Date, nullable=True)
    amount = Column(Numeric(24, 2), nullable=False, default=0)
    currency = Column(String(10), nullable=False, default="IDR")
    description = Column(Text, nullable=False)
    detected_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    assigned_to = Column(String(255), nullable=True)
    resolution = Column(Text, nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    period_label = Column(String(50), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class PurchaseImportTemplate(Base):
    """Pola kolom file laporan pembelian (CSV/Excel) yang sudah "dipelajari"
    untuk 1 klien -- versi Purchase dari SalesImportTemplate &
    JournalEntryImportTemplate (bentuk kolom PERSIS sama, lihat
    SALES_IMPORT_TEMPLATES.md di root untuk alurnya). Sengaja tabel
    TERPISAH supaya pola kolom Sales/Journal Entry/Purchase tidak saling
    bentrok walau milik klien yang sama.

    client_id reference ke management_clients (BUKAN management_users
    seperti 4 tabel financial_transaction_purchase_* lain) -- pola kolom
    laporan adalah properti PERUSAHAAN klien, bukan akun yang upload."""
    __tablename__ = "financial_transaction_purchase_import_templates"
    __table_args__ = (
        UniqueConstraint("client_id", "file_type", "column_signature_hash", name="uq_purchase_import_templates_signature"),
        Index("idx_purchase_import_templates_client", "client_id"),
        Index("idx_purchase_import_templates_client_code", "client_code"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    client_code = Column(String(50), nullable=False)
    file_type = Column(String(20), nullable=False)
    sheet_name = Column(String(255), nullable=True)
    header_row_index = Column(Integer, nullable=False, default=1)
    data_start_row_index = Column(Integer, nullable=False, default=2)
    column_signature_hash = Column(String(64), nullable=False)
    header_columns = Column(JSONB, nullable=False)
    mapping_rules = Column(JSONB, nullable=False)
    detected_by = Column(String(20), nullable=False, default="ai")
    ai_model_version = Column(String(50), nullable=True)
    ai_confidence = Column(Numeric(5, 2), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    usage_count = Column(Integer, nullable=False, default=0)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


# ============================================================
# MANAGEMENT > COA -- DDL: root/ddl-table (bagian "FITUR MANAGEMENT > COA")
# ============================================================

class ManagementClientCoa(Base):
    """[BARU] Master Chart of Accounts per klien (management_clients).

    Sumber awal: dataset/COA/COA_Clients_GOUF.xlsx (sheet "COA <KODE>"),
    di-seed lewat migrations/seed_coa_*.sql. Kolom mengikuti persis kolom
    sheet tsb: nomor & nama akun ASLI klien (acc_no/account_name) + lapisan
    semantik standar lintas-klien (classification/head/sub/standard_account_code,
    IFRS-aligned) -- jadi 1001, 1-1000 dan 110101 di 3 klien berbeda bisa
    punya standard_account_code yang sama.

    TERPISAH dari tabel `coa` lama (FK ke `clients` integer, dipakai modul
    akuntansi/upload lama) -- tabel ini FK ke management_clients (UUID),
    sama seperti fitur Transactions yang baru.

    normal_balance (DEBIT/CREDIT) TIDAK ada di Excel -- diturunkan dari
    account_classification + akun kontra (akumulasi penyusutan, cadangan
    kerugian piutang, potongan/retur pembelian, potongan penjualan, prive),
    lihat migrations/generate_seed_coa.py::normal_balance().

    client_id BOLEH NULL = akun "unassigned": dibuat dulu tanpa klien, lalu
    kelak di-assign ke klien lewat POST /api/v1/management/coa/assign (baris
    yang sama diisi client_id-nya, bukan disalin). UNIQUE (client_id, acc_no)
    tidak berlaku antar baris NULL di Postgres, jadi keunikan acc_no di pool
    unassigned dijaga di API (modules/management/coa_v1.py). Lihat
    migrations/17-allow_unassigned_management_client_coa.py.
    """
    __tablename__ = "management_client_coa"
    __table_args__ = (
        UniqueConstraint("client_id", "acc_no", name="uq_management_client_coa_client_acc_no"),
        # UNIQUE di atas tidak berlaku antar client_id NULL -> jaga acc_no unik di pool unassigned.
        Index(
            "uq_management_client_coa_unassigned_acc_no", "acc_no", unique=True,
            postgresql_where=text("client_id IS NULL AND deleted_at IS NULL"),
        ),
        Index("idx_management_client_coa_client", "client_id"),
        Index("idx_management_client_coa_standard_code", "standard_account_code"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)  # NULL = unassigned
    client_code = Column(String(50), nullable=True)
    acc_no = Column(String(50), nullable=False)
    # Kode akun sistem lama klien (Source Account Code import Legacy COA, migration 50).
    # Kode yang DITAMPILKAN = source_acc_no, kosong -> acc_no; acc_no tetap kunci internal.
    source_acc_no = Column(String(50), nullable=True)
    account_name = Column(String(255), nullable=False)
    account_classification = Column(String(30), nullable=False)  # ASSET/LIABILITY/EQUITY/REVENUE/COST OF SALES/EXPENSE/OTHER INCOME/OTHER EXPENSE/INCOME TAX
    account_head = Column(String(50), nullable=True)             # mis. CURRENT ASSET, OPERATING EXPENSE
    account_sub = Column(String(100), nullable=True)             # mis. CASH & CASH EQUIVALENTS
    normal_balance = Column(String(10), nullable=True)           # DEBIT/CREDIT
    description = Column(Text, nullable=True)
    international_standard_group = Column(String(255), nullable=True)
    standard_account_code = Column(String(100), nullable=True)   # mis. std_asset_current_cash_bank
    ifrs_taxonomy_reference = Column(String(255), nullable=True)
    ifrs_source = Column(String(255), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementClientCoaOpeningBalance(Base):
    """Header saldo awal (opening balance) COA: 1 set per klien + tahun buku +
    cabang. Saat di-post, set ini menghasilkan 1 jurnal POSTED (source_type
    "Opening Balance") di financial_transaction_journal_entry_drafts supaya
    Financial Statements otomatis membacanya sebagai saldo awal. Lihat
    modules/management/opening_balance_v1.py & migrations/25-*.py.

    branch NULL = tanpa cabang (kantor pusat / konsolidasi). Selisih debit vs
    kredit diparkir ke suspense_coa_id (akun penampung) saat posting."""
    __tablename__ = "management_client_coa_opening_balances"
    __table_args__ = (
        Index("idx_management_client_coa_ob_client_year", "client_id", "fiscal_year"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    fiscal_year = Column(Integer, nullable=False)
    as_of_date = Column(Date, nullable=False)                 # tanggal cut-off = tanggal jurnal
    branch = Column(String(100), nullable=True)               # NULL = tanpa cabang
    suspense_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=True)
    reference = Column(String(255), nullable=True)            # mis. "Neraca audited 2024"
    notes = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="draft", server_default=text("'draft'"))  # draft/posted/locked
    revision = Column(Integer, nullable=False, default=0, server_default=text("0"))  # naik tiap kali di-post ulang
    journal_entry_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_drafts.id"), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(PG_UUID(as_uuid=False), nullable=True)
    locked_at = Column(DateTime(timezone=True), nullable=True)
    locked_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementClientCoaOpeningBalanceLine(Base):
    """Baris saldo awal: 1 akun COA, isi debit ATAU kredit (salah satu 0)."""
    __tablename__ = "management_client_coa_opening_balance_lines"
    __table_args__ = (
        UniqueConstraint("opening_balance_id", "coa_id", name="uq_management_client_coa_ob_line_coa"),
        Index("idx_management_client_coa_ob_line_header", "opening_balance_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    opening_balance_id = Column(
        PG_UUID(as_uuid=False),
        ForeignKey("management_client_coa_opening_balances.id", ondelete="CASCADE"),
        nullable=False,
    )
    coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=False)
    debit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    credit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementClientCoaOpeningBalanceImport(Base):
    """Batch import data saldo awal (tab Import Data di editor opening balance).
    1 upload file = 1 batch untuk 1 modul: coa (COA legacy + saldo
    non-subledger), ar, ap, inventory, asset. Alur status:
    validated -> submitted -> approved / rejected; cancelled = dibatalkan
    pengunggah. Lihat modules/management/opening_balance_import_v1.py &
    migrations/45-*.py."""
    __tablename__ = "management_client_coa_opening_balance_imports"
    __table_args__ = (
        Index("idx_management_client_coa_ob_import_ob_module", "opening_balance_id", "module"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    opening_balance_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa_opening_balances.id"), nullable=False)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    module = Column(String(20), nullable=False)               # coa / ar / ap / inventory / asset
    file_name = Column(String(255), nullable=False)
    status = Column(String(20), nullable=False, default="validated", server_default=text("'validated'"))
    total_rows = Column(Integer, nullable=False, default=0, server_default=text("0"))
    valid_rows = Column(Integer, nullable=False, default=0, server_default=text("0"))
    warning_rows = Column(Integer, nullable=False, default=0, server_default=text("0"))
    error_rows = Column(Integer, nullable=False, default=0, server_default=text("0"))
    total_debit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    total_credit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(200), nullable=True)
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    submitted_by = Column(PG_UUID(as_uuid=False), nullable=True)
    submitted_by_name = Column(String(200), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)   # approve / reject
    reviewed_by = Column(PG_UUID(as_uuid=False), nullable=True)
    reviewed_by_name = Column(String(200), nullable=True)
    review_note = Column(Text, nullable=True)                       # wajib saat reject
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    cancelled_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementClientCoaOpeningBalanceImportRow(Base):
    """Baris hasil baca file 1 batch import (sudah dinormalisasi + hasil validasi)."""
    __tablename__ = "management_client_coa_opening_balance_import_rows"
    __table_args__ = (
        Index("idx_management_client_coa_ob_import_row_import", "import_id", "row_no"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    import_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa_opening_balance_imports.id", ondelete="CASCADE"), nullable=False)
    row_no = Column(Integer, nullable=False)                  # nomor baris di file Excel
    data = Column(JSONB, nullable=False)
    coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=True)  # akun ZAFEB hasil mapping (modul coa)
    debit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    credit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    status = Column(String(10), nullable=False, default="valid", server_default=text("'valid'"))  # valid / warning / error
    messages = Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    # true = baris TIDAK dipilih approver saat approve (select data) -> tidak diterapkan (migration 49).
    is_excluded = Column(Boolean, nullable=False, default=False, server_default=text("false"))


# source_type jurnal penutup tahun buku (Year-End Closing). Financial
# Statements MENGABAIKAN jurnal ini (laba ditahan & laba berjalan tetap
# dihitung dari akun P&L) -- lihat ambil_baris_jurnal_posted_transaksi.
SOURCE_TYPE_TUTUP_BUKU = "Year-End Closing"


class ManagementClientFiscalClosing(Base):
    """Year-End Closing: 1 baris per klien + tahun buku. status 'closed' =
    periode s.d. period_end TERKUNCI (trigger DB menolak posting/ubah/hapus
    transaksi posted bertanggal <= period_end) & jurnal penutup
    (journal_entry_id) memindahkan laba tahun itu ke Retained Earnings.
    'reopened' = kunci dibuka, jurnal penutup sudah dibalik
    (reversal_journal_id). Lihat modules/management/year_end_closing_v1.py &
    migrations/33-*.py."""
    __tablename__ = "management_client_fiscal_closings"
    __table_args__ = (
        UniqueConstraint("client_id", "fiscal_year", name="uq_management_client_fiscal_closing_year"),
        Index("idx_management_client_fiscal_closing_client_status", "client_id", "status"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    fiscal_year = Column(Integer, nullable=False)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    status = Column(String(20), nullable=False, default="closed", server_default=text("'closed'"))  # closed/reopened
    revision = Column(Integer, nullable=False, default=0, server_default=text("0"))  # naik tiap kali ditutup ulang
    retained_earnings_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=True)
    journal_entry_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_drafts.id"), nullable=True)
    reversal_journal_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_drafts.id"), nullable=True)
    net_profit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    snapshot = Column(JSONB, nullable=True)                   # ringkasan angka & checklist saat ditutup
    notes = Column(Text, nullable=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    closed_by = Column(PG_UUID(as_uuid=False), nullable=True)
    closed_by_name = Column(String(255), nullable=True)
    reopened_at = Column(DateTime(timezone=True), nullable=True)
    reopened_by = Column(PG_UUID(as_uuid=False), nullable=True)
    reopened_by_name = Column(String(255), nullable=True)
    reopen_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    edited_at = Column(DateTime(timezone=True), nullable=True)


class ManagementClientFiscalClosingLog(Base):
    """Audit trail Year-End Closing (append-only): tiap close / reopen."""
    __tablename__ = "management_client_fiscal_closing_logs"
    __table_args__ = (
        Index("idx_management_client_fiscal_closing_log_client", "client_id", "fiscal_year"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    closing_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_fiscal_closings.id", ondelete="CASCADE"), nullable=False)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    fiscal_year = Column(Integer, nullable=False)
    action = Column(String(20), nullable=False)               # close/reopen
    journal_entry_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_drafts.id"), nullable=True)
    net_profit = Column(Numeric(24, 2), nullable=True)
    reason = Column(Text, nullable=True)
    snapshot = Column(JSONB, nullable=True)
    performed_by = Column(PG_UUID(as_uuid=False), nullable=True)
    performed_by_name = Column(String(255), nullable=True)
    performed_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


# ============================================================
# CASH & BANK (Transactions > Cash & Bank) -- migrations/34-*.py,
# router AKTIF: modules/transactions/bank_cash_willi.py (bank_cash_v1.py = versi Fase 1 lama, tidak dipasang)
# ============================================================

SOURCE_TYPE_KAS_BANK = "Cash & Bank"


class BankCashImportTemplate(Base):
    """Pola ekstraksi rekening koran (PDF/Excel/CSV) yang sudah "dipelajari"
    untuk 1 klien -- versi Cash & Bank dari Sales/Purchase/Journal Entry
    Import Template (bentuk kolom sama, plus template_name). Dicocokkan lewat
    column_signature_hash = SHA-256 header tabel mutasi yang dinormalisasi.

    mapping_rules (lihat modules/transactions/bank_statement_extractor.py):
        columns          [{header, role}] -- role: date/description/debit/credit/
                         amount/dc_flag/balance/reference/ignore
        amount_mode      'split' (kolom debit & kredit) / 'single' (1 kolom + penanda)
        default_direction arah baris 'single' tanpa penanda DB/CR (credit/debit)
        number_format    'en' (1,234.56) / 'id' (1.234,56)
        date_order       'dmy' / 'mdy' / 'ymd'
        method           'grid' / 'words' / 'ocr' / 'table'
        bank_name        label bank terdeteksi (hanya untuk tampilan)

    detected_by: 'auto' (lolos validasi saldo otomatis) / 'manual' (dikoreksi
    user di modal review sebelum import)."""
    __tablename__ = "financial_transaction_bank_cash_import_templates"
    __table_args__ = (
        UniqueConstraint("client_id", "file_type", "column_signature_hash", name="uq_bank_cash_import_templates_signature"),
        Index("idx_bank_cash_import_templates_client", "client_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    client_code = Column(String(50), nullable=False)
    template_name = Column(String(150), nullable=True)
    file_type = Column(String(20), nullable=False)               # PDF / Excel / CSV
    sheet_name = Column(String(255), nullable=True)
    header_row_index = Column(Integer, nullable=False, default=1)
    data_start_row_index = Column(Integer, nullable=False, default=2)
    column_signature_hash = Column(String(64), nullable=False)
    header_columns = Column(JSONB, nullable=False)
    mapping_rules = Column(JSONB, nullable=False)
    detected_by = Column(String(20), nullable=False, default="auto")
    ai_model_version = Column(String(50), nullable=True)
    ai_confidence = Column(Numeric(5, 2), nullable=True)         # % baris terverifikasi saat template dibuat
    is_active = Column(Boolean, nullable=False, default=True)
    usage_count = Column(Integer, nullable=False, default=0)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class BankCashBankMapping(Base):
    """Mapping bank / rekening -> akun kas-bank COA klien (migration 36), supaya file
    rekening koran yang di-upload ke Bank Feed otomatis masuk ke akun yang benar
    (mis. SAU: BCA 6281900118 -> 11200001 BANK BCA, Laporan Kas Kasir -> 11100002).

    Urutan pencocokan (modules/transactions/bank_cash_v1.py::_cari_mapping_bank):
      1. account_number  = nomor rekening di header dokumen (digit saja)
      2. match_keyword   = teks yang muncul di judul dokumen (mis. 'LAPORAN KAS KASIR')
      3. template_id     = template ekstraksi yang cocok dengan file
      4. bank_name       = nama bank terdeteksi, kalau hanya 1 mapping aktif untuk bank itu"""
    __tablename__ = "financial_transaction_bank_cash_bank_mappings"
    __table_args__ = (
        Index("idx_bank_cash_bank_mappings_client", "client_id"),
        Index("uq_bank_cash_bank_mappings_rekening", "client_id", "account_number",
              unique=True, postgresql_where=text("deleted_at IS NULL AND account_number IS NOT NULL")),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    client_code = Column(String(50), nullable=False)
    bank_name = Column(String(100), nullable=False)              # BCA / BRI / Mandiri / Kas Kasir
    account_number = Column(String(50), nullable=True)           # digit saja
    match_keyword = Column(String(255), nullable=True)
    bank_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=False)
    template_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_bank_cash_import_templates.id", ondelete="SET NULL"), nullable=True)
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    usage_count = Column(Integer, nullable=False, default=0, server_default=text("0"))
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class BankCashStatement(Base):
    """1 file rekening koran yang di-upload ke Bank Feed untuk 1 akun bank
    (management_client_coa). Baris mutasinya di BankCashMutation."""
    __tablename__ = "financial_transaction_bank_cash_statements"
    __table_args__ = (
        Index("idx_bank_cash_statement_client_bank", "client_id", "bank_coa_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    bank_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=False)
    file_name = Column(String(255), nullable=False)
    file_hash = Column(String(64), nullable=True)               # sha256 isi file
    period_start = Column(Date, nullable=True)
    period_end = Column(Date, nullable=True)
    opening_balance = Column(Numeric(24, 2), nullable=True)     # saldo awal resmi (footer PDF), kalau terbaca
    closing_balance = Column(Numeric(24, 2), nullable=True)
    total_debit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))   # uang keluar
    total_credit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))  # uang masuk
    line_count = Column(Integer, nullable=False, default=0, server_default=text("0"))
    duplicate_count = Column(Integer, nullable=False, default=0, server_default=text("0"))
    warnings = Column(JSONB, nullable=True)
    # migration 35: jejak ekstraksi -- format file, jalur (grid/words/ocr/table/legacy),
    # template yang dipakai/dibuat, ringkasan validasi saldo & total footer.
    file_type = Column(String(20), nullable=True)
    extraction_method = Column(String(20), nullable=True)
    template_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_bank_cash_import_templates.id", ondelete="SET NULL"), nullable=True)
    validation = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class BankCashMutation(Base):
    """1 baris mutasi rekening koran (Bank Feed). debit = uang KELUAR dari
    rekening, credit = uang MASUK (sudut pandang rekening koran).
    status: unmatched (belum dicocokkan) / matched (sudah jadi transaksi Cash
    & Bank, lihat transaction_id) / ignored (sengaja diabaikan, mis. baris
    saldo). row_hash mencegah baris yang sama tersimpan dua kali saat file
    yang sama di-upload ulang."""
    __tablename__ = "financial_transaction_bank_cash_mutations"
    __table_args__ = (
        Index("idx_bank_cash_mutation_client_status", "client_id", "status"),
        Index("idx_bank_cash_mutation_bank_date", "bank_coa_id", "mutation_date"),
        Index("uq_bank_cash_mutation_hash_aktif", "client_id", "bank_coa_id", "row_hash",
              unique=True, postgresql_where=text("deleted_at IS NULL")),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    statement_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_bank_cash_statements.id", ondelete="CASCADE"), nullable=False)
    bank_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=False)
    line_no = Column(Integer, nullable=False)
    mutation_date = Column(Date, nullable=False)
    description = Column(Text, nullable=True)
    debit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    credit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    balance_after = Column(Numeric(24, 2), nullable=True)       # saldo di rekening koran (kalau ada)
    row_hash = Column(String(64), nullable=False)
    status = Column(String(20), nullable=False, default="unmatched", server_default=text("'unmatched'"))
    transaction_id = Column(PG_UUID(as_uuid=False), nullable=True)  # FK dipasang migration (tabel transaksi dibuat sesudahnya)
    ignore_reason = Column(Text, nullable=True)
    # migration 35: keyakinan hasil ekstraksi per baris -- high (terverifikasi
    # saldo/total resmi), medium (tidak bisa diverifikasi), low (tidak cocok,
    # wajib review manual; dilewati auto-match). NULL = baris sebelum fitur ini.
    confidence = Column(String(10), nullable=True)
    confidence_notes = Column(JSONB, nullable=True)
    page_no = Column(Integer, nullable=True)
    reference = Column(String(255), nullable=True)              # No. referensi dari rekening koran (bila terbaca) -> Payment ID di GL
    # [migration 53] true = baris pernah dibatalkan/dihapus/dibalik oleh user -> aturan otomatis tidak menyentuhnya lagi.
    auto_rule_skip = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    reviewed_by_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class BankCashTransaction(Base):
    """Header transaksi Cash & Bank: Cash Receipt (uang masuk ke akun kas/bank)
    atau Cash Payment (uang keluar). Lahir dari pencocokan mutasi Bank Feed
    (source 'bank_feed', mutation_id terisi), input manual ('manual'), atau
    Record Receipt / Record Payment di Accounts Receivable / Payable ('ar' /
    'ap', modules/finance/receivables_payables_v1.py).

    Alur status: draft -> approved -> posted -> reversed. Jurnalnya TIDAK
    disalin ke Journal Entry -- GL/FS membaca langsung transaksi posted
    (db_client.ambil_baris_jurnal_posted_transaksi, sumber "cash_bank"):
        receipt: Dr akun kas/bank amount ; Cr/Dr baris lawan
        payment: Cr akun kas/bank amount ; Dr/Cr baris lawan
    reversed = jurnal asal tetap di tx_date + jurnal pembalik (RV-<tx_number>)
    di reversal_date. Pelunasan invoice (Sales.paid_amount, Purchase.
    payment_status) diterapkan saat posted & dikembalikan saat reversed."""
    __tablename__ = "financial_transaction_bank_cash_transactions"
    __table_args__ = (
        UniqueConstraint("client_id", "tx_number", name="uq_bank_cash_transaction_number"),
        Index("idx_bank_cash_transaction_client_status", "client_id", "status"),
        Index("idx_bank_cash_transaction_client_date", "client_id", "tx_date"),
        # 1 mutasi = 1 transaksi aktif; transaksi yang dibalik melepas mutasinya (boleh dicocokkan ulang).
        Index("uq_bank_cash_transaction_mutation_aktif", "mutation_id",
              unique=True, postgresql_where=text("deleted_at IS NULL AND mutation_id IS NOT NULL AND status <> 'reversed'")),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    tx_number = Column(String(50), nullable=False)               # CR-2610-0001 / CP-2610-0001
    direction = Column(String(10), nullable=False)               # receipt / payment
    tx_date = Column(Date, nullable=False)
    bank_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=False)
    bank_account_code = Column(String(50), nullable=False)       # snapshot akun kas/bank saat dibuat
    bank_account_name = Column(String(255), nullable=False)
    amount = Column(Numeric(24, 2), nullable=False)
    kind = Column(String(20), nullable=False)                    # invoice / non_invoice
    category = Column(String(100), nullable=True)                # Customer Payment, Vendor Payment, Bank Charges, ...
    counterparty = Column(String(255), nullable=True)
    description = Column(Text, nullable=True)
    reference = Column(String(255), nullable=True)
    # [migration 37] Diisi form Record Receipt (Accounts Receivable) / Record
    # Payment (Accounts Payable); transaksi Bank Feed/manual boleh kosong.
    payment_method = Column(String(30), nullable=True)           # bank_transfer / cash / cheque / giro / ...
    reference_date = Column(Date, nullable=True)
    currency = Column(String(10), nullable=False, default="IDR", server_default=text("'IDR'"))
    # [migration 59] Nominal VALAS yang bergerak di rekening kas/bank valas (finance_fx_bank_accounts) + kurs pencatatannya.
    # Kosong = diturunkan dari baris pelunasan invoice valas (fx_amount) atau belum dikonversi (lihat fx_bank_v1).
    fx_amount = Column(Numeric(24, 2), nullable=True)
    fx_rate = Column(Numeric(24, 6), nullable=True)
    # [migration 83] Dimensi seluruh transaksi; dibaca laporan per segmen.
    branch = Column(String(150), nullable=True)
    department = Column(String(150), nullable=True)
    project = Column(String(150), nullable=True)
    cost_center = Column(String(150), nullable=True)
    source = Column(String(20), nullable=False, default="manual", server_default=text("'manual'"))  # bank_feed / manual / ar / ap
    mutation_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_bank_cash_mutations.id"), nullable=True)
    status = Column(String(20), nullable=False, default="draft", server_default=text("'draft'"))
    approved_at = Column(DateTime(timezone=True), nullable=True)
    approved_by = Column(PG_UUID(as_uuid=False), nullable=True)
    approved_by_name = Column(String(255), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(PG_UUID(as_uuid=False), nullable=True)
    posted_by_name = Column(String(255), nullable=True)
    reversal_date = Column(Date, nullable=True)
    reversal_reason = Column(Text, nullable=True)
    reversed_at = Column(DateTime(timezone=True), nullable=True)
    reversed_by = Column(PG_UUID(as_uuid=False), nullable=True)
    reversed_by_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class BankCashTransactionLine(Base):
    """Baris lawan 1 transaksi Cash & Bank (sisi selain akun kas/bank).
    line_type: sales_invoice (pelunasan piutang -- akun = piutang invoice),
    purchase (pelunasan hutang -- akun = hutang invoice), account (akun bebas:
    biaya admin, bunga, transfer antar rekening, setoran modal, ...).
    debit/credit = sisi jurnal baris ini; total (credit - debit) baris =
    amount header untuk receipt, (debit - credit) = amount untuk payment."""
    __tablename__ = "financial_transaction_bank_cash_transaction_lines"
    __table_args__ = (
        Index("idx_bank_cash_line_transaction", "transaction_id"),
        Index("idx_bank_cash_line_sales_invoice", "sales_invoice_id"),
        Index("idx_bank_cash_line_purchase", "purchase_transaction_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    transaction_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_bank_cash_transactions.id", ondelete="CASCADE"), nullable=False)
    line_no = Column(Integer, nullable=False)
    line_type = Column(String(20), nullable=False)               # sales_invoice / purchase / account
    sales_invoice_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_sales_invoices.id"), nullable=True)
    purchase_transaction_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_purchase_transactions.id"), nullable=True)
    coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=True)
    account_code = Column(String(50), nullable=False)
    account_name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    debit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    credit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)

    # [migration 51] Baris selisih kecil (adjustment) saat mutasi bank dicocokkan ke invoice:
    # biaya admin bank / diskon / pembulatan. Tetap line_type 'account'; flag ini yang menandainya.
    is_adjustment = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    adjustment_category = Column(String(30), nullable=True)      # bank_fee / discount / rounding
    adjustment_type = Column(String(10), nullable=True)          # expense / income

    # [migration 57] Pelunasan invoice valas. Baris sales_invoice/purchase: debit/credit = nilai tercatat dalam IDR
    # (fx_amount x kurs invoice), fx_amount = nominal valas yang dilunasi, fx_rate = kurs pelunasan (IDR per 1 unit).
    # Baris selisih kurs terealisasi = line_type 'account' ke akun FX Gain/Loss, is_fx_difference true.
    fx_amount = Column(Numeric(24, 2), nullable=True)
    fx_rate = Column(Numeric(24, 6), nullable=True)
    is_fx_difference = Column(Boolean, nullable=False, default=False, server_default=text("false"))


class BankCashSetting(Base):
    """[migration 51] Pengaturan Cash & Bank per klien (1 baris per klien). Saat ini: toleransi
    selisih kecil saat rekonsiliasi (adjustment). Akun tujuan selisih TIDAK disimpan di sini,
    tetapi di Settings > Account Mapping (key bank_adjustment_expense / bank_adjustment_income)."""
    __tablename__ = "financial_transaction_bank_cash_settings"
    __table_args__ = (
        UniqueConstraint("client_id", name="uq_bank_cash_settings_client"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    adjustment_enabled = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    adjustment_limit = Column(Numeric(24, 2), nullable=False, default=100, server_default=text("100"))
    # [migration 52] true = begitu file rekening koran selesai di-upload, auto-match (invoice pasti + aturan otomatis)
    # langsung dijalankan. Hasilnya tetap transaksi DRAFT. Default false: dinyalakan sadar dari panel Auto Rules.
    auto_match_on_upload = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    # [migration 55] On/off per jenis auto-match. AR = uang masuk -> invoice Sales, AP = uang keluar -> invoice Purchase,
    # rules = aturan mutasi tanpa invoice. Auto-approve invoice: hasil match invoice langsung APPROVED (Post tetap manual).
    # auto_include_low_confidence: baris berconfidence rendah ikut diproses (selalu DRAFT, tidak pernah auto-approve).
    auto_match_ar = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    auto_match_ap = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    auto_match_rules = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    auto_approve_ar = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    auto_approve_ap = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    auto_include_low_confidence = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)


class BankCashAutoRule(Base):
    """[migration 52] Aturan otomatis untuk mutasi bank TANPA invoice yang berulang (biaya admin 2.500 / 6.500,
    bunga, pajak bunga, dst). Mutasi unmatched yang cocok dengan aturan dicatat otomatis ke akun lawan sebagai
    transaksi DRAFT (modules/transactions/bank_cash_willi.py::_cocok_aturan), tidak pernah langsung posted.

    Cocok kalau: arah sama (payment = debet, receipt = kredit) DAN keterangan mutasi memuat salah satu kata kunci
    (huruf kecil, tanpa spasi/tanda baca) DAN nominal ada di `amounts` (persis) atau <= `max_amount`.
    Wajib salah satu dari amounts / max_amount supaya aturan tidak menelan transaksi besar."""
    __tablename__ = "financial_transaction_bank_cash_auto_rules"
    __table_args__ = (
        Index("idx_bank_cash_auto_rules_client", "client_id"),
        CheckConstraint("direction IN ('payment', 'receipt')", name="ck_bank_cash_auto_rule_direction"),
        CheckConstraint("amounts IS NOT NULL OR max_amount IS NOT NULL OR kind IN ('invoice', 'transfer')", name="ck_bank_cash_auto_rule_nominal"),
        CheckConstraint("kind IN ('account', 'invoice', 'transfer')", name="ck_bank_cash_auto_rule_kind"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    name = Column(String(150), nullable=False)                    # mis. "Biaya admin bank"
    direction = Column(String(10), nullable=False)                # payment (uang keluar) / receipt (uang masuk)
    keywords = Column(Text, nullable=False)                       # dipisah baris baru / koma / titik koma
    amounts = Column(JSONB, nullable=True)                        # [2500, 6500] -> nominal persis
    max_amount = Column(Numeric(24, 2), nullable=True)            # alternatif: nominal <= batas ini
    bank_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=True)  # null = semua rekening
    counter_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=True)  # null = aturan invoice
    category = Column(String(100), nullable=False, default="Bank admin fee", server_default=text("'Bank admin fee'"))
    counterparty = Column(String(255), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    # [migration 54] true = hasil aturan ini langsung APPROVED (Post tetap manual). Hanya untuk `amounts` persis.
    auto_approve = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    # [migration 55] Kondisi tambahan & jenis aturan.
    #  kind: 'account' = catat ke akun lawan (tanpa invoice) | 'invoice' = cocokkan ke 1 invoice AR/AP
    #        | 'transfer' = [migration 65] transfer antar akun bank sendiri (counter_coa_id = akun bank/kas lawan).
    #  keyword_mode: 'any' = salah satu kata kunci cukup, 'all' = semua kata kunci harus ada.
    #  exclude_keywords: kalau salah satu ada di keterangan, aturan TIDAK berlaku.
    #  reference_keywords: nomor/pola referensi yang harus ada di keterangan (salah satu).
    #  counterparty_keywords: nama pihak yang harus ada di keterangan; untuk aturan invoice juga membatasi invoice ke pihak itu.
    #  min_amount / max_amount: rentang nominal. amount_tolerance: toleransi +/- untuk `amounts` (aturan akun),
    #  atau selisih yang boleh ditutup adjustment terhadap sisa invoice (aturan invoice).
    #  priority: angka kecil dicoba lebih dulu.
    kind = Column(String(10), nullable=False, default="account", server_default=text("'account'"))
    keyword_mode = Column(String(5), nullable=False, default="any", server_default=text("'any'"))
    exclude_keywords = Column(Text, nullable=True)
    reference_keywords = Column(Text, nullable=True)
    counterparty_keywords = Column(Text, nullable=True)
    min_amount = Column(Numeric(24, 2), nullable=True)
    amount_tolerance = Column(Numeric(24, 2), nullable=True)
    priority = Column(Integer, nullable=False, default=100, server_default=text("100"))
    # [migration 65] Aturan transfer: true = hanya dicatat kalau baris pasangan di akun lawan sudah ada & pasti.
    require_pair = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    usage_count = Column(Integer, nullable=False, default=0, server_default=text("0"))
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


# ============================================================
# ACCOUNTS RECEIVABLE -- Create Invoice, Collections, Customer Statements
# (migrations/38-create_ar_invoice_collection_statement_tables.py,
# modules/finance/receivables_ar_v1.py). Invoice dari Create Invoice tetap
# disimpan di financial_transaction_sales_invoices (header + dpp/ppn/gross)
# supaya alur approve/post Sales, AR, dan GL/FS tetap satu jalur; tabel di
# bawah hanya menyimpan detail tambahan (item, pajak, alamat tagih).
# ============================================================

class ArCustomer(Base):
    """Master customer per klien (kode CUST-###, NPWP, alamat tagih, kontak).
    Customer AR tetap dikenali dari Sales.customer_name (dinormalisasi
    huruf besar); master ini melengkapi data kontaknya untuk invoice &
    statement. Nama unik per klien (case-insensitive, index parsial)."""
    __tablename__ = "financial_ar_customers"
    __table_args__ = (
        Index("idx_ar_customers_client", "client_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    code = Column(String(30), nullable=False)
    name = Column(String(255), nullable=False)
    npwp = Column(String(30), nullable=True)
    billing_address = Column(Text, nullable=True)
    phone = Column(String(50), nullable=True)
    email = Column(String(255), nullable=True)
    contact_person = Column(String(255), nullable=True)
    payment_terms = Column(String(50), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class SalesInvoiceDetail(Base):
    """Detail 1:1 invoice Sales yang dibuat lewat AR > Create Invoice:
    customer master, mata uang, alamat tagih, pengaturan pajak, ringkasan
    subtotal/diskon/pajak. Invoice hasil import Sales tidak punya baris ini."""
    __tablename__ = "financial_transaction_sales_invoice_details"

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    invoice_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_sales_invoices.id", ondelete="CASCADE"), nullable=False, unique=True)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    customer_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_ar_customers.id"), nullable=True)
    currency = Column(String(10), nullable=False, default="IDR", server_default=text("'IDR'"))
    billing_address = Column(Text, nullable=True)
    tax_type = Column(String(20), nullable=False, default="ppn_11", server_default=text("'ppn_11'"))   # ppn_11 / ppn_12 / non_ppn
    tax_inclusive = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    subtotal = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))           # qty x harga, sebelum diskon
    discount_total = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    tax_total = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    entry_source = Column(String(20), nullable=False, default="ar", server_default=text("'ar'"))
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    submitted_by_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)


class SalesInvoiceLine(Base):
    """Item invoice (produk/jasa). dpp = nilai setelah diskon tanpa pajak,
    tax_amount = pajak baris, line_total = qty x harga - diskon (kolom
    Amount di form). Jumlah dpp/tax_amount = Sales.dpp/ppn header."""
    __tablename__ = "financial_transaction_sales_invoice_lines"
    __table_args__ = (
        Index("idx_sales_invoice_lines_invoice", "invoice_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    invoice_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_sales_invoices.id", ondelete="CASCADE"), nullable=False)
    line_no = Column(Integer, nullable=False)
    product_name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    quantity = Column(Numeric(18, 4), nullable=False, default=1, server_default=text("1"))
    unit = Column(String(30), nullable=True)
    unit_price = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    discount_type = Column(String(10), nullable=False, default="percent", server_default=text("'percent'"))  # percent / amount
    discount_value = Column(Numeric(24, 4), nullable=False, default=0, server_default=text("0"))
    discount_amount = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    tax_code = Column(String(20), nullable=False, default="ppn_11", server_default=text("'ppn_11'"))     # ppn_11 / ppn_12 / non_ppn
    tax_rate = Column(Numeric(6, 3), nullable=False, default=0, server_default=text("0"))
    dpp = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    tax_amount = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    line_total = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


class ArCollectionAccount(Base):
    """Status penagihan 1 customer (tab Collections): status follow-up,
    prioritas (NULL = otomatis dari umur piutang), collector, janji bayar,
    jadwal follow-up berikutnya. 1 baris per (klien, customer)."""
    __tablename__ = "financial_ar_collection_accounts"
    __table_args__ = (
        UniqueConstraint("client_id", "party", name="uq_ar_collection_accounts_client_party"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    party = Column(String(255), nullable=False)                                     # customer_name dinormalisasi (UPPER)
    status = Column(String(20), nullable=False, default="to_contact", server_default=text("'to_contact'"))  # to_contact / promised / escalated / resolved
    priority = Column(String(10), nullable=True)                                    # high / medium / low; NULL = otomatis
    collector_name = Column(String(255), nullable=True)
    next_follow_up_date = Column(Date, nullable=True)
    last_contact_date = Column(Date, nullable=True)
    last_contact_method = Column(String(20), nullable=True)
    promise_amount = Column(Numeric(24, 2), nullable=True)
    promise_date = Column(Date, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ArCollectionActivity(Base):
    """Riwayat follow-up penagihan (append-only): kontak, hasil, janji bayar."""
    __tablename__ = "financial_ar_collection_activities"
    __table_args__ = (
        Index("idx_ar_collection_activities_account", "account_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    account_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_ar_collection_accounts.id", ondelete="CASCADE"), nullable=False)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    activity_date = Column(Date, nullable=False)
    method = Column(String(20), nullable=False)                                     # call / email / whatsapp / visit / meeting / letter / other
    status_after = Column(String(20), nullable=False)
    notes = Column(Text, nullable=True)
    promise_amount = Column(Numeric(24, 2), nullable=True)
    promise_date = Column(Date, nullable=True)
    next_follow_up_date = Column(Date, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)


class ArApStatement(Base):
    """Log Customer / Vendor Statement yang di-generate (tab Statements):
    periode, saldo, cara kirim (email / download) dan statusnya."""
    __tablename__ = "financial_ar_ap_statements"
    __table_args__ = (
        Index("idx_ar_ap_statements_client_side", "client_id", "side"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    side = Column(String(5), nullable=False)                                        # ar / ap
    party = Column(String(255), nullable=False)
    date_from = Column(Date, nullable=False)
    date_to = Column(Date, nullable=False)
    currency = Column(String(10), nullable=False, default="IDR", server_default=text("'IDR'"))
    open_items_only = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    opening_balance = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    closing_balance = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    delivery_method = Column(String(20), nullable=True)                             # email / download
    delivery_status = Column(String(20), nullable=False, default="generated", server_default=text("'generated'"))  # generated / sent / downloaded / failed
    recipient_email = Column(String(255), nullable=True)
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    generated_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    generated_by = Column(PG_UUID(as_uuid=False), nullable=True)
    generated_by_name = Column(String(255), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementSettingPurchase(Base):
    """Management > Settings > Purchase: variabel default fitur purchase,
    1 baris per klien (company). Lihat modules/management/settings_v1.py
    (GET/PUT /api/v1/management/settings/purchase) & migrations/27-*.py.

    preferred_purchase_term: salah satu PURCHASE_TERMS di settings_v1.py
    (Net 30, Cash on Delivery, ..., Custom). Flag boolean menyalakan bagian
    form purchase (supplier di Purchase Request, shipping, diskon, diskon per
    baris, deposit)."""
    __tablename__ = "management_setting_purchase"
    __table_args__ = (
        UniqueConstraint("client_id", name="uq_management_setting_purchase_client"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    preferred_purchase_term = Column(String(50), nullable=True)
    activate_supplier_in_purchase_request = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    shipping = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    discount = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    discount_per_lines = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    deposit = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    default_purchase_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementSettingProduct(Base):
    """Management > Settings > Product > Subfeature settings: 1 baris per
    klien. Lihat modules/management/settings_v1.py (GET/PUT
    /api/v1/management/settings/product) & migrations/28-*.py."""
    __tablename__ = "management_setting_product"
    __table_args__ = (
        UniqueConstraint("client_id", name="uq_management_setting_product_client"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    stock_info_on_sales_purchases = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    product_variant = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementSettingProductCategory(Base):
    """Settings > Product > Basic setting: master product category per klien
    (nama + amount diinput manual). Soft delete lewat deleted_at; nama unik
    per klien (case-insensitive) di antara baris yang belum dihapus --
    unique index parsial dipasang migrations/28-*.py."""
    __tablename__ = "management_setting_product_categories"
    __table_args__ = (
        Index("idx_management_setting_product_categories_client", "client_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    name = Column(String(150), nullable=False)
    amount = Column(Numeric(18, 2), nullable=False, default=0, server_default=text("0"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementSettingProductUnit(Base):
    """Settings > Product > Basic setting: master product unit (satuan) per
    klien, struktur sama dengan ManagementSettingProductCategory."""
    __tablename__ = "management_setting_product_units"
    __table_args__ = (
        Index("idx_management_setting_product_units_client", "client_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    name = Column(String(150), nullable=False)
    amount = Column(Numeric(18, 2), nullable=False, default=0, server_default=text("0"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementSettingAccountMapping(Base):
    """Management > Settings > Account Mapping: akun COA default per fungsi
    (Sales Revenue, Account Receivable, Inventory, ...) per klien. Bentuk
    key-value: 1 baris = 1 mapping_key -> 1 akun management_client_coa milik
    klien yang sama. Mapping yang dikosongkan = barisnya dihapus.

    Katalog mapping_key (grup Sales/Purchase/AR-AP/Inventory/Others) ada di
    modules/management/settings_v1.py::ACCOUNT_MAPPING_GROUPS -- menambah
    input baru cukup di sana, tanpa migration. Lihat migrations/29-*.py."""
    __tablename__ = "management_setting_account_mappings"
    __table_args__ = (
        UniqueConstraint("client_id", "mapping_key", name="uq_management_setting_account_mappings_client_key"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    mapping_key = Column(String(60), nullable=False)          # mis. sales_revenue, account_payable
    coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    # [migration 43] Mapping terkunci tidak bisa diubah/dihapus dari menu mana pun
    # (dijaga trigger DB, termasuk akun COA-nya: hapus, nonaktif, ganti kode/klien)
    # sampai dibuka lagi di Settings > Account Mapping.
    is_locked = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    locked_at = Column(DateTime(timezone=True), nullable=True)
    locked_by = Column(PG_UUID(as_uuid=False), nullable=True)
    locked_by_name = Column(String(255), nullable=True)


# ============================================================
# FINANCIAL STATEMENTS -- mapping laporan keuangan & CALK
# (Task Plan 16-20, migrations/31-create_financial_statement_mapping.py).
# Laporan dibangun dari GL posted + COA klien; tabel di bawah menyimpan
# mapping per akun (cash flow, komponen ekuitas, note CALK, override
# seksi/baris laporan) dan framework CALK (template -> note per klien ->
# isi per periode + override angka ber-audit-trail). Mesin hitungnya
# modules/financial_statements/mapped.py.
# ============================================================

class ManagementFsMappingRule(Base):
    """Aturan mapping DEFAULT lintas klien, dicocokkan ke
    management_client_coa.standard_account_code dengan PREFIX TERPANJANG
    (mis. aturan 'std_asset_current_cash' berlaku untuk
    std_asset_current_cash_bank/_petty/...). Di-seed lewat
    migrations/seed_fs_mapping_rules.sql. Tidak memakai nama akun klien."""
    __tablename__ = "management_fs_mapping_rules"

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    standard_account_code = Column(String(100), nullable=False, unique=True)  # prefix
    cash_flow_category = Column(String(20), nullable=True)   # CASH/OPERATING/INVESTING/FINANCING/NON_CASH (NULL utk akun laba rugi)
    cash_flow_line = Column(String(150), nullable=True)
    equity_component = Column(String(40), nullable=True)     # share_capital/additional_paid_in_capital/retained_earnings/...
    note_key = Column(String(60), nullable=True)             # management_fs_note_templates.note_key
    description = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


class ManagementClientFsMapping(Base):
    """Mapping laporan keuangan per akun COA milik 1 klien -- "master per
    client". Kolom NULL = ikut default (COA head/sub atau aturan
    ManagementFsMappingRule). Baris dibuat lewat tombol "Apply defaults" /
    edit manual di halaman Financial Statements > Mapping."""
    __tablename__ = "management_client_fs_mappings"
    __table_args__ = (
        UniqueConstraint("client_id", "coa_id", name="uq_management_client_fs_mappings_client_coa"),
        Index("idx_management_client_fs_mappings_client", "client_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id", ondelete="CASCADE"), nullable=False)
    fs_section = Column(String(40), nullable=True)           # override seksi laporan (current_assets, revenue, ...)
    fs_line = Column(String(150), nullable=True)             # override label baris laporan
    equity_component = Column(String(40), nullable=True)
    cash_flow_category = Column(String(20), nullable=True)
    cash_flow_line = Column(String(150), nullable=True)
    cash_flow_direct = Column(String(40), nullable=True)     # [migration 83] baris arus kas metode langsung
    note_key = Column(String(60), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementFsNoteTemplate(Base):
    """Template note CALK global (Cash & Cash Equivalents, Receivables, ...).
    Di-seed lewat migrations/seed_fs_note_templates.sql. Narasi boleh
    memakai placeholder {company}, {period_start}, {period_end}, {year}."""
    __tablename__ = "management_fs_note_templates"

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    note_key = Column(String(60), nullable=False, unique=True)
    title = Column(String(200), nullable=False)
    statement = Column(String(30), nullable=False)           # GENERAL/BALANCE_SHEET/PROFIT_LOSS/EQUITY/CASH_FLOW
    note_type = Column(String(20), nullable=False)           # policy (narasi saja) / account (narasi + tabel angka)
    sort_order = Column(Integer, nullable=False, default=0)
    default_narrative = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


class ManagementClientFsNote(Base):
    """Note CALK milik 1 klien (salinan template, atau note custom kalau
    template_id NULL). narrative = narasi tetap klien (berlaku semua
    periode, NULL = pakai narasi template)."""
    __tablename__ = "management_client_fs_notes"
    __table_args__ = (
        UniqueConstraint("client_id", "note_key", name="uq_management_client_fs_notes_client_key"),
        Index("idx_management_client_fs_notes_client", "client_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    template_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_fs_note_templates.id"), nullable=True)
    note_key = Column(String(60), nullable=False)
    title = Column(String(200), nullable=False)
    statement = Column(String(30), nullable=False)
    note_type = Column(String(20), nullable=False)
    sort_order = Column(Integer, nullable=False, default=0)
    narrative = Column(Text, nullable=True)
    is_enabled = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementClientFsNoteContent(Base):
    """Isi note khusus 1 periode (tanggal laporan): narasi periode +
    status draft/final. Mengalahkan narasi klien & template."""
    __tablename__ = "management_client_fs_note_contents"
    __table_args__ = (
        UniqueConstraint("client_note_id", "period_end", name="uq_management_client_fs_note_contents_note_period"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_note_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_fs_notes.id", ondelete="CASCADE"), nullable=False)
    period_end = Column(Date, nullable=False)
    narrative = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="draft", server_default=text("'draft'"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementClientFsNoteOverride(Base):
    """Controlled override angka hasil sistem di tabel note (per akun per
    periode). Wajib alasan; dihapus = soft-delete. Riwayat lengkap di
    ManagementClientFsNoteAudit."""
    __tablename__ = "management_client_fs_note_overrides"
    __table_args__ = (
        Index(
            "uq_management_client_fs_note_overrides_aktif", "client_note_id", "period_end", "row_key", unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_note_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_fs_notes.id", ondelete="CASCADE"), nullable=False)
    period_end = Column(Date, nullable=False)
    row_key = Column(String(50), nullable=False)             # acc_no
    system_value = Column(Numeric(24, 2), nullable=True)     # angka sistem saat override dibuat
    override_value = Column(Numeric(24, 2), nullable=False)
    reason = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementClientFsNoteAudit(Base):
    """Audit trail CALK (append-only): ubah narasi, ubah pengaturan note,
    pasang/hapus override."""
    __tablename__ = "management_client_fs_note_audit"
    __table_args__ = (
        Index("idx_management_client_fs_note_audit_note", "client_note_id", "created_at"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    client_note_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_fs_notes.id", ondelete="CASCADE"), nullable=False)
    period_end = Column(Date, nullable=True)
    action = Column(String(40), nullable=False)              # narrative_update/note_update/override_set/override_remove/note_create
    field = Column(String(60), nullable=True)
    old_value = Column(Text, nullable=True)
    new_value = Column(Text, nullable=True)
    reason = Column(Text, nullable=True)
    user_id = Column(PG_UUID(as_uuid=False), nullable=True)
    user_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


class ManagementCoaIndustryTemplate(Base):
    """Master industri (KBLI 2020 kategori A..U) + template COA default-nya.
    Sumber: dataset/COA/COA_Industry.xlsx sheet "COA_JENIS INDUSTRY", dimuat
    migrations/30-*.py. industry_name_en = pilihan "Industry" di form client
    (management_clients.industry menyimpan teks ini). template_sheet = nama
    sheet asal akun-akunnya (ManagementCoaIndustryTemplateAccount)."""
    __tablename__ = "management_coa_industry_templates"
    __table_args__ = (
        UniqueConstraint("kbli_category", name="uq_management_coa_industry_templates_kbli"),
        UniqueConstraint("industry_name_en", name="uq_management_coa_industry_templates_name_en"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    kbli_category = Column(String(5), nullable=False)             # A..U
    industry_name_id = Column(String(255), nullable=True)         # INDUSTRY (INDONESIA)
    industry_name_en = Column(String(150), nullable=False)        # INDUSTRY (ENGLISH)
    template_sheet = Column(String(100), nullable=False)          # mis. "COA A AGRI"
    universal_accounts = Column(Integer, nullable=True)
    industry_specific_accounts = Column(Integer, nullable=True)
    total_template_accounts = Column(Integer, nullable=True)
    recommended_use = Column(Text, nullable=True)
    framework_note = Column(Text, nullable=True)
    official_source = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    edited_at = Column(DateTime(timezone=True), nullable=True)


class ManagementCoaIndustryTemplateAccount(Base):
    """Akun default 1 template industri -- kolom sama dengan
    management_client_coa supaya bisa disalin apa adanya saat client baru
    dibuat (db_client.salin_coa_template_industri)."""
    __tablename__ = "management_coa_industry_template_accounts"
    __table_args__ = (
        UniqueConstraint("template_id", "acc_no", name="uq_management_coa_industry_template_accounts_acc_no"),
        Index("idx_management_coa_industry_template_accounts_template", "template_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    template_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_coa_industry_templates.id", ondelete="CASCADE"), nullable=False)
    sort_order = Column(Integer, nullable=False, default=0)       # urutan baris di sheet
    acc_no = Column(String(50), nullable=False)
    account_name = Column(String(255), nullable=False)
    account_classification = Column(String(30), nullable=False)
    account_head = Column(String(50), nullable=True)
    account_sub = Column(String(100), nullable=True)
    normal_balance = Column(String(10), nullable=True)            # DEBIT/CREDIT, diturunkan dari klasifikasi
    description = Column(Text, nullable=True)
    international_standard_group = Column(String(255), nullable=True)
    standard_account_code = Column(String(100), nullable=True)
    ifrs_taxonomy_reference = Column(String(255), nullable=True)
    ifrs_source = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


class UserClientAccess(Base):
    """Pembatasan client per user. tahap_5 dapat full access; role lain wajib mapping di production."""
    __tablename__ = "management_user_client_access"
    __table_args__ = (
        UniqueConstraint("user_id", "client_id", name="uq_user_client_access"),
        Index("idx_user_client_access_user", "user_id"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=False)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    access_role = Column(String(50), nullable=True)
    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.now)


# ============================================================
# MODUL PURCHASE (BARU) -- tabel dibuat manual oleh user lewat Supabase
# SQL Editor (purchase_tables.sql), BUKAN lewat init_db()/create_all() --
# jadi model di bawah ini hanya MEMETAKAN tabel yang sudah ada (kolom
# harus PERSIS sama dengan skema fisik di Supabase, dicek langsung via
# information_schema.columns oleh user). PK-nya uuid (bukan Integer
# serial seperti tabel lain di file ini), jadi pakai PG_UUID.
#
# CATATAN: tabel fisik awalnya bernama "journal_entries" (bentrok dengan
# tabel resmi JournalEntry di atas, Accounting Core V2) -- sudah di-rename
# manual oleh user jadi "purchase_journal_lines" sebelum model ini dibuat.
# ============================================================


# ============================================================
# DOCUMENTS -- schema "7_Management", tabel "management_documents"
# ============================================================
# [BARU] Tabel khusus untuk halaman Documents (src/app/documents/*), dibuat
# manual oleh user lewat Supabase SQL Editor -- sama pola dengan modul
# Purchase. Sebelum ini halaman Documents cuma menebak-nebak data dari
# tabel generik "hasil" (lihat komentar lama di
# src/app/documents/lib/useDocumentsData.ts). Field di sini sudah 1:1
# dengan tipe frontend FinancialDocument (src/lib/documentsMockData.tsx).
class DocumentRow(Base):
    __tablename__ = "management_documents"

    id = Column(PG_UUID(as_uuid=True), primary_key=True)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    name = Column(String(200), nullable=False)
    category = Column(String(50), nullable=True)  # DocumentType: Invoice/Receipt/Bank Statement/dst
    file_format = Column(String(20), nullable=True)  # PDF/Excel/Image/CSV/Word
    file_size = Column(String(30), nullable=True)  # mis. "2.4 MB" -- disimpan sebagai teks, bukan angka
    storage_url = Column(Text, nullable=True)  # link file asli (mis. Supabase Storage), boleh kosong
    uploaded_by = Column(String(100), nullable=True)
    status = Column(String(30), nullable=True)  # Processed/Pending Review/Needs Attention/Archived
    tags = Column(String(255), nullable=True)  # disimpan sebagai 1 string dipisah koma, bukan array
    related_record = Column(String(200), nullable=True)  # mis. nomor invoice/PO terkait
    file_path = Column(Text, nullable=True)  # [BARU] lokasi file asli di disk server (modules/document_files.py)
    file_hash = Column(String(64), nullable=True)  # [BARU] SHA-256 isi file, untuk cegah simpan ganda
    source = Column(String(60), nullable=True)  # [BARU] asal upload: bank_statement / sales_import / dst
    created_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column("edited_at", DateTime(timezone=True), nullable=True)


def ambil_data_documents(client_id: str) -> List[Dict[str, Any]]:
    """
    [BARU] Ambil seluruh baris tabel Documents (schema "7_Management") milik
    satu client. Dipetakan ke tipe FinancialDocument di frontend oleh
    src/app/documents/lib/documentsDbBridge.ts -- kalau nama/tipe field di
    sini diubah, sesuaikan juga di sana.
    """
    session = SessionLocal()
    try:
        rows = session.query(DocumentRow).filter(
            DocumentRow.client_id == client_id
        ).order_by(DocumentRow.created_at.desc()).all()

        def _iso(d):
            return d.isoformat() if d else None

        return [
            {
                "id": str(d.id),
                "name": d.name,
                "category": d.category,
                "file_format": d.file_format,
                "file_size": d.file_size,
                "storage_url": d.storage_url,
                "uploaded_by": d.uploaded_by,
                "status": d.status,
                "tags": d.tags,
                "related_record": d.related_record,
                "has_file": bool(d.file_path),
                "source": d.source,
                "created_at": _iso(d.created_at),
                "updated_at": _iso(d.updated_at),
            }
            for d in rows
        ]
    finally:
        session.close()


# ============================================================
# REPORTS -- schema "7_Management", tabel "report_registry" & "report_schedule"
# ============================================================
# [BARU] Tabel khusus untuk halaman Reports (src/app/reports/*), dibuat
# manual oleh user lewat Supabase SQL Editor -- sama pola dengan Documents.
# Sebelum ini halaman Reports HANYA menggabung 3 sumber otomatis (riwayat
# generate Laporan Keuangan, CALK, PPh Badan -- lihat
# useReportsData.ts) dan tidak punya tempat utk kategori 'management',
# 'ar-ap', 'budget', 'audit', 'custom' (dipertahankan dari data contoh).
# report_registry mengisi celah itu: daftar laporan APAPUN kategorinya yang
# dicatat manual/oleh proses lain. report_schedule = jadwal laporan berkala
# (tab "Report Scheduler"), sebelumnya cuma state lokal di browser
# (initialScheduledReports), tidak pernah tersimpan ke database.
class ReportRegistryRow(Base):
    __tablename__ = "management_report_registry"

    id = Column(PG_UUID(as_uuid=True), primary_key=True)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    category = Column(String(50), nullable=False)  # financial-statements/management/tax/ar-ap/budget/audit/custom
    period = Column(String(50), nullable=True)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    formats = Column(String(100), nullable=True)  # disimpan sebagai 1 string dipisah koma, bukan array
    status = Column(String(30), nullable=True)  # ready/generating/scheduled/error
    file_size = Column(String(30), nullable=True)
    tags = Column(String(255), nullable=True)  # disimpan sebagai 1 string dipisah koma, bukan array
    created_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column("edited_at", DateTime(timezone=True), nullable=True)


class ReportScheduleRow(Base):
    __tablename__ = "management_report_schedule"

    id = Column(PG_UUID(as_uuid=True), primary_key=True)
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    report_name = Column(String(200), nullable=False)
    frequency = Column(String(20), nullable=False)  # Daily/Weekly/Monthly/Quarterly/Yearly
    recipients = Column(Text, nullable=True)  # 1 string dipisah koma (daftar email)
    format = Column(String(20), nullable=True)  # PDF/Excel/CSV/Word
    next_run = Column(Date, nullable=True)
    status = Column(String(20), nullable=True)  # Active/Paused/Error
    created_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column("edited_at", DateTime(timezone=True), nullable=True)


def ambil_data_report_registry(client_id: str) -> List[Dict[str, Any]]:
    """Daftar laporan tercatat manual/proses lain -- lihat komentar modul di atas."""
    session = SessionLocal()
    try:
        rows = session.query(ReportRegistryRow).filter(
            ReportRegistryRow.client_id == client_id
        ).order_by(ReportRegistryRow.created_at.desc()).all()

        def _iso(d):
            return d.isoformat() if d else None

        return [
            {
                "id": str(r.id), "name": r.name, "description": r.description,
                "category": r.category, "period": r.period,
                "created_by": r.created_by, "formats": r.formats,
                "status": r.status, "file_size": r.file_size, "tags": r.tags,
                "created_at": _iso(r.created_at), "updated_at": _iso(r.updated_at),
            }
            for r in rows
        ]
    finally:
        session.close()


def ambil_data_report_schedule(client_id: str) -> List[Dict[str, Any]]:
    """Jadwal laporan berkala (tab "Report Scheduler") -- lihat komentar modul di atas."""
    session = SessionLocal()
    try:
        rows = session.query(ReportScheduleRow).filter(
            ReportScheduleRow.client_id == client_id
        ).order_by(ReportScheduleRow.next_run).all()

        def _iso_date(d):
            return d.isoformat() if d else None

        return [
            {
                "id": str(r.id), "report_name": r.report_name,
                "frequency": r.frequency, "recipients": r.recipients,
                "format": r.format, "next_run": _iso_date(r.next_run),
                "status": r.status,
            }
            for r in rows
        ]
    finally:
        session.close()


# [BARU] Nilai kolom yang dibolehkan -- dipakai modules/management/documents_v1.py & reports_v1.py.
DOCUMENT_CATEGORY_VALID = {"Invoice", "Receipt", "Bank Statement", "Tax Document", "Contract", "Audit Evidence", "Financial Report", "Other"}
DOCUMENT_FORMAT_VALID = {"PDF", "Excel", "Image", "CSV", "Word"}
DOCUMENT_STATUS_VALID = {"Processed", "Pending Review", "Needs Attention", "Archived"}
REPORT_CATEGORY_VALID = {"financial-statements", "management", "tax", "ar-ap", "budget", "audit", "custom"}
REPORT_STATUS_VALID = {"ready", "generating", "scheduled", "error"}
REPORT_FORMAT_VALID = {"PDF", "Excel", "CSV", "Word"}
REPORT_FREQUENCY_VALID = {"Daily", "Weekly", "Monthly", "Quarterly", "Yearly"}
REPORT_SCHEDULE_STATUS_VALID = {"Active", "Paused", "Error"}


def tambah_dokumen(
    client_id: str, name: str, category: Optional[str] = None, file_format: Optional[str] = None,
    file_size: Optional[str] = None, storage_url: Optional[str] = None, tags: Optional[str] = None,
    related_record: Optional[str] = None, uploaded_by: Optional[str] = None,
) -> Dict[str, Any]:
    """[BARU] Catat 1 dokumen baru (tombol "Upload" di halaman Documents).

    File fisiknya sendiri TIDAK disimpan di sini -- `storage_url` diisi
    frontend setelah upload ke storage terpisah (mis. Supabase Storage).
    Kalau `storage_url` kosong, baris tetap dibuat (status default
    'Pending Review') supaya metadata dokumen tidak hilang; frontend boleh
    PATCH storage_url belakangan setelah upload selesai.
    """
    _ar_uuid(client_id, "Client")
    nama = (name or "").strip()
    if not nama:
        raise ValueError("Nama dokumen tidak boleh kosong.")
    if category and category not in DOCUMENT_CATEGORY_VALID:
        raise ValueError(f"Kategori tidak dikenal. Nilai sah: {sorted(DOCUMENT_CATEGORY_VALID)}.")
    if file_format and file_format not in DOCUMENT_FORMAT_VALID:
        raise ValueError(f"Format file tidak dikenal. Nilai sah: {sorted(DOCUMENT_FORMAT_VALID)}.")

    session = SessionLocal()
    try:
        row = DocumentRow(
            id=uuid.uuid4(), client_id=client_id, name=nama, category=category,
            file_format=file_format, file_size=(file_size or "").strip()[:30] or None,
            storage_url=storage_url, uploaded_by=(uploaded_by or "").strip()[:100] or None,
            status="Pending Review", tags=(tags or "").strip()[:255] or None,
            related_record=(related_record or "").strip()[:200] or None,
            created_at=datetime.now(), updated_at=datetime.now(),
        )
        session.add(row)
        session.commit()
        return {"id": str(row.id), "name": row.name, "status": row.status}
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def ubah_status_dokumen(client_id: str, document_id: str, status: str) -> Dict[str, Any]:
    """[BARU] Ubah status dokumen (mis. tandai 'Archived'/'Processed' setelah direview manual)."""
    _ar_uuid(client_id, "Client")
    doc_uuid = _ar_uuid(document_id, "Document")
    status_bersih = (status or "").strip()
    if status_bersih not in DOCUMENT_STATUS_VALID:
        raise ValueError(f"Status tidak dikenal. Nilai sah: {sorted(DOCUMENT_STATUS_VALID)}.")

    session = SessionLocal()
    try:
        row = session.query(DocumentRow).filter(
            DocumentRow.id == doc_uuid, DocumentRow.client_id == client_id
        ).with_for_update().first()
        if row is None:
            raise ValueError("Dokumen tidak ditemukan untuk client ini.")
        row.status = status_bersih
        row.updated_at = datetime.now()
        session.commit()
        return {"id": str(row.id), "status": row.status}
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def tambah_report_registry(
    client_id: str, name: str, category: str, description: Optional[str] = None,
    period: Optional[str] = None, formats: Optional[str] = None, tags: Optional[str] = None,
    created_by: Optional[str] = None,
) -> Dict[str, Any]:
    """[BARU] Catat 1 laporan baru ke registry (tombol "Create Report")."""
    _ar_uuid(client_id, "Client")
    nama = (name or "").strip()
    if not nama:
        raise ValueError("Nama laporan tidak boleh kosong.")
    kategori = (category or "").strip()
    if kategori not in REPORT_CATEGORY_VALID:
        raise ValueError(f"Kategori tidak dikenal. Nilai sah: {sorted(REPORT_CATEGORY_VALID)}.")
    if formats:
        for f in [x.strip() for x in formats.split(",") if x.strip()]:
            if f not in REPORT_FORMAT_VALID:
                raise ValueError(f"Format '{f}' tidak dikenal. Nilai sah: {sorted(REPORT_FORMAT_VALID)}.")

    session = SessionLocal()
    try:
        row = ReportRegistryRow(
            id=uuid.uuid4(), client_id=client_id, name=nama, description=description,
            category=kategori, period=(period or "").strip()[:50] or None,
            created_by=created_by, formats=formats, status="ready",
            tags=(tags or "").strip()[:255] or None,
            created_at=datetime.now(), updated_at=datetime.now(),
        )
        session.add(row)
        session.commit()
        return {"id": str(row.id), "name": row.name, "status": row.status}
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def tambah_report_schedule(
    client_id: str, report_name: str, frequency: str, recipients: Optional[str] = None,
    format: Optional[str] = None, next_run: Any = None,
) -> Dict[str, Any]:
    """[BARU] Buat 1 jadwal laporan berkala baru (tombol "Add Schedule")."""
    _ar_uuid(client_id, "Client")
    nama = (report_name or "").strip()
    if not nama:
        raise ValueError("Nama laporan tidak boleh kosong.")
    freq = (frequency or "").strip()
    if freq not in REPORT_FREQUENCY_VALID:
        raise ValueError(f"Frekuensi tidak dikenal. Nilai sah: {sorted(REPORT_FREQUENCY_VALID)}.")
    if format and format not in REPORT_FORMAT_VALID:
        raise ValueError(f"Format tidak dikenal. Nilai sah: {sorted(REPORT_FORMAT_VALID)}.")
    tgl_next_run = _ar_tanggal(next_run, "Next run") if next_run else None

    session = SessionLocal()
    try:
        row = ReportScheduleRow(
            id=uuid.uuid4(), client_id=client_id, report_name=nama, frequency=freq,
            recipients=recipients, format=format, next_run=tgl_next_run, status="Active",
            created_at=datetime.now(), updated_at=datetime.now(),
        )
        session.add(row)
        session.commit()
        return {"id": str(row.id), "report_name": row.report_name, "status": row.status}
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def ubah_status_report_schedule(client_id: str, schedule_id: str, status: str) -> Dict[str, Any]:
    """[BARU] Ubah status jadwal laporan (tombol "Pause"/"Resume" di tab Report Scheduler)."""
    _ar_uuid(client_id, "Client")
    sched_uuid = _ar_uuid(schedule_id, "Schedule")
    status_bersih = (status or "").strip()
    if status_bersih not in REPORT_SCHEDULE_STATUS_VALID:
        raise ValueError(f"Status tidak dikenal. Nilai sah: {sorted(REPORT_SCHEDULE_STATUS_VALID)}.")

    session = SessionLocal()
    try:
        row = session.query(ReportScheduleRow).filter(
            ReportScheduleRow.id == sched_uuid, ReportScheduleRow.client_id == client_id
        ).with_for_update().first()
        if row is None:
            raise ValueError("Jadwal laporan tidak ditemukan untuk client ini.")
        row.status = status_bersih
        row.updated_at = datetime.now()
        session.commit()
        return {"id": str(row.id), "status": row.status}
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# ============================================================
# ACCOUNTS RECEIVABLE (AR) -- schema "3_Financial"
# ============================================================


# ------------------------------------------------------------------
# [BARU] AR -- operasi TULIS (catat pembayaran, catatan penagihan, status
# manual invoice). Dipakai endpoint POST/PATCH /api/client/{id}/ar/... di
# main.py. Semua fungsi raise ValueError dengan pesan siap tampil ke user
# (main.py mengubahnya jadi HTTP 400). Database sendiri TIDAK membatasi total
# pembayaran, jadi aturan "tidak boleh melebihi sisa tagihan" dijaga di sini.
# ------------------------------------------------------------------
AR_MANUAL_STATUS_VALID = {"Disputed", "Written Off"}


def _ar_uuid(nilai: Any, label: str) -> uuid.UUID:
    try:
        return nilai if isinstance(nilai, uuid.UUID) else uuid.UUID(str(nilai))
    except (ValueError, AttributeError, TypeError):
        raise ValueError(f"{label} tidak valid.")


def _ar_tanggal(nilai: Any, label: str) -> date:
    if isinstance(nilai, datetime):
        return nilai.date()
    if isinstance(nilai, date):
        return nilai
    try:
        return datetime.strptime(str(nilai)[:10], "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"{label} tidak valid (format YYYY-MM-DD).")


def _ar_angka_lunas(a: Any, b: Any) -> bool:
    """True kalau total dibayar `a` >= nominal invoice `b` (pembulatan 2 desimal, hindari galat float)."""
    from decimal import Decimal
    return Decimal(str(a)).quantize(Decimal("0.01")) >= Decimal(str(b)).quantize(Decimal("0.01"))


PURCHASE_STATUS_VALID = {
    "draft", "pending_review", "approved", "pending_posting",
    "posted", "rejected", "exception", "cancelled",
}
PURCHASE_EXCEPTION_STATUS_VALID = {
    "Open", "Under Review", "Requires Correction", "Resolved", "Ignored",
}

# [SESUAI DB] Kolom status di tabel fisik berisi label tampilan ("Pending Review",
# "Approved", "Posted", "Exception", ...), sedangkan kode lama membandingkan &
# menulis snake_case ("pending_review"). Semua perbandingan sekarang lewat
# _norm_status_purchase(), dan penulisan memakai label yang sama dengan DB.
PURCHASE_STATUS_LABEL_DB = {
    "draft": "Draft", "pending_review": "Pending Review", "approved": "Approved",
    "pending_posting": "Pending Posting", "posted": "Posted", "rejected": "Rejected",
    "exception": "Exception", "cancelled": "Cancelled",
}


def _norm_status_purchase(s: Optional[str]) -> str:
    """'Pending Review' / 'pending-review' / 'pending_review' -> 'pending_review'."""
    return "_".join(str(s or "").strip().lower().replace("-", " ").replace("_", " ").split())


SOURCE_DATA_STATUS_VALID = {"Imported", "Pending Mapping", "Mapped", "Validation Error"}
SOURCE_DATA_VALIDATION_VALID = {"Valid", "Pending Validation", "Invalid"}


# ============================================================
# MODUL ACCOUNTS PAYABLE (BARU) -- menyambungkan halaman AP ke tabel resmi,
# pola SAMA seperti AR (lihat ambil_data_ar() di atas): vendor & bill BUKAN
# tabel baru (dipakai ulang dari modul Purchase -- financial_transaction_
# purchase_vendor sbg vendor master, financial_transaction_purchase_
# transaction sbg bill), sedangkan payment & note ADALAH 2 tabel baru yang
# user buat manual di Supabase khusus utk AP. Lihat
# src/app/accounts-payable/lib/apDbBridge.ts utk sisi frontend (mapping ke
# Bill[]/Vendor[] dipakai ulang dari src/app/transactions/lib/apBridge.ts).
# ============================================================


# ------------------------------------------------------------------
# [BARU] AP -- operasi TULIS, pola SAMA dengan AR (lihat catat_pembayaran_ar/
# tambah_catatan_ar di atas): validasi, kunci baris bill (FOR UPDATE) sebelum
# menghitung sisa tagihan, raise ValueError dengan pesan siap tampil.
# ------------------------------------------------------------------
AP_MANUAL_STATUS_VALID = {"Disputed", "On Hold"}
AP_PAYMENT_STATUS_VALID = {"Scheduled", "Paid", "Cancelled"}


def _ap_uuid(nilai: Any, label: str) -> uuid.UUID:
    try:
        return nilai if isinstance(nilai, uuid.UUID) else uuid.UUID(str(nilai))
    except (ValueError, AttributeError, TypeError):
        raise ValueError(f"{label} tidak valid.")


def _ap_tanggal(nilai: Any, label: str) -> date:
    if isinstance(nilai, datetime):
        return nilai.date()
    if isinstance(nilai, date):
        return nilai
    try:
        return datetime.strptime(str(nilai)[:10], "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"{label} tidak valid (format YYYY-MM-DD).")


# ============================================================
# MODUL BUDGET & FORECAST (BARU) -- 2 tabel dibuat manual oleh user lewat
# Supabase di schema "5_Planning": forecast_assumption (asumsi budget per
# client/tahun -- dipakai ForecastAssumptions.tsx & budgetBridge.ts sbg
# pengganti konstanta hardcoded BUDGET_ASSUMPTIONS) dan scenario (skenario
# custom tersimpan -- dipakai ScenarioPlanning.tsx sbg tambahan atas 3
# skenario bawaan Base/Optimistic/Conservative yang tetap dihitung dari
# actual run-rate, bukan diganti).
# ============================================================


def _forecast_num(v):
    return float(v) if v is not None else None


# [BARU -- tuntaskan Budget & Forecast] Default dipakai HANYA sekali, saat
# baris forecast_assumption client+tahun ybs belum pernah ada sama sekali,
# supaya "Budget" di halaman selalu dihitung dari tabel (bukan lagi dari
# konstanta hardcoded BUDGET_ASSUMPTIONS di budgetBridge.ts). Angkanya SAMA
# dengan BUDGET_ASSUMPTIONS lama (revenue +8%, opex +5%) supaya perilaku
# halaman tidak berubah tiba-tiba utk client yang sudah lama pakai --
# bedanya sekarang tersimpan sbg baris asli, bisa dilihat & diubah lewat
# ForecastAssumptions.tsx seperti asumsi manapun juga.
_DEFAULT_FORECAST_ASSUMPTION = {
    "revenue_growth_pct": 8.0,
    "cogs_pct": None,  # None = frontend pakai delta rasio COGS lama (-1pp) sbg fallback
    "payroll_growth_pct": 0.0,
    "opex_growth_pct": 5.0,
    "collection_rate_pct": 95.0,
    "tax_rate_pct": None,  # None = frontend pakai PPh badan aktual (PL_CORE.incomeTax)
    "capex": 0.0,
    "interest_expense": None,  # None = frontend pakai interest expense aktual
}


# ============================================================
# MODUL OVERVIEW (BARU) -- 2 tabel dibuat manual oleh user lewat Supabase
# di schema "2_Overview": overview_management_branches (daftar
# cabang per client, dipakai dropdown "Branch" di halaman Financial
# Overview) dan overview_financial_budget (angka Anggaran P&L
# per client/cabang/tahun/bulan, dipakai mode "Budget" di KPIBentoGrid --
# menggantikan konstanta hardcoded BUDGET di src/lib/financialData.tsx).
# ============================================================


# ============================================================
# MODUL FINANCIAL STATEMENTS (BARU) -- 3 tabel dibuat manual lewat Supabase
# di schema "3_Financial", dipakai halaman /financial-statements/*:
#   - ..._profit and loss_finance_budget_li  -> kolom "Budget" di kartu
#     "Profitability vs Budget" (Profit & Loss). Baris per client/tahun/
#     bulan/kategori (Revenue, COGS, Gross Profit, Operating Expenses,
#     EBITDA, Net Profit), nominal dalam RUPIAH penuh.
#   - ..._profit and loss_finance_insights   -> panel "AI Performance
#     Insights" (Profit & Loss). Kolom `modul` membedakan halaman asal
#     insight ("profit_loss"; "cash_flow" bisa dipakai nanti).
#   - ..._Cash Flow_cash_flow_forecast       -> grafik & tabel "Cash Flow
#     Forecast" / "Projected Cash Position" (Cash Flow), nominal RUPIAH.
# Nama tabel memang mengandung spasi/huruf besar -- SQLAlchemy otomatis
# memberi tanda kutip, jadi string di __tablename__ harus PERSIS sama.
# ============================================================


# ============================================================
# FIXED ASSETS (grup Assets & Equity, migrations/39-*.py) -- modul
# modules/assets_and_equity/fixed_assets_v1.py, UI dataset/picture/Template
# UI/Fix Assets/1-6.jpeg (tab Overview, Asset Register, Depreciation,
# Disposal, Reports, Posted).
#
#   asset_fixed_asset_categories         kategori + metode/umur default + akun COA
#   asset_fixed_assets                   register per unit (tabel lama, kolom ditambah)
#   asset_fixed_asset_depreciation_runs  batch penyusutan bulanan DEP-YYYY-MM
#   asset_fixed_asset_depreciation_lines penyusutan per aset dalam 1 batch
#   asset_fixed_asset_disposals          pelepasan aset DSP-YYYY-###
#   asset_fixed_asset_journals (+_lines) jurnal posted FA-YYYY-#### (acquisition,
#                                        depreciation, disposal, adjustment)
#   asset_fixed_asset_report_logs        riwayat laporan yang di-generate
#
# Jurnal TIDAK disalin ke Journal Entry -- GL/FS membaca langsung
# asset_fixed_asset_journals berstatus posted/reversed (sumber "fixed_asset"
# di ambil_baris_jurnal_posted_transaksi). Reversed = jurnal asal + jurnal
# pembalik RV-<no> di reversal_date. Nilai buku aset dihitung dari:
#   biaya       = cost + sum(cost_change jurnal adjustment)
#   akumulasi   = opening_accumulated_depreciation + sum(accum_change jurnal)
# (jurnal yang sudah dibalik tidak dihitung sejak reversal_date).
# ============================================================

class FixedAssetCategory(Base):
    __tablename__ = "asset_fixed_asset_categories"
    __table_args__ = (
        Index("idx_fixed_asset_categories_client", "client_id"),
        Index("uq_fixed_asset_categories_name", "client_id", text("upper(name)"),
              unique=True, postgresql_where=text("deleted_at IS NULL")),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    name = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)
    is_depreciable = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    depreciation_method = Column(String(30), nullable=False, default="straight_line", server_default=text("'straight_line'"))
    useful_life_months = Column(Integer, nullable=True)
    residual_rate = Column(Numeric(7, 4), nullable=False, default=0, server_default=text("0"))   # % dari biaya
    asset_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=True)
    accum_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=True)
    expense_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class FixedAsset(Base):
    """Register aset tetap per unit. Tabel lama (dibuat manual di Supabase);
    migration 39 menambah kolom kategori, cabang, custodian, akun COA,
    akumulasi awal, dan soft delete. `coa_id` = akun aset (biaya perolehan).
    status: active / under_construction / inactive / disposed."""
    __tablename__ = "asset_fixed_assets"

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    asset_code = Column(String, nullable=True)
    name = Column(String, nullable=False)
    category = Column(String, nullable=True)                     # snapshot nama kategori
    purchase_date = Column(Date, nullable=True)                  # tanggal perolehan
    cost = Column(Numeric, nullable=True)
    residual_value = Column(Numeric, nullable=True)
    useful_life_years = Column(Integer, nullable=True)           # legacy; sumber utama useful_life_months
    depreciation_method = Column(String, nullable=True)          # straight_line / declining_balance / none
    location = Column(String, nullable=True)
    department = Column(String, nullable=True)
    status = Column(String, nullable=True)
    disposal_date = Column(Date, nullable=True)
    disposal_value = Column(Numeric, nullable=True)
    coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    needs_review = Column(Boolean, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=True, server_default=text("now()"))
    updated_at = Column("edited_at", DateTime(timezone=True), nullable=True)
    # [migration 39]
    category_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_fixed_asset_categories.id"), nullable=True)
    branch = Column(String(100), nullable=True)
    custodian = Column(String(255), nullable=True)
    description = Column(Text, nullable=True)
    serial_number = Column(String(100), nullable=True)
    supplier = Column(String(255), nullable=True)
    reference = Column(String(100), nullable=True)               # no. PO / invoice perolehan
    useful_life_months = Column(Integer, nullable=True)
    depreciation_start_date = Column(Date, nullable=True)
    opening_accumulated_depreciation = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    accum_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    expense_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    acquisition_journal_id = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)
    # [migration 90] Upload daftar aset: akumulasi awal sudah termasuk penyusutan s.d. tanggal ini; asal upload.
    opening_accumulated_date = Column(Date, nullable=True)
    import_id = Column(PG_UUID(as_uuid=False), nullable=True)
    import_name = Column(String(255), nullable=True)
    # [migration 59] Draft: belum masuk register (tidak disusutkan, tidak di KPI/laporan, tanpa jurnal).
    is_draft = Column(Boolean, nullable=False, default=False, server_default=text("false"))


class FixedAssetDepreciationRun(Base):
    """Batch penyusutan 1 bulan. draft -> approved -> posted -> reversed.
    Saat posted, tiap baris jadi 1 jurnal FA (Dr beban penyusutan / Cr akumulasi)."""
    __tablename__ = "asset_fixed_asset_depreciation_runs"
    __table_args__ = (
        Index("idx_fixed_asset_dep_runs_client", "client_id", "period"),
        Index("uq_fixed_asset_dep_runs_period", "client_id", "period",
              unique=True, postgresql_where=text("deleted_at IS NULL AND status <> 'reversed'")),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    run_no = Column(String(30), nullable=False)                  # DEP-2024-12
    period = Column(Date, nullable=False)                        # tanggal 1 bulan penyusutan
    posting_date = Column(Date, nullable=False)                  # akhir bulan
    asset_count = Column(Integer, nullable=False, default=0, server_default=text("0"))
    total_amount = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    status = Column(String(20), nullable=False, default="draft", server_default=text("'draft'"))
    notes = Column(Text, nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    approved_by = Column(PG_UUID(as_uuid=False), nullable=True)
    approved_by_name = Column(String(255), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(PG_UUID(as_uuid=False), nullable=True)
    posted_by_name = Column(String(255), nullable=True)
    reversal_date = Column(Date, nullable=True)
    reversal_reason = Column(Text, nullable=True)
    reversed_at = Column(DateTime(timezone=True), nullable=True)
    reversed_by = Column(PG_UUID(as_uuid=False), nullable=True)
    reversed_by_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class FixedAssetDepreciationLine(Base):
    __tablename__ = "asset_fixed_asset_depreciation_lines"
    __table_args__ = (
        UniqueConstraint("run_id", "asset_id", name="uq_fixed_asset_dep_line_asset"),
        Index("idx_fixed_asset_dep_lines_asset", "asset_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    run_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_fixed_asset_depreciation_runs.id", ondelete="CASCADE"), nullable=False)
    asset_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_fixed_assets.id"), nullable=False)
    method = Column(String(30), nullable=False)
    cost = Column(Numeric(24, 2), nullable=False)
    accumulated_before = Column(Numeric(24, 2), nullable=False)
    amount = Column(Numeric(24, 2), nullable=False)
    expense_account_code = Column(String(50), nullable=False)
    expense_account_name = Column(String(255), nullable=False)
    accum_account_code = Column(String(50), nullable=False)
    accum_account_name = Column(String(255), nullable=False)
    journal_id = Column(PG_UUID(as_uuid=False), nullable=True)


class FixedAssetDisposal(Base):
    """Pelepasan aset: draft -> pending (diajukan) -> approved -> posted -> reversed
    (atau rejected). Posted membuat jurnal FA disposal:
        Dr akumulasi penyusutan, Dr akun hasil (proceeds), Dr rugi / Cr laba, Cr akun aset."""
    __tablename__ = "asset_fixed_asset_disposals"
    __table_args__ = (
        UniqueConstraint("client_id", "disposal_no", name="uq_fixed_asset_disposal_no"),
        Index("idx_fixed_asset_disposals_client", "client_id", "status"),
        Index("uq_fixed_asset_disposal_aktif", "asset_id",
              unique=True, postgresql_where=text("deleted_at IS NULL AND status NOT IN ('reversed', 'rejected')")),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    disposal_no = Column(String(30), nullable=False)
    asset_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_fixed_assets.id"), nullable=False)
    disposal_date = Column(Date, nullable=False)                 # rencana (pending) / tanggal pelepasan
    method = Column(String(20), nullable=False)                  # sold / scrapped / lost / transferred / donated
    reason = Column(Text, nullable=True)
    counterparty = Column(String(255), nullable=True)            # pembeli / penerima
    proceeds = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    proceeds_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    gain_loss_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    cost_at_disposal = Column(Numeric(24, 2), nullable=True)     # diisi saat posted
    accumulated_at_disposal = Column(Numeric(24, 2), nullable=True)
    nbv_at_disposal = Column(Numeric(24, 2), nullable=True)
    gain_loss = Column(Numeric(24, 2), nullable=True)
    status = Column(String(20), nullable=False, default="draft", server_default=text("'draft'"))
    journal_id = Column(PG_UUID(as_uuid=False), nullable=True)
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    approved_by = Column(PG_UUID(as_uuid=False), nullable=True)
    approved_by_name = Column(String(255), nullable=True)
    rejected_reason = Column(Text, nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(PG_UUID(as_uuid=False), nullable=True)
    posted_by_name = Column(String(255), nullable=True)
    reversal_date = Column(Date, nullable=True)
    reversal_reason = Column(Text, nullable=True)
    reversed_at = Column(DateTime(timezone=True), nullable=True)
    reversed_by = Column(PG_UUID(as_uuid=False), nullable=True)
    reversed_by_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class FixedAssetJournal(Base):
    """Jurnal posted modul Fixed Assets (sumber GL "fixed_asset").
    journal_type: acquisition / depreciation / disposal / adjustment.
    cost_change & accum_change = efek jurnal ke biaya & akumulasi aset."""
    __tablename__ = "asset_fixed_asset_journals"
    __table_args__ = (
        UniqueConstraint("client_id", "journal_no", name="uq_fixed_asset_journal_no"),
        Index("idx_fixed_asset_journals_client_date", "client_id", "journal_date"),
        Index("idx_fixed_asset_journals_asset", "asset_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    journal_no = Column(String(30), nullable=False)              # FA-2024-0001
    journal_type = Column(String(20), nullable=False)
    journal_date = Column(Date, nullable=False)
    asset_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_fixed_assets.id"), nullable=True)
    depreciation_run_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_fixed_asset_depreciation_runs.id"), nullable=True)
    disposal_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_fixed_asset_disposals.id"), nullable=True)
    # [migration 83] Cabang & departemen aset SAAT di-post; memindahkan aset tidak mengubah jurnal lama.
    branch = Column(String(255), nullable=True)
    department = Column(String(255), nullable=True)
    reference = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    amount = Column(Numeric(24, 2), nullable=False)
    cost_change = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    accum_change = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    status = Column(String(20), nullable=False, default="posted", server_default=text("'posted'"))
    posted_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(PG_UUID(as_uuid=False), nullable=True)
    posted_by_name = Column(String(255), nullable=True)
    reversal_date = Column(Date, nullable=True)
    reversal_reason = Column(Text, nullable=True)
    reversed_at = Column(DateTime(timezone=True), nullable=True)
    reversed_by = Column(PG_UUID(as_uuid=False), nullable=True)
    reversed_by_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


class FixedAssetJournalLine(Base):
    __tablename__ = "asset_fixed_asset_journal_lines"
    __table_args__ = (Index("idx_fixed_asset_journal_lines_journal", "journal_id"),)

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    journal_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_fixed_asset_journals.id", ondelete="CASCADE"), nullable=False)
    line_no = Column(Integer, nullable=False)
    coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    account_code = Column(String(50), nullable=False)
    account_name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    debit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    credit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))


class FixedAssetReportLog(Base):
    """Riwayat laporan Fixed Assets yang di-generate (kartu "Recent Generated Reports")."""
    __tablename__ = "asset_fixed_asset_report_logs"
    __table_args__ = (Index("idx_fixed_asset_report_logs_client", "client_id", "created_at"),)

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    report_type = Column(String(40), nullable=False)
    period_from = Column(Date, nullable=True)
    period_to = Column(Date, nullable=True)
    file_format = Column(String(10), nullable=False)             # pdf / xlsx / csv
    filters = Column(JSONB, nullable=True)
    row_count = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)


# ============================================================
# INVENTORY (grup Assets & Equity, migrations/40-*.py) -- modul
# modules/assets_and_equity/inventory_v1.py, UI dataset/picture/Template
# UI/Inventory/1-8.jpeg (Overview, Item List, Stock Movement, Adjustments,
# Transfer, Reports).
#
#   asset_inventory_warehouses       gudang / lokasi stok
#   asset_inventory_categories       kategori item + akun COA (persediaan, HPP, selisih)
#   asset_inventory_items            master item (kode, satuan, stok minimum)
#   asset_inventory_documents(+lines) dokumen stok: opening / receipt / issue /
#                                    adjustment / transfer (draft -> posted -> void)
#   asset_inventory_movements        kartu stok (1 baris per item per gudang per
#                                    dokumen posted) -- sumber saldo & nilai
#   asset_inventory_journals(+lines) jurnal INV-YYYY-#### (sumber GL "inventory")
#
# Metode biaya: rata-rata bergerak per item (semua gudang). Barang keluar
# dinilai rata-rata per tanggal dokumen saat diposting; nilai tersimpan di
# movement sehingga laporan historis tidak berubah.
# ============================================================

class InventoryWarehouse(Base):
    __tablename__ = "asset_inventory_warehouses"
    __table_args__ = (
        Index("uq_inventory_warehouses_code", "client_id", "code", unique=True, postgresql_where=text("deleted_at IS NULL")),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    code = Column(String(30), nullable=False)
    name = Column(String(150), nullable=False)
    address = Column(Text, nullable=True)
    branch = Column(String(150), nullable=True)                  # [migration 83] cabang jurnal dari gudang ini
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class InventoryCategory(Base):
    __tablename__ = "asset_inventory_categories"
    __table_args__ = (
        Index("uq_inventory_categories_name", "client_id", text("upper(name)"), unique=True, postgresql_where=text("deleted_at IS NULL")),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    name = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)
    inventory_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=True)
    cogs_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=True)
    adjustment_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class InventoryItem(Base):
    __tablename__ = "asset_inventory_items"
    __table_args__ = (
        Index("uq_inventory_items_code", "client_id", "code", unique=True, postgresql_where=text("deleted_at IS NULL")),
        Index("idx_inventory_items_category", "category_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    code = Column(String(50), nullable=False)
    name = Column(String(255), nullable=False)
    barcode = Column(String(100), nullable=True)
    category_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_inventory_categories.id"), nullable=True)
    unit = Column(String(30), nullable=False, default="Pcs", server_default=text("'Pcs'"))
    min_stock = Column(Numeric(18, 4), nullable=False, default=0, server_default=text("0"))
    reorder_qty = Column(Numeric(18, 4), nullable=True)
    default_warehouse_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_inventory_warehouses.id"), nullable=True)
    purchase_price = Column(Numeric(24, 2), nullable=True)       # informatif (harga beli terakhir/standar)
    sale_price = Column(Numeric(24, 2), nullable=True)
    description = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="active", server_default=text("'active'"))   # active / inactive
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class InventoryDocument(Base):
    """Dokumen stok. doc_type:
        opening     saldo awal (tanpa jurnal; nilai GL dari Opening Balance)
        receipt     barang masuk (dari Purchase posted atau manual; jurnal opsional Dr persediaan / Cr lawan)
        issue       barang keluar (untuk Sales atau pemakaian; jurnal HPP opsional Dr HPP|lawan / Cr persediaan)
        adjustment  koreksi stok (qty +/-; jurnal Dr/Cr persediaan vs akun selisih)
        transfer    pindah gudang (tanpa jurnal)
    status: draft -> posted -> void (void = movement pembalik + jurnal dibalik di void_date)."""
    __tablename__ = "asset_inventory_documents"
    __table_args__ = (
        UniqueConstraint("client_id", "doc_no", name="uq_inventory_document_no"),
        Index("idx_inventory_documents_client", "client_id", "doc_type", "doc_date"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    doc_no = Column(String(30), nullable=False)
    doc_type = Column(String(20), nullable=False)
    doc_date = Column(Date, nullable=False)
    warehouse_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_inventory_warehouses.id"), nullable=False)
    to_warehouse_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_inventory_warehouses.id"), nullable=True)
    reason = Column(String(40), nullable=True)                   # adjustment: stock_count / damaged / ...
    source_type = Column(String(20), nullable=True)              # purchase / sales
    source_id = Column(PG_UUID(as_uuid=False), nullable=True)
    source_ref = Column(String(100), nullable=True)              # nomor PO / invoice
    notes = Column(Text, nullable=True)
    post_journal = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    offset_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    total_qty = Column(Numeric(18, 4), nullable=False, default=0, server_default=text("0"))
    total_value = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    status = Column(String(20), nullable=False, default="draft", server_default=text("'draft'"))
    journal_id = Column(PG_UUID(as_uuid=False), nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(PG_UUID(as_uuid=False), nullable=True)
    posted_by_name = Column(String(255), nullable=True)
    void_date = Column(Date, nullable=True)
    void_reason = Column(Text, nullable=True)
    voided_at = Column(DateTime(timezone=True), nullable=True)
    voided_by = Column(PG_UUID(as_uuid=False), nullable=True)
    voided_by_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class InventoryDocumentLine(Base):
    __tablename__ = "asset_inventory_document_lines"
    __table_args__ = (Index("idx_inventory_document_lines_doc", "document_id"),)

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    document_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_inventory_documents.id", ondelete="CASCADE"), nullable=False)
    line_no = Column(Integer, nullable=False)
    item_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_inventory_items.id"), nullable=False)
    quantity = Column(Numeric(18, 4), nullable=False)            # adjustment: +/-; lainnya > 0
    system_qty = Column(Numeric(18, 4), nullable=True)           # adjustment stock count: qty buku saat dihitung
    counted_qty = Column(Numeric(18, 4), nullable=True)
    unit_cost = Column(Numeric(24, 4), nullable=True)            # masuk: diisi user; keluar: rata-rata saat posting
    amount = Column(Numeric(24, 2), nullable=True)
    source_line_id = Column(PG_UUID(as_uuid=False), nullable=True)
    notes = Column(Text, nullable=True)


class InventoryMovement(Base):
    """Kartu stok. qty_in/qty_out & value_in/value_out >= 0; is_reversal = pembalik dari void."""
    __tablename__ = "asset_inventory_movements"
    __table_args__ = (
        Index("idx_inventory_movements_item", "client_id", "item_id", "movement_date"),
        Index("idx_inventory_movements_document", "document_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    item_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_inventory_items.id"), nullable=False)
    warehouse_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_inventory_warehouses.id"), nullable=False)
    movement_date = Column(Date, nullable=False)
    movement_type = Column(String(20), nullable=False)           # opening / purchase / receipt / sales / issue / adjustment / transfer
    document_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_inventory_documents.id"), nullable=False)
    document_line_id = Column(PG_UUID(as_uuid=False), nullable=True)
    reference_no = Column(String(30), nullable=False)
    source_ref = Column(String(100), nullable=True)
    qty_in = Column(Numeric(18, 4), nullable=False, default=0, server_default=text("0"))
    qty_out = Column(Numeric(18, 4), nullable=False, default=0, server_default=text("0"))
    unit_cost = Column(Numeric(24, 4), nullable=False, default=0, server_default=text("0"))
    value_in = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    value_out = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    is_reversal = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at = Column(DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)


class InventoryJournal(Base):
    """Jurnal posted modul Inventory (sumber GL "inventory"): adjustment, receipt, issue (HPP)."""
    __tablename__ = "asset_inventory_journals"
    __table_args__ = (
        UniqueConstraint("client_id", "journal_no", name="uq_inventory_journal_no"),
        Index("idx_inventory_journals_client_date", "client_id", "journal_date"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    journal_no = Column(String(30), nullable=False)
    journal_type = Column(String(20), nullable=False)            # receipt / issue / adjustment
    journal_date = Column(Date, nullable=False)
    document_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_inventory_documents.id"), nullable=True)
    branch = Column(String(150), nullable=True)                  # [migration 83] cabang gudang SAAT di-post
    reference = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    amount = Column(Numeric(24, 2), nullable=False)
    status = Column(String(20), nullable=False, default="posted", server_default=text("'posted'"))
    posted_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(PG_UUID(as_uuid=False), nullable=True)
    posted_by_name = Column(String(255), nullable=True)
    reversal_date = Column(Date, nullable=True)
    reversal_reason = Column(Text, nullable=True)
    reversed_at = Column(DateTime(timezone=True), nullable=True)
    reversed_by = Column(PG_UUID(as_uuid=False), nullable=True)
    reversed_by_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


class InventoryJournalLine(Base):
    __tablename__ = "asset_inventory_journal_lines"
    __table_args__ = (Index("idx_inventory_journal_lines_journal", "journal_id"),)

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    journal_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_inventory_journals.id", ondelete="CASCADE"), nullable=False)
    line_no = Column(Integer, nullable=False)
    coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    account_code = Column(String(50), nullable=False)
    account_name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    debit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    credit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))


# ============================================================
# TAX COMPLIANCE (grup Planning, migrations/41-*.py) -- modul
# modules/planning/tax_compliance_v1.py, UI dataset/picture/Template
# UI/Tax Compliance/1-8.jpeg (Overview, Tax Ledger, PPh, VAT, Payments,
# Reconciliation, Exceptions, Reports).
#
#   planning_tax_account_mappings  akun COA per jenis pajak (rekonsiliasi GL)
#   planning_tax_ledger            buku pajak: hasil sinkron transaksi posted
#                                  (Sales, Purchase, Journal Entry, Cash & Bank)
#                                  + adjustment manual
#   planning_tax_payments          setoran pajak (kode billing, NTPN); opsional
#                                  dibuat sebagai transaksi Cash & Bank source 'tax'
#   planning_tax_filings           SPT Masa / Tahunan per periode
#   planning_tax_exceptions        temuan (otomatis dari aturan / manual)
#   planning_tax_reconciliations   snapshot rekonsiliasi Tax Ledger vs GL
# Status bayar & lapor per baris ledger DIHITUNG (tidak disimpan) dari
# payments & filings, supaya selalu konsisten.
# ============================================================

class TaxAccountMapping(Base):
    __tablename__ = "planning_tax_account_mappings"
    __table_args__ = (UniqueConstraint("client_id", "tax_type", "coa_id", name="uq_tax_account_mapping"),)

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    tax_type = Column(String(20), nullable=False)
    coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)


class TaxLedgerEntry(Base):
    __tablename__ = "planning_tax_ledger"
    __table_args__ = (
        Index("idx_tax_ledger_client_period", "client_id", "tax_period", "tax_type"),
        Index("uq_tax_ledger_source_key", "client_id", "source_key", unique=True, postgresql_where=text("deleted_at IS NULL")),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    entry_date = Column(Date, nullable=False)
    tax_period = Column(Date, nullable=False)                    # tanggal 1 masa pajak
    tax_type = Column(String(20), nullable=False)                # vat_output / vat_input / pph21 / pph23 / ...
    tax_code = Column(String(30), nullable=True)                 # kode objek pajak, mis. 24-104-01
    tax_object = Column(String(255), nullable=True)              # uraian objek, mis. Jasa Konsultansi
    source_module = Column(String(20), nullable=False)           # sales / purchase / journal_entry / cash_bank / manual
    source_id = Column(PG_UUID(as_uuid=False), nullable=True)
    source_key = Column(String(120), nullable=False)             # kunci sinkron unik per baris sumber
    source_document = Column(String(100), nullable=True)
    journal_no = Column(String(60), nullable=True)
    party_name = Column(String(255), nullable=True)
    party_type = Column(String(20), nullable=True)               # customer / vendor / employee / other
    party_npwp = Column(String(30), nullable=True)
    dpp = Column(Numeric(24, 2), nullable=True)
    dpp_estimated = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    rate = Column(Numeric(7, 4), nullable=True)                  # persen
    tax_amount = Column(Numeric(24, 2), nullable=False)
    gl_account_code = Column(String(50), nullable=True)
    gl_account_name = Column(String(255), nullable=True)
    tax_document_no = Column(String(60), nullable=True)          # nomor e-Faktur / e-Bupot
    tax_document_date = Column(Date, nullable=True)
    is_manual = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    notes = Column(Text, nullable=True)
    synced_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class TaxPayment(Base):
    __tablename__ = "planning_tax_payments"
    __table_args__ = (
        UniqueConstraint("client_id", "payment_no", name="uq_tax_payment_no"),
        Index("idx_tax_payments_client_period", "client_id", "tax_period", "tax_type"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    payment_no = Column(String(30), nullable=False)              # TXP-2026-0001
    payment_date = Column(Date, nullable=False)
    tax_type = Column(String(20), nullable=False)                # vat / pph21 / pph23 / ...
    tax_period = Column(Date, nullable=False)
    related_liability = Column(String(255), nullable=True)
    dpp = Column(Numeric(24, 2), nullable=True)
    amount = Column(Numeric(24, 2), nullable=False)
    billing_code = Column(String(30), nullable=True)
    ntpn = Column(String(30), nullable=True)
    bank_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    bank_account_code = Column(String(50), nullable=True)
    bank_account_name = Column(String(255), nullable=True)
    payable_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    bank_cash_transaction_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_bank_cash_transactions.id"), nullable=True)
    status = Column(String(20), nullable=False, default="paid", server_default=text("'paid'"))   # pending / paid / cancelled
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class TaxFiling(Base):
    __tablename__ = "planning_tax_filings"
    __table_args__ = (
        Index("uq_tax_filing_period", "client_id", "return_type", "tax_period", unique=True, postgresql_where=text("deleted_at IS NULL")),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    return_type = Column(String(30), nullable=False)             # ppn / pph21 / unifikasi / annual_corporate / other
    tax_period = Column(Date, nullable=False)                    # tanggal 1 masa (tahunan: 1 Jan)
    due_date = Column(Date, nullable=True)
    filed_date = Column(Date, nullable=True)
    status = Column(String(20), nullable=False, default="draft", server_default=text("'draft'"))   # draft / filed / not_required
    receipt_no = Column(String(60), nullable=True)               # BPE / NTTE
    amount = Column(Numeric(24, 2), nullable=True)
    is_amendment = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class TaxException(Base):
    __tablename__ = "planning_tax_exceptions"
    __table_args__ = (
        Index("uq_tax_exception_fingerprint", "client_id", "fingerprint", unique=True, postgresql_where=text("deleted_at IS NULL")),
        Index("idx_tax_exceptions_client_status", "client_id", "status"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    exception_no = Column(String(30), nullable=False)            # EXC-2026-001
    rule_code = Column(String(40), nullable=False)               # vat_output_no_efaktur / manual / ...
    fingerprint = Column(String(160), nullable=False)
    ledger_id = Column(PG_UUID(as_uuid=False), ForeignKey("planning_tax_ledger.id"), nullable=True)
    tax_type = Column(String(20), nullable=True)
    tax_period = Column(Date, nullable=True)
    source_document = Column(String(100), nullable=True)
    party_name = Column(String(255), nullable=True)
    reason = Column(Text, nullable=False)
    dpp = Column(Numeric(24, 2), nullable=True)
    potential_tax = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    severity = Column(String(10), nullable=False, default="medium", server_default=text("'medium'"))   # high / medium / low
    assigned_to = Column(String(255), nullable=True)
    status = Column(String(20), nullable=False, default="open", server_default=text("'open'"))   # open / in_review / on_hold / resolved / dismissed
    is_auto = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    detected_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolved_by_name = Column(String(255), nullable=True)
    resolution_note = Column(Text, nullable=True)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class TaxReconciliation(Base):
    __tablename__ = "planning_tax_reconciliations"
    __table_args__ = (Index("idx_tax_reconciliations_client", "client_id", "run_at"),)

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    period_from = Column(Date, nullable=False)
    period_to = Column(Date, nullable=False)
    total_ledger = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    total_gl = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    difference_count = Column(Integer, nullable=False, default=0, server_default=text("0"))
    rows = Column(JSONB, nullable=True)
    notes = Column(Text, nullable=True)
    run_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    run_by = Column(PG_UUID(as_uuid=False), nullable=True)
    run_by_name = Column(String(255), nullable=True)


# ============================================================
# TRANSACTIONS > OTHER (migrations/42-*.py) -- modul
# modules/transactions/other_v1.py, UI dataset/picture/Template UI/other/1-7.png
# (Overview, Source Data, Other Transaction, Journal Preview, Exceptions, Posted).
# Jurnal lain-lain di luar Sales, Purchase, dan Cash & Bank (CapEx, akrual,
# reklasifikasi, transaksi belum terkategori).
#
#   financial_transaction_other_journals       header OTH-YYYY-MM-####
#                                              draft -> approved -> posted -> reversed (atau rejected)
#   financial_transaction_other_journal_lines  baris akun (debit / kredit)
#
# GL/FS membaca jurnal posted/reversed langsung (sumber "other" di
# db_client.ambil_baris_jurnal_posted_transaksi); tidak disalin ke Journal Entry.
# ============================================================

class OtherJournal(Base):
    __tablename__ = "financial_transaction_other_journals"
    __table_args__ = (
        UniqueConstraint("client_id", "journal_no", name="uq_other_journal_no"),
        Index("idx_other_journals_client_status", "client_id", "status"),
        Index("idx_other_journals_client_date", "client_id", "journal_date"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    journal_no = Column(String(40), nullable=False)
    journal_date = Column(Date, nullable=False)
    category = Column(String(40), nullable=False, default="general", server_default=text("'general'"))
    reference = Column(String(255), nullable=True)               # pihak / referensi, mis. PT Sumber Makmur / INV-1847
    description = Column(Text, nullable=True)
    review_note = Column(Text, nullable=True)
    total_debit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    total_credit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    source = Column(String(20), nullable=False, default="manual", server_default=text("'manual'"))   # manual / import
    status = Column(String(20), nullable=False, default="draft", server_default=text("'draft'"))
    approved_at = Column(DateTime(timezone=True), nullable=True)
    approved_by = Column(PG_UUID(as_uuid=False), nullable=True)
    approved_by_name = Column(String(255), nullable=True)
    rejected_reason = Column(Text, nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(PG_UUID(as_uuid=False), nullable=True)
    posted_by_name = Column(String(255), nullable=True)
    reversal_date = Column(Date, nullable=True)
    reversal_reason = Column(Text, nullable=True)
    reversed_at = Column(DateTime(timezone=True), nullable=True)
    reversed_by = Column(PG_UUID(as_uuid=False), nullable=True)
    reversed_by_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class OtherJournalLine(Base):
    __tablename__ = "financial_transaction_other_journal_lines"
    __table_args__ = (Index("idx_other_journal_lines_journal", "journal_id"),)

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    journal_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_other_journals.id", ondelete="CASCADE"), nullable=False)
    line_no = Column(Integer, nullable=False)
    coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    account_code = Column(String(50), nullable=False)
    account_name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    debit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    credit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))


# ============================================================
# OTHER TRANSACTIONS (grup Assets & Equity, awalan asset_) --
# modules/assets_and_equity/other_transactions_v1.py, UI
# dataset/picture/Template UI/other/1-8.jpeg, migrations/48-*.py.
# Menggantikan financial_transaction_other_journals (migration 42; tabel lama
# tidak dihapus, isinya disalin migration 48).
#
#   asset_other_transaction_templates    template per jenis peristiwa bisnis
#                                        (employee advance, security deposit, ...)
#   asset_other_transaction_rules        aturan jurnal per template + sub jenis:
#                                        akun default per peran (main/bank/offset/extra)
#   asset_other_transactions             header OT-YYYY-#### draft -> pending_review
#                                        -> approved -> posted -> reversed (atau rejected)
#   asset_other_transaction_lines        jurnal hasil aturan (debit / kredit)
#   asset_other_transaction_attachments  dokumen pendukung (disimpan di DB, maks 10 MB)
#   asset_other_transaction_events       jejak aktivitas (submit, approve, post, ...)
#
# GL/FS membaca transaksi posted/reversed langsung (sumber "other").
# ============================================================

class OtherTransactionTemplate(Base):
    __tablename__ = "asset_other_transaction_templates"
    __table_args__ = (
        UniqueConstraint("client_id", "code", name="uq_other_tx_template_code"),
        Index("idx_other_tx_templates_client", "client_id", "type_key"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    type_key = Column(String(40), nullable=False)               # employee_advance / security_deposit / ...
    code = Column(String(40), nullable=False)
    name = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)
    requires_approval = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    auto_post = Column(Boolean, nullable=False, default=False, server_default=text("false"))   # langsung post saat disetujui
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    is_system = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    sort_order = Column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)


class OtherTransactionRule(Base):
    __tablename__ = "asset_other_transaction_rules"
    __table_args__ = (
        UniqueConstraint("template_id", "subtype", name="uq_other_tx_rule_subtype"),
        Index("idx_other_tx_rules_client", "client_id"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    template_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_other_transaction_templates.id", ondelete="CASCADE"), nullable=False)
    subtype = Column(String(40), nullable=False)                # loan_received / loan_repayment / ...
    main_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    bank_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    offset_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    extra_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)


class OtherTransaction(Base):
    __tablename__ = "asset_other_transactions"
    __table_args__ = (
        UniqueConstraint("client_id", "journal_no", name="uq_other_tx_no"),
        Index("idx_other_tx_client_status", "client_id", "status"),
        Index("idx_other_tx_client_date", "client_id", "journal_date"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    template_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_other_transaction_templates.id"), nullable=True)
    type_key = Column(String(40), nullable=False)
    subtype = Column(String(40), nullable=False)
    journal_no = Column(String(40), nullable=False)             # OT-YYYY-####
    journal_date = Column(Date, nullable=False)
    counterparty = Column(String(255), nullable=True)           # karyawan / vendor / lender / investor / entitas
    counterparty_code = Column(String(100), nullable=True)      # mis. EMP-0012
    reference_no = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    currency = Column(String(3), nullable=False, default="IDR", server_default=text("'IDR'"))
    exchange_rate = Column(Numeric(18, 6), nullable=False, default=1, server_default=text("1"))
    amount = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))        # total, mata uang transaksi
    extra_amount = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))  # porsi akun extra (bunga / tambahan modal disetor)
    main_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    bank_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    offset_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    extra_coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    branch = Column(String(150), nullable=True)
    department = Column(String(150), nullable=True)
    project = Column(String(150), nullable=True)
    cost_center = Column(String(150), nullable=True)
    due_date = Column(Date, nullable=True)                      # settlement due / review / maturity / due date
    period_start = Column(Date, nullable=True)                  # claim period (reimbursement)
    period_end = Column(Date, nullable=True)
    details = Column(JSONB, nullable=True)                      # isian khusus jenis (interest rate, loan term, ...)
    notes = Column(Text, nullable=True)
    requires_approval = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    total_debit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    total_credit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    source = Column(String(20), nullable=False, default="manual", server_default=text("'manual'"))   # manual / import / legacy
    status = Column(String(20), nullable=False, default="draft", server_default=text("'draft'"))
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    submitted_by = Column(PG_UUID(as_uuid=False), nullable=True)
    submitted_by_name = Column(String(255), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    approved_by = Column(PG_UUID(as_uuid=False), nullable=True)
    approved_by_name = Column(String(255), nullable=True)
    rejected_at = Column(DateTime(timezone=True), nullable=True)
    rejected_by_name = Column(String(255), nullable=True)
    rejected_reason = Column(Text, nullable=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)
    posted_by = Column(PG_UUID(as_uuid=False), nullable=True)
    posted_by_name = Column(String(255), nullable=True)
    reversal_date = Column(Date, nullable=True)
    reversal_reason = Column(Text, nullable=True)
    reversed_at = Column(DateTime(timezone=True), nullable=True)
    reversed_by = Column(PG_UUID(as_uuid=False), nullable=True)
    reversed_by_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class JournalVoucher(Base):
    """Read-only register managed by migration 80 PostgreSQL triggers."""
    __tablename__ = "zafeb_journal_vouchers"
    source_kind = Column(Text, primary_key=True)
    source_id = Column(PG_UUID(as_uuid=False), primary_key=True)
    event = Column(Text, primary_key=True)
    company_id = Column(PG_UUID(as_uuid=False))
    voucher_no = Column(Text)
    entry_method = Column(Text, nullable=False)
    voucher_type = Column(Text)
    fiscal_year = Column(Integer)
    seq_no = Column(BigInteger)
    posting_sequence = Column(BigInteger)
    original_source_id = Column(PG_UUID(as_uuid=False))
    original_source_kind = Column(Text)


def _voucher_field(model, source, field, event="original"):
    return column_property(select(getattr(JournalVoucher, field)).where(
        JournalVoucher.source_kind == source, JournalVoucher.source_id == model.id,
        JournalVoucher.event == event,
    ).correlate_except(JournalVoucher).scalar_subquery())


for _voucher_model, _voucher_source in (
    (SalesInvoice, "sales"), (PurchaseTransaction, "purchase"),
    (JournalEntryDraft, "journal_entry"), (BankCashTransaction, "cash_bank"),
    (OtherTransaction, "other"),
):
    for _field in ("voucher_no", "entry_method", "voucher_type", "posting_sequence"):
        setattr(_voucher_model, "journal_voucher_no" if _field == "voucher_no" else "voucher_" + _field if _field in ("entry_method", "posting_sequence") else _field,
                _voucher_field(_voucher_model, _voucher_source, _field))
    _voucher_model.reversal_voucher_no = _voucher_field(_voucher_model, _voucher_source, "voucher_no", "reversal")


def journal_voucher_fields(obj, reversal=False):
    """Do not include in input allowlists; original document numbers remain intact."""
    return {
        "journal_voucher_no": getattr(obj, "reversal_voucher_no" if reversal else "journal_voucher_no", None),
        "voucher_entry_method": "AUT" if reversal and getattr(obj, "reversal_voucher_no", None) else getattr(obj, "voucher_entry_method", None),
        "voucher_type": "RJV" if reversal and getattr(obj, "reversal_voucher_no", None) else getattr(obj, "voucher_type", None),
        "reversal_voucher_no": getattr(obj, "reversal_voucher_no", None),
        "voucher_posting_sequence": None if reversal else getattr(obj, "voucher_posting_sequence", None),
    }


def set_journal_voucher_origin(session, method):
    """Trusted backend creation path only; transaction-local, never supplied by the client."""
    session.execute(text("SELECT set_config('zafeb.voucher_origin', :method, true)"), {"method": method})


class OtherTransactionLine(Base):
    __tablename__ = "asset_other_transaction_lines"
    __table_args__ = (Index("idx_other_tx_lines_journal", "journal_id"),)

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    journal_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_other_transactions.id", ondelete="CASCADE"), nullable=False)
    line_no = Column(Integer, nullable=False)
    role = Column(String(20), nullable=True)                    # main / bank / offset / extra
    coa_id = Column(PG_UUID(as_uuid=False), nullable=True)
    account_code = Column(String(50), nullable=False)
    account_name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    debit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    credit = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))


class OtherTransactionAttachment(Base):
    __tablename__ = "asset_other_transaction_attachments"
    __table_args__ = (Index("idx_other_tx_attachments_tx", "transaction_id"),)

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    transaction_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_other_transactions.id", ondelete="CASCADE"), nullable=False)
    file_name = Column(String(255), nullable=False)
    content_type = Column(String(100), nullable=True)
    size_bytes = Column(Integer, nullable=False, default=0, server_default=text("0"))
    content = Column(LargeBinary, nullable=False)
    uploaded_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    uploaded_by = Column(PG_UUID(as_uuid=False), nullable=True)
    uploaded_by_name = Column(String(255), nullable=True)


class OtherTransactionEvent(Base):
    __tablename__ = "asset_other_transaction_events"
    __table_args__ = (Index("idx_other_tx_events_tx", "transaction_id"),)

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    transaction_id = Column(PG_UUID(as_uuid=False), ForeignKey("asset_other_transactions.id", ondelete="CASCADE"), nullable=False)
    action = Column(String(30), nullable=False)                 # created / edited / submitted / approved / rejected / posted / reversed / ...
    note = Column(Text, nullable=True)
    actor_id = Column(PG_UUID(as_uuid=False), nullable=True)
    actor_name = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)


# ============================================================
# MODUL BANK & CASH (BARU) -- tabel "finance_transaction_bank_cash" dibuat
# manual oleh user lewat Supabase SQL Editor (bukan lewat init_db()/
# create_all()), skemanya SENGAJA dibuat identik dengan JurnalPosting di
# atas (jurnal_posting) -- bedanya tabel ini KHUSUS menampung entri jurnal
# kelompok Cash Payment & Cash Receipt (dibedakan lewat kolom
# `jenis_dokumen`, nilai 'cash_payment'/'cash_receipt'), TERPISAH dari
# jurnal_posting umum (Sales/Expense/Other) -- lihat bankCashBridge.ts di
# frontend utk pemetaan balik ke Transaction.
# ============================================================

STATUS_BANK_CASH_VALID = {"draft", "terposting", "ditolak"}
JENIS_DOKUMEN_BANK_CASH_VALID = {"cash_payment", "cash_receipt"}


# ============================================================
# [BARU] MODUL BANK FEED -- tabel "bank_feed_mutation" (lihat
# migrations/12-create_bank_feed_mutation_table.py), menampung mutasi
# rekening koran MENTAH (sebelum dijurnal) untuk tab "Bank Feed" &
# "Reconciliation" di halaman Cash & Bank. TERPISAH dari
# finance_transaction_bank_cash (yang sudah berbentuk jurnal double-entry
# lengkap) -- baris di sini murni "tanggal segini, uang masuk/keluar
# sekian" seperti apa adanya di rekening koran, lalu dicocokkan manual/
# otomatis ke satu baris Cash Payment/Cash Receipt yang sudah tercatat
# (matched_tx_id menyimpan id Transaction frontend, prefix "BC-"/"JE-" --
# lihat bankCashBridge.ts). Ekstraksi baris mentahnya REUSE
# ak.proses_file_rekening_koran() yang sudah ada (field mutasi_debet/
# mutasi_kredit per baris draf_jurnal) -- lihat modules/finance/
# bank_feed_v1.py, tidak ada parser baru yang ditulis.
# ============================================================

STATUS_BANK_FEED_VALID = {"unmatched", "matched"}


def _pesan_dari_trigger(e: Exception, penanda: tuple) -> Optional[str]:
    """Ambil teks pesan dari error trigger/fungsi PostgreSQL yang diawali penanda
    (mis. 'MAPPING_LOCKED: ...'). None kalau error ini bukan error kunci."""
    teks = str(getattr(e, "orig", None) or e)
    for p in penanda:
        i = teks.find(p)
        if i >= 0:
            sisa = teks[i + len(p):].split("\n")[0].strip()
            return sisa or "Data ini terkunci."
    return None


def pesan_mapping_terkunci(e: Exception) -> Optional[str]:
    """Pesan untuk error trigger kunci Account Mapping (migration 43: 'MAPPING_LOCKED: ...')."""
    return _pesan_dari_trigger(e, ("MAPPING_LOCKED:",))


def pesan_periode_terkunci(e: Exception) -> Optional[str]:
    """Pesan untuk error trigger kunci periode (fn_tolak_periode_terkunci).
    Penanda yang dikenali: 'PERIOD_LOCKED:' / 'PERIODE_TERKUNCI:'."""
    return _pesan_dari_trigger(e, ("PERIOD_LOCKED:", "PERIODE_TERKUNCI:"))


# ============================================================
# [BARU] MODUL OTHER (JURNAL LAIN-LAIN) -- tabel
# "finance_transaction_other" dibuat manual oleh user lewat Supabase SQL
# Editor (bukan lewat init_db()/create_all()), skemanya SUDAH mengikuti
# bentuk final Transaction di frontend (satu baris = SATU KAKI/leg jurnal,
# bukan sepasang debet+kredit dalam satu baris seperti
# finance_transaction_bank_cash) -- dua baris dengan je_id yang sama adalah
# sepasang leg debet+kredit dari satu entri jurnal yang sama. Tabel ini
# KHUSUS menampung entri jurnal kelompok "Other" (lihat halaman
# src/app/transactions/other/page.tsx), menggantikan sumber lama yang lewat
# jurnal_posting umum + tebakan kategori/nama akun -- lihat otherBridge.ts
# di frontend utk pemetaan balik ke Transaction.
#
# je_id di sini SELALU berformat "OTH-<suffix>" (mis. "OTH-1", dibuat lewat
# _buat_je_id_other() di bawah) -- prefix ini dipakai frontend
# (extractOtherJeId() di otherBridge.ts) untuk membedakan baris dari tabel
# ini vs baris jurnal_posting biasa ("JE-<id>") atau bank & cash ("BC-<id>").
# ============================================================

STATUS_FINANCE_OTHER_VALID = {"Unposted", "Posted", "Draft", "Reconciled", "Voided"}


def _buat_je_id_other() -> str:
    """je_id baru unik berformat "OTH-<8 hex>" -- lihat catatan format di
    komentar modul di atas."""
    return f"OTH-{uuid.uuid4().hex[:8]}"


# ============================================================
# [BARU] ACTIVITY LOG -- Bank & Cash dan Other
# ============================================================
# Dua tabel ini dibuat manual oleh user lewat Supabase SQL Editor,
# skemanya SENGAJA dibuat mirip financial_transaction_sales_activity_log
# (activity log modul Sales yang sudah ada lebih dulu) -- bedanya
# masing-masing merujuk ke tabel sumbernya sendiri (financial_transaction_
# bank_cash / finance_transaction_other), BUKAN ke sales invoice.
#
# Satu baris di sini = SATU kejadian/event pada satu transaksi Bank &
# Cash atau Other (dibuat, diedit, diposting, ditolak/di-void) --
# ditulis lewat _catat_log_bank_cash()/_catat_log_finance_other() di
# DALAM session yang sama dengan operasi utamanya, SEBELUM
# session.commit(), supaya log dan perubahan datanya selalu satu
# transaksi (kalau salah satu gagal, keduanya rollback bareng).
# ============================================================


class ExchangeRate(Base):
    """[BARU - migration 56] Master kurs (Management > Exchange Rates). GLOBAL (tidak per
    klien): 1 baris = nilai tukar 1 unit `currency` dalam IDR pada `rate_date`.
    rate_type: middle (kurs tengah/BI), buy, sell, tax (kurs pajak KMK).
    source: manual / auto (tarik otomatis dari penyedia kurs). Kunci unik:
    (currency, rate_date, rate_type) -- input ulang = timpa."""
    __tablename__ = "management_exchange_rates"
    __table_args__ = (
        UniqueConstraint("currency", "rate_date", "rate_type", name="uq_exchange_rates_ccy_date_type"),
        CheckConstraint("rate > 0 AND currency <> 'IDR' AND rate_type IN ('middle', 'buy', 'sell', 'tax') AND source IN ('manual', 'auto')",
                        name="ck_exchange_rates_nilai"),
        Index("idx_exchange_rates_ccy_date", "currency", "rate_date"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    currency = Column(String(3), nullable=False)
    rate_date = Column(Date, nullable=False)
    rate_type = Column(String(10), nullable=False, default="middle", server_default=text("'middle'"))
    rate = Column(Numeric(18, 6), nullable=False)                 # IDR per 1 unit currency
    source = Column(String(10), nullable=False, default="manual", server_default=text("'manual'"))
    source_name = Column(String(100), nullable=True)              # mis. "Frankfurter (ECB)", "BI JISDOR", "KMK 123/2026"
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_by_name = Column(String(255), nullable=True)


class FxRevaluationRun(Base):
    """[BARU - migration 58] Riwayat REVALUASI akhir periode saldo AR/AP valas (Fase 3A kurs), modul
    modules/finance/fx_revaluation_v1.py. 1 baris = 1 run: jurnal revaluasi (tanggal as_of) + jurnal
    pembalik otomatis (as_of + 1 hari), keduanya di financial_transaction_journal_entry_drafts
    (source_type 'Revaluation'). Hanya SATU run berstatus 'posted' per (client_id, as_of_date); run yang
    dibatalkan (status 'cancelled') tetap tercatat sebagai riwayat. `detail` = snapshot per dokumen
    saat run dibuat, `rates` = kurs penutup yang dipakai {mata uang: kurs}."""
    __tablename__ = "finance_fx_revaluation_runs"
    __table_args__ = (
        CheckConstraint("status IN ('posted', 'cancelled')", name="ck_fx_reval_runs_status"),
        Index("idx_fx_reval_runs_client_date", "client_id", "as_of_date"),
        Index("uq_fx_reval_runs_posted", "client_id", "as_of_date", unique=True, postgresql_where=text("status = 'posted'")),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    as_of_date = Column(Date, nullable=False)
    reversal_date = Column(Date, nullable=False)
    status = Column(String(20), nullable=False, default="posted", server_default=text("'posted'"))
    rates = Column(JSONB, nullable=True)
    total_gain = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    total_loss = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))
    document_count = Column(Integer, nullable=False, default=0, server_default=text("0"))
    detail = Column(JSONB, nullable=True)
    journal_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_drafts.id"), nullable=True)
    reversal_journal_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_drafts.id"), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    cancelled_by = Column(PG_UUID(as_uuid=False), nullable=True)
    cancelled_by_name = Column(String(255), nullable=True)
    cancel_reason = Column(Text, nullable=True)


class FxBankAccount(Base):
    """[BARU - migration 59] Penanda rekening kas/bank VALAS milik klien (Fase 3B kurs, modul
    modules/finance/fx_bank_v1.py). Akun COA-nya tetap satu (nilai buku dalam IDR); tabel ini menambah
    mata uang rekening, tanggal mulai pelacakan saldo valas, dan saldo valas awal (sebelum tanggal itu)."""
    __tablename__ = "finance_fx_bank_accounts"
    __table_args__ = (
        UniqueConstraint("client_id", "coa_id", name="uq_fx_bank_accounts_client_coa"),
        CheckConstraint("currency <> 'IDR' AND char_length(currency) = 3", name="ck_fx_bank_accounts_currency"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=False)
    currency = Column(String(3), nullable=False)
    tracking_start = Column(Date, nullable=False)                 # transaksi mulai tanggal ini dihitung ke saldo valas
    opening_foreign = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))  # saldo valas sebelum tracking_start
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by_name = Column(String(255), nullable=True)


class FxTransfer(Base):
    """[BARU - migration 59] Transfer antar rekening kas/bank BEDA MATA UANG (Fase 3C kurs), modul
    modules/finance/fx_bank_v1.py. 1 baris = 1 transfer: jurnal POSTED di financial_transaction_journal_entry_drafts
    (source_type 'FxTransfer'): Dr rekening tujuan (nilai_masuk) ; Cr rekening asal (nilai_keluar, biaya rata-rata untuk
    rekening valas) ; selisihnya ke akun FX Gain/Loss terealisasi. status: posted / reversed (jurnal pembalik RV-<nomor>)."""
    __tablename__ = "finance_fx_transfers"
    __table_args__ = (
        UniqueConstraint("client_id", "transfer_no", name="uq_fx_transfers_client_no"),
        CheckConstraint("status IN ('posted', 'reversed')", name="ck_fx_transfers_status"),
        CheckConstraint("from_amount > 0 AND to_amount > 0", name="ck_fx_transfers_amount"),
        Index("idx_fx_transfers_client_date", "client_id", "transfer_date"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    transfer_no = Column(String(50), nullable=False)              # FXT-2611-0001
    transfer_date = Column(Date, nullable=False)
    from_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=False)
    from_account_code = Column(String(50), nullable=False)
    from_account_name = Column(String(255), nullable=False)
    from_currency = Column(String(3), nullable=False)
    from_amount = Column(Numeric(24, 2), nullable=False)          # nominal keluar, dalam mata uang rekening asal
    to_coa_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_client_coa.id"), nullable=False)
    to_account_code = Column(String(50), nullable=False)
    to_account_name = Column(String(255), nullable=False)
    to_currency = Column(String(3), nullable=False)
    to_amount = Column(Numeric(24, 2), nullable=False)            # nominal masuk, dalam mata uang rekening tujuan
    rate_in = Column(Numeric(24, 6), nullable=True)               # kurs penilaian sisi masuk (IDR per 1 unit), NULL kalau tujuan IDR / sama mata uang
    value_out_idr = Column(Numeric(24, 2), nullable=False)
    value_in_idr = Column(Numeric(24, 2), nullable=False)
    fx_difference = Column(Numeric(24, 2), nullable=False, default=0, server_default=text("0"))  # > 0 untung, < 0 rugi
    status = Column(String(20), nullable=False, default="posted", server_default=text("'posted'"))
    journal_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_drafts.id"), nullable=True)
    reversal_journal_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_journal_entry_drafts.id"), nullable=True)
    reversal_date = Column(Date, nullable=True)
    reversal_reason = Column(Text, nullable=True)
    reference = Column(String(255), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_by_name = Column(String(255), nullable=True)
    reversed_at = Column(DateTime(timezone=True), nullable=True)
    reversed_by = Column(PG_UUID(as_uuid=False), nullable=True)
    reversed_by_name = Column(String(255), nullable=True)


class FinanceTransactionBankCashException(Base):
    """[BARU] Catatan PENANGANAN exception tab "Exceptions" di Cash & Bank.

    Tabel ini SENGAJA hanya menyimpan status penanganan (Open / In Review /
    Resolved, assigned_to, resolved_at/by), BUKAN salinan masalahnya --
    deteksi masalah (amount mismatch, duplicate, mutasi unmatched, akun
    lawan kosong, dst) dihitung ulang dari Bank Feed + Reconciliation
    setiap tab dibuka, lalu dicocokkan ke baris tabel ini lewat
    (client_id, bank_mutation_ref, exception_type). Masalah yang sudah
    tidak terdeteksi lagi otomatis hilang dari daftar walau barisnya di
    sini masih ada.

    Tabel dibuat manual lewat Supabase (bukan init_db()/create_all()).
    client_id -> management_clients (SAMA seperti finance_transaction_
    bank_cash), BUKAN management_users seperti tabel exceptions Sales.
    bank_mutation_ref berupa teks (id mutasi Bank Feed / no transaksi
    kas-bank), bukan FK -- Bank Feed tidak disimpan permanen dan Cash
    Payment/Receipt tidak punya satu tabel tunggal.
    """
    __tablename__ = "financial_transaction_bank_cash_exceptions"
    __table_args__ = (
        Index("idx_bank_cash_exceptions_client_status", "client_id", "status"),
        Index("idx_bank_cash_exceptions_mutation_ref", "bank_mutation_ref"),
        # [BARU] Sudah ada di DB (uq_bank_cash_exceptions_key_aktif): 1 baris aktif per kunci upsert.
        Index("uq_bank_cash_exceptions_key_aktif", "client_id", "bank_mutation_ref", "exception_type",
              unique=True, postgresql_where=text("deleted_at IS NULL")),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=True)
    bank_mutation_ref = Column(String(100), nullable=False)
    linked_sales_invoice_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_sales_invoices.id"), nullable=True)
    linked_purchase_transaction_id = Column(PG_UUID(as_uuid=False), ForeignKey("financial_transaction_purchase_transactions.id"), nullable=True)
    exception_type = Column(String(100), nullable=False)
    source = Column(String(30), nullable=False)  # 'Reconciliation' | 'Classification'
    priority = Column(String(10), nullable=False, default="Medium")
    status = Column(String(20), nullable=False, default="Open")
    ai_confidence = Column(Numeric(5, 2), nullable=True)
    ai_suggestion = Column(Text, nullable=True)
    source_snippet = Column(JSONB, nullable=True)
    assigned_to = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolved_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    notes = Column(Text, nullable=True)  # [BARU] catatan penanganan (diisi user)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), ForeignKey("management_users.id_user"), nullable=True)


# ============================================================
# [BARU] financial_transaction_bank_cash_exceptions -- catatan penanganan
# exception tab "Exceptions" Cash & Bank (lihat
# FinanceTransactionBankCashException di atas). Memakai helper CRUD
# generic _sales_crud_*() (sudah generic: model + daftar field), jadi
# perilakunya (soft-delete, created_by/edited_by, urutan created_at desc)
# sama persis dengan exceptions Sales.
# ============================================================

CRUD_FIELDS_BANK_CASH_EXCEPTION = [
    "client_id", "bank_mutation_ref", "linked_sales_invoice_id",
    "linked_purchase_transaction_id", "exception_type", "source", "priority",
    "status", "ai_confidence", "ai_suggestion", "source_snippet",
    "assigned_to", "resolved_at", "resolved_by", "notes",
]

def create_bank_cash_exception(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_create(FinanceTransactionBankCashException, CRUD_FIELDS_BANK_CASH_EXCEPTION, data, created_by)

def get_bank_cash_exception_by_id(exception_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _sales_crud_get_by_id(FinanceTransactionBankCashException, CRUD_FIELDS_BANK_CASH_EXCEPTION, exception_id, termasuk_nonaktif)

def list_bank_cash_exceptions(
    client_id: str,
    status: Optional[str] = None,
    bank_mutation_ref: Optional[str] = None,
    source: Optional[str] = None,
    termasuk_nonaktif: bool = False,
) -> List[Dict[str, Any]]:
    return _sales_crud_list(
        FinanceTransactionBankCashException, CRUD_FIELDS_BANK_CASH_EXCEPTION,
        {"client_id": client_id, "status": status, "bank_mutation_ref": bank_mutation_ref, "source": source},
        termasuk_nonaktif,
    )

def update_bank_cash_exception(exception_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_update(FinanceTransactionBankCashException, CRUD_FIELDS_BANK_CASH_EXCEPTION, exception_id, data, updated_by)

def soft_delete_bank_cash_exception(exception_id: str, deleted_by: Optional[str] = None) -> bool:
    return _sales_crud_soft_delete(FinanceTransactionBankCashException, exception_id, deleted_by)

def upsert_bank_cash_exception(data: Dict[str, Any], user_id: Optional[str] = None, _ulang: bool = False) -> Optional[Dict[str, Any]]:
    """Cocokkan baris penanganan berdasarkan (client_id, bank_mutation_ref,
    exception_type) -- kunci yang sama dipakai tab Exceptions untuk
    menggabungkan hasil deteksi dengan status penanganan. Ada -> update
    field yang dikirim saja; belum ada -> buat baru (default status
    'Open'). Hasilnya dict baris + kunci "_dibuat" (True kalau baru
    dibuat) supaya router bisa membalas 201 vs 200."""
    session = SessionLocal()
    try:
        obj = session.query(FinanceTransactionBankCashException).filter(
            FinanceTransactionBankCashException.client_id == data.get("client_id"),
            FinanceTransactionBankCashException.bank_mutation_ref == data.get("bank_mutation_ref"),
            FinanceTransactionBankCashException.exception_type == data.get("exception_type"),
            FinanceTransactionBankCashException.deleted_at.is_(None),
        ).first()
        dibuat = obj is None
        if dibuat:
            obj = FinanceTransactionBankCashException(
                **{k: v for k, v in data.items() if k in CRUD_FIELDS_BANK_CASH_EXCEPTION},
                created_by=user_id,
            )
            session.add(obj)
            session.flush()
        else:
            for kolom, nilai in data.items():
                if kolom in CRUD_FIELDS_BANK_CASH_EXCEPTION:
                    setattr(obj, kolom, nilai)
            obj.edited_at = datetime.now()
            obj.edited_by = user_id
        hasil = _sales_row_ke_dict(obj, CRUD_FIELDS_BANK_CASH_EXCEPTION)
        session.commit()
        hasil["_dibuat"] = dibuat
        return hasil
    except IntegrityError:
        # [BARU] Dua request bersamaan membuat baris yang sama -> unique index menolak
        # yang kedua. Ulangi sekali: kali ini barisnya sudah ada, jadi jalur update.
        session.rollback()
        if not _ulang:
            return upsert_bank_cash_exception(data, user_id, _ulang=True)
        print(f"Error upsert {FinanceTransactionBankCashException.__tablename__}: tabrakan unique berulang")
        return None
    except Exception as e:
        session.rollback()
        print(f"Error upsert {FinanceTransactionBankCashException.__tablename__}: {e}")
        return None
    finally:
        session.close()


# ============================================================
# FUNGSI INISIALISASI
# ============================================================

def init_db():
    """Buat semua tabel jika belum ada."""
    Base.metadata.create_all(engine)


def cek_koneksi() -> bool:
    """Cek apakah koneksi database berhasil."""
    session = SessionLocal()
    try:
        session.execute(text("SELECT 1"))
        return True
    except Exception:
        session.rollback()
        return False


# ============================================================
# FUNGSI CLIENT
# ============================================================
    finally:
        session.close()

def tambah_client(
    nama: str,
    lokasi: Optional[str] = None,
    tipe: str = "accounting",
    nomor_wa: Optional[str] = None,
    email: Optional[str] = None,
    industry: Optional[str] = None,
    status: Optional[str] = None,
    assigned_accountant: Optional[str] = None,
    contact_name: Optional[str] = None,
    npwp: Optional[str] = None,
    address: Optional[str] = None,
) -> Optional[int]:
    """Tambah client baru. Semua field profil (industry/status/dll) opsional,
    bisa diisi belakangan lewat update_profil_client()."""
    session = SessionLocal()
    try:
        client = Client(
            nama=nama, lokasi=lokasi, tipe=tipe, nomor_wa=nomor_wa, email=email,
            industry=industry, status=status, assigned_accountant=assigned_accountant,
            contact_name=contact_name, npwp=npwp, address=address,
        )
        session.add(client)
        session.commit()
        client_id = client.id
        return client_id
    except Exception as e:
        session.rollback()
        print(f"Error tambah client: {e}")
        return None
    finally:
        session.close()


def daftar_client(tipe: Optional[str] = None, punya_esb: Optional[bool] = None) -> List[Dict[str, Any]]:
    """Daftar semua client, opsional filter tipe, dan opsional filter
    berdasarkan status integrasi ESB:
        punya_esb=True  -> hanya client yang sudah punya >=1 akun ESB
        punya_esb=False -> hanya client yang BELUM punya akun ESB sama sekali
        punya_esb=None  -> semua client (default, perilaku lama tidak berubah)
    """
    session = SessionLocal()
    try:
        query = session.query(Client)
        # [DIUBAH] `tipe` (jenis layanan "accounting"/"pajak") tidak lagi
        # kolom fisik di database (lihat docstring class Client) -- filter
        # ini untuk sementara TIDAK memfilter apa pun, semua client tetap
        # dikembalikan berapa pun nilai `tipe` yang diminta pemanggil.

        if punya_esb is True:
            query = query.filter(Client.esb_accounts.any())
        elif punya_esb is False:
            query = query.filter(~Client.esb_accounts.any())

        clients = query.all()
        result = [
            {
                "id": c.id,
                "nama": c.nama,
                "lokasi": c.lokasi,
                "tipe": c.tipe,
                "nomor_wa": c.nomor_wa,
                "email": c.email,
                "industry": c.industry,
                "status": c.status,
                "assigned_accountant": c.assigned_accountant,
                "contact_name": c.contact_name,
                "npwp": c.npwp,
                "address": c.address,
                "dibuat_at": c.dibuat_at.isoformat() if c.dibuat_at else None,
                "jumlah_akun_esb": len(c.esb_accounts),
            }
            for c in clients
        ]
        return result
    except Exception as e:
        session.rollback()
        print(f"Error daftar client: {e}")
        return []
    finally:
        session.close()


def ambil_client(client_id: str) -> Optional[Dict[str, Any]]:
    """Ambil data client berdasarkan ID."""
    session = SessionLocal()
    try:
        client = session.query(Client).filter(Client.id == client_id).first()
        if not client:
            return None
        result = {
            "id": client.id,
            "nama": client.nama,
            "lokasi": client.lokasi,
            "tipe": client.tipe,
            "nomor_wa": client.nomor_wa,
            "email": client.email,
            "dibuat_at": client.dibuat_at.isoformat() if client.dibuat_at else None,
        }
        return result
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()


def ubah_tipe_client(client_id: str, tipe_baru: str) -> bool:
    """
    [DIUBAH] `tipe` (jenis layanan "accounting"/"pajak") tidak lagi kolom
    fisik di database (lihat docstring class Client) -- fungsi ini untuk
    sementara jadi no-op (tidak benar-benar mengubah apa pun tersimpan),
    tapi tetap dipertahankan supaya endpoint/pemanggil lama yang memanggil
    fungsi ini tidak error. Return True selama client_id-nya valid.
    """
    session = SessionLocal()
    try:
        client = session.query(Client).filter(Client.id == client_id).first()
        if not client:
            return False
        return True
    except Exception:
        session.rollback()
        return False


# ============================================================
# [BARU] FUNGSI ESB ACCOUNTS (integrasi API POS/kasir per client)
# ============================================================
# consumer_secret SENGAJA tidak pernah dikembalikan apa adanya oleh fungsi
# manapun di bawah -- selalu di-mask jadi "••••1234" (4 karakter terakhir
# saja) supaya aman dikirim ke frontend/API response, sama seperti
# password_hash yang tidak pernah dikirim balik di fungsi User.
    finally:
        session.close()

def _mask_secret(secret: Optional[str]) -> Optional[str]:
    if not secret:
        return None
    if len(secret) <= 4:
        return "•" * len(secret)
    return "•" * (len(secret) - 4) + secret[-4:]


def daftar_client_dengan_esb(tipe: Optional[str] = None) -> List[Dict[str, Any]]:
    """Shortcut: client yang SUDAH punya minimal 1 akun ESB."""
    return daftar_client(tipe=tipe, punya_esb=True)


def daftar_client_tanpa_esb(tipe: Optional[str] = None) -> List[Dict[str, Any]]:
    """Shortcut: client yang BELUM punya akun ESB sama sekali."""
    return daftar_client(tipe=tipe, punya_esb=False)


def log_audit(
    client_id: Optional[str],
    user: str,
    aksi: str,
    detail: Optional[Dict[str, Any]] = None,
) -> bool:
    """Catat satu entri riwayat perubahan (audit trail).

    [DIUBAH -- migrasi ke management_audit_trails] Tabel baru pakai
    `id_user` (uuid, FK ke management_users) sebagai identitas pelaku,
    bukan string nama bebas seperti `audit_log` (lama). Supaya ~20 titik
    pemanggil log_audit(client_id, user.get("username", ...), ...) di
    main.py TIDAK perlu diubah satu-satu, fungsi ini sekarang mencari
    id_user dari `user` (username) dulu sebelum insert.

    CATATAN: kolom `detail` (JSON bebas, dulu ada di audit_log) TIDAK
    ADA padanannya di management_audit_trails -- parameter detail masih
    diterima supaya pemanggil lama tidak error, tapi isinya TIDAK
    tersimpan ke DB. Kalau detail penting untuk ditelusuri lagi nanti,
    kolom baru perlu ditambahkan ke management_audit_trails dulu.
    """
    session = SessionLocal()
    try:
        id_user = None
        if user:
            row = session.query(User.id_user).filter(User.username == user).first()
            if row:
                id_user = row[0]
        if id_user is None:
            print(f"Warning log_audit: username '{user}' tidak ditemukan di management_users, audit trail dilewati")
            return False
        entry = AuditLog(
            id_user=id_user,
            client_id=client_id,
            aksi=aksi,
        )
        session.add(entry)
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error log audit: {e}")
        return False
    finally:
        session.close()


def get_audit_history(
    client_id: Optional[str] = None,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    """Ambil riwayat perubahan terbaru, opsional filter per client."""
    session = SessionLocal()
    try:
        query = session.query(AuditLog)
        if client_id is not None:
            query = query.filter(AuditLog.client_id == client_id)
        query = query.order_by(AuditLog.dibuat_at.desc()).limit(limit)

        results = []
        for entry in query.all():
            # [DIUBAH] "user" & "detail" tidak lagi tersimpan sebagai
            # kolom (lihat catatan di log_audit()/class AuditLog) --
            # username di-lookup balik dari id_user; detail selalu {}.
            username = None
            if entry.id_user:
                u = session.query(User.username).filter(User.id_user == entry.id_user).first()
                username = u[0] if u else None
            results.append({
                "id": entry.id,
                "client_id": entry.client_id,
                "user": username,
                "aksi": entry.aksi,
                "detail": {},
                "dibuat_at": entry.dibuat_at.isoformat() if entry.dibuat_at else None,
            })
        return results
    except Exception as e:
        session.rollback()
        print(f"Error get audit history: {e}")
        return []


# ============================================================
# FUNGSI USER
# ============================================================
    finally:
        session.close()

def _user_ke_dict(user: "User") -> Dict[str, Any]:
    """Bentuk dict balikan dipertahankan sama seperti sebelum pindah ke
    management_users (id/nama/aktif), supaya modules/auth/*.py & pemanggil
    lain tidak perlu ikut berubah. `id` sekarang UUID (str), bukan int.

    `role` di DB tersimpan langsung sebagai string ("tahap_N"/"super_admin"/
    "client_lv_N", lihat modules/auth/core.py LEVELS/CLIENT_LEVELS) -- tidak
    ada konversi int<->string lagi."""
    return {
        "id": user.id_user,
        "username": user.username,
        "password_hash": user.password_hash,
        "role": user.role,
        "nama": user.nama_user,
        # Nonaktif kalau di-soft-delete ATAU is_active=false (Settings > User Management).
        "aktif": user.deleted_at is None and user.is_active is not False,
    }


def create_user(username: str, password_hash: str, role: str, nama: Optional[str] = None) -> bool:
    """Buat user baru. `nama_user` wajib diisi di DB -- fallback ke username kalau nama tidak dikirim.

    `role` disimpan apa adanya sebagai string ("tahap_N"/"super_admin"/
    "client_lv_N")."""
    session = SessionLocal()
    try:
        user = User(
            username=username,
            password_hash=password_hash,
            role=role,
            nama_user=nama or username,
        )
        session.add(user)
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error create user: {e}")
        return False
    finally:
        session.close()


def get_user_by_username(username: str) -> Optional[Dict[str, Any]]:
    """Ambil user berdasarkan username."""
    session = SessionLocal()
    try:
        user = session.query(User).filter(User.username == username).first()
        if not user:
            return None
        return _user_ke_dict(user)
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()


def list_users() -> List[Dict[str, Any]]:
    """Daftar semua user."""
    session = SessionLocal()
    try:
        users = session.query(User).all()
        return [_user_ke_dict(u) for u in users]
    except Exception:
        session.rollback()
        return []
    finally:
        session.close()


def update_user_role(username: str, role: str) -> bool:
    """Update role user. `role` tetap string "tahap_N" (lihat create_user())."""
    session = SessionLocal()
    try:
        user = session.query(User).filter(User.username == username).first()
        if not user:
            return False
        user.role = role
        session.commit()
        return True
    except Exception:
        session.rollback()
        return False
    finally:
        session.close()


def get_user_by_id(user_id: str) -> Optional[Dict[str, Any]]:
    """Ambil user berdasarkan ID (UUID string)."""
    session = SessionLocal()
    try:
        user = session.query(User).filter(User.id_user == user_id).first()
        if not user:
            return None
        return _user_ke_dict(user)
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()


def update_user_password(username: str, password_hash_baru: str) -> bool:
    """Ganti password (hash) user yang sudah ada."""
    session = SessionLocal()
    try:
        user = session.query(User).filter(User.username == username).first()
        if not user:
            return False
        user.password_hash = password_hash_baru
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error update password: {e}")
        return False
    finally:
        session.close()


def set_user_aktif(username: str, aktif: bool) -> bool:
    """Aktifkan/nonaktifkan user tanpa menghapus datanya (mis. saat karyawan resign).

    Diterjemahkan ke pola soft-delete management_users: aktif=True -> deleted_at
    dikosongkan, aktif=False -> deleted_at diisi waktu sekarang.
    """
    session = SessionLocal()
    try:
        user = session.query(User).filter(User.username == username).first()
        if not user:
            return False
        user.deleted_at = None if aktif else datetime.now()
        session.commit()
        return True
    except Exception:
        session.rollback()
        return False
    finally:
        session.close()


def delete_user(username: str) -> bool:
    """Hapus user secara permanen dari database."""
    session = SessionLocal()
    try:
        user = session.query(User).filter(User.username == username).first()
        if not user:
            return False
        session.delete(user)
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error delete user: {e}")
        return False
    finally:
        session.close()


# ============================================================
# FUNGSI MANAGEMENT_CLIENTS -- profil klien (RBAC client_id, data
# perusahaan). Lihat root/ddl-table & modules/management/clients_v1.py.
# Kolom yang di-set SERVER SENDIRI (created_by/edited_by/created_at/
# edited_at/deleted_at/deleted_by) SENGAJA tidak diterima dari payload
# CRUD_FIELDS -- lihat clients_v1.py.
# ============================================================

CRUD_FIELDS_MANAGEMENT_CLIENT = [
    "client_code", "nama_client", "tipe_badan_usaha", "npwp", "nomor_akta_nib",
    "status_pkp", "klasifikasi_lapangan_usaha", "email", "no_telepon",
    "no_handphone", "nama_pic", "jabatan_pic", "alamat", "kota", "provinsi",
    "kode_pos", "industry", "tahun_buku_mulai", "mata_uang_default", "status",
    "akuntan_penanggung_jawab", "tanggal_mulai_kerjasama", "logo",
]

# CRUD_FIELDS_MANAGEMENT_CLIENT dipakai sejak fitur ini dibuat di atas class
# ManagementClient (dihapus, lihat catatan dekat class Client) yang atribut
# Python-nya = nama kolom fisik apa adanya. Sekarang jalan di atas class
# Client yang atributnya DIALIASKAN (lihat docstring class Client) -- map di
# bawah menerjemahkan nama field CRUD_FIELDS_MANAGEMENT_CLIENT (dipakai
# clients_v1.py & response API) ke nama atribut Python di Client, HANYA
# untuk yang namanya beda. Field yang tidak disebut di sini namanya identik
# di Client.
_CLIENT_FIELD_ALIAS = {
    "nama_client": "nama",
    "no_handphone": "nomor_wa",
    "nama_pic": "contact_name",
    "alamat": "address",
    "kota": "lokasi",
    "status": "status_kerjasama",
    "akuntan_penanggung_jawab": "assigned_accountant",
}


def _client_attr(kolom: str) -> str:
    return _CLIENT_FIELD_ALIAS.get(kolom, kolom)


# Kata bentuk badan usaha yang TIDAK ikut disingkat ("PT Sumber Alodie Utama" -> SAU).
_KATA_BADAN_USAHA = {
    "PT", "CV", "TBK", "UD", "PD", "FA", "FIRMA", "PERSERO", "PERUM", "KOPERASI", "KOP", "YAYASAN",
    "LTD", "LIMITED", "INC", "CORP", "CO", "LLC", "PTE",
}


def singkatan_nama_klien(nama: Optional[str]) -> str:
    """Singkatan nama klien untuk client_code: huruf pertama tiap kata, tanpa
    bentuk badan usaha; kata berupa angka ikut utuh. Contoh: "CV SUMBER ALODIE
    UTAMA" -> SAU, "PT Well Star Indonesia" -> WSI, "Client 2" -> C2.
    Nama 1 kata -> 3 huruf pertama ("MALAMADRE" -> MAL). Fallback "CLIENT"."""
    kata = [k for k in _re.split(r"[^A-Z0-9]+", (nama or "").upper()) if k]
    inti = [k for k in kata if k not in _KATA_BADAN_USAHA] or kata
    if not inti:
        return "CLIENT"
    if len(inti) == 1:
        return inti[0][:3]
    return "".join(k if k.isdigit() else k[0] for k in inti)[:20]


def buat_kode_klien(session, nama: Optional[str], kecuali_id: Optional[str] = None) -> str:
    """client_code unik (case-insensitive, termasuk klien yang sudah dihapus
    supaya kode lama tidak dipakai ulang): singkatan nama, kalau sudah dipakai
    ditambah angka urut -> SAU, SAU2, SAU3, ... Pemanggil wajib di dalam
    transaksi; advisory lock mencegah 2 klien baru mendapat kode yang sama."""
    session.execute(text("select pg_advisory_xact_lock(hashtext('management_clients:client_code'))"))
    dasar = singkatan_nama_klien(nama)
    q = session.query(func.upper(Client.client_code)).filter(Client.client_code.isnot(None))
    if kecuali_id:
        q = q.filter(Client.id != kecuali_id)
    dipakai = {k for (k,) in q.all() if k}
    if dasar not in dipakai:
        return dasar
    n = 2
    while f"{dasar}{n}" in dipakai:
        n += 1
    return f"{dasar}{n}"


def _management_client_ke_dict(mc: "Client") -> Dict[str, Any]:
    data = {kolom: getattr(mc, _client_attr(kolom)) for kolom in CRUD_FIELDS_MANAGEMENT_CLIENT}
    data.update({
        "id": mc.id,
        "created_at": mc.dibuat_at,
        "created_by": mc.dibuat_oleh,
        "edited_at": mc.diperbarui_at,
        "edited_by": mc.diperbarui_oleh,
        "aktif": mc.deleted_at is None,
    })
    return data


def salin_coa_template_industri(session, client_id: str, industry: Optional[str], client_code: Optional[str] = None,
                                created_by: Optional[str] = None) -> Dict[str, Any]:
    """Isi management_client_coa 1 client dari template COA industrinya
    (management_coa_industry_templates.industry_name_en = industry, tidak
    case-sensitive). Akun yang acc_no-nya sudah ada di client dilewati.
    TIDAK commit -- dipanggil di dalam transaksi pemanggil.
    Hasil: {"template": nama sheet | None, "created": jumlah akun dibuat}."""
    nama = (industry or "").strip()
    if not nama:
        return {"template": None, "created": 0}
    tpl = session.query(ManagementCoaIndustryTemplate).filter(
        func.lower(ManagementCoaIndustryTemplate.industry_name_en) == nama.lower(),
        ManagementCoaIndustryTemplate.is_active.is_(True),
    ).first()
    if tpl is None:
        return {"template": None, "created": 0}
    sudah = {r[0] for r in session.query(ManagementClientCoa.acc_no).filter(ManagementClientCoa.client_id == client_id).all()}
    akun = session.query(ManagementCoaIndustryTemplateAccount).filter(
        ManagementCoaIndustryTemplateAccount.template_id == tpl.id
    ).order_by(ManagementCoaIndustryTemplateAccount.sort_order).all()
    dibuat = 0
    for a in akun:
        if a.acc_no in sudah:
            continue
        session.add(ManagementClientCoa(
            client_id=client_id, client_code=client_code, acc_no=a.acc_no, account_name=a.account_name,
            account_classification=a.account_classification, account_head=a.account_head,
            account_sub=a.account_sub, normal_balance=a.normal_balance, description=a.description,
            international_standard_group=a.international_standard_group,
            standard_account_code=a.standard_account_code, ifrs_taxonomy_reference=a.ifrs_taxonomy_reference,
            ifrs_source=a.ifrs_source, is_active=True, created_by=created_by,
        ))
        sudah.add(a.acc_no)
        dibuat += 1
    return {"template": tpl.template_sheet, "created": dibuat}


def create_management_client(data: Dict[str, Any], created_by: Optional[str] = None,
                             isi_coa_template: bool = True) -> Optional[Dict[str, Any]]:
    """Buat client baru. `data` hanya boleh berisi key dari CRUD_FIELDS_MANAGEMENT_CLIENT.
    isi_coa_template=True -> COA client langsung diisi dari template industri
    yang dipilih (salin_coa_template_industri), dalam transaksi yang SAMA.
    Hasil memuat "coa_template" = {"template", "created"}."""
    session = SessionLocal()
    try:
        kwargs = {_client_attr(k): v for k, v in data.items() if k in CRUD_FIELDS_MANAGEMENT_CLIENT}
        # client_code SELALU otomatis dari singkatan nama (input manual diabaikan).
        kwargs["client_code"] = buat_kode_klien(session, data.get("nama_client"))
        data = {**data, "client_code": kwargs["client_code"]}
        mc = Client(**kwargs, dibuat_oleh=created_by)
        session.add(mc)
        session.flush()  # kirim INSERT & isi id/created_at (server_default) ke objek TANPA expire attribute lain (beda dari commit)
        hasil = _management_client_ke_dict(mc)
        hasil["coa_template"] = (
            salin_coa_template_industri(session, mc.id, data.get("industry"), data.get("client_code"), created_by)
            if isi_coa_template else {"template": None, "created": 0}
        )
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error create management_client: {e}")
        return None
    finally:
        session.close()


def get_management_client_by_id(client_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    """Ambil 1 management_client berdasarkan id. Soft-deleted disembunyikan kecuali termasuk_nonaktif=True."""
    session = SessionLocal()
    try:
        query = session.query(Client).filter(Client.id == client_id)
        if not termasuk_nonaktif:
            query = query.filter(Client.deleted_at.is_(None))
        mc = query.first()
        return _management_client_ke_dict(mc) if mc else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()


def list_management_clients(
    termasuk_nonaktif: bool = False,
    q: Optional[str] = None,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Daftar management_client. Soft-deleted disembunyikan kecuali termasuk_nonaktif=True.

    `q` mencari (case-insensitive) di nama_client / client_code, `limit`
    membatasi jumlah baris -- dipakai autocomplete Switch Company di header.
    """
    session = SessionLocal()
    try:
        query = session.query(Client)
        if not termasuk_nonaktif:
            query = query.filter(Client.deleted_at.is_(None))
        kata = (q or "").strip()
        if kata:
            pola = f"%{kata}%"
            query = query.filter(or_(Client.nama.ilike(pola), Client.client_code.ilike(pola)))
        query = query.order_by(Client.dibuat_at.desc())
        if limit:
            query = query.limit(limit)
        return [_management_client_ke_dict(mc) for mc in query.all()]
    except Exception:
        session.rollback()
        return []
    finally:
        session.close()


def update_management_client(client_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Update sebagian/semua kolom management_client. `data` hanya boleh berisi key dari CRUD_FIELDS_MANAGEMENT_CLIENT."""
    session = SessionLocal()
    try:
        mc = session.query(Client).filter(
            Client.id == client_id, Client.deleted_at.is_(None)
        ).first()
        if not mc:
            return None
        for kolom, nilai in data.items():
            # client_code otomatis & tetap (disalin ke tabel lain) -> tidak bisa diubah lewat update.
            if kolom in CRUD_FIELDS_MANAGEMENT_CLIENT and kolom != "client_code":
                setattr(mc, _client_attr(kolom), nilai)
        mc.diperbarui_at = datetime.now()
        mc.diperbarui_oleh = updated_by
        # Dibaca SEBELUM commit -- expire_on_commit bikin akses attribute
        # SETELAH commit perlu reload dari DB, dan reload itu (session.refresh
        # atau akses expired attribute) kena bug tipe UUID di beberapa dialect.
        # Semua nilai di bawah sudah final di memory (tidak ada onupdate= di
        # level DB untuk tabel ini), jadi aman dibaca sebelum commit.
        hasil = _management_client_ke_dict(mc)
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error update management_client: {e}")
        return None
    finally:
        session.close()


def soft_delete_management_client(client_id: str, deleted_by: Optional[str] = None) -> bool:
    """Nonaktifkan (soft-delete) management_client -- data tidak dihapus permanen."""
    session = SessionLocal()
    try:
        mc = session.query(Client).filter(
            Client.id == client_id, Client.deleted_at.is_(None)
        ).first()
        if not mc:
            return False
        mc.deleted_at = datetime.now()
        mc.deleted_by = deleted_by
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error soft-delete management_client: {e}")
        return False
    finally:
        session.close()


# ============================================================
# MANAGEMENT > COA -- CRUD management_client_coa (lihat model
# ManagementClientCoa & modules/management/coa_v1.py). create/get/update/
# soft-delete memakai helper generic _sales_crud_* di bawah (kolom audit
# tabel ini sama persis).
# ============================================================

CRUD_FIELDS_MANAGEMENT_CLIENT_COA = [
    "client_id", "client_code", "acc_no", "source_acc_no", "account_name", "account_classification",
    "account_head", "account_sub", "normal_balance", "description",
    "international_standard_group", "standard_account_code",
    "ifrs_taxonomy_reference", "ifrs_source", "is_active",
]


def kode_tampil_akun(a: Any) -> str:
    """Kode akun yang DITAMPILKAN ke user: Source Account Code (kode sistem lama
    klien) kalau ada, else acc_no (kode ZAFEB). acc_no tetap kunci internal."""
    return ((getattr(a, "source_acc_no", None) or "").strip() or str(a.acc_no or "")).strip()


def peta_kode_tampil(client_id: Optional[str]) -> Dict[str, str]:
    """acc_no -> kode tampilan (kode_tampil_akun) semua akun 1 klien, termasuk
    yang nonaktif/terhapus supaya jurnal lama tetap tampil dengan kodenya.
    Dipakai dokumen yang dibuat backend (mis. CALK .docx)."""
    if not client_id:
        return {}
    session = SessionLocal()
    try:
        C = ManagementClientCoa
        return {
            str(acc): ((src or "").strip() or str(acc))
            # Akun terhapus diproses dulu -> akun aktif dgn acc_no sama menimpa (yang menang).
            for acc, src in session.query(C.acc_no, C.source_acc_no).filter(C.client_id == client_id)
            .order_by(C.deleted_at.isnot(None).desc()).all()
        }
    finally:
        session.close()


def peta_kode_ke_acc_no(client_id: Optional[str], session=None) -> Dict[str, Tuple[str, str]]:
    """kode (huruf kecil) -> (acc_no, account_name) untuk akun AKTIF 1 klien.
    Berisi 2 jenis kunci: acc_no (kode ZAFEB / kunci internal) DAN source_acc_no
    (kode sistem lama klien, mis. 1-10102 -> 130001). Kalau 1 kode muncul sebagai
    acc_no akun A dan source_acc_no akun B, acc_no (A) yang menang. Dipakai untuk
    menerjemahkan akun di transaksi hasil import (yang masih membawa kode lama)
    ke acc_no sebelum divalidasi / diposting ke GL."""
    if not client_id:
        return {}
    milik_sendiri = session is None
    session = session or SessionLocal()
    try:
        C = ManagementClientCoa
        peta: Dict[str, Tuple[str, str]] = {}
        for acc, src, nama in session.query(C.acc_no, C.source_acc_no, C.account_name).filter(
            C.client_id == client_id, C.deleted_at.is_(None),
        ).order_by(C.acc_no).all():
            acc = str(acc or "").strip()
            src = (src or "").strip()
            if src and src.lower() not in peta:
                peta[src.lower()] = (acc, nama or "")
        for acc, src, nama in session.query(C.acc_no, C.source_acc_no, C.account_name).filter(
            C.client_id == client_id, C.deleted_at.is_(None),
        ).all():
            acc = str(acc or "").strip()
            if acc:
                peta[acc.lower()] = (acc, nama or "")  # acc_no menimpa source_acc_no yang kebetulan sama
        return peta
    except Exception as e:
        print(f"Error peta_kode_ke_acc_no: {e}")
        return {}
    finally:
        if milik_sendiri:
            session.close()


def terjemah_kode_akun(kode: Optional[str], peta: Dict[str, Tuple[str, str]]) -> Optional[Tuple[str, str]]:
    """(acc_no, account_name) untuk `kode` (acc_no ATAU source_acc_no), None kalau tidak ada di COA."""
    k = (kode or "").strip().lower()
    return peta.get(k) if k else None


def normalisasi_kode_objek(o: Any, kolom_kode: str, kolom_nama: Optional[str], peta: Dict[str, Tuple[str, str]]) -> bool:
    """Ubah o.<kolom_kode> dari kode lama (source_acc_no) ke acc_no COA klien; nama ikut COA.
    o boleh dict atau ORM object. Kode yang sudah acc_no / tidak dikenal TIDAK diubah.
    True kalau ada yang berubah."""
    dict_ = isinstance(o, dict)
    kode = o.get(kolom_kode) if dict_ else getattr(o, kolom_kode, None)
    hit = terjemah_kode_akun(kode, peta)
    if not hit or hit[0] == (kode or "").strip():
        return False
    if dict_:
        o[kolom_kode] = hit[0]
        if kolom_nama:
            o[kolom_nama] = hit[1]
    else:
        setattr(o, kolom_kode, hit[0])
        if kolom_nama:
            setattr(o, kolom_nama, hit[1])
    return True


def normalisasi_akun_purchase(transaction: Any, lines: List[Any], peta: Dict[str, Tuple[str, str]]) -> bool:
    """Terjemahkan akun AP / PPN header & akun tiap baris Purchase dari kode lama klien ke acc_no."""
    if not peta:
        return False
    diubah = False
    for prefix in ("ap_account", "tax_account"):
        diubah |= normalisasi_kode_objek(transaction, f"{prefix}_code", f"{prefix}_name", peta)
    for l in lines:
        diubah |= normalisasi_kode_objek(l, "account_code", "account_name", peta)
    return diubah


def cari_bentrok_kode_tampil(client_id: Optional[str], kode: str, kecuali_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Akun aktif (belum dihapus) 1 klien yang kode tampilannya = `kode`
    (case-insensitive), selain `kecuali_id`. None kalau tidak ada / client_id None."""
    if not client_id or not (kode or "").strip():
        return None
    session = SessionLocal()
    try:
        C = ManagementClientCoa
        q = session.query(C).filter(
            C.client_id == client_id, C.deleted_at.is_(None),
            func.lower(func.coalesce(C.source_acc_no, C.acc_no)) == kode.strip().lower(),
        )
        if kecuali_id:
            q = q.filter(C.id != kecuali_id)
        obj = q.first()
        return _sales_row_ke_dict(obj, CRUD_FIELDS_MANAGEMENT_CLIENT_COA) if obj else None
    finally:
        session.close()


def _filter_client_coa(query, client_id: Optional[str]):
    """client_id None = akun unassigned (client_id IS NULL)."""
    if client_id is None:
        return query.filter(ManagementClientCoa.client_id.is_(None))
    return query.filter(ManagementClientCoa.client_id == client_id)


def list_management_client_coa(
    client_id: Optional[str],
    search: Optional[str] = None,
    account_classification: Optional[str] = None,
    hanya_aktif: bool = False,
    termasuk_nonaktif: bool = False,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """COA 1 klien (client_id None = akun unassigned), terurut acc_no.
    `search` mencocokkan acc_no ATAU account_name (case-insensitive,
    substring) -- dipakai autocomplete Account Name di New Journal Entry
    & pencarian akun unassigned."""
    session = SessionLocal()
    try:
        query = _filter_client_coa(session.query(ManagementClientCoa), client_id)
        if not termasuk_nonaktif:
            query = query.filter(ManagementClientCoa.deleted_at.is_(None))
        if hanya_aktif:
            query = query.filter(ManagementClientCoa.is_active.is_(True))
        if account_classification:
            query = query.filter(ManagementClientCoa.account_classification == account_classification.upper())
        if search and search.strip():
            pola = f"%{search.strip()}%"
            query = query.filter(
                (ManagementClientCoa.acc_no.ilike(pola)) | (ManagementClientCoa.account_name.ilike(pola))
                | (ManagementClientCoa.source_acc_no.ilike(pola))
            )
        query = query.order_by(ManagementClientCoa.acc_no)
        if limit:
            query = query.limit(limit)
        return [_sales_row_ke_dict(obj, CRUD_FIELDS_MANAGEMENT_CLIENT_COA) for obj in query.all()]
    except Exception as e:
        session.rollback()
        print(f"Error list management_client_coa: {e}")
        return []
    finally:
        session.close()


def get_management_client_coa_by_id(coa_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _sales_crud_get_by_id(ManagementClientCoa, CRUD_FIELDS_MANAGEMENT_CLIENT_COA, coa_id, termasuk_nonaktif)


def cari_management_client_coa_by_acc_no(client_id: Optional[str], acc_no: str) -> Optional[Dict[str, Any]]:
    """1 akun berdasarkan (client_id, acc_no) persis -- TERMASUK yang sudah
    di-soft-delete (lihat field `aktif`), karena UNIQUE (client_id, acc_no)
    tetap berlaku untuk baris yang dihapus. client_id None = pool unassigned
    (bisa >1 baris dgn acc_no sama kalau ada yang terhapus -> yang aktif
    diutamakan)."""
    session = SessionLocal()
    try:
        obj = _filter_client_coa(session.query(ManagementClientCoa), client_id).filter(
            ManagementClientCoa.acc_no == acc_no
        ).order_by(ManagementClientCoa.deleted_at.desc().nullsfirst()).first()
        return _sales_row_ke_dict(obj, CRUD_FIELDS_MANAGEMENT_CLIENT_COA) if obj else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()


def create_management_client_coa(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_create(ManagementClientCoa, CRUD_FIELDS_MANAGEMENT_CLIENT_COA, data, created_by)


def update_management_client_coa(coa_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_update(ManagementClientCoa, CRUD_FIELDS_MANAGEMENT_CLIENT_COA, coa_id, data, updated_by)


def restore_management_client_coa(coa_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Hidupkan lagi akun yang sudah di-soft-delete sekaligus timpa isinya --
    dipakai saat user membuat akun dengan acc_no yang dulu pernah dihapus."""
    session = SessionLocal()
    try:
        obj = session.query(ManagementClientCoa).filter(ManagementClientCoa.id == coa_id).first()
        if not obj:
            return None
        for kolom, nilai in data.items():
            if kolom in CRUD_FIELDS_MANAGEMENT_CLIENT_COA:
                setattr(obj, kolom, nilai)
        obj.deleted_at = None
        obj.deleted_by = None
        obj.edited_at = datetime.now()
        obj.edited_by = updated_by
        hasil = _sales_row_ke_dict(obj, CRUD_FIELDS_MANAGEMENT_CLIENT_COA)
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error restore management_client_coa: {e}")
        return None
    finally:
        session.close()


def soft_delete_management_client_coa(coa_id: str, deleted_by: Optional[str] = None) -> bool:
    return _sales_crud_soft_delete(ManagementClientCoa, coa_id, deleted_by)


def assign_management_client_coa(
    coa_ids: List[str], client_id: str, client_code: Optional[str], assigned_by: Optional[str] = None
) -> Dict[str, List[Dict[str, Any]]]:
    """Assign akun unassigned (client_id NULL) ke 1 klien -- baris YANG SAMA
    diisi client_id-nya (akun keluar dari pool unassigned). 1 transaksi.

    Per akun:
      - tidak ada / sudah dihapus / sudah punya klien -> skipped
      - acc_no sudah dipakai akun AKTIF klien tujuan   -> skipped
      - acc_no dipakai akun klien tujuan yang SUDAH DIHAPUS -> baris terhapus
        itu dihidupkan lagi dengan isi akun unassigned, lalu akun unassigned
        di-soft-delete (UNIQUE (client_id, acc_no) tidak memberi pilihan lain;
        pola sama dengan POST create yang menghidupkan akun terhapus).
    Return {"assigned": [...akun], "skipped": [{id, acc_no, account_name, reason}]}.
    """
    session = SessionLocal()
    hasil: Dict[str, List[Dict[str, Any]]] = {"assigned": [], "skipped": []}
    try:
        rows = session.query(ManagementClientCoa).filter(ManagementClientCoa.id.in_(coa_ids)).all()
        by_id = {r.id: r for r in rows}
        existing = {
            r.acc_no: r for r in session.query(ManagementClientCoa).filter(
                ManagementClientCoa.client_id == client_id
            ).all()
        }
        # Kode tampilan (source_acc_no / acc_no) akun aktif klien tujuan -- harus unik (migration 50).
        tampil = {kode_tampil_akun(r).lower(): r for r in existing.values() if r.deleted_at is None}
        sekarang = datetime.now()
        for coa_id in dict.fromkeys(coa_ids):  # buang id dobel, urutan dipertahankan
            obj = by_id.get(coa_id)
            if obj is None or obj.deleted_at is not None:
                hasil["skipped"].append({"id": coa_id, "acc_no": None, "account_name": None, "reason": "Akun tidak ditemukan."})
                continue
            if obj.client_id is not None:
                hasil["skipped"].append({"id": coa_id, "acc_no": obj.acc_no, "account_name": obj.account_name,
                                         "reason": "Akun sudah terhubung ke klien lain."})
                continue
            bentrok = existing.get(obj.acc_no)
            if bentrok is not None and bentrok.deleted_at is None:
                hasil["skipped"].append({"id": coa_id, "acc_no": obj.acc_no, "account_name": obj.account_name,
                                         "reason": f"ACC NO sudah dipakai akun '{bentrok.account_name}' di klien ini."})
                continue
            lain = tampil.get(kode_tampil_akun(obj).lower())
            if lain is not None:
                hasil["skipped"].append({"id": coa_id, "acc_no": obj.acc_no, "account_name": obj.account_name,
                                         "reason": f"Kode akun {kode_tampil_akun(obj)} sudah dipakai akun '{lain.account_name}' di klien ini."})
                continue
            if bentrok is not None:
                for kolom in CRUD_FIELDS_MANAGEMENT_CLIENT_COA:
                    if kolom not in ("client_id", "client_code"):
                        setattr(bentrok, kolom, getattr(obj, kolom))
                bentrok.client_code = client_code
                bentrok.deleted_at = None
                bentrok.deleted_by = None
                bentrok.edited_at = sekarang
                bentrok.edited_by = assigned_by
                obj.deleted_at = sekarang
                obj.deleted_by = assigned_by
                target = bentrok
            else:
                obj.client_id = client_id
                obj.client_code = client_code
                obj.edited_at = sekarang
                obj.edited_by = assigned_by
                existing[obj.acc_no] = obj
                target = obj
            tampil[kode_tampil_akun(target).lower()] = target
            hasil["assigned"].append(_sales_row_ke_dict(target, CRUD_FIELDS_MANAGEMENT_CLIENT_COA))
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error assign management_client_coa: {e}")
        raise
    finally:
        session.close()


# ============================================================
# TRANSACTIONS > SALES -- CRUD (lihat model di atas & DDL root/ddl-table)
# ============================================================
# Ke-6 tabel Sales sengaja punya bentuk kolom audit yang SAMA persis
# (id, created_at/created_by, edited_at/edited_by, deleted_at/deleted_by)
# -- beda dengan management_users/management_audit_trails yang pakai
# updated_at/updated_by. Daripada menulis ulang create/get/list/update/
# soft-delete 6x (30 fungsi hampir identik), dipakai helper generic di
# bawah (pola yang sama seperti _bulk_upsert() di atas), lalu tiap tabel
# tetap punya fungsi bernama sendiri (dipanggil dari modules/transactions)
# supaya pemanggil tidak perlu tahu soal model/fields secara langsung.

def _sales_row_ke_dict(obj, fields: List[str]) -> Dict[str, Any]:
    data = {kolom: getattr(obj, kolom) for kolom in fields}
    data.update({
        "id": obj.id,
        "created_at": obj.created_at,
        "created_by": obj.created_by,
        "edited_at": obj.edited_at,
        "edited_by": obj.edited_by,
        "aktif": obj.deleted_at is None,
    })
    return data


def _sales_crud_create(model, fields: List[str], data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    session = SessionLocal()
    try:
        obj = model(**{k: v for k, v in data.items() if k in fields}, created_by=created_by)
        session.add(obj)
        session.flush()  # kirim INSERT & isi id/created_at (server_default) tanpa expire attribute lain
        hasil = _sales_row_ke_dict(obj, fields)
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error create {model.__tablename__}: {e}")
        return None
    finally:
        session.close()


def _sales_crud_get_by_id(model, fields: List[str], row_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    session = SessionLocal()
    try:
        query = session.query(model).filter(model.id == row_id)
        if not termasuk_nonaktif:
            query = query.filter(model.deleted_at.is_(None))
        obj = query.first()
        return _sales_row_ke_dict(obj, fields) if obj else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()


def _sales_crud_list(model, fields: List[str], filters: Optional[Dict[str, Any]] = None, termasuk_nonaktif: bool = False) -> List[Dict[str, Any]]:
    session = SessionLocal()
    try:
        query = session.query(model)
        for kolom, nilai in (filters or {}).items():
            if nilai is not None:
                query = query.filter(getattr(model, kolom) == nilai)
        if not termasuk_nonaktif:
            query = query.filter(model.deleted_at.is_(None))
        return [_sales_row_ke_dict(obj, fields) for obj in query.order_by(model.created_at.desc()).all()]
    except Exception:
        session.rollback()
        return []
    finally:
        session.close()


def _sales_crud_update(model, fields: List[str], row_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    session = SessionLocal()
    try:
        obj = session.query(model).filter(model.id == row_id, model.deleted_at.is_(None)).first()
        if not obj:
            return None
        for kolom, nilai in data.items():
            if kolom in fields:
                setattr(obj, kolom, nilai)
        obj.edited_at = datetime.now(timezone.utc)
        obj.edited_by = updated_by
        hasil = _sales_row_ke_dict(obj, fields)
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error update {model.__tablename__}: {e}")
        return None
    finally:
        session.close()


def _sales_crud_soft_delete(model, row_id: str, deleted_by: Optional[str] = None) -> bool:
    session = SessionLocal()
    try:
        obj = session.query(model).filter(model.id == row_id, model.deleted_at.is_(None)).first()
        if not obj:
            return False
        obj.deleted_at = datetime.now(timezone.utc)
        obj.deleted_by = deleted_by
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error soft-delete {model.__tablename__}: {e}")
        return False
    finally:
        session.close()


# --- 1) financial_transaction_sales_source_files ---

CRUD_FIELDS_SALES_SOURCE_FILE = [
    "client_id", "management_client_id", "file_name", "file_type", "storage_path", "period_label",
    "customer_hint", "rows_detected", "rows_valid", "rows_invalid",
    "duplicate_count", "status_ekstraksi", "status_mapping", "confidence_score",
    "dpp_total", "ppn_total", "grand_total", "extraction_duration_ms",
    "ai_model_version", "mapping_rules", "template_id", "processed_by", "uploaded_at", "uploaded_by",
]

def create_sales_source_file(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_create(SalesSourceFile, CRUD_FIELDS_SALES_SOURCE_FILE, data, created_by)

def get_sales_source_file_by_id(source_file_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _sales_crud_get_by_id(SalesSourceFile, CRUD_FIELDS_SALES_SOURCE_FILE, source_file_id, termasuk_nonaktif)

def list_sales_source_files(client_id: Optional[str] = None, termasuk_nonaktif: bool = False, management_client_id: Optional[str] = None) -> List[Dict[str, Any]]:
    return _sales_crud_list(SalesSourceFile, CRUD_FIELDS_SALES_SOURCE_FILE, {"client_id": client_id, "management_client_id": management_client_id}, termasuk_nonaktif)

def update_sales_source_file(source_file_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_update(SalesSourceFile, CRUD_FIELDS_SALES_SOURCE_FILE, source_file_id, data, updated_by)

def soft_delete_sales_source_file(source_file_id: str, deleted_by: Optional[str] = None) -> bool:
    return _sales_crud_soft_delete(SalesSourceFile, source_file_id, deleted_by)


# --- 2) financial_transaction_sales_source_rows ---

CRUD_FIELDS_SALES_SOURCE_ROW = [
    "source_file_id", "client_id", "row_no", "tanggal", "no_invoice",
    "nama_customer", "cabang", "dpp", "ppn", "total", "is_valid", "validation_notes",
    "is_duplicate_candidate",
]

def create_sales_source_row(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_create(SalesSourceRow, CRUD_FIELDS_SALES_SOURCE_ROW, data, created_by)

def create_sales_source_rows_bulk(rows: List[Dict[str, Any]], source_file_id: str, client_id: Optional[str], created_by: Optional[str] = None, chunk_size: int = 1000) -> int:
    """Insert massal baris source_rows dalam SATU transaksi (menggantikan create_sales_source_row
    satu-per-satu yang ~0,3 dtk/baris ke Supabase -> file 10rb+ baris butuh berjam-jam dan
    memblokir server). Semua-atau-tidak-sama-sekali: gagal di tengah = rollback, return 0."""
    if not rows:
        return 0
    session = SessionLocal()
    try:
        payload = []
        for r in rows:
            item = {k: v for k, v in r.items() if k in CRUD_FIELDS_SALES_SOURCE_ROW}
            item["source_file_id"] = source_file_id
            item["client_id"] = client_id
            item["created_by"] = created_by
            payload.append(item)
        for i in range(0, len(payload), chunk_size):
            session.bulk_insert_mappings(SalesSourceRow, payload[i:i + chunk_size])
        session.commit()
        return len(payload)
    except Exception as e:
        session.rollback()
        print(f"Error bulk create {SalesSourceRow.__tablename__}: {e}")
        return 0
    finally:
        session.close()

def sales_source_row_id_sudah_jadi_invoice(source_file_id: str) -> set:
    """ID baris source_rows milik 1 file yang sudah punya invoice aktif (belum dihapus) -- dipakai UI Source Data
    untuk menandai 'Invoice sudah dibuat'. Gagal baca -> set kosong (UI tetap menampilkan tabel)."""
    session = SessionLocal()
    try:
        return {str(r[0]) for r in session.query(SalesInvoice.source_row_id).filter(
            SalesInvoice.source_row_id.in_(session.query(SalesSourceRow.id).filter(SalesSourceRow.source_file_id == source_file_id)),
            SalesInvoice.deleted_at.is_(None)).all()}
    except Exception:
        session.rollback()
        return set()
    finally:
        session.close()

def get_sales_source_row_by_id(source_row_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _sales_crud_get_by_id(SalesSourceRow, CRUD_FIELDS_SALES_SOURCE_ROW, source_row_id, termasuk_nonaktif)

def hitung_sales_baris_siap_invoice(source_file_ids: List[str]) -> Dict[str, int]:
    """Jumlah baris staging per file yang MASIH bisa dijadikan invoice (valid, punya no. invoice & tanggal, belum ada
    invoice aktif dari baris itu) -- aturan sama dengan promote_sales_rows_bulk. Dipakai tombol Buat Semua Invoice:
    kalau semua file bernilai 0, tombolnya disembunyikan. 1 query untuk semua file."""
    if not source_file_ids:
        return {}
    session = SessionLocal()
    try:
        sudah = session.query(SalesInvoice.id).filter(
            SalesInvoice.source_row_id == SalesSourceRow.id, SalesInvoice.deleted_at.is_(None)).exists()
        q = session.query(SalesSourceRow.source_file_id, func.count(SalesSourceRow.id)).filter(
            SalesSourceRow.source_file_id.in_(source_file_ids),
            SalesSourceRow.deleted_at.is_(None),
            SalesSourceRow.is_valid.is_(True),
            SalesSourceRow.no_invoice.isnot(None), SalesSourceRow.no_invoice != "",
            SalesSourceRow.tanggal.isnot(None),
            ~sudah,
        ).group_by(SalesSourceRow.source_file_id)
        return {str(fid): int(n) for fid, n in q.all()}
    finally:
        session.close()

def list_sales_source_rows(source_file_id: Optional[str] = None, client_id: Optional[str] = None, termasuk_nonaktif: bool = False) -> List[Dict[str, Any]]:
    return _sales_crud_list(SalesSourceRow, CRUD_FIELDS_SALES_SOURCE_ROW, {"source_file_id": source_file_id, "client_id": client_id}, termasuk_nonaktif)

def update_sales_source_row(source_row_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_update(SalesSourceRow, CRUD_FIELDS_SALES_SOURCE_ROW, source_row_id, data, updated_by)

def soft_delete_sales_source_row(source_row_id: str, deleted_by: Optional[str] = None) -> bool:
    return _sales_crud_soft_delete(SalesSourceRow, source_row_id, deleted_by)


# --- 3) financial_transaction_sales_invoices ---

CRUD_FIELDS_SALES_INVOICE = [
    "client_id", "management_client_id", "invoice_no", "invoice_date", "due_date", "customer_name",
    "customer_npwp", "description", "transaction_type", "project_name",
    "sales_person", "term_of_payment", "cabang", "dpp", "ppn", "pph", "gross_amount",
    "paid_amount", "tax_invoice_status", "posting_status", "reconcile_status",
    "journal_sync_status", "journal_entry_id", "source_row_id", "posted_at", "posted_by",
    "currency", "exchange_rate", "foreign_amount",
]

def _sales_invoice_ke_dict(obj: "SalesInvoice") -> Dict[str, Any]:
    data = _sales_row_ke_dict(obj, CRUD_FIELDS_SALES_INVOICE)
    data["outstanding_amount"] = obj.outstanding_amount
    data["journal_dpp"], data["journal_ppn"] = pecah_dpp_ppn_sales(
        float(obj.gross_amount or 0), float(obj.dpp or 0), float(obj.ppn or 0))
    # Journal voucher assigned by the database on posting; GL still derives lines from the original invoice.
    sudah_masuk_gl = (obj.posting_status in ("Posted", "Partial", "Paid")) and not obj.is_opening_balance
    data.update(journal_voucher_fields(obj))
    data["journal_no"] = obj.journal_voucher_no if sudah_masuk_gl else None
    return data

def create_sales_invoice(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    session = SessionLocal()
    try:
        invoice = SalesInvoice(
            **{k: v for k, v in data.items() if k in CRUD_FIELDS_SALES_INVOICE},
            created_by=created_by,
        )
        session.add(invoice)
        session.commit()  # butuh commit (bukan sekadar flush) supaya outstanding_amount (GENERATED) ikut dihitung DB
        session.refresh(invoice)
        return _sales_invoice_ke_dict(invoice)
    except Exception as e:
        session.rollback()
        print(f"Error create financial_transaction_sales_invoices: {e}")
        return None
    finally:
        session.close()

def get_sales_invoice_by_id(invoice_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    session = SessionLocal()
    try:
        query = session.query(SalesInvoice).filter(SalesInvoice.id == invoice_id)
        if not termasuk_nonaktif:
            query = query.filter(SalesInvoice.deleted_at.is_(None))
        invoice = query.first()
        return _sales_invoice_ke_dict(invoice) if invoice else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()

def get_sales_invoice_by_source_row_id(source_row_id: str) -> Optional[Dict[str, Any]]:
    """Cek apakah 1 source_row SUDAH pernah "dinaikkan" jadi invoice --
    dipakai endpoint promote-to-invoices (modules/transactions/
    sales_import_v1.py) supaya idempoten (aman dipanggil ulang, tidak
    membuat invoice dobel utk baris yang sama)."""
    session = SessionLocal()
    try:
        obj = session.query(SalesInvoice).filter(
            SalesInvoice.source_row_id == source_row_id,
            SalesInvoice.deleted_at.is_(None),
        ).first()
        return _sales_invoice_ke_dict(obj) if obj else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()


def get_sales_invoice_by_client_and_no(client_id: Optional[str], invoice_no: str) -> Optional[Dict[str, Any]]:
    """Dipakai untuk pre-check UniqueConstraint(client_id, invoice_no) SEBELUM
    insert, supaya endpoint bisa membalas 409 yang jelas (pola sama seperti
    dbc.get_user_by_username() di POST /api/v1/auth/register), bukan
    menunggu IntegrityError generik dari database."""
    session = SessionLocal()
    try:
        obj = session.query(SalesInvoice).filter(
            SalesInvoice.client_id == client_id,
            SalesInvoice.invoice_no == invoice_no,
            SalesInvoice.deleted_at.is_(None),
        ).first()
        return _sales_invoice_ke_dict(obj) if obj else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()


def get_sales_invoice_by_management_client_and_no(management_client_id: Optional[str], invoice_no: str) -> Optional[Dict[str, Any]]:
    """Seperti get_sales_invoice_by_client_and_no, tapi per PERUSAHAAN
    (management_clients) -- bukan per user pembuat (invoices.client_id ->
    management_users). Dipakai promote-to-invoices supaya nomor yang sudah
    dipakai invoice perusahaan ini dilewati walau dibuat user lain (mis. file
    UBD tahun berjalan yang di-upload ulang tiap bulan)."""
    if not management_client_id:
        return None
    session = SessionLocal()
    try:
        obj = session.query(SalesInvoice).filter(
            SalesInvoice.management_client_id == management_client_id,
            SalesInvoice.invoice_no == invoice_no,
            SalesInvoice.deleted_at.is_(None),
        ).first()
        return _sales_invoice_ke_dict(obj) if obj else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()


def list_sales_invoices(client_id: Optional[str] = None, posting_status: Optional[str] = None, termasuk_nonaktif: bool = False,
                        management_client_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """client_id = id_user (management_users, akun yang login); management_client_id =
    company (management_clients) -- filter yang dipakai semua tab Sales."""
    session = SessionLocal()
    try:
        query = session.query(SalesInvoice)
        if client_id is not None:
            query = query.filter(SalesInvoice.client_id == client_id)
        if management_client_id is not None:
            query = query.filter(SalesInvoice.management_client_id == management_client_id)
        if posting_status is not None:
            query = query.filter(SalesInvoice.posting_status == posting_status)
        if not termasuk_nonaktif:
            query = query.filter(SalesInvoice.deleted_at.is_(None))
        # Invoice saldo awal (import Opening AR) hanya tampil di AR, bukan di menu Sales.
        query = query.filter(SalesInvoice.is_opening_balance.is_(False))
        return [_sales_invoice_ke_dict(obj) for obj in query.order_by(SalesInvoice.created_at.desc()).all()]
    except Exception:
        session.rollback()
        return []
    finally:
        session.close()

def update_sales_invoice(invoice_id: str, data: Dict[str, Any], updated_by: Optional[str] = None, expected_status: Optional[str] = None) -> Optional[Dict[str, Any]]:
    session = SessionLocal()
    try:
        invoice = session.query(SalesInvoice).filter(
            SalesInvoice.id == invoice_id, SalesInvoice.deleted_at.is_(None)
        ).with_for_update().first()
        if not invoice or (expected_status is not None and invoice.posting_status != expected_status):
            return None
        old_status = (invoice.posting_status or "").lower()
        for kolom, nilai in data.items():
            if kolom in CRUD_FIELDS_SALES_INVOICE:
                setattr(invoice, kolom, nilai)
        invoice.edited_at = datetime.now(timezone.utc)
        invoice.edited_by = updated_by
        if old_status == "draft" and (invoice.posting_status or "").lower() == "review":
            detail = session.query(SalesInvoiceDetail).filter(
                SalesInvoiceDetail.invoice_id == invoice.id
            ).first()
            if detail is not None:
                actor = session.get(User, updated_by) if updated_by else None
                detail.submitted_at = invoice.edited_at
                detail.submitted_by_name = (actor.nama_user or actor.username) if actor else None
        session.commit()  # commit dulu (bukan flush) supaya outstanding_amount ikut dihitung ulang DB
        session.refresh(invoice)
        return _sales_invoice_ke_dict(invoice)
    except Exception as e:
        session.rollback()
        print(f"Error update financial_transaction_sales_invoices: {e}")
        return None
    finally:
        session.close()

def soft_delete_sales_invoice(invoice_id: str, deleted_by: Optional[str] = None) -> bool:
    return _sales_crud_soft_delete(SalesInvoice, invoice_id, deleted_by)


# --- 4) financial_transaction_sales_account_mappings ---

CRUD_FIELDS_SALES_ACCOUNT_MAPPING = [
    "client_id", "invoice_id", "piutang_account_code", "piutang_account_name",
    "pendapatan_account_code", "pendapatan_account_name", "ppn_account_code",
    "ppn_account_name", "pph_account_code", "pph_account_name",
    "is_ai_suggested", "ai_confidence", "mapped_by", "mapped_at",
]

def create_sales_account_mapping(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_create(SalesAccountMapping, CRUD_FIELDS_SALES_ACCOUNT_MAPPING, data, created_by)

def get_sales_account_mapping_by_id(mapping_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _sales_crud_get_by_id(SalesAccountMapping, CRUD_FIELDS_SALES_ACCOUNT_MAPPING, mapping_id, termasuk_nonaktif)

def get_sales_account_mapping_by_invoice(invoice_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    """Ambil mapping akun milik 1 invoice (relasinya 1:1, lihat UniqueConstraint invoice_id)."""
    session = SessionLocal()
    try:
        query = session.query(SalesAccountMapping).filter(SalesAccountMapping.invoice_id == invoice_id)
        if not termasuk_nonaktif:
            query = query.filter(SalesAccountMapping.deleted_at.is_(None))
        obj = query.first()
        return _sales_row_ke_dict(obj, CRUD_FIELDS_SALES_ACCOUNT_MAPPING) if obj else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()

def list_sales_account_mappings(client_id: Optional[str] = None, termasuk_nonaktif: bool = False) -> List[Dict[str, Any]]:
    return _sales_crud_list(SalesAccountMapping, CRUD_FIELDS_SALES_ACCOUNT_MAPPING, {"client_id": client_id}, termasuk_nonaktif)

def update_sales_account_mapping(mapping_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_update(SalesAccountMapping, CRUD_FIELDS_SALES_ACCOUNT_MAPPING, mapping_id, data, updated_by)

def soft_delete_sales_account_mapping(mapping_id: str, deleted_by: Optional[str] = None) -> bool:
    return _sales_crud_soft_delete(SalesAccountMapping, mapping_id, deleted_by)


# ------------------------------------------------------------
# Settings > Account Mapping (management_setting_account_mappings)
# ------------------------------------------------------------
# Akun default per fungsi yang diatur user di /settings/account-mapping
# (katalog key: modules/management/settings_v1.py::ACCOUNT_MAPPING_GROUPS).
# Dipakai sebagai akun default company oleh:
#   - Sales    : akun_default_sales()  -> account_receivable, sales_revenue, sales_tax_payable
#   - Purchase : akun_purchase_setting() -> account_payable, purchase_tax_receivable,
#                purchase_cogs (baris item), purchase_shipping (baris Other Costs)
#   - Opening Balance : opening_balance_equity = akun penampung (suspense) default
# Urutan prioritas: akun spesifik cabang di template import > Account Mapping >
# akun umum template import > default global.

def akun_mapping_setting(management_client_id: Optional[str], session=None) -> Dict[str, Dict[str, Any]]:
    """{mapping_key: {"coa_id", "account_code", "account_name"}} milik 1
    klien. Akun COA yang sudah dihapus diabaikan. {} kalau belum diatur."""
    if not management_client_id:
        return {}
    milik_sendiri = session is None
    session = session or SessionLocal()
    try:
        rows = (
            session.query(ManagementSettingAccountMapping.mapping_key, ManagementClientCoa)
            .join(ManagementClientCoa, ManagementClientCoa.id == ManagementSettingAccountMapping.coa_id)
            .filter(
                ManagementSettingAccountMapping.client_id == management_client_id,
                ManagementClientCoa.client_id == management_client_id,
                ManagementClientCoa.deleted_at.is_(None),
            )
            .all()
        )
        return {
            key: {"coa_id": coa.id, "account_code": coa.acc_no, "account_name": coa.account_name}
            for key, coa in rows
        }
    except Exception as e:
        print(f"Error akun_mapping_setting: {e}")
        return {}
    finally:
        if milik_sendiri:
            session.close()


def akun_purchase_setting(management_client_id: Optional[str], session=None) -> Dict[str, Optional[Dict[str, Any]]]:
    """Akun Purchase dari Account Mapping klien: {"ap", "tax", "line",
    "biaya"} -> {account_code, account_name} atau None kalau belum diatur."""
    m = akun_mapping_setting(management_client_id, session=session)
    return {
        "ap": m.get("account_payable"),
        "tax": m.get("purchase_tax_receivable"),
        "line": m.get("purchase_cogs"),
        "biaya": m.get("purchase_shipping"),
    }


def lengkapi_akun_purchase(transaction: Any, lines: List[Any], akun: Dict[str, Optional[Dict[str, Any]]]) -> bool:
    """Isi akun Purchase yang MASIH KOSONG (ap_account_*, tax_account_*,
    account_code baris) dari akun_purchase_setting(). Akun yang sudah terisi
    tidak diubah. transaction/lines boleh dict atau ORM object.
    True kalau ada yang diisi."""
    def ambil(o, k):
        return o.get(k) if isinstance(o, dict) else getattr(o, k, None)

    def isi(o, k, v):
        if isinstance(o, dict):
            o[k] = v
        else:
            setattr(o, k, v)

    diubah = False
    for prefix, kunci in (("ap_account", "ap"), ("tax_account", "tax")):
        a = akun.get(kunci)
        if a and not (ambil(transaction, f"{prefix}_code") or "").strip():
            isi(transaction, f"{prefix}_code", a["account_code"])
            isi(transaction, f"{prefix}_name", a["account_name"])
            diubah = True
    a = akun.get("line")
    if a:
        for l in lines:
            if not (ambil(l, "account_code") or "").strip():
                isi(l, "account_code", a["account_code"])
                isi(l, "account_name", a["account_name"])
                diubah = True
    return diubah


# ------------------------------------------------------------
# Akun jurnal Sales per klien (mengikuti master COA klien)
# ------------------------------------------------------------
# Akun default disimpan di mapping_rules template import Sales klien
# (pola sama dengan Purchase -- lihat purchase_import_v1.py):
#   piutang_account              {account_code, account_name}  Dr Piutang
#   pendapatan_account           {account_code, account_name}  Cr Pendapatan (default)
#   pendapatan_account_by_cabang {"CRS": {...}, ...}           Cr Pendapatan per cabang
#   piutang_account_by_cabang    {"ASF": {...}, ...}           Dr Piutang per cabang (opsional)
#   ppn_account                  {account_code, account_name}  Cr PPN Keluaran
# Tiap invoice tetap punya mapping sendiri (financial_transaction_sales_account_mappings)
# yang dibuat otomatis dari default ini dan bisa diubah user di Journal Preview.

def akun_default_sales(management_client_id: Optional[str], cabang: Optional[str] = None, session=None) -> Optional[Dict[str, tuple]]:
    """{"piutang": (kode, nama), "pendapatan": (...), "ppn": (...)} untuk 1
    klien, atau None kalau piutang/pendapatan belum bisa ditentukan.

    Prioritas: pendapatan / piutang per cabang di template > Settings > Account
    Mapping (account_receivable / sales_revenue / sales_tax_payable) > akun umum
    template import Sales."""
    if not management_client_id:
        return None
    milik_sendiri = session is None
    session = session or SessionLocal()
    try:
        rules: Dict[str, Any] = {}
        for (mr,) in session.query(SalesImportTemplate.mapping_rules).filter(
            SalesImportTemplate.client_id == management_client_id,
            SalesImportTemplate.deleted_at.is_(None),
        ).order_by(SalesImportTemplate.created_at).all():
            if isinstance(mr, dict) and mr.get("piutang_account") and mr.get("pendapatan_account"):
                rules = mr
                break
        setting = akun_mapping_setting(management_client_id, session=session)
        kunci_cabang = (cabang or "").strip().upper()
        pendapatan = ((rules.get("pendapatan_account_by_cabang") or {}).get(kunci_cabang)
                      or setting.get("sales_revenue") or rules.get("pendapatan_account"))
        # Piutang per cabang (opsional, mis. Birawa: "Piutang - <pelanggan>") -- polanya sama dengan
        # pendapatan per cabang: kalau cabang ada di peta resep, itu yang dipakai; kalau tidak, jatuh ke
        # Settings > Account Mapping lalu akun piutang umum. Resep tanpa peta ini tidak berubah perilakunya.
        piutang = ((rules.get("piutang_account_by_cabang") or {}).get(kunci_cabang)
                   or setting.get("account_receivable") or rules.get("piutang_account"))
        akun = {
            "piutang": piutang,
            "pendapatan": pendapatan,
            "ppn": setting.get("sales_tax_payable") or rules.get("ppn_account"),
        }
        if not akun["piutang"] or not akun["pendapatan"]:
            return None
        peta_coa = peta_kode_ke_acc_no(management_client_id, session=session)

        def _ke_coa(v):
            if not v:
                return None
            kode, nama = v.get("account_code"), v.get("account_name")
            hit = terjemah_kode_akun(kode, peta_coa)
            return (hit[0], hit[1] or nama) if hit else (kode, nama)
        return {k: _ke_coa(v) for k, v in akun.items()}
    except Exception as e:
        print(f"Error akun_default_sales: {e}")
        return None
    finally:
        if milik_sendiri:
            session.close()


def pastikan_mapping_sales(invoice_id: str, dibuat_oleh: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Mapping akun invoice; kalau belum ada, dibuat dari akun_default_sales()
    klien. None = belum ada mapping DAN klien belum punya akun default."""
    ada = get_sales_account_mapping_by_invoice(invoice_id)
    if ada:
        return ada
    inv = get_sales_invoice_by_id(invoice_id)
    if not inv:
        return None
    akun = akun_default_sales(inv.get("management_client_id"), inv.get("cabang"))
    if not akun:
        return None
    return create_sales_account_mapping({
        "client_id": inv.get("management_client_id"),
        "invoice_id": invoice_id,
        "piutang_account_code": akun["piutang"][0], "piutang_account_name": akun["piutang"][1],
        "pendapatan_account_code": akun["pendapatan"][0], "pendapatan_account_name": akun["pendapatan"][1],
        "ppn_account_code": akun["ppn"][0] if akun["ppn"] else None,
        "ppn_account_name": akun["ppn"][1] if akun["ppn"] else None,
        "is_ai_suggested": False,
        "mapped_by": dibuat_oleh,
    }, created_by=dibuat_oleh)


def validasi_posting_sales(invoice_id: str) -> List[str]:
    """Alasan invoice TIDAK boleh diposting (kosong = boleh). Kalau klien
    punya master COA, invoice wajib punya mapping akun & semua akunnya
    (piutang, pendapatan, PPN kalau ada PPN, PPh kalau diisi) ada di COA."""
    inv = get_sales_invoice_by_id(invoice_id)
    if not inv or not inv.get("management_client_id"):
        return ["Select a company before posting."]
    session = SessionLocal()
    try:
        coa = {r[0] for r in session.query(ManagementClientCoa.acc_no).filter(
            ManagementClientCoa.client_id == inv["management_client_id"],
            ManagementClientCoa.deleted_at.is_(None), ManagementClientCoa.is_active.is_(True),
        ).all()}
    finally:
        session.close()
    if not coa:
        return ["Configure an active chart of accounts before posting."]
    gross=Decimal(str(inv.get("gross_amount") or 0))
    dpp=Decimal(str(inv.get("dpp") or 0))
    ppn=Decimal(str(inv.get("ppn") or 0))
    if gross<=0 or dpp<0 or ppn<0 or (dpp and ppn and dpp+ppn!=gross) or dpp>gross or ppn>gross:
        return ["Invoice amounts do not produce a positive balanced journal. Review the source or use the correction workflow."]
    m = get_sales_account_mapping_by_invoice(invoice_id)
    if not m:
        return ["Accounts are not mapped yet. Set them for all invoices in Settings > Account Mapping, or for this invoice with Edit Mapping in Journal Preview."]
    # Mapping lama / hasil import bisa membawa kode lama klien (source_acc_no) -> ubah ke acc_no COA & simpan,
    # supaya jurnal GL / laporan (yang memakai acc_no) cocok.
    peta_coa = peta_kode_ke_acc_no(inv["management_client_id"])
    perubahan: Dict[str, Any] = {}
    for pre in ("piutang", "pendapatan", "ppn", "pph"):
        tmp = {"c": m.get(f"{pre}_account_code"), "n": m.get(f"{pre}_account_name")}
        if tmp["c"] and normalisasi_kode_objek(tmp, "c", "n", peta_coa):
            perubahan[f"{pre}_account_code"], perubahan[f"{pre}_account_name"] = tmp["c"], tmp["n"]
    if perubahan:
        update_sales_account_mapping(m["id"], perubahan)
        m = {**m, **perubahan}
    dipakai = {m["piutang_account_code"], m["pendapatan_account_code"]}
    _,booked_tax=pecah_dpp_ppn_sales(float(gross),float(dpp),float(ppn))
    if booked_tax:
        if not m.get("ppn_account_code"):
            return ["Map the actual VAT account before posting."]
        dipakai.add(m["ppn_account_code"])
    if not m.get("piutang_account_code") or not m.get("pendapatan_account_code"):
        return ["Receivable and revenue account mapping is required."]
    if m.get("pph_account_code"):
        dipakai.add(m["pph_account_code"])
    tidak_ada = sorted(k for k in dipakai if k and k not in coa)
    if tidak_ada:
        return [f"Account(s) not found in the client's chart of accounts: {', '.join(tidak_ada)}."]
    return []


def _hari_termin_sales(teks: Optional[str]) -> Optional[int]:
    """Termin teks -> jumlah hari ("Net 30" -> 30, "Due on Receipt"/COD -> 0, kosong/tak terbaca -> None).
    Aturan sama dengan modul AR/AP (receivables_payables_v1._hari_termin)."""
    import re as _re
    t = (teks or "").strip().lower()
    if not t:
        return None
    if t in ("cod", "cash", "tunai", "cbd", "due on receipt"):
        return 0
    m = _re.search(r"(\d{1,3})", t)
    return int(m.group(1)) if m else None


def hitung_due_date_sales(tgl: Optional[date], termin: Optional[str]) -> Optional[date]:
    """Jatuh tempo = tanggal invoice + hari termin. Tanpa tanggal / tanpa termin terbaca -> None (tidak menebak)."""
    from datetime import timedelta as _td
    hari = _hari_termin_sales(termin)
    if tgl is None or hari is None:
        return None
    return tgl + _td(days=hari)


def _norm_pihak_sales(s: Optional[str]) -> str:
    import re as _re
    return _re.sub(r"\s+", " ", (s or "").strip()).upper()


def promote_sales_rows_bulk(source_file_id: str, management_client_id: Optional[str], user_id: Optional[str] = None,
                            chunk: int = 500) -> Dict[str, int]:
    """[BARU] Versi MASSAL dari loop promote-to-invoices (tombol "Buat Invoice"): naikkan baris valid satu file jadi
    invoice Draft + mapping akun default klien. Aturan SAMA dengan loop lama (baris tidak valid / tanpa no. invoice
    dilewati; baris yang sudah pernah naik dilewati; no. invoice yang sudah dipakai klien -- juga yang dobel di
    dalam file ini -- dilewati sebagai 'bentrok'), tapi memakai 3 query baca + INSERT multi-baris per potongan,
    bukan ~8 query per baris. Return {total_baris, invoice_dibuat, dilewati_*}."""
    import uuid as _uuid
    from sqlalchemy.dialects.postgresql import insert as _pg_insert
    session = SessionLocal()
    try:
        rows = session.query(
            SalesSourceRow.id, SalesSourceRow.is_valid, SalesSourceRow.no_invoice, SalesSourceRow.tanggal,
            SalesSourceRow.nama_customer, SalesSourceRow.cabang, SalesSourceRow.dpp, SalesSourceRow.ppn, SalesSourceRow.total,
        ).filter(SalesSourceRow.source_file_id == source_file_id, SalesSourceRow.deleted_at.is_(None)).all()
        # [BARU] Tipe transaksi & termin default invoice diambil dari resep template klien (mapping_rules.transaction_type
        # / mapping_rules.default_payment_terms, diisi di seed). Resep disalin ke source file saat upload; file lama
        # (diupload sebelum kunci ini ada) dicari di template induknya lewat varian dengan format_type yang sama.
        tipe_transaksi = None
        termin_default = None
        _sf = session.query(SalesSourceFile.mapping_rules, SalesSourceFile.template_id).filter(
            SalesSourceFile.id == source_file_id).first()
        if _sf:
            _resep = _sf[0] or {}
            tipe_transaksi = _resep.get("transaction_type")
            termin_default = _resep.get("default_payment_terms")
            if (not tipe_transaksi or not termin_default) and _sf[1]:
                _tpl = session.query(SalesImportTemplate.mapping_rules).filter(SalesImportTemplate.id == _sf[1]).first()
                _tr = (_tpl[0] if _tpl else None) or {}
                for _v in (_tr.get("variants") or [_tr]):
                    _mr = _v.get("mapping_rules") or _v
                    if _resep.get("format_type") and _mr.get("format_type") != _resep.get("format_type"):
                        continue
                    tipe_transaksi = tipe_transaksi or _mr.get("transaction_type")
                    termin_default = termin_default or _mr.get("default_payment_terms")
                    if tipe_transaksi and termin_default:
                        break
        tipe_transaksi = (str(tipe_transaksi).strip()[:50] or None) if tipe_transaksi else None
        termin_default = (str(termin_default).strip()[:50] or None) if termin_default else None
        # Termin per customer dari master customer AR (menimpa termin default template).
        termin_customer = {_norm_pihak_sales(n): t for (n, t) in session.query(ArCustomer.name, ArCustomer.payment_terms).filter(
            ArCustomer.client_id == management_client_id, ArCustomer.deleted_at.is_(None),
            ArCustomer.payment_terms.isnot(None)).all() if (t or "").strip()}
        sudah_row = {str(r[0]) for r in session.query(SalesInvoice.source_row_id).filter(
            SalesInvoice.source_row_id.in_(session.query(SalesSourceRow.id).filter(SalesSourceRow.source_file_id == source_file_id)),
            SalesInvoice.deleted_at.is_(None)).all()}
        # [DIUBAH] Konvensi tabel invoice: client_id = id USER pembuat (sama dengan modul AR, Add Sales Invoice manual dan
        # data lama); company ada di management_client_id. Bentrok no. invoice dicek per company ATAU per user, karena
        # unique constraint (client_id, invoice_no) berlaku per client_id.
        _syarat_milik = SalesInvoice.management_client_id == management_client_id
        if user_id:
            _syarat_milik = or_(_syarat_milik, SalesInvoice.client_id == user_id)
        dipakai_no = {r[0] for r in session.query(SalesInvoice.invoice_no).filter(
            _syarat_milik, SalesInvoice.deleted_at.is_(None)).all()}
    finally:
        session.close()

    tidak_valid = sudah_pernah = bentrok = 0
    gagal_insert = 0  # [BARU] gagal karena ERROR database (bukan bentrok no. invoice) -- dipisah supaya tidak menyesatkan
    error_insert: Optional[str] = None
    kandidat = []
    masalah = []  # [BARU] baris yang dilewati -> dibuatkan Exception otomatis (tab Exceptions), lihat _catat_exception_promote
    for (rid, valid, no, tgl, cust, cab, dpp, ppn, total) in rows:
        _snip = {"no_invoice": no, "customer": cust, "tanggal": str(tgl) if tgl else None, "total": float(total or 0)}
        if not valid:
            tidak_valid += 1
            masalah.append((str(rid), "Invalid source row", "Medium", "Baris tidak lolos validasi ekstraksi. Periksa kolom tanggal, no. invoice dan nilai di file sumber, lalu upload ulang file yang sudah diperbaiki.", _snip))
            continue
        if str(rid) in sudah_row:
            sudah_pernah += 1; continue
        if not no or tgl is None:  # invoice_date NOT NULL: baris tanpa tanggal tidak bisa jadi invoice
            tidak_valid += 1
            masalah.append((str(rid), "Invalid source row", "Medium", "Baris tidak punya nomor invoice atau tanggal sehingga tidak bisa dijadikan invoice. Lengkapi datanya di file sumber.", _snip))
            continue
        if no in dipakai_no:
            bentrok += 1
            masalah.append((str(rid), "Duplicate invoice", "High", f"No. invoice {no} sudah dipakai invoice lain milik klien ini. Pastikan bukan transaksi dobel; kalau memang transaksi baru, beri nomor berbeda di file sumber.", _snip))
            continue
        dipakai_no.add(no)
        kandidat.append({
            "id": str(_uuid.uuid4()), "client_id": user_id, "management_client_id": management_client_id,
            "invoice_no": no, "invoice_date": tgl, "customer_name": cust or "-", "cabang": cab,
            "dpp": dpp or 0, "ppn": ppn or 0, "pph": 0, "gross_amount": total or 0, "paid_amount": 0,
            "tax_invoice_status": "Belum Terbit Faktur", "posting_status": "Draft", "reconcile_status": "Unreconciled",
            "journal_sync_status": "Pending", "is_opening_balance": False, "source_row_id": str(rid), "created_by": user_id,
            "transaction_type": tipe_transaksi,
        })
        # Kunci selalu ada di semua dict (INSERT multi-baris SQLAlchemy mewajibkan kunci seragam); None kalau termin tak ada.
        _termin = termin_customer.get(_norm_pihak_sales(cust)) or termin_default
        kandidat[-1]["term_of_payment"] = _termin
        kandidat[-1]["due_date"] = hitung_due_date_sales(tgl, _termin)

    dibuat = 0
    akun_cache: Dict[tuple, Any] = {}
    for k in range(0, len(kandidat), chunk):
        potong = kandidat[k:k + chunk]
        session = SessionLocal()
        try:
            hasil = session.execute(
                _pg_insert(SalesInvoice.__table__).values(potong).on_conflict_do_nothing().returning(SalesInvoice.__table__.c.id)
            ).all()
            masuk = {str(r[0]) for r in hasil}
            peta = []
            for inv in potong:
                if inv["id"] not in masuk:
                    continue
                kunci = (management_client_id, inv["cabang"] or "")
                if kunci not in akun_cache:
                    akun_cache[kunci] = akun_default_sales(management_client_id, inv["cabang"], session=session)
                a = akun_cache[kunci]
                if not a:
                    continue
                peta.append({
                    "client_id": management_client_id, "invoice_id": inv["id"],
                    "piutang_account_code": a["piutang"][0], "piutang_account_name": a["piutang"][1],
                    "pendapatan_account_code": a["pendapatan"][0], "pendapatan_account_name": a["pendapatan"][1],
                    "ppn_account_code": a["ppn"][0] if a["ppn"] else None, "ppn_account_name": a["ppn"][1] if a["ppn"] else None,
                    "is_ai_suggested": False, "mapped_by": user_id, "created_by": user_id,
                })
            if peta:
                session.execute(_pg_insert(SalesAccountMapping.__table__).values(peta).on_conflict_do_nothing())
            session.commit()
            dibuat += len(masuk)
            bentrok += len(potong) - len(masuk)
        except Exception as e:
            session.rollback()
            print(f"Error promote_sales_rows_bulk: {e}", flush=True)
            gagal_insert += len(potong)
            if error_insert is None:
                error_insert = (str(getattr(e, "orig", None) or e)).strip()[:400]
        finally:
            session.close()
    exception_dibuat = _catat_exception_promote(masalah, management_client_id, user_id)
    return {"total_baris": len(rows), "invoice_dibuat": dibuat, "dilewati_tidak_valid": tidak_valid,
            "dilewati_sudah_pernah_dipromosikan": sudah_pernah, "dilewati_invoice_no_bentrok": bentrok,
            "dilewati_gagal_insert": gagal_insert, "error_insert": error_insert,
            "exception_dibuat": exception_dibuat}


def _catat_exception_promote(masalah: List[tuple], management_client_id: Optional[str], user_id: Optional[str],
                             chunk: int = 500) -> int:
    """[BARU] Tab Exceptions sebelumnya tidak pernah terisi otomatis. Sekarang setiap baris source yang DILEWATI saat Buat
    Invoice (tidak valid / no. invoice bentrok) dicatat sebagai Exception Open dengan saran perbaikan. Idempoten:
    baris yang sudah punya exception Open bertipe sama tidak dicatat lagi, jadi menekan Buat Invoice berulang aman.
    Tidak pernah menggagalkan pembuatan invoice (error -> hanya log). Return jumlah exception baru."""
    if not masalah:
        return 0
    from sqlalchemy.dialects.postgresql import insert as _pg_insert
    baru = 0
    session = SessionLocal()
    try:
        id_baris = [m[0] for m in masalah]
        ada = set()
        for k in range(0, len(id_baris), 1000):
            for (rid, tipe) in session.query(SalesException.source_row_id, SalesException.exception_type).filter(
                    SalesException.source_row_id.in_(id_baris[k:k + 1000]), SalesException.status != "Resolved",
                    SalesException.deleted_at.is_(None)).all():
                ada.add((str(rid), tipe))
        data = [{"client_id": management_client_id, "source_row_id": rid, "exception_type": tipe, "priority": prio,
                 "status": "Open", "ai_suggestion": saran, "source_snippet": snip, "created_by": user_id}
                for (rid, tipe, prio, saran, snip) in masalah if (rid, tipe) not in ada]
        for k in range(0, len(data), chunk):
            potong = data[k:k + chunk]
            session.execute(_pg_insert(SalesException.__table__).values(potong))
            baru += len(potong)
        session.commit()
    except Exception as e:
        session.rollback()
        print(f"Error _catat_exception_promote: {e}", flush=True)
        baru = 0
    finally:
        session.close()
    return baru


def hapus_total_source_file(source_file_id: str) -> Dict[str, Any]:
    """Purge raw staging only. Preserve every generated transaction and its audit history."""
    session=SessionLocal()
    try:
        source_file_id=str(uuid.UUID(str(source_file_id)))
        session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),{"key":"gouf-source-file:"+source_file_id})
        sf=session.query(SalesSourceFile).filter(SalesSourceFile.id==source_file_id,SalesSourceFile.deleted_at.is_(None)).with_for_update().first()
        if sf is None:return {"ok":False,"kode":"NOT_FOUND"}
        baris=session.query(SalesSourceRow.id).filter(SalesSourceRow.source_file_id==source_file_id).with_for_update().all()
        id_baris = [r[0] for r in baris]
        linked_count = session.query(SalesInvoice.id).filter(SalesInvoice.source_row_id.in_(id_baris)).count() if id_baris else 0
        if linked_count:
            return {"ok":False,"kode":"SOURCE_ALREADY_PROMOTED","jumlah":linked_count}
        from modules.transactions.newer_version import pulihkan_berkas   # versi lama yang digantikan file ini dikembalikan
        dipulihkan=pulihkan_berkas(session,"sales",source_file_id,None)
        if id_baris:session.query(SalesException).filter(SalesException.source_row_id.in_(id_baris),SalesException.invoice_id.is_(None)).delete(synchronize_session=False)
        session.query(SalesSourceRow).filter(SalesSourceRow.source_file_id==source_file_id).delete(synchronize_session=False)
        session.query(SalesSourceFile).filter(SalesSourceFile.id==source_file_id).delete(synchronize_session=False)
        session.commit()
        return {"ok":True,"invoice_dihapus":0,"baris_dihapus":len(baris),"versions_restored":dipulihkan}
    except Exception as e:
        session.rollback()
        print(f"Error hapus_total_source_file: {e}")
        return {"ok":False,"kode":"DB_ERROR"}
    finally:
        session.close()


def rekonsiliasi_file_kumulatif(source_file_id: str, management_client_id: Optional[str], user_id: Optional[str] = None,
                                nama_user: Optional[str] = None) -> Dict[str, Any]:
    """[BARU] File KUMULATIF (resep mapping_rules.file_kumulatif = true, mis. UBD "Monitoring Project Income": tiap
    bulan isinya Jan s/d bulan itu): file yang LEBIH BARU menggantikan file lama untuk klien + template yang sama.
    Dipanggil setelah promote. Invoice yang berasal dari file lama dan:
      - tidak ada lagi di file terbaru -> belum Posted: dibatalkan (soft delete + activity log);
                                          sudah Posted: TIDAK disentuh, dibuatkan Exception 'High' (perlu reversal manual);
      - masih ada tapi nilai/tanggal/customer berubah -> belum Posted: diperbarui; sudah Posted: Exception.
    Tidak jalan kalau file ini bukan file terbaru untuk template-nya (supaya mempromosikan file lama tidak membatalkan
    invoice dari file yang lebih baru). Return ringkasan angka + daftar voucher yang dibatalkan."""
    hasil: Dict[str, Any] = {"aktif": False, "dibatalkan": 0, "diperbarui": 0, "perlu_reversal": 0, "voucher_dibatalkan": []}
    session = SessionLocal()
    try:
        sf = session.query(SalesSourceFile).filter(SalesSourceFile.id == source_file_id).first()
        if sf is None or not sf.template_id or not (sf.mapping_rules or {}).get("file_kumulatif"):
            return hasil
        lebih_baru = session.query(SalesSourceFile.id).filter(
            SalesSourceFile.template_id == sf.template_id,
            SalesSourceFile.management_client_id == sf.management_client_id,
            SalesSourceFile.deleted_at.is_(None), SalesSourceFile.id != sf.id,
            SalesSourceFile.uploaded_at > sf.uploaded_at).first()
        if lebih_baru is not None:
            hasil["dilewati"] = "Ada file yang lebih baru untuk template ini -- file ini tidak dipakai sebagai acuan."
            return hasil
        hasil["aktif"] = True

        baru = {r[0]: r for r in session.query(
            SalesSourceRow.no_invoice, SalesSourceRow.tanggal, SalesSourceRow.nama_customer,
            SalesSourceRow.dpp, SalesSourceRow.ppn, SalesSourceRow.total,
        ).filter(SalesSourceRow.source_file_id == source_file_id, SalesSourceRow.deleted_at.is_(None),
                 SalesSourceRow.is_valid.is_(True)).all() if r[0]}
        # File lama yang sudah dihapus dari daftar Source Data tetap dihitung: invoice hasil promote-nya tidak ikut terhapus.
        id_file_lama = session.query(SalesSourceFile.id).filter(
            SalesSourceFile.template_id == sf.template_id,
            SalesSourceFile.management_client_id == sf.management_client_id,
            SalesSourceFile.id != sf.id,
            SalesSourceFile.uploaded_at < sf.uploaded_at)
        invoices = session.query(SalesInvoice).join(SalesSourceRow, SalesSourceRow.id == SalesInvoice.source_row_id).filter(
            SalesSourceRow.source_file_id.in_(id_file_lama),
            SalesInvoice.management_client_id == management_client_id,
            SalesInvoice.deleted_at.is_(None), SalesInvoice.is_opening_balance.is_(False)).all()

        sekarang = datetime.now(timezone.utc)
        oleh = nama_user or "System"

        def _log(inv, tipe, teks):
            session.add(SalesActivityLog(client_id=management_client_id, invoice_id=inv.id, event_type=tipe,
                                         description=teks, reference_no=inv.invoice_no, performed_by=oleh, created_by=user_id))

        def _exception(inv, teks, snippet):
            ada = session.query(SalesException.id).filter(
                SalesException.invoice_id == inv.id, SalesException.exception_type == "Perubahan File Kumulatif",
                SalesException.status == "Open", SalesException.deleted_at.is_(None)).first()
            if ada is None:
                session.add(SalesException(client_id=management_client_id, invoice_id=inv.id,
                                           exception_type="Perubahan File Kumulatif", priority="High", status="Open",
                                           ai_suggestion=teks, source_snippet=snippet, created_by=user_id))
            hasil["perlu_reversal"] += 1

        for inv in invoices:
            posted = (inv.posting_status or "").strip().lower() == "posted"
            b = baru.get(inv.invoice_no)
            if b is None:
                if posted:
                    _exception(inv, f"Voucher {inv.invoice_no} sudah Posted tetapi tidak ada lagi di file terbaru "
                                    f"({sf.file_name}). Cek apakah perlu dibalik (reversal).",
                               {"invoice_no": inv.invoice_no, "gross_amount": float(inv.gross_amount or 0), "file": sf.file_name})
                else:
                    inv.deleted_at = sekarang
                    inv.deleted_by = user_id
                    _log(inv, "Dibatalkan", f"Voucher tidak ada lagi di file terbaru {sf.file_name} -- invoice dibatalkan otomatis.")
                    hasil["dibatalkan"] += 1
                    hasil["voucher_dibatalkan"].append(inv.invoice_no)
                continue
            _, tgl, cust, dpp, ppn, total = b
            beda = (round(float(total or 0), 2) != round(float(inv.gross_amount or 0), 2)
                    or round(float(dpp or 0), 2) != round(float(inv.dpp or 0), 2)
                    or (tgl is not None and tgl != inv.invoice_date)
                    or ((cust or "-") != (inv.customer_name or "-")))
            if not beda:
                continue
            if posted:
                _exception(inv, f"Voucher {inv.invoice_no} sudah Posted tetapi nilai/tanggal/customer di file terbaru "
                                f"({sf.file_name}) berbeda: total {float(inv.gross_amount or 0):,.2f} -> {float(total or 0):,.2f}.",
                           {"invoice_no": inv.invoice_no, "gross_lama": float(inv.gross_amount or 0), "gross_baru": float(total or 0)})
            else:
                lama = float(inv.gross_amount or 0)
                inv.dpp, inv.ppn, inv.gross_amount = dpp or 0, ppn or 0, total or 0
                if tgl is not None:
                    inv.invoice_date = tgl
                inv.customer_name = cust or "-"
                inv.edited_at, inv.edited_by = sekarang, user_id
                _log(inv, "Diperbarui", f"Disesuaikan dengan file terbaru {sf.file_name}: total {lama:,.2f} -> {float(total or 0):,.2f}.")
                hasil["diperbarui"] += 1
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error rekonsiliasi_file_kumulatif: {e}")
        return {**hasil, "error": str(e)}
    finally:
        session.close()


# --- 5) financial_transaction_sales_exceptions ---

CRUD_FIELDS_SALES_EXCEPTION = [
    "client_id", "invoice_id", "source_row_id", "exception_type", "priority",
    "status", "ai_confidence", "ai_suggestion", "source_snippet",
    "assigned_to", "resolved_at", "resolved_by",
]

def create_sales_exception(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_create(SalesException, CRUD_FIELDS_SALES_EXCEPTION, data, created_by)

def get_sales_exception_by_id(exception_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _sales_crud_get_by_id(SalesException, CRUD_FIELDS_SALES_EXCEPTION, exception_id, termasuk_nonaktif)

def list_sales_exceptions(client_id: Optional[str] = None, status: Optional[str] = None, termasuk_nonaktif: bool = False,
                          management_client_id: Optional[str] = None) -> List[Dict[str, Any]]:
    if management_client_id is None:
        return _sales_crud_list(SalesException, CRUD_FIELDS_SALES_EXCEPTION, {"client_id": client_id, "status": status}, termasuk_nonaktif)
    # Tabel exception tidak punya kolom company sendiri -> lewat invoice ATAU source row -> source file.
    session = SessionLocal()
    try:
        query = (
            session.query(SalesException)
            .outerjoin(SalesInvoice, SalesInvoice.id == SalesException.invoice_id)
            .outerjoin(SalesSourceRow, SalesSourceRow.id == SalesException.source_row_id)
            .outerjoin(SalesSourceFile, SalesSourceFile.id == SalesSourceRow.source_file_id)
            .filter(or_(SalesInvoice.management_client_id == management_client_id,
                        SalesSourceFile.management_client_id == management_client_id))
        )
        if client_id is not None:
            query = query.filter(SalesException.client_id == client_id)
        if status is not None:
            query = query.filter(SalesException.status == status)
        if not termasuk_nonaktif:
            query = query.filter(SalesException.deleted_at.is_(None))
        return [_sales_row_ke_dict(obj, CRUD_FIELDS_SALES_EXCEPTION) for obj in query.order_by(SalesException.created_at.desc()).all()]
    except Exception:
        session.rollback()
        return []
    finally:
        session.close()

def update_sales_exception(exception_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_update(SalesException, CRUD_FIELDS_SALES_EXCEPTION, exception_id, data, updated_by)

def soft_delete_sales_exception(exception_id: str, deleted_by: Optional[str] = None) -> bool:
    return _sales_crud_soft_delete(SalesException, exception_id, deleted_by)


# --- 6) financial_transaction_sales_activity_log ---
# Append-only (tidak ada update/soft-delete -- jejak aktivitas seharusnya
# tidak diubah/dihapus setelah tercatat).

CRUD_FIELDS_SALES_ACTIVITY_LOG = [
    "client_id", "invoice_id", "event_type", "description", "reference_no", "performed_by",
]

def create_sales_activity_log(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_create(SalesActivityLog, CRUD_FIELDS_SALES_ACTIVITY_LOG, data, created_by)

def get_sales_activity_log_by_id(log_id: str) -> Optional[Dict[str, Any]]:
    return _sales_crud_get_by_id(SalesActivityLog, CRUD_FIELDS_SALES_ACTIVITY_LOG, log_id, termasuk_nonaktif=True)

def list_sales_activity_logs(client_id: Optional[str] = None, invoice_id: Optional[str] = None,
                             management_client_id: Optional[str] = None) -> List[Dict[str, Any]]:
    if management_client_id is None:
        return _sales_crud_list(SalesActivityLog, CRUD_FIELDS_SALES_ACTIVITY_LOG, {"client_id": client_id, "invoice_id": invoice_id}, termasuk_nonaktif=True)
    # Log tidak punya kolom company sendiri -> lewat invoice-nya.
    session = SessionLocal()
    try:
        query = (
            session.query(SalesActivityLog)
            .join(SalesInvoice, SalesInvoice.id == SalesActivityLog.invoice_id)
            .filter(SalesInvoice.management_client_id == management_client_id)
        )
        if client_id is not None:
            query = query.filter(SalesActivityLog.client_id == client_id)
        if invoice_id is not None:
            query = query.filter(SalesActivityLog.invoice_id == invoice_id)
        return [_sales_row_ke_dict(obj, CRUD_FIELDS_SALES_ACTIVITY_LOG) for obj in query.order_by(SalesActivityLog.created_at.desc()).all()]
    except Exception:
        session.rollback()
        return []
    finally:
        session.close()


# --- 7) financial_transaction_sales_import_templates ---
# Lihat SALES_IMPORT_TEMPLATES.md (root) untuk alur lengkapnya. client_id
# di sini reference ke management_clients (BEDA dari 6 tabel Sales lain
# yang reference ke management_users) -- lihat catatan di ORM model.

CRUD_FIELDS_SALES_IMPORT_TEMPLATE = [
    "client_id", "client_code", "file_type", "sheet_name",
    "header_row_index", "data_start_row_index", "column_signature_hash",
    "header_columns", "mapping_rules", "detected_by", "ai_model_version",
    "ai_confidence", "is_active",
]

def create_sales_import_template(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _sales_crud_create(SalesImportTemplate, CRUD_FIELDS_SALES_IMPORT_TEMPLATE, data, created_by)

def get_sales_import_template_by_id(template_id: str) -> Optional[Dict[str, Any]]:
    return _sales_crud_get_by_id(SalesImportTemplate, CRUD_FIELDS_SALES_IMPORT_TEMPLATE, template_id, termasuk_nonaktif=True)

def list_sales_import_templates(client_id: Optional[str] = None, file_type: Optional[str] = None, hanya_aktif: bool = True) -> List[Dict[str, Any]]:
    """Daftar template pola kolom -- dipakai untuk mencocokkan file baru
    (lihat _cocokkan_template di modules/transactions/sales_import_v1.py)
    dan untuk halaman kelola template (kalau dibangun nanti)."""
    session = SessionLocal()
    try:
        query = session.query(SalesImportTemplate).filter(SalesImportTemplate.deleted_at.is_(None))
        if client_id is not None:
            query = query.filter(SalesImportTemplate.client_id == client_id)
        if file_type is not None:
            query = query.filter(SalesImportTemplate.file_type == file_type)
        if hanya_aktif:
            query = query.filter(SalesImportTemplate.is_active.is_(True))
        return [_sales_row_ke_dict(obj, CRUD_FIELDS_SALES_IMPORT_TEMPLATE) for obj in query.order_by(SalesImportTemplate.usage_count.desc()).all()]
    except Exception:
        session.rollback()
        return []
    finally:
        session.close()

def touch_sales_import_template_usage(template_id: str) -> bool:
    """Naikkan usage_count +1 & set last_used_at=now() -- dipanggil setiap
    kali template ini berhasil dipakai mencocokkan file baru."""
    session = SessionLocal()
    try:
        obj = session.query(SalesImportTemplate).filter(SalesImportTemplate.id == template_id).first()
        if not obj:
            return False
        obj.usage_count = (obj.usage_count or 0) + 1
        obj.last_used_at = datetime.now(timezone.utc)
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error touch usage sales_import_template: {e}")
        return False
    finally:
        session.close()


# ============================================================
# FITUR TRANSACTIONS > JOURNAL ENTRY -- CRUD 4 tabel
# financial_transaction_journal_entry_* (DDL: root/ddl-table). Bentuk
# kolom audit SAMA persis dengan 6 tabel Sales (id, created_at/by,
# edited_at/by, deleted_at/by), jadi helper generic-nya juga sama polanya
# dengan _sales_crud_* di atas -- sengaja dipisah nama (bukan dipakai
# ulang lintas fitur) supaya tiap fitur tetap berdiri sendiri kalau salah
# satunya perlu berubah bentuk kolom audit-nya belakangan.

def _je_row_ke_dict(obj, fields: List[str]) -> Dict[str, Any]:
    data = {kolom: getattr(obj, kolom) for kolom in fields}
    if isinstance(obj, JournalEntryDraft):
        data.update(journal_voucher_fields(obj))
    data.update({
        "id": obj.id,
        "created_at": obj.created_at,
        "created_by": obj.created_by,
        "edited_at": obj.edited_at,
        "edited_by": obj.edited_by,
        "aktif": obj.deleted_at is None,
    })
    return data


def _je_daftar_ringan(q, model, fields: List[str]) -> List[Dict[str, Any]]:
    """Seperti _je_row_ke_dict untuk seluruh hasil `q`, tetapi hanya mengambil kolomnya (bukan objek ORM): daftar puluhan ribu
    baris berkali-kali lebih cepat."""
    kolom = list(dict.fromkeys([*fields, "id", "created_at", "created_by", "edited_at", "edited_by"]))
    voucher = ["journal_voucher_no", "voucher_entry_method", "voucher_type", "reversal_voucher_no", "voucher_posting_sequence"] if model is JournalEntryDraft else []
    semua = [*kolom, *[v for v in voucher if v not in kolom], "aktif"]
    baris = q.with_entities(*[getattr(model, k) for k in semua[:-1]], model.deleted_at.is_(None)).all()
    return [dict(zip(semua, b)) for b in baris]


def _je_crud_create(model, fields: List[str], data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    session = SessionLocal()
    try:
        if model is JournalEntryDraftLine:
            parent=session.query(JournalEntryDraft).filter_by(id=data.get("draft_id")).with_for_update().first()
            if not parent or parent.deleted_at or parent.status not in JE_STATUS_BISA_EDIT:
                return None
        obj = model(**{k: v for k, v in data.items() if k in fields}, created_by=created_by)
        session.add(obj)
        session.flush()
        hasil = _je_row_ke_dict(obj, fields)
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error create {model.__tablename__}: {e}")
        return None
    finally:
        session.close()


def _je_crud_get_by_id(model, fields: List[str], row_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    session = SessionLocal()
    try:
        query = session.query(model).filter(model.id == row_id)
        if not termasuk_nonaktif:
            query = query.filter(model.deleted_at.is_(None))
        obj = query.first()
        return _je_row_ke_dict(obj, fields) if obj else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()


def _je_crud_list(model, fields: List[str], filters: Optional[Dict[str, Any]] = None, termasuk_nonaktif: bool = False) -> List[Dict[str, Any]]:
    session = SessionLocal()
    try:
        query = session.query(model)
        for kolom, nilai in (filters or {}).items():
            if nilai is not None:
                query = query.filter(getattr(model, kolom) == nilai)
        if not termasuk_nonaktif:
            query = query.filter(model.deleted_at.is_(None))
        return [_je_row_ke_dict(obj, fields) for obj in query.order_by(model.created_at.desc()).all()]
    except Exception:
        session.rollback()
        return []
    finally:
        session.close()


def _je_crud_update(model, fields: List[str], row_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    session = SessionLocal()
    try:
        obj = session.query(model).filter(model.id == row_id, model.deleted_at.is_(None)).with_for_update().first()
        if not obj:
            return None
        if model is JournalEntryDraft and obj.status not in JE_STATUS_BISA_EDIT and set(data)-{"is_adjustment","adjustment_category"}:
            return None
        if model is JournalEntryDraftLine:
            parent=session.query(JournalEntryDraft).filter_by(id=obj.draft_id).with_for_update().first()
            if not parent or parent.deleted_at or parent.status not in JE_STATUS_BISA_EDIT:
                return None
        for kolom, nilai in data.items():
            if kolom in fields:
                setattr(obj, kolom, nilai)
        obj.edited_at = datetime.now(timezone.utc)
        obj.edited_by = updated_by
        hasil = _je_row_ke_dict(obj, fields)
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error update {model.__tablename__}: {e}")
        return None
    finally:
        session.close()


def _je_crud_soft_delete(model, row_id: str, deleted_by: Optional[str] = None) -> bool:
    session = SessionLocal()
    try:
        obj = session.query(model).filter(model.id == row_id, model.deleted_at.is_(None)).with_for_update().first()
        if not obj:
            return False
        if model is JournalEntryDraft and obj.status not in JE_STATUS_BISA_HAPUS:
            return False
        if model is JournalEntryDraftLine:
            parent=session.query(JournalEntryDraft).filter_by(id=obj.draft_id).with_for_update().first()
            if not parent or parent.deleted_at or parent.status not in JE_STATUS_BISA_EDIT:
                return False
        obj.deleted_at = datetime.now(timezone.utc)
        obj.deleted_by = deleted_by
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error soft-delete {model.__tablename__}: {e}")
        return False
    finally:
        session.close()


# --- 1) financial_transaction_journal_entry_source_records ---

CRUD_FIELDS_JE_SOURCE_RECORD = [
    "client_id", "source_code", "source_type", "source_date", "description",
    "amount", "currency", "related_account_code", "related_account_name",
    "party_name", "mapping_status", "sync_status",
]

def create_je_source_record(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _je_crud_create(JournalEntrySourceRecord, CRUD_FIELDS_JE_SOURCE_RECORD, data, created_by)

def get_je_source_record_by_id(source_record_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _je_crud_get_by_id(JournalEntrySourceRecord, CRUD_FIELDS_JE_SOURCE_RECORD, source_record_id, termasuk_nonaktif)

def get_je_source_record_by_client_and_code(client_id: Optional[str], source_code: str) -> Optional[Dict[str, Any]]:
    """Pre-check UniqueConstraint(client_id, source_code) sebelum insert,
    pola sama seperti get_sales_invoice_by_client_and_no()."""
    session = SessionLocal()
    try:
        obj = session.query(JournalEntrySourceRecord).filter(
            JournalEntrySourceRecord.client_id == client_id,
            JournalEntrySourceRecord.source_code == source_code,
            JournalEntrySourceRecord.deleted_at.is_(None),
        ).first()
        return _je_row_ke_dict(obj, CRUD_FIELDS_JE_SOURCE_RECORD) if obj else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()

def list_je_source_records(client_id: Optional[str] = None, source_type: Optional[str] = None, mapping_status: Optional[str] = None, termasuk_nonaktif: bool = False) -> List[Dict[str, Any]]:
    return _je_crud_list(
        JournalEntrySourceRecord, CRUD_FIELDS_JE_SOURCE_RECORD,
        {"client_id": client_id, "source_type": source_type, "mapping_status": mapping_status},
        termasuk_nonaktif,
    )

def update_je_source_record(source_record_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _je_crud_update(JournalEntrySourceRecord, CRUD_FIELDS_JE_SOURCE_RECORD, source_record_id, data, updated_by)

def soft_delete_je_source_record(source_record_id: str, deleted_by: Optional[str] = None) -> bool:
    return _je_crud_soft_delete(JournalEntrySourceRecord, source_record_id, deleted_by)


# --- 2) financial_transaction_journal_entry_drafts ---

CRUD_FIELDS_JE_DRAFT = [
    "client_id", "management_client_id", "je_number", "entry_date", "posting_date", "period_label",
    "description", "source_type", "source_reference", "source_record_id",
    "total_debit", "total_credit", "currency", "status", "created_by_name",
    "reviewed_by_name", "approved_by_name", "notes", "journal_entry_id",
    "posted_at", "posted_by", "is_adjustment", "adjustment_category", "reversal_of", "auto_reverse", "approved_by_id",
]

def create_je_draft(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _je_crud_create(JournalEntryDraft, CRUD_FIELDS_JE_DRAFT, data, created_by)

def get_je_draft_by_id(draft_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _je_crud_get_by_id(JournalEntryDraft, CRUD_FIELDS_JE_DRAFT, draft_id, termasuk_nonaktif)

def get_je_draft_by_client_and_number(client_id: Optional[str], je_number: str,
                                      management_client_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Pre-check unique index (management_client_id, je_number) sebelum insert (migration 61).
    Kalau management_client_id tidak diberikan, fallback ke client_id (perilaku lama)."""
    session = SessionLocal()
    try:
        pemilik = (JournalEntryDraft.management_client_id == management_client_id if management_client_id
                   else JournalEntryDraft.client_id == client_id)
        obj = session.query(JournalEntryDraft).filter(
            pemilik,
            JournalEntryDraft.je_number == je_number,
            JournalEntryDraft.deleted_at.is_(None),
        ).first()
        return _je_row_ke_dict(obj, CRUD_FIELDS_JE_DRAFT) if obj else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()

def list_je_drafts(client_id: Optional[str] = None, status: Optional[str] = None, termasuk_nonaktif: bool = False) -> List[Dict[str, Any]]:
    return _je_crud_list(
        JournalEntryDraft, CRUD_FIELDS_JE_DRAFT,
        {"client_id": client_id, "status": status},
        termasuk_nonaktif,
    )

def update_je_draft(draft_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _je_crud_update(JournalEntryDraft, CRUD_FIELDS_JE_DRAFT, draft_id, data, updated_by)

def soft_delete_je_draft(draft_id: str, deleted_by: Optional[str] = None) -> bool:
    return _je_crud_soft_delete(JournalEntryDraft, draft_id, deleted_by)


# --- 3) financial_transaction_journal_entry_draft_lines ---

CRUD_FIELDS_JE_DRAFT_LINE = [
    "draft_id", "client_id", "line_no", "account_code", "account_name",
    "description", "debit", "credit", "party", "cost_center", "branch", "department", "project",
]

def create_je_draft_line(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _je_crud_create(JournalEntryDraftLine, CRUD_FIELDS_JE_DRAFT_LINE, data, created_by)

def get_je_draft_line_by_id(line_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _je_crud_get_by_id(JournalEntryDraftLine, CRUD_FIELDS_JE_DRAFT_LINE, line_id, termasuk_nonaktif)

def list_je_draft_lines(draft_id: Optional[str] = None, client_id: Optional[str] = None, termasuk_nonaktif: bool = False) -> List[Dict[str, Any]]:
    return _je_crud_list(
        JournalEntryDraftLine, CRUD_FIELDS_JE_DRAFT_LINE,
        {"draft_id": draft_id, "client_id": client_id},
        termasuk_nonaktif,
    )

def update_je_draft_line(line_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _je_crud_update(JournalEntryDraftLine, CRUD_FIELDS_JE_DRAFT_LINE, line_id, data, updated_by)

def soft_delete_je_draft_line(line_id: str, deleted_by: Optional[str] = None) -> bool:
    return _je_crud_soft_delete(JournalEntryDraftLine, line_id, deleted_by)


# --- 4) financial_transaction_journal_entry_activity_log ---
# Append-only (tidak ada update/soft-delete -- jejak aktivitas seharusnya
# tidak diubah/dihapus setelah tercatat), pola sama seperti
# SalesActivityLog.

CRUD_FIELDS_JE_ACTIVITY_LOG = [
    "client_id", "draft_id", "je_number", "event_type", "description",
    "status_snapshot", "performed_by",
]

def create_je_activity_log(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _je_crud_create(JournalEntryActivityLog, CRUD_FIELDS_JE_ACTIVITY_LOG, data, created_by)

def get_je_activity_log_by_id(log_id: str) -> Optional[Dict[str, Any]]:
    return _je_crud_get_by_id(JournalEntryActivityLog, CRUD_FIELDS_JE_ACTIVITY_LOG, log_id, termasuk_nonaktif=True)

def list_je_activity_logs(client_id: Optional[str] = None, draft_id: Optional[str] = None) -> List[Dict[str, Any]]:
    return _je_crud_list(
        JournalEntryActivityLog, CRUD_FIELDS_JE_ACTIVITY_LOG,
        {"client_id": client_id, "draft_id": draft_id},
        termasuk_nonaktif=True,
    )


# --- 5) financial_transaction_journal_entry_import_templates ---
# Pola sama persis dengan financial_transaction_sales_import_templates
# (lihat SALES_IMPORT_TEMPLATES.md) -- client_id reference ke
# management_clients (BEDA dari 4 tabel Journal Entry lain di atas yang
# reference ke management_users), jadi TIDAK dipakaikan _je_crud_list biasa
# (list_sales_import_templates juga custom, ordering by usage_count).

CRUD_FIELDS_JE_IMPORT_TEMPLATE = [
    "client_id", "client_code", "file_type", "sheet_name",
    "header_row_index", "data_start_row_index", "column_signature_hash",
    "header_columns", "mapping_rules", "detected_by", "ai_model_version",
    "ai_confidence", "is_active",
]

def create_je_import_template(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _je_crud_create(JournalEntryImportTemplate, CRUD_FIELDS_JE_IMPORT_TEMPLATE, data, created_by)

def get_je_import_template_by_id(template_id: str) -> Optional[Dict[str, Any]]:
    return _je_crud_get_by_id(JournalEntryImportTemplate, CRUD_FIELDS_JE_IMPORT_TEMPLATE, template_id, termasuk_nonaktif=True)

def list_je_import_templates(client_id: Optional[str] = None, file_type: Optional[str] = None, hanya_aktif: bool = True) -> List[Dict[str, Any]]:
    """Daftar template pola kolom Journal Entry -- dipakai untuk mencocokkan
    file baru (lihat _cocokkan_template di modules/transactions/
    journal_entry_import_v1.py)."""
    session = SessionLocal()
    try:
        query = session.query(JournalEntryImportTemplate).filter(JournalEntryImportTemplate.deleted_at.is_(None))
        if client_id is not None:
            query = query.filter(JournalEntryImportTemplate.client_id == client_id)
        if file_type is not None:
            query = query.filter(JournalEntryImportTemplate.file_type == file_type)
        if hanya_aktif:
            query = query.filter(JournalEntryImportTemplate.is_active.is_(True))
        return [_je_row_ke_dict(obj, CRUD_FIELDS_JE_IMPORT_TEMPLATE) for obj in query.order_by(JournalEntryImportTemplate.usage_count.desc()).all()]
    except Exception:
        session.rollback()
        return []
    finally:
        session.close()

def touch_je_import_template_usage(template_id: str) -> bool:
    """Naikkan usage_count +1 & set last_used_at=now() -- dipanggil setiap
    kali template ini berhasil dipakai mencocokkan file baru."""
    session = SessionLocal()
    try:
        obj = session.query(JournalEntryImportTemplate).filter(JournalEntryImportTemplate.id == template_id).first()
        if not obj:
            return False
        obj.usage_count = (obj.usage_count or 0) + 1
        obj.last_used_at = datetime.now(timezone.utc)
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error touch usage je_import_template: {e}")
        return False
    finally:
        session.close()


# --- 4b) financial_transaction_journal_entry_source_files / _source_rows ---
# Versi Journal Entry dari CRUD purchase_source_files/_rows (tab Source Data).

CRUD_FIELDS_JE_SOURCE_FILE = [
    "client_id", "management_client_id", "file_name", "file_type", "period_label",
    "rows_detected", "rows_valid", "rows_invalid", "duplicate_count", "status_ekstraksi",
    "status_mapping", "confidence_score", "debit_total", "credit_total",
    "extraction_duration_ms", "ai_model_version", "mapping_rules", "template_id",
    "processed_by", "uploaded_at", "uploaded_by",
]

def create_je_source_file(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _je_crud_create(JournalEntrySourceFile, CRUD_FIELDS_JE_SOURCE_FILE, data, created_by)

def get_je_source_file_by_id(source_file_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _je_crud_get_by_id(JournalEntrySourceFile, CRUD_FIELDS_JE_SOURCE_FILE, source_file_id, termasuk_nonaktif)

def list_je_source_files(management_client_id: Optional[str] = None, termasuk_nonaktif: bool = False) -> List[Dict[str, Any]]:
    return _je_crud_list(JournalEntrySourceFile, CRUD_FIELDS_JE_SOURCE_FILE, {"management_client_id": management_client_id}, termasuk_nonaktif)

def hitung_je_baris_siap_jurnal(source_file_ids: List[str]) -> Dict[str, int]:
    """Jumlah baris staging per file yang MASIH bisa dijadikan draft Journal Entry (valid, punya no. JE & tanggal, belum
    punya draft_id) -- aturan sama dengan promote_je_rows_to_drafts. Dipakai tombol Create All Journals: kalau semua file
    bernilai 0, tombolnya disembunyikan. 1 query untuk semua file. Pola sama dengan hitung_sales_baris_siap_invoice."""
    if not source_file_ids:
        return {}
    session = SessionLocal()
    try:
        q = session.query(JournalEntrySourceRow.source_file_id, func.count(JournalEntrySourceRow.id)).filter(
            JournalEntrySourceRow.source_file_id.in_(source_file_ids),
            JournalEntrySourceRow.deleted_at.is_(None),
            JournalEntrySourceRow.is_valid.is_(True),
            JournalEntrySourceRow.je_number.isnot(None), JournalEntrySourceRow.je_number != "",
            JournalEntrySourceRow.tanggal.isnot(None),
            JournalEntrySourceRow.draft_id.is_(None),
        ).group_by(JournalEntrySourceRow.source_file_id)
        return {str(fid): int(n) for fid, n in q.all()}
    except Exception:
        session.rollback()
        return {}
    finally:
        session.close()

def update_je_source_file(source_file_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _je_crud_update(JournalEntrySourceFile, CRUD_FIELDS_JE_SOURCE_FILE, source_file_id, data, updated_by)

def soft_delete_je_source_file(source_file_id: str, deleted_by: Optional[str] = None) -> bool:
    return _je_crud_soft_delete(JournalEntrySourceFile, source_file_id, deleted_by)


def hapus_total_je_source_file(source_file_id: str, deleted_by: Optional[str] = None) -> Dict[str, Any]:
    """Purge raw staging only. Preserve every generated transaction and its audit history."""
    session=SessionLocal()
    try:
        source_file_id=str(uuid.UUID(str(source_file_id)))
        session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),{"key":"gouf-source-file:"+source_file_id})
        sf=session.query(JournalEntrySourceFile).filter(JournalEntrySourceFile.id==source_file_id,JournalEntrySourceFile.deleted_at.is_(None)).with_for_update().first()
        if sf is None:return {"ok":False,"kode":"NOT_FOUND"}
        baris=session.query(JournalEntrySourceRow.id, JournalEntrySourceRow.draft_id).filter(JournalEntrySourceRow.source_file_id==source_file_id).with_for_update().all()
        linked_count = sum(1 for r in baris if r[1] is not None)
        if not linked_count:
            # Jurnal lama yang hanya dikenali dari nama filenya. Yang sudah tercatat milik file lain (namanya kebetulan sama) tidak dihitung.
            milik_lain=session.query(JournalEntrySourceRow.id).filter(JournalEntrySourceRow.draft_id==JournalEntryDraft.id).exists()
            linked_count=session.query(JournalEntryDraft.id).filter(JournalEntryDraft.management_client_id==sf.management_client_id,JournalEntryDraft.source_reference==sf.file_name,~milik_lain).count()
        if linked_count:
            return {"ok":False,"kode":"SOURCE_ALREADY_PROMOTED","jumlah":linked_count}
        # A file with asset side effects must be resolved explicitly in Match Assets.
        payloads=session.query(JournalEntrySourceRow.payload).filter(JournalEntrySourceRow.source_file_id==source_file_id).all()
        if any(line.get("asset_link") for (payload,) in payloads for line in (payload or {}).get("lines") or []):
            return {"ok":False,"kode":"SOURCE_ASSET_LINKED"}
        # Versi lama yang digantikan file ini dikembalikan, supaya transaksinya tidak ikut hilang.
        from modules.transactions.newer_version import pulihkan_jurnal
        pengganti=session.query(JournalEntrySourceRow).filter(JournalEntrySourceRow.source_file_id==source_file_id,JournalEntrySourceRow.deleted_at.is_(None),JournalEntrySourceRow.payload["replaced"].isnot(None)).all()
        dipulihkan=pulihkan_jurnal(session,pengganti,deleted_by,None)
        session.query(JournalEntrySourceRow).filter(JournalEntrySourceRow.source_file_id==source_file_id).delete(synchronize_session=False)
        session.query(JournalEntrySourceFile).filter(JournalEntrySourceFile.id==source_file_id).delete(synchronize_session=False)
        session.commit()
        return {"ok":True,"draft_dihapus":0,"baris_dihapus":len(baris), "versions_restored":[v["number"] for v in dipulihkan.values()], "assets_restored": [], "drafts_removed": [], "assets_kept": []}
    except Exception as e:
        session.rollback()
        print(f"Error hapus_total_je_source_file: {e}")
        return {"ok":False,"kode":"DB_ERROR"}
    finally:
        session.close()


CRUD_FIELDS_JE_SOURCE_ROW = [
    "source_file_id", "client_id", "row_no", "tanggal", "je_number", "description", "source_type",
    "line_count", "debit_total", "credit_total", "is_valid", "validation_notes",
    "is_duplicate_candidate", "payload", "draft_id",
]

def create_je_source_rows_bulk(rows: List[Dict[str, Any]], source_file_id: str, client_id: Optional[str], created_by: Optional[str] = None, chunk_size: int = 500) -> int:
    """Insert massal baris source_rows dalam SATU transaksi (semua-atau-tidak-sama-sekali:
    gagal di tengah = rollback, return 0) -- pola sama dengan create_purchase_source_rows_bulk."""
    if not rows:
        return 0
    session = SessionLocal()
    try:
        payload = []
        for r in rows:
            item = {k: v for k, v in r.items() if k in CRUD_FIELDS_JE_SOURCE_ROW}
            item["source_file_id"] = source_file_id
            item["client_id"] = client_id
            item["created_by"] = created_by
            payload.append(item)
        for i in range(0, len(payload), chunk_size):
            session.bulk_insert_mappings(JournalEntrySourceRow, payload[i:i + chunk_size])
        session.commit()
        return len(payload)
    except Exception as e:
        session.rollback()
        print(f"Error bulk create {JournalEntrySourceRow.__tablename__}: {e}")
        return 0
    finally:
        session.close()

def list_je_source_rows(source_file_id: Optional[str] = None, termasuk_nonaktif: bool = False, dengan_payload: bool = True) -> List[Dict[str, Any]]:
    """Urut row_no naik supaya File Preview menampilkan baris sesuai urutan di file.
    dengan_payload=False membuang JSON baris debit/kredit (berat) -- dipakai panel preview."""
    if not dengan_payload and source_file_id:
        with SessionLocal() as session:
            R = JournalEntrySourceRow
            q = session.query(R).filter(R.source_file_id == source_file_id, *([] if termasuk_nonaktif else [R.deleted_at.is_(None)])).order_by(R.row_no)
            return _je_daftar_ringan(q, R, [k for k in CRUD_FIELDS_JE_SOURCE_ROW if k != "payload"])
    hasil = _je_crud_list(JournalEntrySourceRow, CRUD_FIELDS_JE_SOURCE_ROW, {"source_file_id": source_file_id}, termasuk_nonaktif)
    hasil.sort(key=lambda r: r.get("row_no") or 0)
    if not dengan_payload:
        for r in hasil:
            r.pop("payload", None)
    return hasil

def update_je_source_row(source_row_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _je_crud_update(JournalEntrySourceRow, CRUD_FIELDS_JE_SOURCE_ROW, source_row_id, data, updated_by)


# ============================================================
# Pencocokan akun file import Journal Entry ke COA klien (tahap 1)
# Alur: upload -> tiap kode akun di file dicek ke COA company aktif -> baris yang memakai akun
# tidak dikenal / nonaktif ditandai TIDAK VALID (tidak bisa "Create Journal") sampai user memetakan
# akunnya (POST /source-files/{id}/coa-map) atau menambah akun di halaman COA lalu cek ulang.
# Tidak butuh migrasi: status disimpan di is_valid + validation_notes + payload yang sudah ada.
# ============================================================

JE_COA_NOTE_PREFIX = "Account code not in COA"
JE_MONTH_NOTE_PREFIX = "Month is blank"
JE_LEFT_OUT_PREFIX = "Left out"
JE_VERSION_NOTE_PREFIX = "Changed version of"


def je_catatan_bulan_kosong(baris: str) -> str:
    return f"{JE_MONTH_NOTE_PREFIX} on row {baris}, so a trial balance in the file that adds up by month does not count this journal. Create it only if it is a real transaction"


def je_catatan_versi(v: Dict[str, Any]) -> str:
    """Catatan jurnal yang ditahan karena mirip jurnal yang sudah ada (journal_entry_import_v1._saring_sudah_masuk)."""
    no, status = v.get("number") or "another journal", str(v.get("status") or "")
    awal = f"{JE_VERSION_NOTE_PREFIX} {no}" + (f" ({v['changes']})" if v.get("changes") else "")
    if status == "left out":
        teks = f"{awal}, which was left out before. Leave this one out too, or create it if it is needed now"
    elif status == "not created":
        teks = f"{awal}, which is waiting in an earlier file. Use only one: leave this one out, or leave {no} out in that file and create this one"
    elif status in ("draft", "pending", "exception", "rejected"):
        teks = f"{awal}, which is not posted yet. Choose which version to keep"
    else:
        teks = f"{awal}, which is already {status}. It is never replaced by an upload. Leave this one out and correct {no}, or create it if it is a different transaction"
    return teks.replace("; ", ", ")


# --- Pemetaan permanen (alias) kode akun file -> COA (nomor 2) ---
# Tabel belum dimigrasi / error DB => semua fungsi di bawah gagal DIAM-DIAM (peta kosong / 0 tersimpan), jadi
# upload dan pemetaan per file tetap jalan seperti tahap 1.

def peta_alias_coa(client_id: Optional[str]) -> Dict[str, Dict[str, Any]]:
    """kode file (huruf kecil) -> {id, source_code, acc_no, source_name} pemetaan permanen company."""
    if not client_id:
        return {}
    session = SessionLocal()
    try:
        A = JournalEntryCoaAlias
        rows = session.query(A).filter(A.management_client_id == client_id, A.deleted_at.is_(None)).all()
        return {r.source_code_key: {"id": str(r.id), "source_code": r.source_code, "acc_no": r.target_acc_no,
                                    "source_name": r.source_name or ""} for r in rows}
    except Exception as e:
        print(f"Error peta_alias_coa: {e}")
        return {}
    finally:
        session.close()


def daftar_alias_coa(client_id: Optional[str]) -> List[Dict[str, Any]]:
    """Pemetaan permanen + nama/status akun tujuan di COA sekarang (untuk daftar 'Saved mappings' di modal)."""
    alias = peta_alias_coa(client_id)
    if not alias:
        return []
    peta, _ = peta_coa_untuk_import(client_id)
    hasil = []
    for _k, al in sorted(alias.items()):
        t = peta.get(str(al["acc_no"]).lower())
        hasil.append({**al, "target_name": t["name"] if t else "", "target_active": bool(t and t["aktif"])})
    return hasil


def simpan_alias_coa(client_id: Optional[str], pasangan: List[Dict[str, Any]], user_id: Optional[str] = None) -> int:
    """Simpan / perbarui pemetaan permanen. pasangan: [{code, acc_no, name?}]. Return jumlah baris baru / berubah."""
    if not client_id or not pasangan:
        return 0
    session = SessionLocal()
    try:
        A = JournalEntryCoaAlias
        sekarang = datetime.now(timezone.utc)
        n = 0
        for p in pasangan:
            kode = str(p.get("code") or "").strip()[:100]
            tujuan = str(p.get("acc_no") or "").strip()[:50]
            if not kode or not tujuan or kode.lower() == tujuan.lower():
                continue
            ada = session.query(A).filter(A.management_client_id == client_id, A.source_code_key == kode.lower(),
                                          A.deleted_at.is_(None)).first()
            if ada is None:
                session.add(A(management_client_id=client_id, source_code=kode, source_code_key=kode.lower(),
                              source_name=(str(p.get("name") or "").strip()[:255] or None), target_acc_no=tujuan,
                              created_by=user_id))
                n += 1
            elif ada.target_acc_no != tujuan:
                ada.target_acc_no = tujuan
                ada.edited_at, ada.edited_by = sekarang, user_id
                n += 1
        session.commit()
        return n
    except Exception as e:
        session.rollback()
        print(f"Error simpan_alias_coa: {e}")
        return 0
    finally:
        session.close()


def hapus_alias_coa(client_id: Optional[str], alias_id: str, deleted_by: Optional[str] = None) -> bool:
    """Hapus (soft delete) 1 pemetaan permanen milik company. File yang sudah terlanjur dipetakan tidak diubah."""
    if not client_id or not alias_id:
        return False
    session = SessionLocal()
    try:
        A = JournalEntryCoaAlias
        r = session.query(A).filter(A.id == alias_id, A.management_client_id == client_id, A.deleted_at.is_(None)).first()
        if r is None:
            return False
        r.deleted_at, r.deleted_by = datetime.now(timezone.utc), deleted_by
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error hapus_alias_coa: {e}")
        return False
    finally:
        session.close()


def peta_coa_untuk_import(client_id: Optional[str]) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, str]]]:
    """(peta, daftar) COA 1 company untuk mencocokkan kode akun file import.
    peta   : kode (huruf kecil; acc_no ATAU source_acc_no) -> {acc_no, name, aktif}. acc_no menang atas source_acc_no.
             Akun yang sudah dihapus (deleted_at) tidak ikut; akun nonaktif ikut dengan aktif=False.
    daftar : akun AKTIF saja [{acc_no, code (kode tampilan), name}] -- pilihan tujuan pemetaan + bahan saran."""
    if not client_id:
        return {}, []
    session = SessionLocal()
    try:
        C = ManagementClientCoa
        rows = session.query(C.acc_no, C.source_acc_no, C.account_name, C.is_active).filter(
            C.client_id == client_id, C.deleted_at.is_(None),
        ).order_by(C.acc_no).all()
        peta: Dict[str, Dict[str, Any]] = {}
        daftar: List[Dict[str, str]] = []
        for acc, src, nama, aktif in rows:
            acc = str(acc or "").strip()
            src = (src or "").strip()
            item = {"acc_no": acc, "name": nama or "", "aktif": bool(aktif)}
            if src and src.lower() not in peta:
                peta[src.lower()] = item
            if aktif and acc:
                daftar.append({"acc_no": acc, "code": src or acc, "name": nama or ""})
        for acc, src, nama, aktif in rows:  # acc_no menimpa source_acc_no yang kebetulan sama
            acc = str(acc or "").strip()
            if acc:
                peta[acc.lower()] = {"acc_no": acc, "name": nama or "", "aktif": bool(aktif)}
        return peta, daftar
    # Error database SENGAJA diteruskan: COA kosong palsu membuat pengecekan akun & aset terlewati.
    finally:
        session.close()


def kode_akun_polos(kode: Any) -> str:
    """Kode akun tanpa pemisah dan huruf besar: "1-10006" = "1.10006" = "110006"."""
    return re.sub(r"[^0-9a-z]", "", str(kode or "").lower())


def nama_akun_mirip(a: Any, b: Any) -> bool:
    """Nama akun yang sama walau beda huruf besar, tanda baca, atau sedikit ejaan. Salah satu kosong = tidak bisa dibandingkan, dianggap sama."""
    import difflib
    x, y = (" ".join(re.findall(r"[0-9a-z]+", str(n or "").lower())) for n in (a, b))
    return not x or not y or x == y or f" {x} " in f" {y} " or f" {y} " in f" {x} " or difflib.SequenceMatcher(None, x, y).ratio() >= 0.8


def bentrok_kode_nama(client_id: Optional[str], akun_file: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
    """Kode di file yang kebetulan sama dengan nomor BAWAAN ZAFEB milik akun lain, mis. 140001 = "Piutang - ASF" di file tetapi
    "Advances and Down Payments" di aplikasi. `akun_file` = kode -> nama. Return kode (huruf kecil) -> {acc_no, name}.
    Kode yang memang diisi sebagai kode klien (source_acc_no) tidak pernah dianggap bentrok. Klien yang tidak punya satu pun kode sendiri
    memakai nomor ZAFEB, jadi hanya akun yang tampil dengan kode lain yang diperiksa."""
    if not client_id or not akun_file:
        return {}
    with SessionLocal() as s:
        C = ManagementClientCoa
        rows = [(str(a or "").strip(), (b or "").strip(), n or "") for a, b, n in
                s.query(C.acc_no, C.source_acc_no, C.account_name).filter(C.client_id == client_id, C.deleted_at.is_(None)).all()]
    sendiri = {b.lower() for _, b, _ in rows if b}
    per_acc = {a.lower(): (a, b, n) for a, b, n in rows}
    hasil: Dict[str, Dict[str, Any]] = {}
    for kode, nama in akun_file.items():
        k = str(kode or "").strip().lower()
        a = per_acc.get(k)
        if a is None or k in sendiri or not sendiri or nama_akun_mirip(nama, a[2]):
            continue
        hasil[k] = {"acc_no": a[0], "name": a[2]}
    return hasil


def cari_akun_kode_lama(daftar: List[Dict[str, str]], akun_file: Iterable[Tuple[str, str]]) -> Dict[str, Tuple[Dict[str, str], bool]]:
    """Akun COA yang kode tampilannya (kode lama klien, kosong -> kode ZAFEB) sama dengan kode di file, hanya beda tanda pemisah.
    `daftar` = daftar akun aktif dari peta_coa_untuk_import, `akun_file` = (kode, nama). Return kode (huruf kecil) -> (akun, yakin).
    yakin = namanya juga cocok. Kode yang dipunyai lebih dari satu akun tidak ditebak."""
    import difflib
    per_kode: Dict[str, List[Dict[str, str]]] = {}
    for a in daftar:
        per_kode.setdefault(kode_akun_polos(a["code"]), []).append(a)
    hasil: Dict[str, Tuple[Dict[str, str], bool]] = {}
    for kode, nama in akun_file:
        polos = kode_akun_polos(kode)
        cocok = per_kode.get(polos, []) if len(polos) >= 3 else []
        if len(cocok) != 1:
            continue
        x, y = (" ".join(re.findall(r"[0-9a-z]+", str(n or "").lower())) for n in (nama, cocok[0]["name"]))
        hasil[str(kode).strip().lower()] = (cocok[0], bool(x and y) and (x == y or difflib.SequenceMatcher(None, x, y).ratio() >= 0.85))
    return hasil


def je_akun_bermasalah(lines: Optional[List[Dict[str, Any]]], peta: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    """kode -> 'missing' (tidak ada di COA) | 'inactive' (ada tapi nonaktif) | 'conflict' (nomornya dipakai akun lain, bentrok_kode_nama)
    untuk baris yang kodenya bermasalah.
    Kode kosong tidak dihitung (sudah ditangani validasi lain). COA company kosong = pengecekan dilewati."""
    if not peta:
        return {}
    hasil: Dict[str, str] = {}
    for l in lines or []:
        kode = str(l.get("account_code") or "").strip()
        if not kode:
            continue
        a = peta.get(kode.lower())
        if l.get("code_conflict"):
            hasil.setdefault(kode, "conflict")
        elif a is None:
            hasil.setdefault(kode, "missing")
        elif not a["aktif"]:
            hasil.setdefault(kode, "inactive")
    return hasil


def _je_evaluasi_baris_staging(je_number: Optional[str], tanggal: Any, payload: Dict[str, Any],
                               notes_lama: Optional[str], peta: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Hitung ulang is_valid + validation_notes 1 baris staging (aturan sama dengan saat upload + cek COA)."""
    lines = payload.get("lines") or []
    d = sum(float(l.get("debit") or 0) for l in lines)
    c = sum(float(l.get("credit") or 0) for l in lines)
    seimbang = abs(d - c) < 0.01 and d > 0
    tgl = payload.get("entry_date") or tanggal
    masalah = je_akun_bermasalah(lines, peta)
    valid = seimbang and bool((je_number or "").strip()) and tgl is not None and not masalah and not payload.get("blocked")
    # Bulan kosong ditahan sampai pengguna memutuskan; jurnal yang dikeluarkan pengguna tidak pernah dibuat.
    bulan = payload.get("month_blank")
    valid = valid and not payload.get("left_out") and not (bulan and not payload.get("month_ok"))
    # Mirip jurnal yang sudah ada: ditahan sampai pengguna memutuskan.
    versi = payload.get("version_of") if not payload.get("version_ok") and not payload.get("left_out") else None
    valid = valid and not versi
    catatan = [x for x in (notes_lama or "").split("; ") if x and not x.startswith((JE_COA_NOTE_PREFIX, JE_MONTH_NOTE_PREFIX, JE_LEFT_OUT_PREFIX, JE_VERSION_NOTE_PREFIX))]
    if versi:
        catatan.append(je_catatan_versi(versi))
    if bulan and not payload.get("month_ok") and not payload.get("left_out"):
        catatan.append(je_catatan_bulan_kosong(bulan))
    if payload.get("left_out"):
        catatan.insert(0, f"{JE_LEFT_OUT_PREFIX} by {payload['left_out']}")
    if masalah:
        catatan.append(f"{JE_COA_NOTE_PREFIX}: " + ", ".join(sorted(masalah)) + ".")
    return {"is_valid": valid, "validation_notes": "; ".join(dict.fromkeys(catatan)) or None, "masalah": masalah}


def je_coa_cek_file(source_file_id: str) -> Optional[Dict[str, Any]]:
    """Daftar akun file yang belum cocok dengan COA (dihitung LIVE terhadap COA sekarang, jadi akun yang baru
    ditambah di halaman COA langsung dianggap cocok). Baris yang sudah jadi draft jurnal tidak dihitung."""
    import difflib
    f = get_je_source_file_by_id(source_file_id)
    if f is None:
        return None
    peta, daftar = peta_coa_untuk_import(f.get("management_client_id"))
    alias = peta_alias_coa(f.get("management_client_id"))
    daftar_by_acc = {a["acc_no"].lower(): a for a in daftar}
    rows = list_je_source_rows(source_file_id=source_file_id, dengan_payload=True)
    agg: Dict[str, Dict[str, Any]] = {}
    baris_terdampak = 0
    baris_dicek = 0
    applied: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        if r.get("draft_id"):
            continue
        baris_dicek += 1
        lines = (r.get("payload") or {}).get("lines") or []
        for l in lines:
            asli = str(l.get("original_account_code") or "").strip()
            if asli:
                m = applied.setdefault(asli.lower(), {
                    "code": asli, "name": str(l.get("original_account_name") or ""),
                    "acc_no": str(l.get("account_code") or ""), "account_name": str(l.get("account_name") or ""),
                    "line_count": 0})
                m["line_count"] += 1
        masalah = je_akun_bermasalah(lines, peta)
        if not masalah:
            continue
        baris_terdampak += 1
        je_no = str(r.get("je_number") or "-")
        for l in lines:
            kode = str(l.get("account_code") or "").strip()
            if kode not in masalah:
                continue
            it = agg.setdefault(kode, {"code": kode, "reason": masalah[kode], "name": "", "je_numbers": [],
                                       "line_count": 0, "debit": 0.0, "credit": 0.0})
            it["name"] = it["name"] or str(l.get("account_name") or "")
            it["line_count"] += 1
            it["debit"] += float(l.get("debit") or 0)
            it["credit"] += float(l.get("credit") or 0)
            if je_no not in it["je_numbers"]:
                it["je_numbers"].append(je_no)
    nama_ke_akun: Dict[str, List[Dict[str, str]]] = {}
    for a in daftar:
        nama_ke_akun.setdefault(a["name"].strip().lower(), []).append(a)
    kode_lama = cari_akun_kode_lama(daftar, [(it["code"], it["name"]) for it in agg.values()])
    for it in agg.values():
        it["je_count"] = len(it["je_numbers"])
        it["je_numbers"] = it["je_numbers"][:5]
        it["debit"] = round(it["debit"], 2)
        it["credit"] = round(it["credit"], 2)
        saran: List[Dict[str, str]] = []
        if it["name"]:
            for nm in difflib.get_close_matches(it["name"].strip().lower(), list(nama_ke_akun.keys()), n=3, cutoff=0.5):
                saran.extend(nama_ke_akun[nm])
        lama = kode_lama.get(it["code"].lower())
        if lama:   # kode yang sama mengalahkan nama yang mirip (nama akun bisa dobel)
            saran = [lama[0], *[a for a in saran if a["acc_no"] != lama[0]["acc_no"]]]
        it["suggestions"] = saran[:3]
        # Pemetaan permanen (nomor 2): dipilih otomatis di modal; hanya kalau akun tujuannya masih aktif di COA.
        al = alias.get(str(it["code"]).lower())
        tujuan_al = daftar_by_acc.get(str(al["acc_no"]).lower()) if al else None
        it["saved_mapping"] = ({"acc_no": tujuan_al["acc_no"], "code": tujuan_al["code"], "name": tujuan_al["name"]}
                               if tujuan_al else None)
    unmatched = sorted(agg.values(), key=lambda x: (-x["je_count"], x["code"]))
    return {
        "source_file_id": source_file_id,
        "coa_empty": not peta,
        "rows_checked": baris_dicek,
        "rows_affected": baris_terdampak,
        "unmatched": unmatched,
        "applied": sorted(applied.values(), key=lambda x: x["code"]),
    }


def je_coa_batalkan_pemetaan(source_file_id: str, codes: List[str], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Kembalikan baris (yang belum jadi draft) ke kode akun asli file, hapus alias tersimpannya, lalu validasi ulang.
    Keputusan aset pada baris itu ikut dihapus karena akunnya berubah. Baris yang sudah membuat aset Draft atau
    menandai aset disposed tidak diubah (batalkan dulu di Match Assets)."""
    f = get_je_source_file_by_id(source_file_id)
    if f is None:
        return None
    kid = f.get("management_client_id")
    kunci = {str(c).strip().lower() for c in codes or [] if str(c).strip()}
    dikembalikan = tertahan = 0
    for r in list_je_source_rows(source_file_id=source_file_id, dengan_payload=True):
        if r.get("draft_id"):
            continue
        payload = dict(r.get("payload") or {})
        lines = [dict(l) for l in (payload.get("lines") or [])]
        berubah = False
        for l in lines:
            if str(l.get("original_account_code") or "").strip().lower() not in kunci:
                continue
            al = l.get("asset_link") or {}
            if al.get("action") == "created" or al.get("disposal_effect") == "marked":
                tertahan += 1
                continue
            l["account_code"] = l.pop("original_account_code")
            l["account_name"] = l.pop("original_account_name", "")
            l.pop("asset_link", None)
            dikembalikan += 1
            berubah = True
        if berubah:
            payload["lines"] = lines
            if update_je_source_row(r["id"], {"payload": payload}, updated_by=updated_by) is None:
                raise RuntimeError("Failed to restore a source row.")
    # Alias dihapus SEBELUM validasi ulang, kalau tidak pemetaannya langsung diterapkan lagi.
    for k, al in peta_alias_coa(kid).items():
        if k in kunci and not hapus_alias_coa(kid, al["id"], deleted_by=updated_by):
            raise RuntimeError("Failed to remove the saved mapping.")
    je_coa_terapkan_pemetaan(source_file_id, [], updated_by=updated_by)
    return {"lines_restored": dikembalikan, "lines_blocked": tertahan}


def je_coa_terapkan_pemetaan(source_file_id: str, mappings: List[Dict[str, Any]], updated_by: Optional[str] = None,
                             remember: bool = True) -> Optional[Dict[str, Any]]:
    """Terapkan pemetaan kode akun file -> akun COA (acc_no) ke semua baris staging yang BELUM jadi draft, lalu hitung
    ulang validitas semua baris + angka ringkasan file. mappings kosong = hanya cek ulang (mis. setelah user menambah
    akun di halaman COA). Hanya kode yang memang bermasalah yang diganti; tujuan harus akun AKTIF company ini.
    Pemetaan permanen (alias) company dipakai otomatis untuk kode bermasalah yang belum dipetakan eksplisit; pemetaan
    eksplisit yang diterima disimpan jadi alias baru kalau remember=True."""
    f = get_je_source_file_by_id(source_file_id)
    if f is None:
        return None
    peta, daftar = peta_coa_untuk_import(f.get("management_client_id"))
    aktif_by_acc = {a["acc_no"].lower(): a for a in daftar}
    peta_ganti: Dict[str, Dict[str, str]] = {}
    eksplisit: Dict[str, Dict[str, str]] = {}
    ditolak: List[str] = []
    for m in mappings or []:
        dari = str(m.get("from_code") or "").strip()
        tujuan = aktif_by_acc.get(str(m.get("to_acc_no") or "").strip().lower())
        if not dari:
            continue
        if tujuan is None:
            ditolak.append(dari)
            continue
        peta_ganti[dari.lower()] = tujuan
        eksplisit[dari.lower()] = {"code": dari, "acc_no": tujuan["acc_no"], "name": str(m.get("name") or "")}
    for k_al, al in peta_alias_coa(f.get("management_client_id")).items():  # alias permanen; eksplisit menang
        if k_al in peta_ganti:
            continue
        tujuan_al = aktif_by_acc.get(str(al["acc_no"]).lower())
        if tujuan_al is not None:
            peta_ganti[k_al] = tujuan_al
    nama_di_file: Dict[str, str] = {}

    rows = list_je_source_rows(source_file_id=source_file_id, dengan_payload=True)
    n_valid = n_keluar = 0
    n_dipetakan = 0
    ubah: List[Dict[str, Any]] = []
    sekarang = datetime.now(timezone.utc)
    for r in rows:
        valid_baru = bool(r.get("is_valid"))
        if not r.get("draft_id"):
            payload = dict(r.get("payload") or {})
            lines = [dict(l) for l in (payload.get("lines") or [])]
            berubah = False
            for l in lines:
                kode = str(l.get("account_code") or "").strip()
                tujuan = peta_ganti.get(kode.lower())
                a = peta.get(kode.lower()) if kode else None
                if tujuan and (a is None or not a["aktif"] or l.get("code_conflict") or kode.lower() in eksplisit and a["acc_no"] != kode):
                    l.pop("code_conflict", None)
                    nama_di_file.setdefault(kode.lower(), str(l.get("account_name") or ""))
                    if not l.get("original_account_code"):
                        l["original_account_code"] = kode
                        l["original_account_name"] = str(l.get("account_name") or "")
                    l["account_code"] = tujuan["acc_no"]
                    l["account_name"] = tujuan["name"]
                    berubah = True
            payload["lines"] = lines
            ev = _je_evaluasi_baris_staging(r.get("je_number"), r.get("tanggal"), payload, r.get("validation_notes"), peta)
            upd: Dict[str, Any] = {}
            if berubah:
                upd["payload"] = payload
                n_dipetakan += 1
            if ev["is_valid"] != bool(r.get("is_valid")):
                upd["is_valid"] = ev["is_valid"]
            if ev["validation_notes"] != r.get("validation_notes"):
                upd["validation_notes"] = ev["validation_notes"]
            if upd:
                # Tiap baris membawa semua kolomnya supaya bisa ditulis dalam satu perintah.
                ubah.append({"id": r["id"], "payload": payload, "is_valid": ev["is_valid"], "validation_notes": ev["validation_notes"],
                             "edited_at": sekarang, "edited_by": updated_by})
            valid_baru = ev["is_valid"]
        if valid_baru:
            n_valid += 1
        elif (r.get("payload") or {}).get("left_out"):
            n_keluar += 1
    if ubah:   # sekaligus dalam satu transaksi: puluhan ribu jurnal selesai dalam hitungan detik, dan tidak pernah separuh jadi
        with SessionLocal() as session:
            session.bulk_update_mappings(JournalEntrySourceRow, ubah)
            session.commit()

    n_invalid = len(rows) - n_valid - n_keluar
    ringkas: Dict[str, Any] = {"rows_valid": n_valid, "rows_invalid": n_invalid}
    if f.get("status_ekstraksi") in ("Completed", "Needs Review"):
        ringkas["status_ekstraksi"] = "Completed" if rows and n_invalid == 0 else "Needs Review"
    update_je_source_file(source_file_id, ringkas, updated_by=updated_by)

    tersimpan = 0
    if remember and eksplisit:
        for k_ex, it_ex in eksplisit.items():
            it_ex["name"] = nama_di_file.get(k_ex) or it_ex["name"]
        tersimpan = simpan_alias_coa(f.get("management_client_id"), list(eksplisit.values()), user_id=updated_by)

    sisa = je_coa_cek_file(source_file_id) or {}
    return {
        "saved_aliases": tersimpan,
        "rows_total": len(rows),
        "rows_valid": n_valid,
        "rows_invalid": n_invalid,
        "rows_remapped": n_dipetakan,
        "rejected_mappings": ditolak,
        "remaining_unmatched": [u["code"] for u in sisa.get("unmatched", [])],
    }


def je_putuskan_baris(source_file_id: str, row_ids: List[str], aksi: str, oleh_nama: str, updated_by: Optional[str] = None,
                      alasan: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Keputusan pengguna atas baris staging yang belum jadi jurnal: include = bulan kosong atau mirip jurnal lain tetap dibuat, replace = menggantikan
    versi lama yang belum posted, leave_out = tidak dibuat dan tidak lagi dihitung perlu diperiksa, undo = batalkan keputusan. Angka ringkasan file dihitung ulang."""
    if get_je_source_file_by_id(source_file_id) is None:
        return None
    session = SessionLocal()
    try:
        R = JournalEntrySourceRow
        rows = session.query(R).filter(R.source_file_id == source_file_id, R.id.in_(row_ids), R.deleted_at.is_(None), R.draft_id.is_(None)).with_for_update().all()
        # Versi pengganti yang dikeluarkan: versi lamanya dikembalikan. Kalau keputusannya dibatalkan, jurnal ini ditahan dulu supaya tidak dobel.
        kembali: Dict[str, Dict[str, Any]] = {}
        ditolak: List[str] = []
        if aksi == "replace":
            from modules.transactions.newer_version import pakai_versi_baru
            rows = [r for r in rows if (r.payload or {}).get("version_of")]
            ditolak = pakai_versi_baru(session, rows, updated_by, oleh_nama)
        if aksi == "leave_out" and any((r.payload or {}).get("replaced") for r in rows):
            from modules.transactions.newer_version import pulihkan_jurnal
            kembali = pulihkan_jurnal(session, [r for r in rows if (r.payload or {}).get("replaced")], updated_by, oleh_nama)
        for r in rows:
            if str(r.id) in kembali:
                r.payload = {**{k: v for k, v in r.payload.items() if k != "replaced"}, "version_of": kembali[str(r.id)]}
            p = {k: v for k, v in (r.payload or {}).items() if k not in ("month_ok", "version_ok", "left_out")} if aksi != "replace" else r.payload
            if aksi == "include" and (p.get("month_blank") or p.get("version_of")):
                p.update({k: True for k, ada in (("month_ok", "month_blank"), ("version_ok", "version_of")) if p.get(ada)})
            elif aksi == "leave_out":
                p["left_out"] = (oleh_nama + (f" ({alasan})" if alasan else "")).replace("; ", ", ")[:300]
            r.payload = p
            r.edited_at, r.edited_by = datetime.now(timezone.utc), updated_by
        session.commit()
        n = len(rows)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    ringkas = je_coa_terapkan_pemetaan(source_file_id, [], updated_by=updated_by) or {}
    return {"rows_changed": n, "rows_valid": ringkas.get("rows_valid", 0), "rows_invalid": ringkas.get("rows_invalid", 0), "refused": ditolak}


# ============================================================
# Pencocokan baris file import Journal Entry ke Fixed Assets (tahap 2)
# Alur: setelah akun cocok dengan COA, baris yang menyentuh akun aset tetap dikenali dari kategori aset
# (asset_fixed_asset_categories: akun aset / akumulasi / beban penyusutan) dan dari kartu aset yang sudah ada:
#   - Debit akun aset            -> "acquisition"  : hubungkan ke aset yang ada / buat aset baru (draft) / bukan aset tetap
#   - Kredit akun akumulasi      -> "depreciation" : hubungkan ke aset yang ada / bukan aset tetap
#   - Kredit akun aset           -> "disposal"     : hubungkan ke aset yang dilepas / bukan aset tetap
# Tahap 3: setiap baris dicek terhadap jurnal Fixed Assets yang sudah posted (penyusutan bulan yang sama, jurnal perolehan,
# jurnal disposal) dan diberi peringatan "kemungkinan ganda" supaya GL tidak mencatat dua kali.
# Nomor 3 pasca tahap 3: menghubungkan baris DISPOSAL ke aset yang dilepas SEKALIGUS menandai kartu aset berstatus
# "disposed" (tanggal = tanggal jurnal) bila kreditnya = biaya perolehan penuh -- tanpa membuat jurnal FA disposal
# (GL sudah ada di file). Bisa dibatalkan lewat je_aset_batalkan (status aset dikembalikan).
# Sifatnya NOTIFIKASI (tidak memblokir Create Journal). Keputusan disimpan di payload baris staging
# (payload.lines[i].asset_link) -> tidak butuh migrasi. Menghubungkan TIDAK membuat jurnal FA apa pun
# (jurnal GL-nya sudah ada di file ini), jadi tidak ada risiko posting ganda.
# ============================================================

# Pencocokan aset tetap WAJIB sebelum "Create Journal": entry jurnal yang masih punya baris akun aset tetap tanpa keputusan
# (link / create / skip) dilewati oleh promote_je_rows_to_drafts. JE_ASSET_MATCH_REQUIRED=false mengembalikan perilaku lama
# (hanya notifikasi, tidak memblokir).
JE_ASSET_MATCH_REQUIRED = os.getenv("JE_ASSET_MATCH_REQUIRED", "true").strip().lower() not in ("0", "false", "no", "off")


def _je_fa_depresiasi_dari_jurnal(fa_jurnal: List[Dict[str, Any]]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """(asset_id, 'YYYY-MM') -> {amount, journals} dari jurnal penyusutan Fixed Assets yang posted (hasil Depreciation Run).
    Input: list {no, type, date, asset_id, amount}. Jurnal yang sudah reversed tidak ikut (hanya status posted yang diambil pemanggil)."""
    hasil: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for j in fa_jurnal or []:
        if j.get("type") != "depreciation" or not j.get("asset_id") or not j.get("date"):
            continue
        e = hasil.setdefault((j["asset_id"], j["date"].strftime("%Y-%m")), {"amount": 0.0, "journals": []})
        e["amount"] += float(j.get("amount") or 0)
        if j.get("no"):
            e["journals"].append(j["no"])
    for e in hasil.values():
        e["amount"] = round(e["amount"], 2)
    return hasil


def _je_fa_depresiasi_posted(kid: Optional[str]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """Versi query dari _je_fa_depresiasi_dari_jurnal untuk 1 company (dipakai saat menyimpan keputusan link)."""
    if not kid:
        return {}
    session = SessionLocal()
    try:
        JRN = FixedAssetJournal
        rows = session.query(JRN).filter(
            JRN.client_id == kid, JRN.status == "posted", JRN.journal_type == "depreciation", JRN.asset_id.isnot(None)
        ).all()
        return _je_fa_depresiasi_dari_jurnal([{
            "no": j.journal_no, "type": j.journal_type, "date": j.journal_date,
            "asset_id": str(j.asset_id), "amount": float(j.amount or 0),
        } for j in rows])
    except Exception as e:
        print(f"Error _je_fa_depresiasi_posted: {e}")
        return {}
    finally:
        session.close()


def _je_teks_banding_depresiasi(nominal: float, fa_amount: float) -> str:
    """Kalimat perbandingan total baris file vs penyusutan Fixed Assets (dipakai di peringatan & catatan)."""
    selisih = round(nominal - fa_amount, 2)
    if abs(selisih) < 0.01:
        return f"The file total (Rp {nominal:,.0f}) is the same amount -- it is most likely the same depreciation."
    arah = "higher" if selisih > 0 else "lower"
    return f"The file total (Rp {nominal:,.0f}) is Rp {abs(selisih):,.0f} {arah}."


def peta_akun_aset_tetap(client_id: Optional[str]) -> Dict[str, Dict[str, Any]]:
    """acc_no (huruf kecil) -> {peran: asset|accum|expense, coa_id, category_id, category_name} dari kategori aset company."""
    if not client_id:
        return {}
    session = SessionLocal()
    try:
        cats = session.query(FixedAssetCategory).filter(
            FixedAssetCategory.client_id == client_id, FixedAssetCategory.deleted_at.is_(None)
        ).all()
        coa_ids = {str(v) for c in cats for v in (c.asset_coa_id, c.accum_coa_id, c.expense_coa_id) if v}
        if not coa_ids:
            return {}
        C = ManagementClientCoa
        akun = {str(r.id): r for r in session.query(C).filter(C.id.in_(coa_ids)).all()}
        peta: Dict[str, Dict[str, Any]] = {}
        for peran, kolom in (("expense", "expense_coa_id"), ("accum", "accum_coa_id"), ("asset", "asset_coa_id")):
            for c in cats:  # asset ditulis terakhir -> menang kalau 1 akun dipakai beberapa peran
                a = akun.get(str(getattr(c, kolom) or ""))
                if a is None or not a.acc_no:
                    continue
                peta[str(a.acc_no).strip().lower()] = {
                    "peran": peran, "coa_id": str(a.id), "acc_no": str(a.acc_no).strip(),
                    "category_id": str(c.id), "category_name": c.name,
                }
        return peta
    # Error database SENGAJA diteruskan: peta kosong palsu membuat Create Journal melewati cek aset.
    finally:
        session.close()


def _je_baris_aset(lines: Optional[List[Dict[str, Any]]], peta_coa: Dict[str, Dict[str, Any]],
                   peta_aset: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Baris jurnal yang perlu dicocokkan ke aset tetap (belum punya keputusan asset_link)."""
    hasil: List[Dict[str, Any]] = []
    for idx, l in enumerate(lines or []):
        if l.get("asset_link"):
            continue
        kode = str(l.get("account_code") or "").strip()
        a = peta_coa.get(kode.lower()) if kode else None
        info = peta_aset.get(str((a or {}).get("acc_no") or kode).strip().lower())
        if info is None:
            continue
        debit = float(l.get("debit") or 0)
        kredit = float(l.get("credit") or 0)
        if info["peran"] == "asset" and debit > 0:
            jenis, nominal = "acquisition", debit
        elif info["peran"] == "accum" and kredit > 0:
            jenis, nominal = "depreciation", kredit
        elif info["peran"] == "asset" and kredit > 0:
            jenis, nominal = "disposal", kredit   # kredit akun aset = pelepasan / pengurangan biaya perolehan
        else:
            continue
        hasil.append({"line_index": idx, "line": l, "type": jenis, "amount": nominal, "info": info})
    return hasil


def je_aset_cek_file(source_file_id: str) -> Optional[Dict[str, Any]]:
    """Baris file yang menyentuh akun aset tetap dan belum dicocokkan ke kartu aset (LIVE terhadap COA + kategori sekarang).
    Baris yang sudah jadi draft jurnal tidak dihitung. Hasil: items + daftar aset company untuk pilihan tujuan."""
    import difflib
    f = get_je_source_file_by_id(source_file_id)
    if f is None:
        return None
    kid = f.get("management_client_id")
    peta_coa, _ = peta_coa_untuk_import(kid)
    peta_aset = peta_akun_aset_tetap(kid)
    hasil: Dict[str, Any] = {
        "source_file_id": source_file_id, "has_asset_accounts": bool(peta_aset),
        "rows_checked": 0, "rows_affected": 0, "linked_count": 0, "skipped_count": 0,
        "total_items": 0, "warning_count": 0, "items": [], "assets": [], "categories": [],
        "linked_disposals": [], "decisions": [], "dep_linked": {}, "match_required": JE_ASSET_MATCH_REQUIRED, "fa_depreciation": {},
    }
    if not peta_aset:
        return hasil
    rows = list_je_source_rows(source_file_id=source_file_id, dengan_payload=True)
    kandidat: List[Dict[str, Any]] = []
    baris_terdampak = 0
    total_akun_bulan: Dict[Tuple[str, str], float] = {}  # (acc_no, 'YYYY-MM') -> total baris penyusutan di file
    for r in rows:
        payload_t = r.get("payload") or {}
        bulan_t = str(payload_t.get("entry_date") or r.get("tanggal") or "")[:7]
        for l_t in payload_t.get("lines") or []:
            al_t = l_t.get("asset_link") or {}
            if al_t.get("action") == "skipped":
                continue
            for b in _je_baris_aset([{k: v for k, v in l_t.items() if k != "asset_link"}], peta_coa, peta_aset):
                if b["type"] != "depreciation":
                    continue
                kunci_t = (b["info"]["acc_no"], bulan_t)
                total_akun_bulan[kunci_t] = total_akun_bulan.get(kunci_t, 0.0) + b["amount"]
                if al_t.get("action") == "linked":
                    per_aset = hasil["dep_linked"].setdefault(bulan_t, {})
                    aid = al_t.get("asset_id")
                    per_aset[aid] = round(per_aset.get(aid, 0.0) + b["amount"], 2)
        # Disposal yang sudah menandai aset "disposed" -- ditampilkan terpisah supaya bisa dibatalkan (Undo).
        for i_l, l_d in enumerate((r.get("payload") or {}).get("lines") or []):
            al_d = l_d.get("asset_link") or {}
            if al_d.get("disposal_effect") == "marked":
                tgl_d = (r.get("payload") or {}).get("entry_date") or r.get("tanggal")
                hasil["linked_disposals"].append({
                    "key": f"{r['id']}:{i_l}", "row_id": r["id"], "line_index": i_l,
                    "je_number": str(r.get("je_number") or "-"), "date": str(tgl_d)[:10] if tgl_d else None,
                    "amount": round(float(l_d.get("credit") or 0), 2),
                    "asset_id": al_d.get("asset_id"), "asset_code": al_d.get("asset_code") or "",
                    "disposal_date": al_d.get("disposal_date"),
                })
        if r.get("draft_id") or (r.get("payload") or {}).get("left_out"):   # yang ditinggalkan tidak akan dibuat, jadi tidak perlu dicocokkan
            continue
        hasil["rows_checked"] += 1
        lines = (r.get("payload") or {}).get("lines") or []
        for i_k, l in enumerate(lines):
            al = l.get("asset_link") or {}
            if al and al.get("disposal_effect") != "marked":
                tgl_k = (r.get("payload") or {}).get("entry_date") or r.get("tanggal")
                hasil["decisions"].append({
                    "key": f"{r['id']}:{i_k}", "row_id": r["id"], "line_index": i_k,
                    "je_number": str(r.get("je_number") or "-"), "date": str(tgl_k)[:10] if tgl_k else None,
                    "account_code": str(l.get("account_code") or ""),
                    "amount": round(float(l.get("debit") or 0) or float(l.get("credit") or 0), 2),
                    "action": al.get("action"), "asset_code": al.get("asset_code") or "",
                })
            if al.get("action") == "skipped":
                hasil["skipped_count"] += 1
            elif al:
                hasil["linked_count"] += 1
        butuh = _je_baris_aset(lines, peta_coa, peta_aset)
        if not butuh:
            continue
        baris_terdampak += 1
        tgl = (r.get("payload") or {}).get("entry_date") or r.get("tanggal")
        for b in butuh:
            kandidat.append({
                "key": f"{r['id']}:{b['line_index']}", "row_id": r["id"], "line_index": b["line_index"],
                "je_number": str(r.get("je_number") or "-"), "date": str(tgl)[:10] if tgl else None,
                "account_code": b["info"]["acc_no"], "account_name": str(b["line"].get("account_name") or ""),
                "description": str(b["line"].get("description") or (r.get("payload") or {}).get("description") or ""),
                "type": b["type"], "amount": round(b["amount"], 2),
                "category_id": b["info"]["category_id"], "category_name": b["info"]["category_name"],
                "_coa_id": b["info"]["coa_id"],
            })
    hasil["rows_affected"] = baris_terdampak
    hasil["total_items"] = len(kandidat)
    if not kandidat:
        return hasil

    session = SessionLocal()
    try:
        FA = FixedAsset
        aset = session.query(FA).filter(FA.client_id == kid, FA.deleted_at.is_(None)).order_by(FA.asset_code).all()
        daftar = [{
            "id": str(a.id), "code": a.asset_code or "", "name": a.name or "", "category_id": str(a.category_id) if a.category_id else None,
            "cost": float(a.cost or 0), "purchase_date": a.purchase_date.isoformat() if a.purchase_date else None,
            "is_draft": bool(a.is_draft), "reference": a.reference or "",
            "_coa": str(a.coa_id) if a.coa_id else None, "_accum": str(a.accum_coa_id) if a.accum_coa_id else None,
        } for a in aset]
    finally:
        session.close()

    # Tahap 3: jurnal Fixed Assets yang sudah posted (efektif) -> bahan peringatan ganda.
    session = SessionLocal()
    try:
        JRN = FixedAssetJournal
        fa_jurnal = [{
            "no": j.journal_no, "type": j.journal_type, "date": j.journal_date, "asset_id": str(j.asset_id) if j.asset_id else None,
            "amount": float(j.amount or 0),
        } for j in session.query(JRN).filter(JRN.client_id == kid, JRN.status == "posted").all()]
    except Exception as e:
        print(f"Error je_aset_cek_file (jurnal FA): {e}")
        fa_jurnal = []
    finally:
        session.close()
    fa_per_aset: Dict[Tuple[str, str], List[str]] = {}
    fa_bulanan: Dict[str, Dict[str, Any]] = {}
    for j in fa_jurnal:
        if j["asset_id"]:
            fa_per_aset.setdefault((j["asset_id"], j["type"]), []).append(j["no"])
        if j["type"] == "depreciation" and j["date"]:
            b = fa_bulanan.setdefault(j["date"].strftime("%Y-%m"), {"nos": set(), "total": 0.0})
            b["nos"].add(j["no"].rsplit("-", 1)[0] if j["no"] else "")
            b["total"] += j["amount"]
    jenis_fa = {"acquisition": "acquisition", "disposal": "disposal"}
    # Nomor 4: penyusutan Fixed Assets (Depreciation Run) per aset per bulan -> dibandingkan dengan baris file.
    fa_dep_aset = _je_fa_depresiasi_dari_jurnal(fa_jurnal)
    bulan_dep = {str(it["date"])[:7] for it in kandidat if it["type"] == "depreciation" and it["date"]}
    hasil["fa_depreciation"] = {
        ym: {aid: {"amount": e["amount"], "journals": e["journals"][:3]} for (aid, b), e in fa_dep_aset.items() if b == ym}
        for ym in sorted(bulan_dep)
    }
    hasil["fa_depreciation"] = {ym: v for ym, v in hasil["fa_depreciation"].items() if v}

    cat_aset = {}
    for it in kandidat:
        cat_aset[it["category_id"]] = it["category_name"]
    for it in kandidat:
        skor: List[Tuple[float, Dict[str, Any]]] = []
        teks = (it["description"] or it["account_name"]).strip().lower()
        for a in daftar:
            s = 0.0
            if it["type"] in ("acquisition", "disposal"):
                sama_akun = a["_coa"] == it["_coa_id"] or (a["category_id"] and a["category_id"] == it["category_id"])
            else:
                sama_akun = a["_accum"] == it["_coa_id"] or (a["category_id"] and a["category_id"] == it["category_id"])
            if not sama_akun:
                continue
            s += 1.0
            if it["type"] in ("acquisition", "disposal") and abs(a["cost"] - it["amount"]) < 0.01:
                s += 3.0
            if it["type"] == "depreciation" and it["date"]:
                fa_d = fa_dep_aset.get((a["id"], str(it["date"])[:7]))
                if fa_d and abs(fa_d["amount"] - it["amount"]) < 0.01:
                    s += 3.0   # nominal = penyusutan bulan itu yang sudah diposting Fixed Assets untuk aset ini
            if a["reference"] and a["reference"].strip().lower() == it["je_number"].strip().lower():
                s += 4.0
            if it["date"] and a["purchase_date"] == it["date"]:
                s += 1.0
            if teks and a["name"]:
                s += 2.0 * difflib.SequenceMatcher(None, teks, a["name"].strip().lower()).ratio()
            skor.append((s, a))
        skor.sort(key=lambda x: -x[0])
        jenis_cari = jenis_fa.get(it["type"])
        it["suggestions"] = [{"id": a["id"], "code": a["code"], "name": a["name"], "cost": a["cost"],
                              "purchase_date": a["purchase_date"], "is_draft": a["is_draft"],
                              "fa_journals": (fa_per_aset.get((a["id"], jenis_cari), [])[:3] if jenis_cari else [])}
                             for _, a in skor[:5]]
        peringatan: List[str] = []
        if it["type"] == "depreciation" and it["date"]:
            ym = str(it["date"])[:7]
            # Nomor 4: bandingkan dengan penyusutan Fixed Assets bulan itu untuk aset-aset yang memakai akun akumulasi / kategori ini.
            aset_akun = [a for a in daftar if a["_accum"] == it["_coa_id"] or (a["category_id"] and a["category_id"] == it["category_id"])]
            ada = [(a, fa_dep_aset[(a["id"], ym)]) for a in aset_akun if (a["id"], ym) in fa_dep_aset]
            if ada:
                total_fa = round(sum(e["amount"] for _, e in ada), 2)
                peringatan.append(
                    f"Fixed Assets already posted Rp {total_fa:,.0f} depreciation for {ym} on {len(ada)} asset(s) using {it['account_code']} "
                    f"(category {it['category_name']}). " + _je_teks_banding_depresiasi(total_akun_bulan.get((it["account_code"], ym), it["amount"]), total_fa)
                    + " Posting both may double-count depreciation in the GL.")
            else:
                b = fa_bulanan.get(ym)
                if b:
                    peringatan.append(
                        f"Fixed Assets already posted depreciation for {ym} (total Rp {b['total']:,.0f}, other assets/accounts). "
                        "Check that this line is not the same depreciation.")
        sg = it["suggestions"][0] if it["suggestions"] else None
        if sg and sg["fa_journals"] and it["type"] in ("acquisition", "disposal"):
            peringatan.append(
                f"Asset {sg['code']} already has a Fixed Assets {it['type']} journal ({', '.join(sg['fa_journals'])}). "
                "Check that this line is not the same transaction.")
        it["warnings"] = peringatan
        it["suggested_asset_id"] = skor[0][1]["id"] if skor and skor[0][0] >= 4.0 else None
        it.pop("_coa_id", None)
    hasil["warning_count"] = sum(1 for it in kandidat if it.get("warnings"))
    hasil["items"] = kandidat[:500]
    hasil["assets"] = [{k: v for k, v in a.items() if not k.startswith("_")} for a in daftar][:1000]
    hasil["categories"] = [{"id": k, "name": v} for k, v in cat_aset.items()]
    return hasil


def _je_tandai_aset_dilepas(session, a: Any, nominal: float, tgl: Any, je_no: str) -> Dict[str, Any]:
    """Tandai kartu aset `a` berstatus disposed karena baris jurnal disposal di file import dihubungkan ke aset ini.
    TIDAK membuat jurnal / record disposal Fixed Assets (GL sudah ada di file). Hanya kalau SEMUA syarat aman:
      - aset bukan Draft dan belum disposed; tanggal jurnal valid dan tidak sebelum tanggal perolehan;
      - kredit akun aset = biaya perolehan penuh aset (kredit sebagian = pengurangan biaya / adjustment, tidak ditandai);
      - belum ada record disposal Fixed Assets aktif untuk aset ini (mencegah dobel dengan modul Fixed Assets).
    Return {marked, notes, link}; `link` digabung ke payload asset_link (dasar pembatalan)."""
    kode = a.asset_code or str(a.id)
    hasil: Dict[str, Any] = {"marked": False, "notes": [], "link": {"disposal_effect": "not_marked"}}

    def tolak(alasan: str) -> Dict[str, Any]:
        hasil["notes"].append(f"{je_no or '-'} / {kode}: linked, but the asset was NOT marked as disposed -- {alasan}")
        return hasil

    try:
        tgl_lepas = date.fromisoformat(str(tgl)[:10]) if tgl else None
    except ValueError:
        tgl_lepas = None
    if a.is_draft:
        return tolak("it is still a Draft asset.")
    if (a.status or "") == "disposed":
        return tolak("it is already disposed.")
    if tgl_lepas is None:
        return tolak("the journal has no valid date.")
    if a.purchase_date and tgl_lepas < a.purchase_date:
        return tolak(f"the journal date is before the acquisition date ({a.purchase_date.isoformat()}).")
    biaya = float(a.cost or 0)
    if abs(biaya - float(nominal)) >= 0.01:
        return tolak(f"the credit (Rp {float(nominal):,.0f}) differs from the asset cost (Rp {biaya:,.0f}); treated as a partial disposal / cost reduction.")
    dsp = session.query(FixedAssetDisposal).filter(
        FixedAssetDisposal.asset_id == a.id, FixedAssetDisposal.deleted_at.is_(None),
        FixedAssetDisposal.status.in_(("draft", "pending", "approved", "posted")),
    ).first()
    if dsp is not None:
        return tolak(f"Fixed Assets already has disposal {dsp.disposal_no} ({dsp.status}) for it; finish it in the Disposal tab.")
    status_lama = a.status or "active"
    a.status = "disposed"
    a.disposal_date = tgl_lepas
    a.disposal_value = None
    a.updated_at = datetime.now(timezone.utc)
    lebih_baru = session.query(FixedAssetJournal).filter(
        FixedAssetJournal.asset_id == a.id, FixedAssetJournal.status == "posted", FixedAssetJournal.journal_date > tgl_lepas,
    ).first()
    if lebih_baru is not None:
        hasil["notes"].append(
            f"{je_no or '-'} / {kode}: marked disposed on {tgl_lepas.isoformat()}, but Fixed Assets journal {lebih_baru.journal_no} "
            "is dated after that -- review it in Fixed Assets.")
    hasil["marked"] = True
    hasil["link"] = {"disposal_effect": "marked", "prev_status": status_lama, "disposal_date": tgl_lepas.isoformat()}
    return hasil


def je_aset_terapkan(source_file_id: str, decisions: List[Dict[str, Any]], updated_by: Optional[str] = None,
                     updated_by_name: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Simpan keputusan pencocokan baris -> aset tetap. decisions: [{row_id, line_index, action: link|create|skip, asset_id?}].
    link   : hubungkan ke kartu aset yang ada (kolom Reference aset diisi no. jurnal kalau masih kosong).
    create : (hanya acquisition) buat kartu aset baru berstatus DRAFT dari baris ini -- dilengkapi di Assets > Draft.
    skip   : tandai bukan aset tetap / abaikan. Tidak membuat jurnal Fixed Assets apa pun."""
    f = get_je_source_file_by_id(source_file_id)
    if f is None:
        return None
    kid = f.get("management_client_id")
    peta_coa, _ = peta_coa_untuk_import(kid)
    peta_aset = peta_akun_aset_tetap(kid)
    rows = {r["id"]: r for r in list_je_source_rows(source_file_id=source_file_id, dengan_payload=True)}
    hasil = {"linked": 0, "created": 0, "skipped": 0, "disposed": 0, "rejected": [], "created_assets": [],
             "disposal_notes": [], "depreciation_notes": [], "depreciation_checked": 0}
    fa_dep = _je_fa_depresiasi_posted(kid) if any(str(d.get("action") or "").lower() == "link" for d in decisions or []) else {}
    per_baris: Dict[str, List[Dict[str, Any]]] = {}
    for d in decisions or []:
        per_baris.setdefault(str(d.get("row_id")), []).append(d)

    dep_tersentuh: Dict[Tuple[str, str], str] = {}  # (asset_id, 'YYYY-MM') -> kode aset

    session = SessionLocal()
    try:
        FA = FixedAsset
        for row_id, ds in per_baris.items():
            r = rows.get(row_id)
            if r is None or r.get("draft_id"):
                hasil["rejected"].extend(f"{row_id}:{d.get('line_index')}" for d in ds)
                continue
            payload = dict(r.get("payload") or {})
            lines = [dict(l) for l in (payload.get("lines") or [])]
            je_no = str(r.get("je_number") or "").strip()
            tgl = payload.get("entry_date") or r.get("tanggal")
            for d in ds:
                tag = f"{row_id}:{d.get('line_index')}"
                try:
                    idx = int(d.get("line_index"))
                except (TypeError, ValueError):
                    hasil["rejected"].append(tag)
                    continue
                if idx < 0 or idx >= len(lines):
                    hasil["rejected"].append(tag)
                    continue
                aksi = str(d.get("action") or "").lower()
                if aksi == "skip":
                    lines[idx]["asset_link"] = {"action": "skipped"}
                    hasil["skipped"] += 1
                    continue
                butuh = [b for b in _je_baris_aset([lines[idx]], peta_coa, peta_aset)]
                if aksi == "link":
                    a = session.query(FA).filter(FA.id == str(d.get("asset_id") or ""), FA.client_id == kid, FA.deleted_at.is_(None)).first()
                    if a is None:
                        hasil["rejected"].append(tag)
                        continue
                    if not (a.reference or "").strip() and je_no:
                        a.reference = je_no[:100]
                    lines[idx]["asset_link"] = {"action": "linked", "asset_id": str(a.id), "asset_code": a.asset_code}
                    hasil["linked"] += 1
                    if butuh and butuh[0]["type"] == "depreciation":
                        # Nomor 4: dibandingkan SETELAH semua keputusan tersimpan, sebagai total per aset per bulan.
                        if tgl:
                            dep_tersentuh[(str(a.id), str(tgl)[:7])] = a.asset_code or str(a.id)
                    if butuh and butuh[0]["type"] == "disposal":
                        efek = _je_tandai_aset_dilepas(session, a, butuh[0]["amount"], tgl, je_no)
                        lines[idx]["asset_link"].update(efek["link"])
                        hasil["disposed"] += 1 if efek["marked"] else 0
                        hasil["disposal_notes"].extend(efek["notes"])
                elif aksi == "create":
                    if not butuh or butuh[0]["type"] != "acquisition":
                        hasil["rejected"].append(tag)
                        continue
                    info = butuh[0]["info"]
                    kat = session.query(FixedAssetCategory).filter(FixedAssetCategory.id == info["category_id"]).first()
                    kode_ada = [k for (k,) in session.query(FA.asset_code).filter(FA.client_id == kid).all()]
                    import re as _re
                    urut = max((int(m.group(1)) for k in kode_ada if (m := _re.fullmatch(r"FA-(\d+)", k or ""))), default=0)
                    try:
                        tgl_aset = date.fromisoformat(str(tgl)[:10]) if tgl else None
                    except ValueError:
                        tgl_aset = None
                    nama = (str(lines[idx].get("description") or "").strip() or str(lines[idx].get("account_name") or "").strip()
                            or f"Asset from {je_no}")[:255]
                    baru = FA(
                        client_id=kid, asset_code=f"FA-{urut + 1:04d}", name=nama, category_id=kat.id if kat else None,
                        category=kat.name if kat else None, purchase_date=tgl_aset, depreciation_start_date=tgl_aset,
                        cost=Decimal(str(round(butuh[0]["amount"], 2))), residual_value=Decimal("0"), status="active",
                        coa_id=info["coa_id"], accum_coa_id=kat.accum_coa_id if kat else None,
                        expense_coa_id=kat.expense_coa_id if kat else None,
                        useful_life_months=kat.useful_life_months if kat else None,
                        useful_life_years=(kat.useful_life_months // 12) if kat and kat.useful_life_months else None,
                        reference=je_no[:100] or None, is_draft=True, created_by=updated_by, created_by_name=updated_by_name,
                        description=f"Created from journal import {je_no}" + (f" ({f.get('file_name')})" if f.get("file_name") else ""),
                    )
                    session.add(baru)
                    session.flush()
                    lines[idx]["asset_link"] = {"action": "created", "asset_id": str(baru.id), "asset_code": baru.asset_code}
                    hasil["created"] += 1
                    hasil["created_assets"].append({"id": str(baru.id), "code": baru.asset_code, "name": baru.name})
                else:
                    hasil["rejected"].append(tag)
                    continue
            session.commit()  # kartu aset tersimpan dulu; baru payload baris ditandai (kalau commit gagal, payload tidak berubah)
            payload["lines"] = lines
            update_je_source_row(row_id, {"payload": payload}, updated_by=updated_by)
    except Exception as e:
        session.rollback()
        print(f"Error je_aset_terapkan: {e}")
        raise
    finally:
        session.close()

    _je_cek_total_depresiasi(source_file_id, dep_tersentuh, fa_dep, peta_coa, peta_aset, hasil, updated_by)
    sisa = je_aset_cek_file(source_file_id) or {}
    hasil["remaining"] = sisa.get("total_items", 0)
    return hasil


def _je_cek_total_depresiasi(source_file_id: str, pasangan: Dict[Tuple[str, str], str],
                             fa_dep: Dict[Tuple[str, str], Dict[str, Any]], peta_coa: Dict[str, Any],
                             peta_aset: Dict[str, Any], hasil: Dict[str, Any], updated_by: Optional[str]) -> None:
    """Bandingkan TOTAL baris penyusutan file yang di-link ke 1 aset dalam 1 bulan dengan Depreciation Run."""
    if not any(k in fa_dep for k in pasangan):
        return
    baris: Dict[Tuple[str, str], List[Tuple[Dict[str, Any], int, float]]] = {}
    for r in list_je_source_rows(source_file_id=source_file_id, dengan_payload=True):
        payload = r.get("payload") or {}
        ym = str(payload.get("entry_date") or r.get("tanggal") or "")[:7]
        for i, l in enumerate(payload.get("lines") or []):
            al = l.get("asset_link") or {}
            kunci = (al.get("asset_id"), ym)
            if al.get("action") != "linked" or kunci not in pasangan or kunci not in fa_dep:
                continue
            for b in _je_baris_aset([{k: v for k, v in l.items() if k != "asset_link"}], peta_coa, peta_aset):
                if b["type"] == "depreciation":
                    baris.setdefault(kunci, []).append((r, i, b["amount"]))
    ubah: Dict[str, Dict[str, Any]] = {}
    for kunci, daftar in baris.items():
        fa_d = fa_dep[kunci]
        total = round(sum(n for _, _, n in daftar), 2)
        for r, i, nominal in daftar:
            payload = ubah.setdefault(r["id"], {**r["payload"], "lines": [dict(l) for l in r["payload"]["lines"]]})
            payload["lines"][i]["asset_link"] = {**payload["lines"][i]["asset_link"], "depreciation_check": {
                "period": kunci[1], "line_amount": round(nominal, 2), "total_amount": total,
                "fa_amount": fa_d["amount"], "diff": round(total - fa_d["amount"], 2), "journals": fa_d["journals"][:5],
            }}
        hasil["depreciation_checked"] += 1
        hasil["depreciation_notes"].append(
            f"{pasangan[kunci]}: Fixed Assets already posted Rp {fa_d['amount']:,.0f} depreciation for {kunci[1]} "
            f"({', '.join(fa_d['journals'][:3])}). " + _je_teks_banding_depresiasi(total, fa_d["amount"]))
    for row_id, payload in ubah.items():
        update_je_source_row(row_id, {"payload": payload}, updated_by=updated_by)


def _je_pulihkan_disposal(session, kid: str, al: Dict[str, Any]) -> Tuple[str, str]:
    """Kembalikan status aset yang ditandai disposed oleh asset_link. Return (restored|changed|none, kode aset).
    'changed' = aset sudah diubah di modul Fixed Assets, jadi tidak ditimpa."""
    a = session.query(FixedAsset).filter(FixedAsset.id == str(al.get("asset_id") or ""), FixedAsset.client_id == kid).first()
    if a is None or (a.status or "") != "disposed":
        return "none", ""
    dsp = session.query(FixedAssetDisposal).filter(
        FixedAssetDisposal.asset_id == a.id, FixedAssetDisposal.deleted_at.is_(None),
        FixedAssetDisposal.status.in_(("pending", "approved", "posted")),
    ).first()
    if str(a.disposal_date) != str(al.get("disposal_date")) or dsp is not None:
        return "changed", a.asset_code
    a.status = al.get("prev_status") or "active"
    a.disposal_date = None
    a.disposal_value = None
    a.updated_at = datetime.now(timezone.utc)
    return "restored", a.asset_code


def _je_bereskan_aset_file(session, sf: Any, user_id: Optional[str]) -> Dict[str, List[str]]:
    """Sebelum file dihapus: pulihkan disposal dan hapus (soft delete) aset Draft yang dibuat dari file ini.
    Aset yang sudah dilengkapi / punya jurnal atau disposal Fixed Assets dibiarkan dan dilaporkan."""
    kid = sf.management_client_id
    hasil: Dict[str, List[str]] = {"assets_restored": [], "drafts_removed": [], "assets_kept": []}
    payloads = session.query(JournalEntrySourceRow.payload).filter(JournalEntrySourceRow.source_file_id == sf.id).all()
    for (payload,) in payloads:
        for line in (payload or {}).get("lines") or []:
            al = line.get("asset_link") or {}
            if al.get("disposal_effect") == "marked":
                status, kode = _je_pulihkan_disposal(session, kid, al)
                if status == "restored":
                    hasil["assets_restored"].append(kode)
                elif status == "changed":
                    hasil["assets_kept"].append(kode)
            elif al.get("action") == "created":
                a = session.query(FixedAsset).filter(
                    FixedAsset.id == str(al.get("asset_id") or ""), FixedAsset.client_id == kid,
                    FixedAsset.deleted_at.is_(None)).first()
                if a is None:
                    continue
                dipakai = (not a.is_draft
                           or session.query(FixedAssetJournal).filter(FixedAssetJournal.asset_id == a.id).first() is not None
                           or session.query(FixedAssetDisposal).filter(
                               FixedAssetDisposal.asset_id == a.id, FixedAssetDisposal.deleted_at.is_(None)).first() is not None)
                if dipakai:
                    hasil["assets_kept"].append(a.asset_code)
                else:
                    a.deleted_at = datetime.now(timezone.utc)
                    a.deleted_by = user_id
                    hasil["drafts_removed"].append(a.asset_code)
    return hasil


def je_aset_batalkan(source_file_id: str, items: List[Dict[str, Any]], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Batalkan keputusan pencocokan aset pada baris file: items [{row_id, line_index}].
    - disposal yang menandai aset "disposed" -> status aset dikembalikan (hanya kalau aset masih disposed dengan tanggal yang
      sama dan belum ada record disposal Fixed Assets; kalau tidak, ditolak supaya perubahan di modul FA tidak tertimpa);
    - link / skip biasa -> keputusan dihapus, baris muncul lagi di modal untuk dicocokkan ulang;
    - baris yang membuat aset Draft baru ditolak (hapus drafnya di Assets > Draft)."""
    f = get_je_source_file_by_id(source_file_id)
    if f is None:
        return None
    kid = f.get("management_client_id")
    rows = {r["id"]: r for r in list_je_source_rows(source_file_id=source_file_id, dengan_payload=True)}
    hasil: Dict[str, Any] = {"undone": 0, "assets_restored": [], "rejected": []}
    per_baris: Dict[str, List[Dict[str, Any]]] = {}
    for it in items or []:
        per_baris.setdefault(str(it.get("row_id")), []).append(it)

    session = SessionLocal()
    try:
        FA = FixedAsset
        for row_id, its in per_baris.items():
            r = rows.get(row_id)
            payload = dict((r or {}).get("payload") or {})
            lines = [dict(l) for l in (payload.get("lines") or [])]
            berubah = False
            for it in its:
                tag = f"{row_id}:{it.get('line_index')}"
                try:
                    idx = int(it.get("line_index"))
                except (TypeError, ValueError):
                    idx = -1
                if r is None or idx < 0 or idx >= len(lines):
                    hasil["rejected"].append({"key": tag, "reason": "Line not found."})
                    continue
                al = lines[idx].get("asset_link") or {}
                if not al:
                    hasil["rejected"].append({"key": tag, "reason": "This line has no asset decision."})
                    continue
                if al.get("action") == "created" and session.query(FA).filter(
                        FA.id == str(al.get("asset_id") or ""), FA.client_id == kid, FA.deleted_at.is_(None)).first() is not None:
                    hasil["rejected"].append({"key": tag, "reason": "A draft asset was created from this line -- delete it in Assets > Draft instead."})
                    continue
                if al.get("disposal_effect") == "marked":
                    status, kode_aset = _je_pulihkan_disposal(session, kid, al)
                    if status == "changed":
                        hasil["rejected"].append({"key": tag, "reason": f"{kode_aset} was changed in Fixed Assets after this link (disposal date differs or a disposal record exists). Fix it there."})
                        continue
                    if status == "restored":
                        hasil["assets_restored"].append(kode_aset)
                lines[idx].pop("asset_link", None)
                hasil["undone"] += 1
                berubah = True
            session.commit()  # status aset dulu; baru payload baris (pola sama dengan je_aset_terapkan)
            if berubah and r is not None:
                payload["lines"] = lines
                update_je_source_row(row_id, {"payload": payload}, updated_by=updated_by)
    except Exception as e:
        session.rollback()
        print(f"Error je_aset_batalkan: {e}")
        raise
    finally:
        session.close()

    sisa = je_aset_cek_file(source_file_id) or {}
    hasil["remaining"] = sisa.get("total_items", 0)
    return hasil


def _je_simpan_massal(antre: List[Tuple[Dict[str, Any], List[Dict[str, Any]], str, bool]], user_id: Optional[str]) -> Tuple[int, int]:
    """Simpan banyak jurnal dari file dalam satu transaksi. (dibuat, bentrok). antre = [(draft, baris, id baris file, nomor otomatis)].
    Nomor yang sudah dipakai, dan seluruh kelompok bila transaksinya gagal, dikerjakan satu per satu lewat create_je_draft_with_lines."""
    satu: List[Tuple[Dict[str, Any], List[Dict[str, Any]], str, bool]] = []
    dibuat = bentrok = 0
    session = SessionLocal()
    try:
        D, R, F = JournalEntryDraft, JournalEntrySourceRow, JournalEntrySourceFile
        company = antre[0][0].get("management_client_id")
        nomor = {a[0]["je_number"] for a in antre}
        terpakai = {n for (n,) in session.query(D.je_number).filter(D.deleted_at.is_(None), D.je_number.in_(nomor), D.management_client_id == company).all()}
        baris = {x.id: x for x in session.query(R).join(F, F.id == R.source_file_id).filter(
            R.id.in_([a[2] for a in antre]), R.deleted_at.is_(None), R.draft_id.is_(None), F.deleted_at.is_(None), F.management_client_id == company).with_for_update(of=R).all()}
        siap, di_sini = [], set()
        for a in antre:
            no = a[0]["je_number"]
            if no in terpakai or no in di_sini or a[2] not in baris:
                satu.append(a)
                continue
            di_sini.add(no)
            uang = lambda sisi: sum((Decimal(str(l.get(sisi) or 0)) for l in a[1]), Decimal(0))
            siap.append((a, D(**{k: v for k, v in a[0].items() if k in CRUD_FIELDS_JE_DRAFT and k not in ("total_debit", "total_credit")},
                              total_debit=uang("debit"), total_credit=uang("credit"), created_by=user_id)))
        if siap:
            set_journal_voucher_origin(session, "IMP")
            session.add_all([d for _, d in siap])
            session.flush()
            sekarang = datetime.now(timezone.utc)
            lines, log = [], []
            for (data, isi, rid, _), d in siap:
                x = baris[rid]
                x.draft_id, x.je_number, x.edited_by, x.edited_at = d.id, d.je_number, user_id, sekarang
                kolom = [k for k in CRUD_FIELDS_JE_DRAFT_LINE if k not in ("line_no", "draft_id", "client_id")]
                for i, l in enumerate(isi, 1):
                    lines.append({**{k: l[k] for k in kolom if k in l}, "draft_id": d.id, "client_id": d.client_id, "line_no": l.get("line_no") or i, "created_by": user_id})
                log.append(dict(client_id=d.client_id, draft_id=d.id, je_number=d.je_number, event_type="Created", status_snapshot=d.status, created_by=user_id,
                                description=f"Journal entry {d.je_number} dibuat dari file import ({data.get('import_file_name') or d.source_reference}).",
                                performed_by=data.get("created_by_name") or "System"))
            session.bulk_insert_mappings(JournalEntryDraftLine, lines)
            session.bulk_insert_mappings(JournalEntryActivityLog, log)
            session.commit()
            dibuat = len(siap)
    except Exception as e:  # noqa: BLE001
        session.rollback()
        print(f"Create Journal per kelompok gagal, dilanjutkan satu per satu: {e}")
        satu, dibuat = list(antre), 0
    finally:
        session.close()
    for data, isi, rid, otomatis in satu:
        if get_je_draft_by_client_and_number(user_id, data["je_number"], data.get("management_client_id")):
            if not otomatis:
                bentrok += 1
                continue
            data = {**data, "je_number": "AUTO"}
        if create_je_draft_with_lines(data, isi, created_by=user_id, source_row_id=rid) is None:
            bentrok += 1
        else:
            dibuat += 1
    return dibuat, bentrok


class _BarisSiap:
    """Baris valid yang belum jadi jurnal, dibaca bertahap urut row_no. Setelah `limit` jurnal dibuat, sisanya cukup dihitung."""
    def __init__(self, source_file_id: str, jumlah: int):
        self.f, self.jumlah = source_file_id, jumlah

    def __iter__(self):
        awal, R = -1, JournalEntrySourceRow
        while True:
            session = SessionLocal()
            try:
                rows = [_je_row_ke_dict(r, CRUD_FIELDS_JE_SOURCE_ROW) for r in session.query(R).filter(
                    R.source_file_id == self.f, R.deleted_at.is_(None), R.draft_id.is_(None), R.is_valid.is_(True), R.row_no > awal).order_by(R.row_no).limit(500).all()]
            finally:
                session.close()
            if not rows:
                return
            yield from rows
            awal = rows[-1]["row_no"]


def _je_baris_siap(source_file_id: str, limit: Optional[int]) -> Tuple[int, int, int, _BarisSiap]:
    """(jumlah baris, sudah jadi jurnal, tidak valid, baris yang siap dibuat)."""
    session = SessionLocal()
    try:
        R = JournalEntrySourceRow
        total = sudah = siap = 0
        for jadi, valid, n in session.query(R.draft_id.isnot(None), R.is_valid, func.count(R.id)).filter(
                R.source_file_id == source_file_id, R.deleted_at.is_(None)).group_by(R.draft_id.isnot(None), R.is_valid).all():
            total += n
            sudah += n if jadi else 0
            siap += n if valid and not jadi else 0
        return total, sudah, total - sudah - siap, _BarisSiap(source_file_id, siap)
    finally:
        session.close()


def promote_je_rows_to_drafts(source_file_id: str, client_id: Optional[str], created_by_name: Optional[str] = None, limit: Optional[int] = None,
                              cek_ulang: bool = True) -> Dict[str, int]:
    """Tombol "Create Journal" tab Source Data: naikkan baris VALID satu file jadi draft Journal Entry
    (+ seluruh baris debit/kredit dari payload staging). client_id = akun yang login (pemilik draft,
    sama seperti alur import lama). Idempoten: baris yang sudah punya draft_id dilewati; je_number
    yang sudah dipakai draft lain milik akun ini dilewati sebagai 'bentrok'. Tiap draft dibuat
    atomik (create_je_draft_with_lines) lalu baris ditandai draft_id -- bukan satu transaksi besar,
    jadi kalau gagal di tengah, jalankan ulang aman (yang sudah jadi tidak dobel).
    Entry yang masih punya baris akun aset tetap yang belum dicocokkan (Match Assets) dilewati -> skipped_asset_unmatched
    (kecuali JE_ASSET_MATCH_REQUIRED=false). Entry lain di file yang sama tetap dibuat.
    limit = maksimal jurnal baru per panggilan (file besar dikerjakan bertahap); `remaining` = yang belum sempat dibuat.
    Jurnal bernomor otomatis (payload.auto_number) yang nomornya keburu dipakai jurnal lain mendapat nomor berikutnya.
    cek_ulang=False = panggilan lanjutan: seluruh file sudah dicek pada panggilan pertama, jadi hanya baris yang dibuat sekarang
    yang dicek lagi akunnya. Tanpa ini, file puluhan ribu jurnal dibaca ulang seluruhnya di setiap panggilan."""
    file_row = get_je_source_file_by_id(source_file_id) or {}
    file_name = file_row.get("file_name")
    if cek_ulang:
        je_coa_terapkan_pemetaan(source_file_id, [], updated_by=client_id)  # cek ulang akun ke COA terbaru sebelum membuat jurnal
    total, sudah_pernah, tidak_valid, rows = _je_baris_siap(source_file_id, limit)
    peta_cek, _ = peta_coa_untuk_import(file_row.get("management_client_id")) if not cek_ulang else ({}, [])

    # Aset tetap wajib dicocokkan: entry yang masih punya baris akun aset tetap tanpa keputusan (link/create/skip) dilewati.
    peta_coa_p: Dict[str, Dict[str, Any]] = {}
    peta_aset_p: Dict[str, Dict[str, Any]] = {}
    if JE_ASSET_MATCH_REQUIRED:
        peta_coa_p, _ = peta_coa_untuk_import(file_row.get("management_client_id"))
        peta_aset_p = peta_akun_aset_tetap(file_row.get("management_client_id"))

    dibuat = bentrok = aset_belum = sisa = 0
    dilihat = 0
    antre: List[Tuple[Dict[str, Any], List[Dict[str, Any]], str, bool]] = []
    for r in rows:
        if limit and dibuat >= limit:
            sisa = rows.jumlah - dilihat   # termasuk yang nanti ternyata perlu dicocokkan ke aset; panggilan berikutnya yang memilah
            break
        dilihat += 1
        payload = r.get("payload") or {}
        lines = payload.get("lines") or []
        no = (r.get("je_number") or "").strip()
        tgl = payload.get("entry_date") or r.get("tanggal")
        if isinstance(tgl, str):
            try:
                tgl = date.fromisoformat(tgl[:10])
            except ValueError:
                tgl = None
        if not no or tgl is None or len(lines) < 2 or not cek_ulang and je_akun_bermasalah(lines, peta_cek):
            tidak_valid += 1
            continue
        if peta_aset_p and _je_baris_aset(lines, peta_coa_p, peta_aset_p):
            aset_belum += 1
            continue
        draft_data = {
            "client_id": client_id,
            "management_client_id": file_row.get("management_client_id"),
            "je_number": no,
            "entry_date": tgl,
            "period_label": payload.get("period_label") or f"{tgl.month:02d}/{tgl.year}",
            "description": payload.get("description") or r.get("description"),
            "source_type": payload.get("source_type") or r.get("source_type") or "Import",
            "source_reference": (payload.get("reference") or file_name or "")[:100] or None,
            "import_file_name": file_name,
            "is_adjustment": bool(payload.get("is_adjustment")),
            "adjustment_category": payload.get("adjustment_category") if payload.get("is_adjustment") else None,
            "currency": payload.get("currency") or "IDR",
            "status": "draft",
            "created_by_name": created_by_name,
            "notes": payload.get("notes"),
        }
        if str(draft_data["source_type"]).strip().lower() in ("opening balance","year-end closing"):
            draft_data["source_type"]="Import"
        antre.append((draft_data, lines, r["id"], bool(payload.get("auto_number"))))
        if len(antre) >= min(limit - dibuat if limit else 300, 300):
            b, g = _je_simpan_massal(antre, client_id)
            dibuat, bentrok, antre = dibuat + b, bentrok + g, []
    if antre:
        b, g = _je_simpan_massal(antre, client_id)
        dibuat, bentrok = dibuat + b, bentrok + g
    return {
        "total_rows": total,
        "journals_created": dibuat,
        "skipped_invalid": tidak_valid,
        "skipped_already_promoted": sudah_pernah,
        "skipped_number_conflict": bentrok,
        "skipped_asset_unmatched": aset_belum,
        "remaining": sisa,
    }


def create_je_draft_with_lines(
    draft_data: Dict[str, Any],
    lines_data: List[Dict[str, Any]],
    created_by: Optional[str] = None,
    source_row_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Buat 1 draft Journal Entry + SELURUH baris debit/kredit-nya dalam SATU
    transaksi (atomik) -- dipakai tombol "New Journal Entry" (input manual)
    di JE Transaction, supaya tidak ada draft "yatim" tanpa baris kalau
    request kedua (buat baris) gagal di tengah jalan seperti yang bisa
    terjadi kalau dipanggil sebagai 2 request terpisah (POST /drafts lalu
    N x POST /draft-lines). Juga sekalian mencatat activity_log "Created"
    (event yang sama yang WAJIB muncul di tab Overview -> Recent Activity
    begitu user membuat JE baru lewat UI).

    total_debit/total_credit di draft_data DIABAIKAN kalau ada -- dihitung
    ULANG dari SUM(lines) di sini supaya header tidak bisa "bohong" beda
    dari baris aslinya."""
    session = SessionLocal()
    try:
        source_row = None
        if source_row_id:
            source_row=session.query(JournalEntrySourceRow).join(JournalEntrySourceFile,JournalEntrySourceFile.id==JournalEntrySourceRow.source_file_id).filter(JournalEntrySourceRow.id==source_row_id,JournalEntrySourceRow.deleted_at.is_(None),JournalEntrySourceFile.deleted_at.is_(None),JournalEntrySourceFile.management_client_id==draft_data.get("management_client_id")).with_for_update(of=JournalEntrySourceRow).first()
            if not source_row or source_row.draft_id:
                raise ValueError("Source row is missing or already promoted.")
        total_debit = sum(Decimal(str(l.get("debit") or 0)) for l in lines_data)
        total_credit = sum(Decimal(str(l.get("credit") or 0)) for l in lines_data)

        if draft_data.get("je_number") == "AUTO":
            company = draft_data.get("management_client_id")
            if not company:
                raise ValueError("Company is required for automatic numbering.")
            prefix = draft_data["entry_date"].strftime("JE-%Y-%m-")
            # Transaction-level advisory lock serializes automatic numbering per company/month.
            session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"je-number:{company}:{prefix}"})
            existing = session.query(JournalEntryDraft.je_number).filter(JournalEntryDraft.management_client_id == company, JournalEntryDraft.je_number.like(prefix + "%")).all()
            highest = max((int(n[len(prefix):]) for (n,) in existing if n[len(prefix):].isdigit()), default=0)
            draft_data = dict(draft_data, je_number=f"{prefix}{highest+1:05d}")
        draft = JournalEntryDraft(
            **{k: v for k, v in draft_data.items() if k in CRUD_FIELDS_JE_DRAFT and k not in ("total_debit", "total_credit")},
            total_debit=total_debit,
            total_credit=total_credit,
            created_by=created_by,
        )
        if source_row_id:
            set_journal_voucher_origin(session, "IMP")
        session.add(draft)
        session.flush()  # isi draft.id sebelum dipakai FK baris di bawah
        if source_row is not None:
            source_row.draft_id=draft.id
            source_row.je_number=draft.je_number
            source_row.edited_by=created_by
            source_row.edited_at=datetime.now(timezone.utc)

        for idx, line in enumerate(lines_data, start=1):
            session.add(JournalEntryDraftLine(
                **{k: v for k, v in line.items() if k in CRUD_FIELDS_JE_DRAFT_LINE and k not in ("line_no","draft_id","client_id")},
                draft_id=draft.id,
                client_id=draft.client_id,
                line_no=line.get("line_no") or idx,
                created_by=created_by,
            ))

        session.add(JournalEntryActivityLog(
            client_id=draft.client_id,
            draft_id=draft.id,
            je_number=draft.je_number,
            event_type="Created",
            description=(
                f"Journal entry {draft.je_number} dibuat dari file import ({draft_data.get('import_file_name') or draft.source_reference})."
                if draft.source_type == "Import" and draft.source_reference
                else f"Journal entry {draft.je_number} dibuat manual."
            ),
            status_snapshot=draft.status,
            performed_by=draft_data.get("created_by_name") or "System",
            created_by=created_by,
        ))

        session.commit()
        session.refresh(draft)
        hasil = _je_row_ke_dict(draft, CRUD_FIELDS_JE_DRAFT)
        hasil["lines"] = [
            _je_row_ke_dict(l, CRUD_FIELDS_JE_DRAFT_LINE)
            for l in session.query(JournalEntryDraftLine)
                .filter(JournalEntryDraftLine.draft_id == draft.id)
                .order_by(JournalEntryDraftLine.line_no)
                .all()
        ]
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error create draft+lines financial_transaction_journal_entry_drafts: {e}")
        return None
    finally:
        session.close()


# ============================================================
# FITUR TRANSACTIONS > OTHER -- memakai tabel Journal Entry (source_type="Other")
# ------------------------------------------------------------
# Jurnal halaman Other disimpan di financial_transaction_journal_entry_drafts
# (+ _draft_lines) dengan source_type = "Other". Status 'posted' otomatis
# dibaca Buku Besar / Financial Statements (lihat ambil_baris_jurnal_posted_
# transaksi, bagian "1) Journal Entry"). Alur status:
#   draft/pending/exception --approve--> approved --post--> posted
#   draft/pending/exception/approved --reject--> rejected --reopen--> draft
# ============================================================

JE_STATUS_BISA_APPROVE = ("draft", "pending", "exception")
JE_STATUS_BISA_POST = ("approved",)
JE_STATUS_BISA_REJECT = ("draft", "pending", "exception", "approved")
JE_STATUS_BISA_REOPEN = ("rejected",)
JE_STATUS_BISA_EDIT = ("draft", "pending", "exception", "rejected")
JE_STATUS_BISA_HAPUS = ("draft", "pending", "exception", "rejected")
_TOLERANSI_BALANCE_JE = Decimal("0.01")


def _validasi_posting_je_draft(session, draft: "JournalEntryDraft", lines: List["JournalEntryDraftLine"], coa_per: Optional[Dict[str, Any]] = None) -> List[str]:
    """Alasan draft JE TIDAK boleh diposting (list kosong = boleh). coa_per = simpanan COA per klien selama satu aksi massal."""
    coa_per = {} if coa_per is None else coa_per
    alasan: List[str] = []
    if len(lines) < 2:
        return ["Journal needs at least 2 lines."]
    tanpa_akun = [l.line_no for l in lines if not (l.account_code or "").strip()]
    if tanpa_akun:
        alasan.append(f"Line(s) {', '.join(map(str, tanpa_akun))} have no account code.")
    dua_sisi = [l.line_no for l in lines if Decimal(str(l.debit or 0)) > 0 and Decimal(str(l.credit or 0)) > 0]
    if dua_sisi:
        alasan.append(f"Line(s) {', '.join(map(str, dua_sisi))} fill both debit and credit.")
    kosong = [l.line_no for l in lines if Decimal(str(l.debit or 0)) == 0 and Decimal(str(l.credit or 0)) == 0]
    if kosong:
        alasan.append(f"Line(s) {', '.join(map(str, kosong))} have no amount.")
    debit = sum((Decimal(str(l.debit or 0)) for l in lines), Decimal(0))
    kredit = sum((Decimal(str(l.credit or 0)) for l in lines), Decimal(0))
    if abs(debit - kredit) > _TOLERANSI_BALANCE_JE:
        alasan.append(f"Journal is not balanced (debit {debit:,.2f} vs credit {kredit:,.2f}).")
    if debit <= 0:
        alasan.append("Journal total must be positive.")
    if any(l.debit < 0 or l.credit < 0 for l in lines):
        alasan.append("Negative debit or credit is not allowed.")
    # Kalau klien punya master COA, semua akun jurnal WAJIB ada di COA-nya.
    if draft.management_client_id:
        if draft.management_client_id not in coa_per:
            coa_per[draft.management_client_id] = ({
                r[0] for r in session.query(ManagementClientCoa.acc_no).filter(
                    ManagementClientCoa.client_id == draft.management_client_id,
                    ManagementClientCoa.deleted_at.is_(None), ManagementClientCoa.is_active.is_(True),
                ).all()
            }, peta_kode_ke_acc_no(draft.management_client_id, session=session))
        coa, peta_coa = coa_per[draft.management_client_id]
        if not coa:
            alasan.append("Configure an active chart of accounts before posting.")
        if coa:
            # Baris yang masih memakai kode lama klien (source_acc_no) diubah ke acc_no dulu.
            for l in lines:
                normalisasi_kode_objek(l, "account_code", "account_name", peta_coa)
            tidak_ada = sorted({l.account_code for l in lines if l.account_code and l.account_code not in coa})
            if tidak_ada:
                alasan.append(f"Account(s) not found in the client's chart of accounts: {', '.join(tidak_ada)}.")
    return alasan


def _log_je(session, draft: "JournalEntryDraft", event_type: str, deskripsi: str, oleh_nama: Optional[str], oleh_id: Optional[str]) -> None:
    session.add(JournalEntryActivityLog(
        client_id=draft.client_id, draft_id=draft.id, je_number=draft.je_number,
        event_type=event_type, description=deskripsi, status_snapshot=draft.status,
        performed_by=oleh_nama or "System", created_by=oleh_id,
    ))


def list_je_drafts_with_lines(
    client_id: Optional[str] = None,
    source_type: Optional[str] = None,
    status: Optional[str] = None,
    management_client_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Daftar draft JE LENGKAP dengan baris debit/kreditnya (1 query untuk
    semua baris, bukan N+1) -- dipakai 6 tab halaman Other."""
    session = SessionLocal()
    try:
        q = session.query(JournalEntryDraft).filter(JournalEntryDraft.deleted_at.is_(None))
        if management_client_id:
            q = q.filter(JournalEntryDraft.management_client_id == management_client_id)
        if client_id:
            q = q.filter(JournalEntryDraft.client_id == client_id)
        if source_type:
            q = q.filter(JournalEntryDraft.source_type == source_type)
        if status:
            q = q.filter(func.lower(JournalEntryDraft.status) == status.lower())
        drafts = q.order_by(JournalEntryDraft.entry_date.desc(), JournalEntryDraft.je_number.desc()).all()
        if not drafts:
            return []
        lines_per: Dict[str, List[Dict[str, Any]]] = {}
        for l in session.query(JournalEntryDraftLine).filter(
            JournalEntryDraftLine.draft_id.in_([d.id for d in drafts]),
            JournalEntryDraftLine.deleted_at.is_(None),
        ).order_by(JournalEntryDraftLine.draft_id, JournalEntryDraftLine.line_no).all():
            lines_per.setdefault(l.draft_id, []).append(_je_row_ke_dict(l, CRUD_FIELDS_JE_DRAFT_LINE))
        hasil = []
        for d in drafts:
            row = _je_row_ke_dict(d, CRUD_FIELDS_JE_DRAFT)
            row["lines"] = lines_per.get(d.id, [])
            hasil.append(row)
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error list draft+lines financial_transaction_journal_entry_drafts: {e}")
        return []
    finally:
        session.close()


def ubah_status_je_drafts(
    draft_ids: List[str],
    aksi: str,
    oleh_nama: Optional[str],
    oleh_id: Optional[str] = None,
    posting_date: Optional[date] = None,
    alasan: Optional[str] = None,
    warnings_acknowledged: bool = False,
    batch_ids: Optional[List[str]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Ubah status banyak draft JE sekaligus (1 transaksi DB). Draft yang tidak
    memenuhi syarat dilewati (`skipped` + alasan), sisanya tetap diproses.

    approve : draft/pending/exception -> approved
    post    : approved -> posted (divalidasi: >=2 baris, akun lengkap, tiap baris
              satu sisi, debit = kredit, akun ada di COA klien); posting_date
              default = entry_date
    reject  : draft/pending/exception/approved -> rejected (alasan -> notes)
    reopen  : rejected -> draft
    """
    if aksi not in ("approve", "post", "reject", "reopen"):
        raise ValueError("aksi harus 'approve', 'post', 'reject' atau 'reopen'.")
    from modules.transactions import je_controls as ctl
    session = SessionLocal()
    hasil: Dict[str, List[Dict[str, Any]]] = {"done": [], "skipped": []}
    try:
        drafts = {
            d.id: d for d in session.query(JournalEntryDraft).filter(
                JournalEntryDraft.id.in_(draft_ids), JournalEntryDraft.deleted_at.is_(None)
            ).order_by(JournalEntryDraft.id).with_for_update().all()
        }
        lines_per: Dict[str, List[JournalEntryDraftLine]] = {}
        if drafts and aksi == "post":
            for l in session.query(JournalEntryDraftLine).filter(
                JournalEntryDraftLine.draft_id.in_(list(drafts)), JournalEntryDraftLine.deleted_at.is_(None)
            ).order_by(JournalEntryDraftLine.line_no).all():
                lines_per.setdefault(l.draft_id, []).append(l)

        sekarang = datetime.now(timezone.utc)
        # Riwayat pembanding dibaca sekali untuk semua jurnal, sebelum ada yang berubah status.
        peringatan = ctl.warnings_for_many(session, list(drafts.values()), lines_per, batch_ids or draft_ids) if drafts and aksi == "post" else {}
        coa_per: Dict[str, Tuple[set, Dict[str, Tuple[str, str]]]] = {}
        # Pemeriksaan yang jawabannya sama untuk banyak jurnal cukup sekali per transaksi (kunci perusahaan dipegang sampai commit).
        ingat: Dict[Any, Any] = {}

        def sekali(kunci, hitung):
            if kunci not in ingat:
                ingat[kunci] = hitung()
            return ingat[kunci]

        # Nomor jurnal buku besar terbit saat posting, jadi urutannya mengikuti tanggal dan nomor JE, bukan urutan klik.
        if aksi == "post":
            urut = lambda i: ((d := drafts.get(i)) is None, str(d.entry_date) if d else "", d.je_number or "" if d else "")
            draft_ids = sorted(draft_ids, key=urut)
        for draft_id in dict.fromkeys(draft_ids):
            d = drafts.get(draft_id)
            if d is None:
                hasil["skipped"].append({"id": draft_id, "je_number": None, "reason": "Journal not found."})
                continue
            status_lama = (d.status or "").lower()
            if aksi in ("approve", "post"):
                cid, tgl_post = d.management_client_id, posting_date or d.posting_date
                sekali(("kunci", cid), lambda: je_company_lock(session, cid) or True)
                reason = sekali(("periode", cid, d.entry_date, tgl_post), lambda: ctl.lock_reason(session, cid, d.entry_date, tgl_post))
                if reason:
                    hasil["skipped"].append({"id": draft_id, "je_number": d.je_number, "reason": reason})
                    continue
                if d.auto_reverse and (not d.is_adjustment or d.adjustment_category != "Accrual" or d.reversal_of):
                    hasil["skipped"].append({"id": draft_id, "je_number": d.je_number, "reason": "Auto reversal requires an accrual adjustment."})
                    continue
                if not sekali(("sendiri", cid), lambda: ctl.allow_self(session, cid)):
                    if aksi == "approve" and not ctl.independent_approval(d.created_by, oleh_id):
                        hasil["skipped"].append({"id": draft_id, "je_number": d.je_number, "reason": "Maker cannot approve this journal (or creator identity is missing)."})
                        continue
                    if aksi == "post" and not ctl.independent_approval(d.created_by, d.approved_by_id):
                        hasil["skipped"].append({"id": draft_id, "je_number": d.je_number, "reason": "Independent approval required. Reject/reopen and approve again."})
                        continue
            if aksi == "approve":
                if status_lama not in JE_STATUS_BISA_APPROVE:
                    hasil["skipped"].append({"id": draft_id, "je_number": d.je_number, "reason": f"Status '{d.status}' cannot be approved."})
                    continue
                d.status = "approved"
                d.approved_by_name = oleh_nama
                d.approved_by_id = oleh_id
                _log_je(session, d, "Approved", f"Journal {d.je_number} approved.", oleh_nama, oleh_id)
            elif aksi == "post":
                if status_lama not in JE_STATUS_BISA_POST:
                    pesan = "Approve the journal first." if status_lama in JE_STATUS_BISA_APPROVE else f"Status '{d.status}' cannot be posted."
                    hasil["skipped"].append({"id": draft_id, "je_number": d.je_number, "reason": pesan})
                    continue
                from modules.transactions.advanced_models import EvidencePolicy
                jenis = ["*", d.source_type, "Adjustment:" + str(d.adjustment_category or "")]
                evidence_required = sekali(("bukti", cid, *jenis), lambda: session.query(EvidencePolicy.id).filter(
                    EvidencePolicy.client_id == cid,
                    EvidencePolicy.required.is_(True),
                    EvidencePolicy.source_type.in_(jenis)
                ).first())
                if evidence_required and not d.reversal_of and not session.query(JeAttachment.id).filter(JeAttachment.draft_id==d.id).first():
                    hasil["skipped"].append({"id":draft_id,"je_number":d.je_number,"reason":"Supporting attachment required by company policy."})
                    continue
                masalah = _validasi_posting_je_draft(session, d, lines_per.get(draft_id, []), coa_per)
                if masalah:
                    hasil["skipped"].append({"id": draft_id, "je_number": d.je_number, "reason": " ".join(masalah)})
                    continue
                d.total_debit = sum((l.debit for l in lines_per.get(draft_id, [])), Decimal(0))
                d.total_credit = sum((l.credit for l in lines_per.get(draft_id, [])), Decimal(0))
                flags = peringatan.get(draft_id, [])
                if flags and not warnings_acknowledged:
                    hasil["skipped"].append({"id": draft_id, "je_number": d.je_number, "reason": "Pre-post review required: " + " ".join(flags)})
                    continue
                if flags:
                    _log_je(session, d, "RiskReview", "Warnings acknowledged: " + " ".join(flags), oleh_nama, oleh_id)
                d.status = "posted"
                d.posted_at = sekarang
                d.posted_by = oleh_id
                d.posting_date = posting_date or d.posting_date or d.entry_date
                ctl.schedule_reversal(session, d)
                _log_je(session, d, "Posted", f"Journal {d.je_number} posted to the general ledger.", oleh_nama, oleh_id)
                session.flush()  # nomor terbit satu per satu sesuai urutan di atas
            elif aksi == "reject":
                if status_lama not in JE_STATUS_BISA_REJECT:
                    hasil["skipped"].append({"id": draft_id, "je_number": d.je_number, "reason": f"Status '{d.status}' cannot be rejected."})
                    continue
                d.status = "rejected"
                d.approved_by_id = None
                d.approved_by_name = None
                if alasan:
                    d.notes = alasan
                _log_je(session, d, "Rejected", f"Journal {d.je_number} rejected." + (f" Reason: {alasan}" if alasan else ""), oleh_nama, oleh_id)
            else:  # reopen
                if status_lama not in JE_STATUS_BISA_REOPEN:
                    hasil["skipped"].append({"id": draft_id, "je_number": d.je_number, "reason": f"Status '{d.status}' cannot be reopened."})
                    continue
                d.status = "draft"
                d.approved_by_name = None
                _log_je(session, d, "Reopened", f"Journal {d.je_number} reopened as draft.", oleh_nama, oleh_id)
            d.edited_at = sekarang
            d.edited_by = oleh_id
            hasil["done"].append(_je_row_ke_dict(d, CRUD_FIELDS_JE_DRAFT))
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error {aksi} journal entry drafts: {e}")
        raise
    finally:
        session.close()


def update_je_draft_with_lines(
    draft_id: str,
    draft_data: Dict[str, Any],
    lines_data: Optional[List[Dict[str, Any]]],
    oleh_nama: Optional[str] = None,
    updated_by: Optional[str] = None,
) -> Dict[str, Any]:
    """Edit header (+ ganti seluruh baris kalau `lines_data` diisi) draft JE
    yang belum diposting, atomik. Mengembalikan {"ok": bool, "reason": str|None,
    "data": dict|None}. Baris lama dihapus permanen lalu diganti baris baru
    (UniqueConstraint(draft_id, line_no) membuat soft-delete tidak cocok);
    jejaknya tercatat di activity log."""
    session = SessionLocal()
    try:
        d = session.query(JournalEntryDraft).filter(
            JournalEntryDraft.id == draft_id, JournalEntryDraft.deleted_at.is_(None)
        ).with_for_update().first()
        if d is None:
            return {"ok": False, "reason": "NOT_FOUND", "data": None}
        if (d.status or "").lower() not in JE_STATUS_BISA_EDIT:
            return {"ok": False, "reason": f"Status '{d.status}' cannot be edited.", "data": None}

        bolehkan = {"entry_date", "posting_date", "period_label", "description", "source_reference", "notes", "currency", "je_number", "is_adjustment", "adjustment_category", "auto_reverse"}
        for k, v in draft_data.items():
            if k in bolehkan:
                setattr(d, k, v)

        if lines_data is not None:
            session.query(JournalEntryDraftLine).filter(JournalEntryDraftLine.draft_id == d.id).delete(synchronize_session=False)
            session.flush()
            for idx, line in enumerate(lines_data, start=1):
                session.add(JournalEntryDraftLine(
                    **{k: v for k, v in line.items() if k in CRUD_FIELDS_JE_DRAFT_LINE and k not in ("line_no", "draft_id", "client_id")},
                    draft_id=d.id, client_id=d.client_id, line_no=idx, created_by=updated_by,
                ))
            d.total_debit = sum((Decimal(str(l.get("debit") or 0)) for l in lines_data), Decimal(0))
            d.total_credit = sum((Decimal(str(l.get("credit") or 0)) for l in lines_data), Decimal(0))

        d.edited_at = datetime.now(timezone.utc)
        d.edited_by = updated_by
        _log_je(session, d, "Edited", f"Journal {d.je_number} edited.", oleh_nama, updated_by)
        session.commit()
        session.refresh(d)
        row = _je_row_ke_dict(d, CRUD_FIELDS_JE_DRAFT)
        row["lines"] = [
            _je_row_ke_dict(l, CRUD_FIELDS_JE_DRAFT_LINE)
            for l in session.query(JournalEntryDraftLine).filter(JournalEntryDraftLine.draft_id == d.id)
            .order_by(JournalEntryDraftLine.line_no).all()
        ]
        return {"ok": True, "reason": None, "data": row}
    except IntegrityError as e:
        session.rollback()
        print(f"Error update draft+lines (integrity): {e}")
        return {"ok": False, "reason": "DUPLICATE_JE_NUMBER", "data": None}
    except Exception as e:
        session.rollback()
        print(f"Error update draft+lines financial_transaction_journal_entry_drafts: {e}")
        return {"ok": False, "reason": "DB_ERROR", "data": None}
    finally:
        session.close()


def hapus_je_drafts(draft_ids: List[str], oleh_nama: Optional[str], oleh_id: Optional[str]) -> Dict[str, List[Dict[str, Any]]]:
    """Soft-delete banyak draft JE -- HANYA yang belum diposting/approved."""
    session = SessionLocal()
    hasil: Dict[str, List[Dict[str, Any]]] = {"done": [], "skipped": []}
    try:
        sekarang = datetime.now(timezone.utc)
        for d in session.query(JournalEntryDraft).filter(
            JournalEntryDraft.id.in_(draft_ids), JournalEntryDraft.deleted_at.is_(None)
        ).order_by(JournalEntryDraft.id).with_for_update().all():
            if (d.status or "").lower() not in JE_STATUS_BISA_HAPUS:
                hasil["skipped"].append({"id": d.id, "je_number": d.je_number, "reason": f"Status '{d.status}' cannot be deleted."})
                continue
            d.deleted_at = sekarang
            d.deleted_by = oleh_id
            _log_je(session, d, "Deleted", f"Journal {d.je_number} deleted.", oleh_nama, oleh_id)
            hasil["done"].append({"id": d.id, "je_number": d.je_number})
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error hapus journal entry drafts: {e}")
        raise
    finally:
        session.close()


# ============================================================
# FITUR TRANSACTIONS > PURCHASE -- CRUD 4 tabel
# financial_transaction_purchase_* (DDL: root/ddl-table). Bentuk kolom
# audit SAMA persis dengan Sales/Journal Entry (id, created_at/by,
# edited_at/by, deleted_at/by), helper generic-nya juga pola yang sama --
# sengaja dipisah nama (_purchase_crud_*, bukan dipakai ulang lintas
# fitur) supaya tiap fitur tetap berdiri sendiri, sama alasannya dengan
# _je_crud_* vs _sales_crud_*.

def _purchase_row_ke_dict(obj, fields: List[str]) -> Dict[str, Any]:
    data = {kolom: getattr(obj, kolom) for kolom in fields}
    if isinstance(obj, PurchaseTransaction):
        data.update(journal_voucher_fields(obj))
    data.update({
        "id": obj.id,
        "created_at": obj.created_at,
        "created_by": obj.created_by,
        "edited_at": obj.edited_at,
        "edited_by": obj.edited_by,
        "aktif": obj.deleted_at is None,
    })
    return data


def _purchase_crud_create(model, fields: List[str], data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    session = SessionLocal()
    try:
        obj = model(**{k: v for k, v in data.items() if k in fields}, created_by=created_by)
        session.add(obj)
        session.flush()
        hasil = _purchase_row_ke_dict(obj, fields)
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error create {model.__tablename__}: {e}")
        return None
    finally:
        session.close()


def _purchase_crud_get_by_id(model, fields: List[str], row_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    session = SessionLocal()
    try:
        query = session.query(model).filter(model.id == row_id)
        if not termasuk_nonaktif:
            query = query.filter(model.deleted_at.is_(None))
        obj = query.first()
        return _purchase_row_ke_dict(obj, fields) if obj else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()


def _purchase_crud_list(model, fields: List[str], filters: Optional[Dict[str, Any]] = None, termasuk_nonaktif: bool = False,
                        kondisi_tambahan: Optional[List[Any]] = None) -> List[Dict[str, Any]]:
    session = SessionLocal()
    try:
        query = session.query(model)
        for kolom, nilai in (filters or {}).items():
            if nilai is not None:
                query = query.filter(getattr(model, kolom) == nilai)
        for kondisi in kondisi_tambahan or []:
            query = query.filter(kondisi)
        if not termasuk_nonaktif:
            query = query.filter(model.deleted_at.is_(None))
        return [_purchase_row_ke_dict(obj, fields) for obj in query.order_by(model.created_at.desc()).all()]
    except Exception:
        session.rollback()
        return []
    finally:
        session.close()


def _purchase_crud_update(model, fields: List[str], row_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    session = SessionLocal()
    try:
        obj = session.query(model).filter(model.id == row_id, model.deleted_at.is_(None)).first()
        if not obj:
            return None
        for kolom, nilai in data.items():
            if kolom in fields:
                setattr(obj, kolom, nilai)
        obj.edited_at = datetime.now(timezone.utc)
        obj.edited_by = updated_by
        hasil = _purchase_row_ke_dict(obj, fields)
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error update {model.__tablename__}: {e}")
        return None
    finally:
        session.close()


def _purchase_crud_soft_delete(model, row_id: str, deleted_by: Optional[str] = None) -> bool:
    session = SessionLocal()
    try:
        obj = session.query(model).filter(model.id == row_id, model.deleted_at.is_(None)).first()
        if not obj:
            return False
        obj.deleted_at = datetime.now(timezone.utc)
        obj.deleted_by = deleted_by
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error soft-delete {model.__tablename__}: {e}")
        return False
    finally:
        session.close()


# --- 1) financial_transaction_purchase_source_records ---

CRUD_FIELDS_PURCHASE_SOURCE_RECORD = [
    "client_id", "source_code", "source_type", "vendor_name", "vendor_code",
    "source_date", "invoice_number", "po_number", "description", "amount",
    "tax_amount", "total_amount", "currency", "status", "validation_status",
    "period_label",
]

def create_purchase_source_record(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _purchase_crud_create(PurchaseSourceRecord, CRUD_FIELDS_PURCHASE_SOURCE_RECORD, data, created_by)

def get_purchase_source_record_by_id(source_record_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _purchase_crud_get_by_id(PurchaseSourceRecord, CRUD_FIELDS_PURCHASE_SOURCE_RECORD, source_record_id, termasuk_nonaktif)

def get_purchase_source_record_by_client_and_code(client_id: Optional[str], source_code: str) -> Optional[Dict[str, Any]]:
    """Pre-check UniqueConstraint(client_id, source_code) sebelum insert,
    pola sama seperti get_je_source_record_by_client_and_code()."""
    session = SessionLocal()
    try:
        obj = session.query(PurchaseSourceRecord).filter(
            PurchaseSourceRecord.client_id == client_id,
            PurchaseSourceRecord.source_code == source_code,
            PurchaseSourceRecord.deleted_at.is_(None),
        ).first()
        return _purchase_row_ke_dict(obj, CRUD_FIELDS_PURCHASE_SOURCE_RECORD) if obj else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()

def _filter_company_purchase(management_client_id: Optional[str]):
    """Subquery id transaksi purchase milik 1 company (management_clients.id)
    -- dipakai filter company untuk source_records & exceptions, yang (beda
    dari purchase_transactions) TIDAK punya kolom management_client_id
    sendiri. None kalau filter company tidak diminta."""
    if management_client_id is None:
        return None
    return select(PurchaseTransaction.id, PurchaseTransaction.source_record_id).where(
        PurchaseTransaction.management_client_id == management_client_id
    ).subquery()

def list_purchase_source_records(client_id: Optional[str] = None, source_type: Optional[str] = None, status: Optional[str] = None, termasuk_nonaktif: bool = False,
                                 management_client_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """client_id = id_user (akun yang login); management_client_id = company
    (dropdown "Switch Company") -- source record ikut company transaksi yang
    dibuat darinya (purchase_transactions.source_record_id). Source record
    yang belum jadi transaksi tidak punya company, jadi tidak ikut terfilter."""
    tx = _filter_company_purchase(management_client_id)
    hasil = _purchase_crud_list(
        PurchaseSourceRecord, CRUD_FIELDS_PURCHASE_SOURCE_RECORD,
        {"client_id": client_id, "source_type": source_type, "status": status},
        termasuk_nonaktif,
        kondisi_tambahan=None if tx is None else [PurchaseSourceRecord.id.in_(select(tx.c.source_record_id))],
    )
    # relatedPurchaseId (frontend) TIDAK disimpan sebagai kolom (hindari FK
    # sirkular, lihat catatan di DDL) -- dicari lewat reverse query 1x per
    # panggilan, bukan per-baris (N+1), lalu ditempel ke tiap record.
    if hasil:
        session = SessionLocal()
        try:
            ids = [r["id"] for r in hasil]
            baris = session.query(PurchaseTransaction.id, PurchaseTransaction.source_record_id).filter(
                PurchaseTransaction.source_record_id.in_(ids),
                PurchaseTransaction.deleted_at.is_(None),
            ).all()
            peta = {src_id: tx_id for tx_id, src_id in baris}
            for r in hasil:
                r["related_transaction_id"] = peta.get(r["id"])
        except Exception:
            session.rollback()
            for r in hasil:
                r["related_transaction_id"] = None
        finally:
            session.close()
    return hasil

def update_purchase_source_record(source_record_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _purchase_crud_update(PurchaseSourceRecord, CRUD_FIELDS_PURCHASE_SOURCE_RECORD, source_record_id, data, updated_by)

def soft_delete_purchase_source_record(source_record_id: str, deleted_by: Optional[str] = None) -> bool:
    return _purchase_crud_soft_delete(PurchaseSourceRecord, source_record_id, deleted_by)


# --- 2) financial_transaction_purchase_transactions ---

CRUD_FIELDS_PURCHASE_TRANSACTION = [
    "client_id", "management_client_id", "purchase_no", "purchase_date", "invoice_date", "invoice_number",
    "po_number", "vendor_name", "vendor_code", "source_doc_type", "source_ref",
    "source_record_id", "description", "category", "subtotal", "discount",
    "tax_amount", "total", "accounts_payable", "currency", "payment_status",
    "payment_terms", "due_date", "status", "period_label", "created_by_name",
    "approved_by_name", "posted_by_name", "notes", "journal_entry_id",
    "posting_date", "posted_at",
    "ap_account_code", "ap_account_name", "tax_account_code", "tax_account_name", "approved_at",
    "tax_type", "tax_inclusive", "exchange_rate", "foreign_amount",
    "branch", "department", "project", "cost_center",
]

def create_purchase_transaction(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    # Akun AP/PPN yang kosong diisi dari Settings > Account Mapping klien.
    data = dict(data)
    if data.get("management_client_id"):
        lengkapi_akun_purchase(data, [], akun_purchase_setting(data["management_client_id"]))
    return _purchase_crud_create(PurchaseTransaction, CRUD_FIELDS_PURCHASE_TRANSACTION, data, created_by)

def get_purchase_transaction_by_id(transaction_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _purchase_crud_get_by_id(PurchaseTransaction, CRUD_FIELDS_PURCHASE_TRANSACTION, transaction_id, termasuk_nonaktif)

def purchase_number_reserved():
    """Same predicate as the partial unique index: only never-finalized deleted drafts release numbers."""
    P = PurchaseTransaction
    return ~(P.deleted_at.is_not(None) & (P.status == "draft") & P.posted_at.is_(None)
             & P.posting_date.is_(None) & P.journal_entry_id.is_(None)
             & P.approved_at.is_(None) & P.is_opening_balance.is_(False))


def get_purchase_transaction_by_client_and_no(client_id: Optional[str], purchase_no: str) -> Optional[Dict[str, Any]]:
    """Pre-check UniqueConstraint(client_id, purchase_no) sebelum insert,
    pola sama seperti get_sales_invoice_by_client_and_no()."""
    session = SessionLocal()
    try:
        obj = session.query(PurchaseTransaction).filter(
            PurchaseTransaction.client_id == client_id,
            PurchaseTransaction.purchase_no == purchase_no,
            purchase_number_reserved(),
        ).first()
        return _purchase_row_ke_dict(obj, CRUD_FIELDS_PURCHASE_TRANSACTION) if obj else None
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()

def list_purchase_transactions(client_id: Optional[str] = None, status: Optional[str] = None, termasuk_nonaktif: bool = False,
                               management_client_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """client_id = id_user (akun yang login); management_client_id = company
    (dropdown "Switch Company") -- filter yang dipakai semua tab Purchase."""
    return _purchase_crud_list(
        PurchaseTransaction, CRUD_FIELDS_PURCHASE_TRANSACTION,
        {"client_id": client_id, "status": status, "management_client_id": management_client_id},
        termasuk_nonaktif,
        # Bill saldo awal (import Opening AP) hanya tampil di AP, bukan di menu Purchase.
        kondisi_tambahan=[PurchaseTransaction.is_opening_balance.is_(False)],
    )

def update_purchase_transaction(transaction_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _purchase_crud_update(PurchaseTransaction, CRUD_FIELDS_PURCHASE_TRANSACTION, transaction_id, data, updated_by)

def soft_delete_purchase_transaction(transaction_id: str, deleted_by: Optional[str] = None) -> bool:
    return _purchase_crud_soft_delete(PurchaseTransaction, transaction_id, deleted_by)


PURCHASE_STATUS_BISA_HAPUS = ("draft", "pending_review", "exception", "rejected")


def soft_delete_purchase_transaction_checked(transaction_id: str, deleted_by: Optional[str] = None) -> Dict[str, Any]:
    """Soft-delete transaksi pembelian HANYA kalau statusnya belum approved/posted.
    Mengembalikan {"ok": bool, "reason": "NOT_FOUND" | "INVALID_STATUS" | None, "status": str | None}."""
    session = SessionLocal()
    try:
        obj = session.query(PurchaseTransaction).filter(
            PurchaseTransaction.id == transaction_id, PurchaseTransaction.deleted_at.is_(None)
        ).with_for_update().first()
        if not obj:
            return {"ok": False, "reason": "NOT_FOUND", "status": None}
        status = (obj.status or "").lower()
        if status not in PURCHASE_STATUS_BISA_HAPUS:
            return {"ok": False, "reason": "INVALID_STATUS", "status": obj.status}
        obj.deleted_at = datetime.now(timezone.utc)
        obj.deleted_by = deleted_by
        session.commit()
        return {"ok": True, "reason": None, "status": obj.status}
    except Exception as e:
        session.rollback()
        print(f"Error soft-delete checked purchase transaction: {e}")
        return {"ok": False, "reason": "DB_ERROR", "status": None}
    finally:
        session.close()


# --- 3) financial_transaction_purchase_transaction_lines ---

CRUD_FIELDS_PURCHASE_TRANSACTION_LINE = [
    "transaction_id", "client_id", "line_no", "item_code", "description",
    "quantity", "unit", "unit_price", "discount", "tax_rate", "tax_amount",
    "subtotal", "total", "account_code", "account_name",
    "discount_type", "discount_value", "input_unit_price",
]

def create_purchase_transaction_line(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _purchase_crud_create(PurchaseTransactionLine, CRUD_FIELDS_PURCHASE_TRANSACTION_LINE, data, created_by)

def get_purchase_transaction_line_by_id(line_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _purchase_crud_get_by_id(PurchaseTransactionLine, CRUD_FIELDS_PURCHASE_TRANSACTION_LINE, line_id, termasuk_nonaktif)

def list_purchase_transaction_lines(transaction_id: Optional[str] = None, client_id: Optional[str] = None, termasuk_nonaktif: bool = False) -> List[Dict[str, Any]]:
    return _purchase_crud_list(
        PurchaseTransactionLine, CRUD_FIELDS_PURCHASE_TRANSACTION_LINE,
        {"transaction_id": transaction_id, "client_id": client_id},
        termasuk_nonaktif,
    )

def update_purchase_transaction_line(line_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _purchase_crud_update(PurchaseTransactionLine, CRUD_FIELDS_PURCHASE_TRANSACTION_LINE, line_id, data, updated_by)

def soft_delete_purchase_transaction_line(line_id: str, deleted_by: Optional[str] = None) -> bool:
    return _purchase_crud_soft_delete(PurchaseTransactionLine, line_id, deleted_by)


# --- 4) financial_transaction_purchase_exceptions ---

CRUD_FIELDS_PURCHASE_EXCEPTION = [
    "client_id", "transaction_id", "source_record_id", "exception_type",
    "severity", "status", "vendor_name", "invoice_number", "purchase_date",
    "amount", "currency", "description", "detected_at", "assigned_to",
    "resolution", "resolved_at", "period_label",
]

def create_purchase_exception(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _purchase_crud_create(PurchaseException, CRUD_FIELDS_PURCHASE_EXCEPTION, data, created_by)

def get_purchase_exception_by_id(exception_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _purchase_crud_get_by_id(PurchaseException, CRUD_FIELDS_PURCHASE_EXCEPTION, exception_id, termasuk_nonaktif)

def list_purchase_exceptions(client_id: Optional[str] = None, status: Optional[str] = None, termasuk_nonaktif: bool = False,
                             management_client_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """management_client_id = company -- exception ikut company transaksinya
    (lewat transaction_id, atau source_record_id yang sudah jadi transaksi)."""
    tx = _filter_company_purchase(management_client_id)
    return _purchase_crud_list(
        PurchaseException, CRUD_FIELDS_PURCHASE_EXCEPTION,
        {"client_id": client_id, "status": status},
        termasuk_nonaktif,
        kondisi_tambahan=None if tx is None else [or_(
            PurchaseException.transaction_id.in_(select(tx.c.id)),
            PurchaseException.source_record_id.in_(select(tx.c.source_record_id)),
        )],
    )

def update_purchase_exception(exception_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _purchase_crud_update(PurchaseException, CRUD_FIELDS_PURCHASE_EXCEPTION, exception_id, data, updated_by)

def soft_delete_purchase_exception(exception_id: str, deleted_by: Optional[str] = None) -> bool:
    return _purchase_crud_soft_delete(PurchaseException, exception_id, deleted_by)


_AKUN_DEFAULT_PURCHASE = {
    "ppn_masukan": ("1300", "VAT Recoverable (Input Tax)"),
    "hutang": ("2100", "Accounts Payable"),
}


# Status yang boleh di-approve / di-post (alur Approve -> Post, lihat
# modules/transactions/purchase_v1.py POST /transactions/approve & /post).
PURCHASE_STATUS_BISA_APPROVE = ("draft", "pending_review", "exception")
PURCHASE_STATUS_BISA_POST = ("approved", "pending_posting")
_TOLERANSI_BALANCE_PURCHASE = Decimal("1")


# --- 4b) financial_transaction_purchase_source_files / _source_rows ---
# Versi Purchase dari CRUD sales_source_files/_rows (tab Source Data).

CRUD_FIELDS_PURCHASE_SOURCE_FILE = [
    "client_id", "management_client_id", "file_name", "file_type", "period_label", "vendor_hint",
    "rows_detected", "rows_valid", "rows_invalid", "duplicate_count", "status_ekstraksi",
    "status_mapping", "confidence_score", "dpp_total", "ppn_total", "grand_total",
    "extraction_duration_ms", "ai_model_version", "mapping_rules", "template_id",
    "processed_by", "uploaded_at", "uploaded_by",
]

def create_purchase_source_file(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _purchase_crud_create(PurchaseSourceFile, CRUD_FIELDS_PURCHASE_SOURCE_FILE, data, created_by)

def get_purchase_source_file_by_id(source_file_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _purchase_crud_get_by_id(PurchaseSourceFile, CRUD_FIELDS_PURCHASE_SOURCE_FILE, source_file_id, termasuk_nonaktif)

def list_purchase_source_files(management_client_id: Optional[str] = None, termasuk_nonaktif: bool = False) -> List[Dict[str, Any]]:
    return _purchase_crud_list(PurchaseSourceFile, CRUD_FIELDS_PURCHASE_SOURCE_FILE, {"management_client_id": management_client_id}, termasuk_nonaktif)

def update_purchase_source_file(source_file_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _purchase_crud_update(PurchaseSourceFile, CRUD_FIELDS_PURCHASE_SOURCE_FILE, source_file_id, data, updated_by)

def soft_delete_purchase_source_file(source_file_id: str, deleted_by: Optional[str] = None) -> bool:
    return _purchase_crud_soft_delete(PurchaseSourceFile, source_file_id, deleted_by)


def hapus_total_purchase_source_file(source_file_id: str) -> Dict[str, Any]:
    """Purge raw staging only. Preserve every generated transaction and its audit history."""
    session=SessionLocal()
    try:
        source_file_id=str(uuid.UUID(str(source_file_id)))
        session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),{"key":"gouf-source-file:"+source_file_id})
        sf=session.query(PurchaseSourceFile).filter(PurchaseSourceFile.id==source_file_id,PurchaseSourceFile.deleted_at.is_(None)).with_for_update().first()
        if sf is None:return {"ok":False,"kode":"NOT_FOUND"}
        baris=session.query(PurchaseSourceRow.id, PurchaseSourceRow.transaction_id).filter(PurchaseSourceRow.source_file_id==source_file_id).with_for_update().all()
        linked_count = sum(1 for r in baris if r[1] is not None)
        if linked_count:
            return {"ok":False,"kode":"SOURCE_ALREADY_PROMOTED","jumlah":linked_count}
        from modules.transactions.newer_version import pulihkan_berkas   # versi lama yang digantikan file ini dikembalikan
        dipulihkan=pulihkan_berkas(session,"purchase",source_file_id,None)
        session.query(PurchaseSourceRow).filter(PurchaseSourceRow.source_file_id==source_file_id).delete(synchronize_session=False)
        session.query(PurchaseSourceFile).filter(PurchaseSourceFile.id==source_file_id).delete(synchronize_session=False)
        session.commit()
        return {"ok":True,"transaksi_dihapus":0,"baris_dihapus":len(baris),"versions_restored":dipulihkan}
    except Exception as e:
        session.rollback()
        print(f"Error hapus_total_purchase_source_file: {e}")
        return {"ok":False,"kode":"DB_ERROR"}
    finally:
        session.close()


CRUD_FIELDS_PURCHASE_SOURCE_ROW = [
    "source_file_id", "client_id", "row_no", "tanggal", "no_invoice", "nama_vendor", "vendor_code",
    "no_po", "cabang", "dpp", "ppn", "total", "is_valid", "validation_notes",
    "is_duplicate_candidate", "payload", "transaction_id",
]

def create_purchase_source_rows_bulk(rows: List[Dict[str, Any]], source_file_id: str, client_id: Optional[str], created_by: Optional[str] = None, chunk_size: int = 500) -> int:
    """Insert massal baris source_rows dalam SATU transaksi (semua-atau-tidak-sama-sekali:
    gagal di tengah = rollback, return 0) -- pola sama dengan create_sales_source_rows_bulk."""
    if not rows:
        return 0
    session = SessionLocal()
    try:
        payload = []
        for r in rows:
            item = {k: v for k, v in r.items() if k in CRUD_FIELDS_PURCHASE_SOURCE_ROW}
            item["source_file_id"] = source_file_id
            item["client_id"] = client_id
            item["created_by"] = created_by
            payload.append(item)
        for i in range(0, len(payload), chunk_size):
            session.bulk_insert_mappings(PurchaseSourceRow, payload[i:i + chunk_size])
        session.commit()
        return len(payload)
    except Exception as e:
        session.rollback()
        print(f"Error bulk create {PurchaseSourceRow.__tablename__}: {e}")
        return 0
    finally:
        session.close()

def get_purchase_source_row_by_id(source_row_id: str, termasuk_nonaktif: bool = False) -> Optional[Dict[str, Any]]:
    return _purchase_crud_get_by_id(PurchaseSourceRow, CRUD_FIELDS_PURCHASE_SOURCE_ROW, source_row_id, termasuk_nonaktif)

def hitung_purchase_baris_siap_dibuat(source_file_ids: List[str]) -> Dict[str, int]:
    """Jumlah baris staging per file yang MASIH bisa dibuat jadi transaksi (valid, bukan duplikat, belum punya
    transaction_id) -- aturan sama dengan promote_purchase_rows. Dipakai tombol Create All Transactions: kalau semua
    file bernilai 0, tombolnya disembunyikan. 1 query untuk semua file."""
    if not source_file_ids:
        return {}
    session = SessionLocal()
    try:
        q = session.query(PurchaseSourceRow.source_file_id, func.count(PurchaseSourceRow.id)).filter(
            PurchaseSourceRow.source_file_id.in_(source_file_ids),
            PurchaseSourceRow.deleted_at.is_(None),
            PurchaseSourceRow.transaction_id.is_(None),
            PurchaseSourceRow.is_valid.is_(True),
            or_(PurchaseSourceRow.is_duplicate_candidate.is_(False), PurchaseSourceRow.is_duplicate_candidate.is_(None)),
        ).group_by(PurchaseSourceRow.source_file_id)
        return {str(fid): int(n) for fid, n in q.all()}
    finally:
        session.close()

def list_purchase_source_rows(source_file_id: Optional[str] = None, termasuk_nonaktif: bool = False, dengan_payload: bool = True) -> List[Dict[str, Any]]:
    """Urut row_no naik (bukan created_at desc seperti list lain) supaya File Preview
    menampilkan baris sesuai urutan di file. dengan_payload=False membuang JSON
    item-item (berat) -- dipakai panel preview yang hanya butuh kolom ringkas."""
    hasil = _purchase_crud_list(PurchaseSourceRow, CRUD_FIELDS_PURCHASE_SOURCE_ROW, {"source_file_id": source_file_id}, termasuk_nonaktif)
    hasil.sort(key=lambda r: r.get("row_no") or 0)
    if not dengan_payload:
        for r in hasil:
            r.pop("payload", None)
    return hasil

def update_purchase_source_row(source_row_id: str, data: Dict[str, Any], updated_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _purchase_crud_update(PurchaseSourceRow, CRUD_FIELDS_PURCHASE_SOURCE_ROW, source_row_id, data, updated_by)


def promote_purchase_rows(source_file_id: str, user_id: Optional[str] = None) -> Dict[str, Any]:
    """[BARU] Tombol "Create Transaction" Source Data Purchase: naikkan baris staging VALID satu file jadi Purchase
    Transaction 'draft' + baris itemnya. Header & item dibaca dari kolom `payload` (diisi upload, lihat
    purchase_import_v1._baris_sumber) -- file asli tidak disimpan di server, jadi tidak dibaca ulang.

    Aturan dilewati (dihitung terpisah):
      - tidak valid / tidak punya payload lengkap (baris gagal ekstraksi)
      - duplikat (is_duplicate_candidate: no. pembelian sudah ada di DB/file saat upload)
      - sudah pernah dipromosikan (transaction_id terisi)
      - bentrok: no. pembelian SUDAH dipakai transaksi lain saat promote (dicek ulang karena bisa dibuat setelah
        upload, mis. input manual / file lain) -- juga menangkap no. dobel di dalam file ini
    Tiap baris = 1 transaksi DB atomik (transaksi + item + transaction_id staging); baris yang gagal tidak
    menggagalkan baris lain. Aman dipanggil ulang: baris yang sudah naik dilewati.
    Return {total_baris, transaksi_dibuat, dilewati_*, dilewati_gagal_insert, error_insert, sisa_belum_dibuat}."""
    session = SessionLocal()
    try:
        rows = session.query(
            PurchaseSourceRow.id, PurchaseSourceRow.row_no, PurchaseSourceRow.is_valid,
            PurchaseSourceRow.is_duplicate_candidate, PurchaseSourceRow.transaction_id, PurchaseSourceRow.payload,
        ).filter(
            PurchaseSourceRow.source_file_id == source_file_id, PurchaseSourceRow.deleted_at.is_(None),
        ).order_by(PurchaseSourceRow.row_no).all()
    finally:
        session.close()

    hasil = {
        "total_baris": len(rows), "transaksi_dibuat": 0, "dilewati_tidak_valid": 0, "dilewati_duplikat": 0,
        "dilewati_sudah_pernah_dipromosikan": 0, "dilewati_no_bentrok": 0, "dilewati_gagal_insert": 0,
        "error_insert": None, "sisa_belum_dibuat": 0, "transaksi": [],
    }

    def _tanggal(v: Any) -> Optional[date]:
        if not v:
            return None
        if isinstance(v, date):
            return v
        try:
            return date.fromisoformat(str(v)[:10])
        except ValueError:
            return None

    for (rid, row_no, valid, duplikat, transaction_id, payload) in rows:
        if transaction_id:
            hasil["dilewati_sudah_pernah_dipromosikan"] += 1
            continue
        header = (payload or {}).get("header") if isinstance(payload, dict) else None
        lines = (payload or {}).get("lines") if isinstance(payload, dict) else None
        if duplikat:
            hasil["dilewati_duplikat"] += 1
            continue
        if not valid or not header or not lines:
            hasil["dilewati_tidak_valid"] += 1
            continue
        data = dict(header)
        data["purchase_date"] = _tanggal(data.get("purchase_date"))
        data["due_date"] = _tanggal(data.get("due_date"))  # payload JSON menyimpan tanggal sebagai teks ISO
        # Cek ulang bentrok no. pembelian (client_id = pemilik transaksi, sama dengan cek saat upload).
        if get_purchase_transaction_by_client_and_no(data.get("client_id"), data["purchase_no"]):
            hasil["dilewati_no_bentrok"] += 1
            continue
        error_db: List[str] = []
        dibuat = create_purchase_transaction_with_lines(
            data, lines, created_by=user_id, error_out=error_db, source_row_id=str(rid),
        )
        if dibuat is None:
            pesan = error_db[0] if error_db else ""
            if "SOURCE_ROW_SUDAH_DIPROMOSIKAN" in pesan:
                hasil["dilewati_sudah_pernah_dipromosikan"] += 1
            elif "duplicate key" in pesan:
                hasil["dilewati_no_bentrok"] += 1
            else:
                hasil["dilewati_gagal_insert"] += 1
                if hasil["error_insert"] is None:
                    hasil["error_insert"] = pesan[:400] or "database error"
            continue
        hasil["transaksi_dibuat"] += 1
        hasil["transaksi"].append({"row_no": row_no, "purchase_no": data["purchase_no"], "transaction_id": dibuat.get("id")})

    # Baris yang masih bisa dipromosikan (valid, bukan duplikat, belum punya transaksi, payload lengkap).
    session = SessionLocal()
    try:
        sisa = session.query(PurchaseSourceRow.id, PurchaseSourceRow.payload).filter(
            PurchaseSourceRow.source_file_id == source_file_id, PurchaseSourceRow.deleted_at.is_(None),
            PurchaseSourceRow.is_valid.is_(True), PurchaseSourceRow.is_duplicate_candidate.is_(False),
            PurchaseSourceRow.transaction_id.is_(None),
        ).all()
        hasil["sisa_belum_dibuat"] = sum(1 for _, pl in sisa if isinstance(pl, dict) and pl.get("header") and pl.get("lines"))
    finally:
        session.close()
    return hasil


# --- 5) financial_transaction_purchase_import_templates ---
# Pola sama dengan CRUD_FIELDS_JE_IMPORT_TEMPLATE -- client_id di sini
# reference ke management_clients, list di-order by usage_count.

CRUD_FIELDS_PURCHASE_IMPORT_TEMPLATE = [
    "client_id", "client_code", "file_type", "sheet_name",
    "header_row_index", "data_start_row_index", "column_signature_hash",
    "header_columns", "mapping_rules", "detected_by", "ai_model_version",
    "ai_confidence", "is_active",
]

def create_purchase_import_template(data: Dict[str, Any], created_by: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return _purchase_crud_create(PurchaseImportTemplate, CRUD_FIELDS_PURCHASE_IMPORT_TEMPLATE, data, created_by)

def get_purchase_import_template_by_id(template_id: str) -> Optional[Dict[str, Any]]:
    return _purchase_crud_get_by_id(PurchaseImportTemplate, CRUD_FIELDS_PURCHASE_IMPORT_TEMPLATE, template_id, termasuk_nonaktif=True)

def list_purchase_import_templates(client_id: Optional[str] = None, file_type: Optional[str] = None, hanya_aktif: bool = True) -> List[Dict[str, Any]]:
    """Daftar template pola kolom Purchase -- dipakai untuk mencocokkan file
    baru (lihat _cocokkan_template di modules/transactions/purchase_import_v1.py)."""
    session = SessionLocal()
    try:
        query = session.query(PurchaseImportTemplate).filter(PurchaseImportTemplate.deleted_at.is_(None))
        if client_id is not None:
            query = query.filter(PurchaseImportTemplate.client_id == client_id)
        if file_type is not None:
            query = query.filter(PurchaseImportTemplate.file_type == file_type)
        if hanya_aktif:
            query = query.filter(PurchaseImportTemplate.is_active.is_(True))
        return [_purchase_row_ke_dict(obj, CRUD_FIELDS_PURCHASE_IMPORT_TEMPLATE) for obj in query.order_by(PurchaseImportTemplate.usage_count.desc()).all()]
    except Exception:
        session.rollback()
        return []
    finally:
        session.close()

def touch_purchase_import_template_usage(template_id: str) -> bool:
    """Naikkan usage_count +1 & set last_used_at=now() -- dipanggil setiap
    kali template ini berhasil dipakai mencocokkan file baru."""
    session = SessionLocal()
    try:
        obj = session.query(PurchaseImportTemplate).filter(PurchaseImportTemplate.id == template_id).first()
        if not obj:
            return False
        obj.usage_count = (obj.usage_count or 0) + 1
        obj.last_used_at = datetime.now(timezone.utc)
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error touch usage purchase_import_template: {e}")
        return False
    finally:
        session.close()


def list_purchase_nos_by_client(client_id: str, purchase_nos: List[str]) -> set:
    """Satu query: purchase_no (dari daftar) yang SUDAH ada untuk client ini
    (belum dihapus). Dipakai import massal supaya cek duplikat tidak 1 query
    per transaksi."""
    if not purchase_nos:
        return set()
    session = SessionLocal()
    try:
        rows = session.query(PurchaseTransaction.purchase_no).filter(
            PurchaseTransaction.client_id == client_id,
            PurchaseTransaction.purchase_no.in_(list(purchase_nos)),
            purchase_number_reserved(),
        ).all()
        return {r[0] for r in rows}
    except Exception as e:
        session.rollback()
        print(f"Error list_purchase_nos_by_client: {e}")
        return set()
    finally:
        session.close()


def create_purchase_transactions_bulk(items: List[Dict[str, Any]], created_by: Optional[str] = None) -> bool:
    """Simpan BANYAK Purchase Transaction + baris itemnya dalam SATU sesi &
    SATU commit (atomik: semua berhasil atau tidak ada yang masuk). ID
    dibuat di sisi aplikasi (uuid4) jadi tidak perlu flush per transaksi --
    insert baris memakai batch. Jauh lebih cepat daripada memanggil
    create_purchase_transaction_with_lines() per transaksi (1 sesi + beberapa
    round-trip ke Supabase per transaksi).

    items: [{"transaction": {...}, "lines": [{...}]}, ...]. Header dihitung
    ULANG dari SUM(lines), aturan sama dengan create_purchase_transaction_with_lines.
    Return True kalau semua tersimpan, False kalau gagal (sudah rollback)."""
    if not items:
        return True
    session = SessionLocal()
    try:
        peta_coa_bulk: Dict[str, Dict[str, Tuple[str, str]]] = {}
        for item in items:
            transaction_data = item["transaction"]
            lines_data = item["lines"]
            _cid = transaction_data.get("management_client_id")
            if _cid:
                if _cid not in peta_coa_bulk:
                    peta_coa_bulk[_cid] = peta_kode_ke_acc_no(_cid, session=session)
                normalisasi_akun_purchase(transaction_data, lines_data, peta_coa_bulk[_cid])
            subtotal = sum(Decimal(str(l.get("subtotal") or 0)) for l in lines_data)
            discount = sum(Decimal(str(l.get("discount") or 0)) for l in lines_data)
            tax_amount = sum(Decimal(str(l.get("tax_amount") or 0)) for l in lines_data)
            total = sum(Decimal(str(l.get("total") or 0)) for l in lines_data)
            accounts_payable = Decimal(str(transaction_data.get("accounts_payable"))) if transaction_data.get("accounts_payable") is not None else total

            tx_id = str(uuid.uuid4())
            session.add(PurchaseTransaction(
                **{k: v for k, v in transaction_data.items() if k in CRUD_FIELDS_PURCHASE_TRANSACTION and k not in ("subtotal", "discount", "tax_amount", "total", "accounts_payable")},
                id=tx_id,
                subtotal=subtotal,
                discount=discount,
                tax_amount=tax_amount,
                total=total,
                accounts_payable=accounts_payable,
                created_by=created_by,
            ))
            for idx, line in enumerate(lines_data, start=1):
                session.add(PurchaseTransactionLine(
                    **{k: v for k, v in line.items() if k in CRUD_FIELDS_PURCHASE_TRANSACTION_LINE and k != "line_no"},
                    transaction_id=tx_id,
                    client_id=transaction_data.get("client_id"),
                    line_no=line.get("line_no") or idx,
                    created_by=created_by,
                ))
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error create_purchase_transactions_bulk: {e}")
        return False
    finally:
        session.close()


# Status yang boleh di-approve / di-post (alur Approve -> Post, lihat
# modules/transactions/purchase_v1.py POST /transactions/approve & /post).
PURCHASE_STATUS_BISA_APPROVE = ("draft", "pending_review", "exception")
PURCHASE_STATUS_BISA_POST = ("approved", "pending_posting")
_TOLERANSI_BALANCE_PURCHASE = Decimal("1")


def _validasi_posting_purchase(session, tx: "PurchaseTransaction", lines: List["PurchaseTransactionLine"]) -> List[str]:
    """Alasan transaksi TIDAK boleh diposting (list kosong = boleh)."""
    alasan: List[str] = []
    if not lines:
        return ["Transaction has no item lines."]
    tanpa_akun = [l.line_no for l in lines if not (l.account_code or "").strip()]
    if tanpa_akun:
        alasan.append(f"Line(s) {', '.join(map(str, tanpa_akun))} have no account code.")

    debit = sum((Decimal(str(l.subtotal or 0)) - Decimal(str(l.discount or 0))) for l in lines) + Decimal(str(tx.tax_amount or 0))
    kredit = Decimal(str(tx.accounts_payable or 0))
    if debit<=0 or kredit<=0 or Decimal(str(tx.tax_amount or 0))<0 or any(Decimal(str(l.subtotal or 0))-Decimal(str(l.discount or 0))<0 for l in lines):
        alasan.append("Purchase posting requires positive, non-negative-sided amounts; use the correction workflow for returns.")
    if abs(debit - kredit) > _TOLERANSI_BALANCE_PURCHASE:
        alasan.append(f"Journal is not balanced (debit {debit:,.2f} vs accounts payable {kredit:,.2f}).")

    # Kalau klien punya master COA, semua akun jurnal WAJIB ada di COA-nya.
    if tx.management_client_id:
        coa = {
            r[0] for r in session.query(ManagementClientCoa.acc_no).filter(
                ManagementClientCoa.client_id == tx.management_client_id,
                ManagementClientCoa.deleted_at.is_(None), ManagementClientCoa.is_active.is_(True),
            ).all()
        }
        if not coa:
            alasan.append("Configure an active chart of accounts before posting.")
        if coa:
            normalisasi_akun_purchase(tx, lines, peta_kode_ke_acc_no(tx.management_client_id, session=session))
            akun = akun_posting_purchase(tx)
            dipakai = {l.account_code for l in lines if l.account_code} | {akun["ap"][0]}
            if Decimal(str(tx.tax_amount or 0)) > 0:
                dipakai.add(akun["tax"][0])
            tidak_ada = sorted(k for k in dipakai if k not in coa)
            if tidak_ada:
                alasan.append(f"Account(s) not found in the client's chart of accounts: {', '.join(tidak_ada)}.")
    return alasan


def ubah_status_purchase_transactions(
    transaction_ids: List[str],
    aksi: str,
    oleh_nama: Optional[str],
    oleh_id: Optional[str] = None,
    posting_date: Optional[date] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Approve (`aksi`='approve') atau Post (`aksi`='post') banyak Purchase
    Transaction sekaligus, 1 transaksi DB. Transaksi yang tidak memenuhi
    syarat dilewati (`skipped` + alasan), sisanya tetap diproses.

    approve: status draft/pending_review/exception -> approved (approved_by_name, approved_at)
    post   : status approved/pending_posting -> posted (posted_by_name, posted_at,
             posting_date default = purchase_date) -- divalidasi dulu lewat
             _validasi_posting_purchase (baris & akun lengkap, balance, akun ada di COA klien).
    """
    if aksi not in ("approve", "post"):
        raise ValueError("aksi harus 'approve' atau 'post'.")
    session = SessionLocal()
    hasil: Dict[str, List[Dict[str, Any]]] = {"done": [], "skipped": []}
    try:
        txs = {
            t.id: t for t in session.query(PurchaseTransaction).filter(
                PurchaseTransaction.id.in_(transaction_ids), PurchaseTransaction.deleted_at.is_(None)
            ).order_by(PurchaseTransaction.id).with_for_update().all()
        }
        lines_per_tx: Dict[str, List[PurchaseTransactionLine]] = {}
        if txs:
            for l in session.query(PurchaseTransactionLine).filter(
                PurchaseTransactionLine.transaction_id.in_(list(txs)), PurchaseTransactionLine.deleted_at.is_(None)
            ).order_by(PurchaseTransactionLine.line_no).all():
                lines_per_tx.setdefault(l.transaction_id, []).append(l)

        sekarang = datetime.now(timezone.utc)
        akun_setting_per_klien: Dict[str, Dict[str, Any]] = {}
        peta_coa_per_klien: Dict[str, Dict[str, Tuple[str, str]]] = {}
        for tx_id in dict.fromkeys(transaction_ids):
            tx = txs.get(tx_id)
            if tx is None:
                hasil["skipped"].append({"id": tx_id, "purchase_no": None, "reason": "Transaction not found."})
                continue
            if aksi == "approve" and tx.created_by and str(tx.created_by) == str(oleh_id):
                setting = session.get(JeControlSetting, tx.management_client_id) if tx.management_client_id else None
                if not setting or not setting.allow_self_approval:
                    hasil["skipped"].append({"id":tx_id,"purchase_no":tx.purchase_no,"reason":"A different user must approve this bill. To approve your own work, turn on Settings > Company > Manual transaction approval."})
                    continue
            status_lama = (tx.status or "").lower()
            # Akun yang masih kosong (transaksi lama / input manual) diisi dari
            # Settings > Account Mapping sebelum divalidasi & diposting.
            if tx.management_client_id and status_lama in PURCHASE_STATUS_BISA_APPROVE + PURCHASE_STATUS_BISA_POST:
                if tx.management_client_id not in akun_setting_per_klien:
                    akun_setting_per_klien[tx.management_client_id] = akun_purchase_setting(tx.management_client_id, session=session)
                lengkapi_akun_purchase(tx, lines_per_tx.get(tx_id, []), akun_setting_per_klien[tx.management_client_id])
                if tx.management_client_id not in peta_coa_per_klien:
                    peta_coa_per_klien[tx.management_client_id] = peta_kode_ke_acc_no(tx.management_client_id, session=session)
                normalisasi_akun_purchase(tx, lines_per_tx.get(tx_id, []), peta_coa_per_klien[tx.management_client_id])
            if aksi == "approve":
                if status_lama not in PURCHASE_STATUS_BISA_APPROVE:
                    hasil["skipped"].append({"id": tx_id, "purchase_no": tx.purchase_no, "reason": f"Status '{tx.status}' cannot be approved."})
                    continue
                if not lines_per_tx.get(tx_id):
                    hasil["skipped"].append({"id": tx_id, "purchase_no": tx.purchase_no, "reason": "Transaction has no item lines."})
                    continue
                tx.status = "approved"
                tx.approved_by_name = oleh_nama
                tx.approved_at = sekarang
            else:
                if status_lama not in PURCHASE_STATUS_BISA_POST:
                    alasan = "Approve the transaction first." if status_lama in PURCHASE_STATUS_BISA_APPROVE else f"Status '{tx.status}' cannot be posted."
                    hasil["skipped"].append({"id": tx_id, "purchase_no": tx.purchase_no, "reason": alasan})
                    continue
                if not (posting_date or tx.purchase_date):
                    hasil["skipped"].append({"id": tx_id, "purchase_no": tx.purchase_no, "reason": "Posting date is required: this transaction has no purchase date. Fill in the purchase date or pass posting_date."})
                    continue
                alasan = _validasi_posting_purchase(session, tx, lines_per_tx.get(tx_id, []))
                if not (posting_date or tx.purchase_date):
                    # Import tanpa tanggal (tanggal_wajib=false: NBM/AADL) -- jurnal GL wajib bertanggal.
                    alasan = [*(alasan or []), "Purchase date is empty -- fill in the date before posting."]
                if alasan:
                    hasil["skipped"].append({"id": tx_id, "purchase_no": tx.purchase_no, "reason": " ".join(alasan)})
                    continue
                tx.status = "posted"
                tx.posted_by_name = oleh_nama
                tx.posted_at = sekarang
                tx.posting_date = posting_date or tx.purchase_date
            tx.edited_at = sekarang
            tx.edited_by = oleh_id
            hasil["done"].append(_purchase_row_ke_dict(tx, CRUD_FIELDS_PURCHASE_TRANSACTION))
        session.commit()
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error {aksi} purchase transactions: {e}")
        raise
    finally:
        session.close()


def create_purchase_transaction_with_lines(
    transaction_data: Dict[str, Any],
    lines_data: List[Dict[str, Any]],
    created_by: Optional[str] = None,
    error_out: Optional[List[str]] = None,
    source_row_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """[DIUBAH] source_row_id (opsional, dipakai promote Source Data): baris staging itu dikunci (FOR UPDATE) lalu
    transaction_id-nya diisi di transaksi DB yang SAMA dengan pembuatan transaksi -- atomik, dan klik ganda /
    promote paralel tidak bisa membuat transaksi dobel (yang kedua gagal dengan SOURCE_ROW_SUDAH_DIPROMOSIKAN).

    Buat 1 Purchase Transaction + SELURUH baris item/jasa-nya dalam SATU
    transaksi (atomik) -- pola sama persis alasannya dengan
    create_je_draft_with_lines() (supaya tidak ada transaksi "yatim" tanpa
    baris kalau salah satu insert baris gagal di tengah jalan).

    subtotal/discount/tax_amount/total di transaction_data DIABAIKAN kalau
    ada -- dihitung ULANG dari SUM(lines) di sini supaya header tidak bisa
    "bohong" beda dari baris aslinya (pola sama dengan total_debit/
    total_credit di create_je_draft_with_lines). accounts_payable default
    ikut total kalau tidak dikirim eksplisit. Akun AP/PPN/baris yang kosong
    diisi dari Settings > Account Mapping klien (lengkapi_akun_purchase)."""
    session = SessionLocal()
    try:
        if transaction_data.get("management_client_id"):
            transaction_data = dict(transaction_data)
            lines_data = [dict(l) for l in lines_data]
            lengkapi_akun_purchase(
                transaction_data, lines_data,
                akun_purchase_setting(transaction_data["management_client_id"], session=session),
            )
            normalisasi_akun_purchase(
                transaction_data, lines_data,
                peta_kode_ke_acc_no(transaction_data["management_client_id"], session=session),
            )
        subtotal = sum(Decimal(str(l.get("subtotal") or 0)) for l in lines_data)
        discount = sum(Decimal(str(l.get("discount") or 0)) for l in lines_data)
        tax_amount = sum(Decimal(str(l.get("tax_amount") or 0)) for l in lines_data)
        total = sum(Decimal(str(l.get("total") or 0)) for l in lines_data)
        accounts_payable = Decimal(str(transaction_data.get("accounts_payable"))) if transaction_data.get("accounts_payable") is not None else total

        baris_sumber = None
        if source_row_id:
            baris_sumber = session.query(PurchaseSourceRow).filter(
                PurchaseSourceRow.id == source_row_id, PurchaseSourceRow.deleted_at.is_(None),
            ).with_for_update().first()
            if baris_sumber is None or baris_sumber.transaction_id:
                raise ValueError("SOURCE_ROW_SUDAH_DIPROMOSIKAN")

        tx = PurchaseTransaction(
            **{k: v for k, v in transaction_data.items() if k in CRUD_FIELDS_PURCHASE_TRANSACTION and k not in ("subtotal", "discount", "tax_amount", "total", "accounts_payable")},
            subtotal=subtotal,
            discount=discount,
            tax_amount=tax_amount,
            total=total,
            accounts_payable=accounts_payable,
            created_by=created_by,
        )
        if source_row_id:
            set_journal_voucher_origin(session, "IMP")
        session.add(tx)
        session.flush()  # isi tx.id sebelum dipakai FK baris di bawah
        if baris_sumber is not None:
            baris_sumber.transaction_id = tx.id
            baris_sumber.edited_at = datetime.now(timezone.utc)
            baris_sumber.edited_by = created_by

        for idx, line in enumerate(lines_data, start=1):
            session.add(PurchaseTransactionLine(
                **{k: v for k, v in line.items() if k in CRUD_FIELDS_PURCHASE_TRANSACTION_LINE and k != "line_no"},
                transaction_id=tx.id,
                client_id=tx.client_id,
                line_no=line.get("line_no") or idx,
                created_by=created_by,
            ))

        session.commit()
        session.refresh(tx)
        hasil = _purchase_row_ke_dict(tx, CRUD_FIELDS_PURCHASE_TRANSACTION)
        hasil["lines"] = [
            _purchase_row_ke_dict(l, CRUD_FIELDS_PURCHASE_TRANSACTION_LINE)
            for l in session.query(PurchaseTransactionLine)
                .filter(PurchaseTransactionLine.transaction_id == tx.id)
                .order_by(PurchaseTransactionLine.line_no)
                .all()
        ]
        return hasil
    except Exception as e:
        session.rollback()
        print(f"Error create transaction+lines financial_transaction_purchase_transactions: {e}")
        if error_out is not None:
            # pesan asli DB (baris pertama, tanpa SQL/parameter) -- dipakai pemanggil
            # untuk menampilkan penyebab gagal yang jelas ke user.
            asli = getattr(e, "orig", None) or e
            error_out.append(str(asli).strip().splitlines()[0] if str(asli).strip() else type(e).__name__)
        return None
    finally:
        session.close()


# ============================================================
# FITUR FINANCIAL STATEMENTS -- sumber data buku besar (GL)
# ============================================================
# Laporan keuangan (modules/financial_statements/) dibangun dari tabel
# fitur Transactions yang SUDAH POSTED saja (aturan Accounting Core V2:
# draft tidak boleh bocor ke laporan Actual). 3 sumber dijadikan satu
# daftar baris jurnal datar {tanggal, account_code, debit, kredit, ...}:
#
#   1. Journal Entry  -- draft status 'posted' + draft_lines apa adanya.
#   2. Sales          -- invoice posting_status 'Posted', baris jurnalnya
#                        disusun PERSIS seperti tab Journal Preview Sales
#                        (SalesJournalPreview.tsx): Dr Piutang = gross,
#                        Cr Pendapatan = DPP, Cr PPN Keluaran = PPN, akun
#                        dari financial_transaction_sales_account_mappings
#                        (fallback ke akun default FE kalau belum dimapping).
#   3. Purchase       -- transaksi status 'posted', disusun PERSIS seperti
#                        tab Purchase Preview (purchase/preview/page.tsx):
#                        Dr akun tiap baris = subtotal - diskon, Dr PPN
#                        Masukan = tax_amount, Cr Hutang Usaha = accounts_payable.
#
# Posting Sales/Purchase TIDAK membuat draft Journal Entry, jadi ketiga
# sumber ini tidak saling dobel.

# Akun default -- harus sinkron dengan konstanta di FE yang disebut di atas.
_AKUN_DEFAULT_SALES = {
    "piutang": ("1120-01", "Piutang Usaha - IDR"),
    "pendapatan": ("4100-01", "Pendapatan Jasa Konsultasi"),
    "ppn": ("2100-01", "PPN Keluaran"),
}
_AKUN_DEFAULT_PURCHASE = {
    "ppn_masukan": ("1300", "VAT Recoverable (Input Tax)"),
    "hutang": ("2100", "Accounts Payable"),
}


def akun_posting_purchase(tx: Any) -> Dict[str, tuple]:
    """Akun Cr Hutang Usaha & Dr PPN Masukan 1 Purchase Transaction (ORM
    object atau dict) -- kolom per transaksi (migration 18), fallback ke
    _AKUN_DEFAULT_PURCHASE kalau kosong."""
    ambil = (lambda k: tx.get(k)) if isinstance(tx, dict) else (lambda k: getattr(tx, k, None))
    return {
        "ap": (ambil("ap_account_code"), ambil("ap_account_name") or "") if ambil("ap_account_code") else _AKUN_DEFAULT_PURCHASE["hutang"],
        "tax": (ambil("tax_account_code"), ambil("tax_account_name") or "") if ambil("tax_account_code") else _AKUN_DEFAULT_PURCHASE["ppn_masukan"],
    }


def _angka_gl(v: Any) -> float:
    return float(v) if v is not None else 0.0


# Perilaku lama: invoice Sales tanpa DPP & tanpa PPN dianggap sudah termasuk PPN 11%
# (gross / 1.11). Itu menciptakan utang PPN palsu untuk invoice non-PPN (ekspor,
# bebas PPN, jasa non-JKP, dll), jadi sekarang MATI secara default. Set env
# FS_ASUMSI_PPN_11_BILA_KOSONG=true hanya kalau data lama memang bergantung padanya.
def _asumsi_ppn_11_bila_kosong() -> bool:
    return os.getenv("FS_ASUMSI_PPN_11_BILA_KOSONG", "false").strip().lower() in ("1", "true", "yes", "on")


def pecah_dpp_ppn_sales(gross: float, dpp: float, ppn: float) -> tuple:
    """Pecah total invoice Sales menjadi (dpp, ppn) untuk jurnal GL.

    Hanya memakai angka yang tersimpan di invoice -- tidak menebak tarif:
      - dpp > 0            : dpp apa adanya; ppn tersimpan, kalau kosong = gross - dpp.
      - dpp = 0, ppn > 0   : dpp = gross - ppn (turunan dari PPN yang tercatat).
      - dpp = 0, ppn = 0   : tidak ada bukti PPN -> seluruh gross = pendapatan (dpp),
                             ppn = 0. (Perilaku lama gross/1.11 hanya jika flag env aktif.)
    Jurnal tetap seimbang: piutang(gross) = pendapatan(dpp) + ppn.
    """
    if dpp:
        return dpp, (ppn or (gross - dpp))
    if ppn:
        return gross - ppn, ppn
    if gross and _asumsi_ppn_11_bila_kosong():
        dpp_tebakan = round(gross / 1.11)
        return dpp_tebakan, gross - dpp_tebakan
    return gross, 0.0


def baris_jurnal_kas_bank(tx: "BankCashTransaction", lines: List["BankCashTransactionLine"]) -> List[Dict[str, Any]]:
    """Baris jurnal 1 transaksi Cash & Bank: akun kas/bank (receipt = debit,
    payment = kredit) diikuti baris lawan apa adanya. Dipakai GL/FS & preview."""
    nominal = _angka_gl(tx.amount)
    hasil = [{
        "account_code": tx.bank_account_code, "account_name": tx.bank_account_name,
        "description": tx.description,
        "debit": nominal if tx.direction == "receipt" else 0.0,
        "kredit": nominal if tx.direction == "payment" else 0.0,
    }]
    for l in sorted(lines, key=lambda x: x.line_no):
        hasil.append({
            "account_code": l.account_code, "account_name": l.account_name,
            "description": l.description or tx.description,
            "debit": _angka_gl(l.debit), "kredit": _angka_gl(l.credit),
        })
    return hasil


# Status yang TIDAK pernah masuk GL walau mode "termasuk belum posted" aktif
# (ditolak / dibatalkan / void / dihapus).
_STATUS_DIKECUALIKAN_GL = ("rejected", "void", "voided", "cancelled", "canceled", "ditolak", "dibatalkan", "deleted")


def _syarat_status_gl(kolom, posted_values: tuple, termasuk_belum_posted: bool):
    """Syarat status baris GL. Default: hanya status posted (+reversed). Mode
    termasuk_belum_posted (dipakai halaman General Ledger): semua status KECUALI
    rejected/void/cancelled/dihapus, jadi transaksi di Journal Preview (draft,
    pending, approved) sudah langsung masuk GL tanpa menunggu Post."""
    if termasuk_belum_posted:
        return ~func.lower(kolom).in_(_STATUS_DIKECUALIKAN_GL)
    return func.lower(kolom).in_(posted_values)


def _no_pelunasan(session, kolom_fk, ids) -> Dict[str, List[str]]:
    """invoice/bill id -> nomor transaksi Cash & Bank (CR-/CP-) yang melunasinya (tanpa yang dihapus/ditolak/void)."""
    if not ids:
        return {}
    peta: Dict[str, List[str]] = {}
    rows = session.query(kolom_fk, BankCashTransaction.tx_number).join(
        BankCashTransaction, BankCashTransaction.id == BankCashTransactionLine.transaction_id
    ).filter(
        kolom_fk.in_(list(ids)),
        BankCashTransaction.deleted_at.is_(None),
        ~func.lower(BankCashTransaction.status).in_(_STATUS_DIKECUALIKAN_GL),
    ).order_by(BankCashTransaction.tx_date, BankCashTransaction.tx_number).all()
    for fk, no in rows:
        if no not in peta.setdefault(fk, []):
            peta[fk].append(no)
    return peta


def _segmen_header(j: Any) -> Dict[str, Any]:
    return {"cost_center": j.cost_center, "branch": j.branch, "project": j.project, "department": j.department}


def _baris_gl_kas_bank(session, management_client_id: str, sampai_tanggal: Optional[date], termasuk_belum_posted: bool = False, syarat_tambahan=()) -> List[Dict[str, Any]]:
    """Transaksi Cash & Bank posted/reversed -> baris GL. Reversed = jurnal
    asal (tx_date) + jurnal pembalik RV-<no> (reversal_date, sisi dibalik)."""
    q = session.query(BankCashTransaction).filter(
        BankCashTransaction.client_id == management_client_id,
        _syarat_status_gl(BankCashTransaction.status, ("posted", "reversed"), termasuk_belum_posted),
        BankCashTransaction.deleted_at.is_(None),
        *syarat_tambahan,
    )
    if sampai_tanggal:
        q = q.filter(BankCashTransaction.tx_date <= sampai_tanggal)
    transaksi = q.order_by(BankCashTransaction.tx_date, BankCashTransaction.tx_number).all()
    if not transaksi:
        return []
    baris_per_tx: Dict[str, List[BankCashTransactionLine]] = {}
    for l in session.query(BankCashTransactionLine).filter(
        BankCashTransactionLine.transaction_id.in_([t.id for t in transaksi])
    ).all():
        baris_per_tx.setdefault(l.transaction_id, []).append(l)

    # Kolom tambahan GL (Payment ID / Order ID / Refund / Recon No.): murni dari data sistem, tanpa tebakan.
    id_sales = {l.sales_invoice_id for ls in baris_per_tx.values() for l in ls if l.sales_invoice_id}
    id_beli = {l.purchase_transaction_id for ls in baris_per_tx.values() for l in ls if l.purchase_transaction_id}
    id_mutasi = {t.mutation_id for t in transaksi if t.mutation_id}
    no_sales = dict(session.query(SalesInvoice.id, SalesInvoice.invoice_no).filter(SalesInvoice.id.in_(id_sales)).all()) if id_sales else {}
    no_beli = {r[0]: (r[1] or r[2]) for r in session.query(PurchaseTransaction.id, PurchaseTransaction.invoice_number, PurchaseTransaction.purchase_no).filter(PurchaseTransaction.id.in_(id_beli)).all()} if id_beli else {}
    # Referensi yang terpotong baris (mis. "2026061008405 03740") disambung: angka-spasi-angka = satu nomor.
    info_mutasi = {r[0]: (f"{r[1]}#{r[2]}", re.sub(r"(?<=\d) (?=\d)", "", (r[3] or "").strip())) for r in session.query(
        BankCashMutation.id, BankCashStatement.file_name, BankCashMutation.line_no, BankCashMutation.reference).join(
        BankCashStatement, BankCashStatement.id == BankCashMutation.statement_id).filter(BankCashMutation.id.in_(id_mutasi)).all()} if id_mutasi else {}
    asal_mutasi = {k: v[0] for k, v in info_mutasi.items()}

    hasil: List[Dict[str, Any]] = []
    for tx in transaksi:
        jurnal = baris_jurnal_kas_bank(tx, baris_per_tx.get(tx.id, []))
        no_invoice = []
        for l in baris_per_tx.get(tx.id, []):
            n = no_sales.get(l.sales_invoice_id) if l.sales_invoice_id else (no_beli.get(l.purchase_transaction_id) if l.purchase_transaction_id else None)
            if n and n not in no_invoice:
                no_invoice.append(str(n))
        ref_tx = (tx.reference or "").strip()
        tambahan = {
            # Payment ID: referensi di transaksi; kalau kosong, nomor referensi bank dari mutasi rekening koran.
            "payment_id": (ref_tx if ref_tx and ref_tx != tx.tx_number else "") or (info_mutasi.get(tx.mutation_id, ("", ""))[1] if tx.mutation_id else ""),
            "order_id": ", ".join(no_invoice),
            "refund": "Refund" if re.search(r"refund|pengembalian\s+dana|retur", f"{tx.category or ''}", re.I) else "",
            "recon_no": asal_mutasi.get(tx.mutation_id, "") if tx.mutation_id else "",
        }
        dasar = {
            "sumber": "cash_bank", "jurnal_id": f"cash_bank:{tx.id}", "nomor": tx.tx_number,
            **journal_voucher_fields(tx),
            "tanggal": tx.tx_date, "pihak": tx.counterparty, "segmen": _segmen_header(tx), "status": tx.status, "tambahan": tambahan,
        }
        source_lines = sorted(baris_per_tx.get(tx.id, []), key=lambda x: x.line_no)
        for i, b in enumerate(jurnal, 1):
            identity = f"cash_bank:{tx.id}:bank" if i == 1 else str(source_lines[i-2].id)
            hasil.append({**dasar, "detail_line_no": i, "detail_line_id": identity, "keterangan": b["description"] or tx.category or tx.tx_number,
                          "account_code": b["account_code"], "account_name": b["account_name"],
                          "debit": b["debit"], "kredit": b["kredit"]})
        if tx.status == "reversed" and tx.reversal_date and (not sampai_tanggal or tx.reversal_date <= sampai_tanggal):
            dasar_rv = {**dasar, **journal_voucher_fields(tx, reversal=True), "jurnal_id": f"cash_bank_rv:{tx.id}", "nomor": f"RV-{tx.tx_number}", "tanggal": tx.reversal_date}
            for i, b in enumerate(jurnal, 1):
                identity = f"cash_bank:{tx.id}:bank" if i == 1 else str(source_lines[i-2].id)
                hasil.append({**dasar_rv, "detail_line_no": i, "detail_line_id": f"reversal:{identity}", "keterangan": f"Reversal {tx.tx_number}: {tx.reversal_reason or ''}".strip(),
                              "account_code": b["account_code"], "account_name": b["account_name"],
                              "debit": b["kredit"], "kredit": b["debit"]})
    return hasil


def _baris_gl_jurnal_modul(session, model, model_baris, sumber: str, management_client_id: str,
                           sampai_tanggal: Optional[date], kolom_pihak: str = "reference",
                           termasuk_belum_posted: bool = False,
                           segmen_fn=None, syarat_tambahan=()) -> List[Dict[str, Any]]:
    """Jurnal modul (header journal_no/journal_date/status + baris) posted/reversed
    -> baris GL. Reversed = jurnal asal + pembalik RV-<no> di reversal_date."""
    q = session.query(model).filter(model.client_id == management_client_id, _syarat_status_gl(model.status, ("posted", "reversed"), termasuk_belum_posted), *syarat_tambahan)
    if hasattr(model, "deleted_at"):
        q = q.filter(model.deleted_at.is_(None))
    if sampai_tanggal:
        q = q.filter(model.journal_date <= sampai_tanggal)
    jurnal = q.order_by(model.journal_date, model.journal_no).all()
    if not jurnal:
        return []
    baris_per_j: Dict[str, List[Any]] = {}
    for l in session.query(model_baris).filter(model_baris.journal_id.in_([j.id for j in jurnal])).order_by(model_baris.line_no).all():
        baris_per_j.setdefault(l.journal_id, []).append(l)
    hasil: List[Dict[str, Any]] = []
    for j in jurnal:
        dasar = {"sumber": sumber, "jurnal_id": f"{sumber}:{j.id}", "nomor": j.journal_no,
                 **journal_voucher_fields(j),
                 "tanggal": j.journal_date, "pihak": getattr(j, kolom_pihak, None), "status": j.status,
                 # segmen_fn(j) -> dimensi (cost_center/branch/project/department) dari header jurnal; kosong kalau modul tak punya.
                 "segmen": (segmen_fn(j) if segmen_fn else {}) or {}}
        for l in baris_per_j.get(j.id, []):
            hasil.append({**dasar, "detail_line_no": l.line_no, "detail_line_id": str(l.id), "keterangan": l.description or j.description or j.journal_no,
                          "account_code": l.account_code, "account_name": l.account_name,
                          "debit": _angka_gl(l.debit), "kredit": _angka_gl(l.credit)})
        if j.status == "reversed" and j.reversal_date and (not sampai_tanggal or j.reversal_date <= sampai_tanggal):
            dasar_rv = {**dasar, **journal_voucher_fields(j, reversal=True), "jurnal_id": f"{sumber}_rv:{j.id}", "nomor": f"RV-{j.journal_no}", "tanggal": j.reversal_date}
            for l in baris_per_j.get(j.id, []):
                hasil.append({**dasar_rv, "detail_line_no": l.line_no, "detail_line_id": f"reversal:{l.id}", "keterangan": f"Reversal {j.journal_no}: {j.reversal_reason or ''}".strip(),
                              "account_code": l.account_code, "account_name": l.account_name,
                              "debit": _angka_gl(l.credit), "kredit": _angka_gl(l.debit)})
    return hasil


def _baris_gl_persediaan(session, management_client_id: str, sampai_tanggal: Optional[date], termasuk_belum_posted: bool = False, syarat_tambahan=()) -> List[Dict[str, Any]]:
    """Jurnal Inventory posted/reversed -> baris GL (sumber "inventory")."""
    return _baris_gl_jurnal_modul(session, InventoryJournal, InventoryJournalLine, "inventory", management_client_id, sampai_tanggal,
                                  termasuk_belum_posted=termasuk_belum_posted, syarat_tambahan=syarat_tambahan,
                                  segmen_fn=lambda j: {"branch": j.branch})


def _baris_gl_aset_tetap(session, management_client_id: str, sampai_tanggal: Optional[date], termasuk_belum_posted: bool = False, syarat_tambahan=()) -> List[Dict[str, Any]]:
    """Jurnal Fixed Assets posted/reversed -> baris GL (sumber "fixed_asset")."""
    return _baris_gl_jurnal_modul(session, FixedAssetJournal, FixedAssetJournalLine, "fixed_asset", management_client_id, sampai_tanggal,
                                  termasuk_belum_posted=termasuk_belum_posted, syarat_tambahan=syarat_tambahan,
                                  segmen_fn=lambda j: {"branch": j.branch, "department": j.department})


def ambil_baris_jurnal_posted_transaksi(
    client_id: Optional[str] = None,
    sampai_tanggal: Optional[date] = None,
    management_client_id: Optional[str] = None,
    termasuk_belum_posted: bool = False,
    termasuk_penutup: bool = False,
    session_override=None,
    ringkas: bool = False,
    dari_tanggal: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """Baris jurnal untuk laporan. Klien yang buku besarnya sudah aktif (gl_ledger_state, migration 82) dibaca dari
    `gl_entries`; selain itu, dan untuk mode Working / filter per user, disusun dari modul transaksi. Bentuk hasil &
    arti parameter: lihat ambil_baris_jurnal_dari_sumber. `ringkas=True`: pemanggil tidak butuh data tampilan (status,
    voucher, nomor pelunasan), jadi modul transaksi tidak perlu dibaca sama sekali. `dari_tanggal`: baris sebelum itu
    tidak dikembalikan."""
    if management_client_id and not client_id and not termasuk_belum_posted and engine.dialect.name == "postgresql":
        from modules.financial_statements import gl_ledger
        baris = gl_ledger.baca(management_client_id, sampai_tanggal, termasuk_penutup, session=session_override, ringkas=ringkas, dari=dari_tanggal)
        if baris is not None:
            return baris
    baris = ambil_baris_jurnal_dari_sumber(
        client_id=client_id, sampai_tanggal=sampai_tanggal, management_client_id=management_client_id,
        termasuk_belum_posted=termasuk_belum_posted, termasuk_penutup=termasuk_penutup, session_override=session_override,
    )
    return baris if dari_tanggal is None else [b for b in baris if b["tanggal"] and b["tanggal"] >= dari_tanggal]


def ambil_baris_jurnal_dari_sumber(
    client_id: Optional[str] = None,
    sampai_tanggal: Optional[date] = None,
    management_client_id: Optional[str] = None,
    termasuk_belum_posted: bool = False,
    termasuk_penutup: bool = False,
    session_override=None,
    hanya: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Semua baris jurnal POSTED s.d. `sampai_tanggal` (inklusif, None =
    semua), difilter per `management_client_id` (klien/perusahaan -- filter
    utama Financial Statements) dan/atau `client_id` (id_user
    management_users, akun yang login). Minimal salah satu WAJIB diisi.
    Tiap baris: sumber, jurnal_id, nomor, tanggal (date), keterangan, pihak, status (status transaksi sumber),
    account_code, account_name, debit, kredit, segmen (dimensi untuk filter
    segment P&L): JE -> per baris; Purchase, Cash & Bank, Other -> header;
    Sales -> branch (cabang) & project; Fixed Assets -> branch & department
    aset saat di-post; Inventory -> branch gudang saat di-post; ditimpa
    gl_dimension_tags kalau ditandai setelah posting (dimensi.py).

    `termasuk_belum_posted=True` (HANYA dipakai halaman General Ledger): semua
    transaksi yang sudah masuk Journal Preview (draft/pending/approved) ikut
    dibaca; yang rejected/void/cancelled/dihapus tetap dikeluarkan. Default False
    = perilaku lama (hanya posted) untuk COA, Financial Statements, dll.

    Jurnal penutup tahun buku (source_type SOURCE_TYPE_TUTUP_BUKU) hanya ikut
    kalau `termasuk_penutup=True` (General Ledger) -- Financial Statements
    menghitung laba ditahan dari akun P&L, jadi jurnal itu tidak dibaca agar
    laba tidak terhitung dua kali & P&L tahun yang ditutup tidak jadi nol.
    (Dipulihkan 2026-11-18: sempat hilang di merge c0b5121.)

    `hanya` = {kind: {id dokumen}}: hanya dokumen itu yang disusun (dipakai gl_ledger saat posting)."""
    if not client_id and not management_client_id:
        raise ValueError("client_id atau management_client_id wajib diisi.")

    def _filter_pemilik(model):
        syarat = []
        if client_id:
            syarat.append(model.client_id == client_id)
        if management_client_id:
            syarat.append(model.management_client_id == management_client_id)
        return syarat

    def _dokumen(kind, model):
        return [] if hanya is None else [model.id.in_(list(hanya.get(kind) or ()))]

    def _perlu(kind):
        return hanya is None or bool(hanya.get(kind))

    session = session_override if session_override is not None else SessionLocal()
    hasil: List[Dict[str, Any]] = []
    try:
        # --- 1) Journal Entry ---
        # Hanya kolom yang dipakai (bukan objek ORM): klien dengan puluhan ribu jurnal dibaca berkali-kali lebih cepat.
        JD, JL = JournalEntryDraft, JournalEntryDraftLine
        q = session.query(
            JD.id, JD.je_number, JD.entry_date, JD.description, JD.source_reference, JD.source_type, JD.status, JD.is_adjustment,
            JD.journal_voucher_no, JD.voucher_entry_method, JD.voucher_type, JD.reversal_voucher_no, JD.voucher_posting_sequence,
            JL.id.label("line_id"), JL.line_no, JL.account_code, JL.account_name, JL.description.label("line_description"), JL.debit, JL.credit,
            JL.cost_center, JL.branch, JL.project, JL.department,
        ).join(JL, JL.draft_id == JD.id).filter(
            *_filter_pemilik(JournalEntryDraft), *_dokumen("journal_entry", JournalEntryDraft),
            _syarat_status_gl(JournalEntryDraft.status, ("posted",), termasuk_belum_posted),
            JournalEntryDraft.deleted_at.is_(None),
            JournalEntryDraftLine.deleted_at.is_(None),
        )
        if sampai_tanggal:
            q = q.filter(JournalEntryDraft.entry_date <= sampai_tanggal)
        if not termasuk_penutup:
            q = q.filter(JournalEntryDraft.source_type != SOURCE_TYPE_TUTUP_BUKU)
        for b in (q.order_by(JournalEntryDraft.entry_date, JournalEntryDraftLine.line_no).all() if _perlu("journal_entry") else []):
            hasil.append({
                "sumber": "year_end_closing" if b.source_type == SOURCE_TYPE_TUTUP_BUKU else "journal_entry",
                "jurnal_id": f"je:{b.id}",
                "detail_line_no": b.line_no, "detail_line_id": str(b.line_id),
                "nomor": b.je_number,
                **journal_voucher_fields(b),
                "tanggal": b.entry_date,
                "keterangan": b.line_description or b.description,
                "pihak": b.source_reference,
                "account_code": b.account_code,
                "account_name": b.account_name,
                "debit": _angka_gl(b.debit),
                "kredit": _angka_gl(b.credit),
                "segmen": {"cost_center": b.cost_center, "branch": b.branch, "project": b.project, "department": b.department},
                "status": b.status,
                "is_adjustment": bool(b.is_adjustment),  # [BARU] dibaca Reports > Adjustment
            })

        # --- 2) Sales ---
        default_klien_sales: Dict[tuple, Dict[str, tuple]] = {}
        q = session.query(SalesInvoice, SalesAccountMapping).outerjoin(
            SalesAccountMapping,
            (SalesAccountMapping.invoice_id == SalesInvoice.id) & SalesAccountMapping.deleted_at.is_(None),
        ).filter(
            *_filter_pemilik(SalesInvoice), *_dokumen("sales", SalesInvoice),
            _syarat_status_gl(SalesInvoice.posting_status, ("posted", "partial", "paid"), termasuk_belum_posted),
            SalesInvoice.deleted_at.is_(None),
            # Invoice saldo awal (import Opening AR) sudah diwakili jurnal opening balance.
            SalesInvoice.is_opening_balance.is_(False),
        )
        if sampai_tanggal:
            q = q.filter(SalesInvoice.invoice_date <= sampai_tanggal)
        baris_sales = q.order_by(SalesInvoice.invoice_date).all() if _perlu("sales") else []
        pelunasan_sales = _no_pelunasan(session, BankCashTransactionLine.sales_invoice_id, {inv.id for inv, _ in baris_sales})
        for inv, mapping in baris_sales:
            gross = _angka_gl(inv.gross_amount)
            dpp, ppn = pecah_dpp_ppn_sales(gross, _angka_gl(inv.dpp), _angka_gl(inv.ppn))
            akun = {
                "piutang": (mapping.piutang_account_code, mapping.piutang_account_name) if mapping else None,
                "pendapatan": (mapping.pendapatan_account_code, mapping.pendapatan_account_name) if mapping else None,
                "ppn": (mapping.ppn_account_code, mapping.ppn_account_name) if mapping and mapping.ppn_account_code else None,
            }
            # Belum ada mapping -> akun default klien (template Sales), baru default global.
            if not mapping or None in akun.values():
                kunci_cache = (inv.management_client_id, (inv.cabang or "").upper())
                if kunci_cache not in default_klien_sales:
                    default_klien_sales[kunci_cache] = akun_default_sales(inv.management_client_id, inv.cabang, session=session) or {}
                akun = {k: v or default_klien_sales[kunci_cache].get(k) for k, v in akun.items()}
            akun = {k: v or _AKUN_DEFAULT_SALES[k] for k, v in akun.items()}
            dasar = {
                "sumber": "sales",
                "jurnal_id": f"sales:{inv.id}",
                "nomor": inv.invoice_no,
                **journal_voucher_fields(inv),
                "tanggal": inv.invoice_date,
                "keterangan": inv.description or f"Penjualan {inv.invoice_no}",
                "pihak": inv.customer_name,
                "segmen": {"branch": inv.cabang, "project": inv.project_name},
                "status": inv.posting_status,
                "tambahan": {"payment_id": ", ".join(pelunasan_sales.get(inv.id, [])), "order_id": inv.invoice_no or ""},
            }
            for line_no, (kunci, debit, kredit) in enumerate((("piutang", gross, 0.0), ("pendapatan", 0.0, dpp), ("ppn", 0.0, ppn)), 1):
                if debit or kredit:
                    hasil.append({**dasar, "detail_line_no": line_no, "detail_line_id": f"sales:{inv.id}:{kunci}", "account_code": akun[kunci][0], "account_name": akun[kunci][1], "debit": debit, "kredit": kredit})

        # --- 3) Purchase ---
        q = session.query(PurchaseTransaction).filter(
            *_filter_pemilik(PurchaseTransaction), *_dokumen("purchase", PurchaseTransaction),
            _syarat_status_gl(PurchaseTransaction.status, ("posted",), termasuk_belum_posted),
            PurchaseTransaction.deleted_at.is_(None),
            # Bill saldo awal (import Opening AP) sudah diwakili jurnal opening balance.
            PurchaseTransaction.is_opening_balance.is_(False),
        )
        if sampai_tanggal:
            q = q.filter(PurchaseTransaction.purchase_date <= sampai_tanggal)
        transaksi = q.order_by(PurchaseTransaction.purchase_date).all() if _perlu("purchase") else []
        baris_per_tx: Dict[str, List[PurchaseTransactionLine]] = {}
        if transaksi:
            for line in session.query(PurchaseTransactionLine).filter(
                PurchaseTransactionLine.transaction_id.in_([t.id for t in transaksi]),
                PurchaseTransactionLine.deleted_at.is_(None),
            ).order_by(PurchaseTransactionLine.line_no).all():
                baris_per_tx.setdefault(line.transaction_id, []).append(line)
        pelunasan_beli = _no_pelunasan(session, BankCashTransactionLine.purchase_transaction_id, {t.id for t in transaksi})
        for tx in transaksi:
            dasar = {
                "sumber": "purchase",
                "jurnal_id": f"purchase:{tx.id}",
                "nomor": tx.purchase_no,
                **journal_voucher_fields(tx),
                "tanggal": tx.purchase_date,
                "keterangan": tx.description or f"Pembelian {tx.purchase_no}",
                "pihak": tx.vendor_name,
                "segmen": _segmen_header(tx),
                "status": tx.status,
                "tambahan": {"order_id": (tx.po_number or "").strip(), "payment_id": ", ".join(pelunasan_beli.get(tx.id, []))},
            }
            per_akun: Dict[str, List[Any]] = {}
            for line in baris_per_tx.get(tx.id, []):
                entri = per_akun.setdefault(line.account_code, [line.account_name, 0.0])
                entri[1] += _angka_gl(line.subtotal) - _angka_gl(line.discount)
            line_no = 0
            for kode, (nama, nilai) in per_akun.items():
                if nilai:
                    line_no += 1
                    hasil.append({**dasar, "detail_line_no": line_no, "detail_line_id": f"purchase:{tx.id}:expense:{kode}", "account_code": kode, "account_name": nama, "debit": nilai, "kredit": 0.0})
            if _angka_gl(tx.tax_amount) > 0:
                kode, nama = akun_posting_purchase(tx)["tax"]
                line_no += 1
                hasil.append({**dasar, "detail_line_no": line_no, "detail_line_id": f"purchase:{tx.id}:tax", "account_code": kode, "account_name": nama, "debit": _angka_gl(tx.tax_amount), "kredit": 0.0})
            if _angka_gl(tx.accounts_payable):
                kode, nama = akun_posting_purchase(tx)["ap"]
                line_no += 1
                hasil.append({**dasar, "detail_line_no": line_no, "detail_line_id": f"purchase:{tx.id}:ap", "account_code": kode, "account_name": nama, "debit": 0.0, "kredit": _angka_gl(tx.accounts_payable)})

        # --- 4) Cash & Bank --- client_id tabel ini = management_clients,
        # jadi hanya ikut kalau difilter per klien (management_client_id).
        if management_client_id:
            if _perlu("cash_bank"):
                hasil.extend(_baris_gl_kas_bank(session, management_client_id, sampai_tanggal, termasuk_belum_posted, _dokumen("cash_bank", BankCashTransaction)))
            # --- 5) Fixed Assets (jurnal FA-..., sama: client_id = management_clients) ---
            if _perlu("fixed_asset"):
                hasil.extend(_baris_gl_aset_tetap(session, management_client_id, sampai_tanggal, termasuk_belum_posted, _dokumen("fixed_asset", FixedAssetJournal)))
            # --- 6) Inventory (jurnal INV-... penyesuaian / HPP / penerimaan) ---
            if _perlu("inventory"):
                hasil.extend(_baris_gl_persediaan(session, management_client_id, sampai_tanggal, termasuk_belum_posted, _dokumen("inventory", InventoryJournal)))
            # --- 7) Other Transactions (OT-..., asset_other_transactions; jurnal OTH- lama
            #        sudah disalin ke tabel ini oleh migration 48) ---
            if _perlu("other"):
                hasil.extend(_baris_gl_jurnal_modul(session, OtherTransaction, OtherTransactionLine, "other", management_client_id,
                                                sampai_tanggal, kolom_pihak="counterparty",
                                                termasuk_belum_posted=termasuk_belum_posted, syarat_tambahan=_dokumen("other", OtherTransaction),
                                                segmen_fn=_segmen_header))
            # Dimensi yang ditetapkan setelah dokumen di-post (halaman Branch Tagging).
            from modules.financial_statements import dimensi
            dimensi.pasang_tanda(session, management_client_id, hasil, hanya)

        return hasil
    except Exception as e:
        if session_override is None: session.rollback()
        print(f"Error ambil baris jurnal posted (financial statements): {e}")
        raise
    finally:
        if session_override is None: session.close()


# ============================================================
# FUNGSI TAMBAHAN CLIENT
# ============================================================

def get_client_by_nama(nama: str) -> Optional[Dict[str, Any]]:
    """Cari client berdasarkan nama persis."""
    session = SessionLocal()
    try:
        client = session.query(Client).filter(Client.nama == nama).first()
        if not client:
            return None
        result = {
            "id": client.id,
            "nama": client.nama,
            "lokasi": client.lokasi,
            "tipe": client.tipe,
            "dibuat_at": client.dibuat_at.isoformat() if client.dibuat_at else None,
        }
        return result
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()


def delete_client(client_id: str) -> bool:
    """Hapus client (management_clients)."""
    session = SessionLocal()
    try:
        client = session.query(Client).filter(Client.id == client_id).first()
        if not client:
            return False
        session.delete(client)
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error delete client: {e}")
        return False


# ============================================================
# FUNGSI TAMBAHAN HASIL
# ============================================================
    finally:
        session.close()


# ============================================================
# FUNGSI POLA AUGMENTASI (feedback koreksi user, persisten)
# ============================================================


# ============================================================
# [FIX] FUNGSI ALERT ANOMALI -- sebelumnya dipanggil dari main.py tapi
# tidak pernah didefinisikan di sini sama sekali (lihat catatan di atas
# model AlertAnomali). Sekaligus dipakai sbg kotak masuk in-app utk
# reminder deadline SPT.
# ============================================================


def update_kontak_client(client_id: str, nomor_wa: Optional[str] = None, email: Optional[str] = None) -> bool:
    """Update nomor WA dan/atau email client. Kirim None utk field yang
    tidak mau diubah (bukan dikosongkan) -- utk sengaja mengosongkan,
    kirim string kosong ""."""
    session = SessionLocal()
    try:
        row = session.query(Client).filter(Client.id == client_id).first()
        if row is None:
            return False
        if nomor_wa is not None:
            row.nomor_wa = nomor_wa or None
        if email is not None:
            row.email = email or None
        row.diperbarui_at = datetime.now()
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error update kontak client: {e}")
        return False


def update_profil_client(
    client_id: str,
    industry: Optional[str] = None,
    status: Optional[str] = None,
    assigned_accountant: Optional[str] = None,
    contact_name: Optional[str] = None,
    npwp: Optional[str] = None,
    address: Optional[str] = None,
) -> bool:
    """Update field profil client (halaman Clients di dashboard). Kirim
    None utk field yang tidak mau diubah; kirim "" utk mengosongkan."""
    session = SessionLocal()
    try:
        row = session.query(Client).filter(Client.id == client_id).first()
        if row is None:
            return False
        if industry is not None:
            row.industry = industry or None
        if status is not None:
            row.status = status or None
        if assigned_accountant is not None:
            row.assigned_accountant = assigned_accountant or None
        if contact_name is not None:
            row.contact_name = contact_name or None
        if npwp is not None:
            row.npwp = npwp or None
        if address is not None:
            row.address = address or None
        row.diperbarui_at = datetime.now()
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        print(f"Error update profil client: {e}")
        return False
    finally:
        session.close()


# ============================================================
# [BARU] FUNGSI REMINDER DEADLINE SPT
# ============================================================
# Dipanggil dari main.py /api/proses-file setelah ak.proses_file_spt()
# supaya setiap kewajiban lapor/setor per NPWP+jenis+periode tercatat
# sbg 1 baris yang bisa dipantau scheduler harian (lihat modules/
# notifikasi.py -- jalankan_pengecekan_reminder_spt()).


# [BARU -- nomor 3, pencegahan] Kata kunci nama akun yang dianggap Kas/Bank.
# Dicek via "in" (substring, case-insensitive) terhadap nama_akun yang sudah
# di-lower() -- jadi "Bank Mandiri", "Kas Kecil", "Petty Cash Kantor",
# "Giro BCA", "Tabungan BRI", "Deposito Berjangka" semuanya kena.
#
# [DIUBAH -- sinkron dengan COA IFRS standar] Kata kunci ini HANYA dipakai
# kalau sub_kategori dari sumber data kosong/generik (lihat
# _SUB_KATEGORI_UMUM_ASET). Kalau sumber data sudah menyebut sub_kategori yang
# spesifik (mis. "SHORT-TERM FINANCIAL ASSETS" untuk akun "Deposito", atau
# "TRADE RECEIVABLES" untuk akun "Bank Transfer"), sub_kategori itu DIHORMATI
# dan tidak ditimpa jadi 'Kas' cuma karena namanya kebetulan mengandung kata
# "bank"/"deposito".
_KATA_KUNCI_AKUN_KAS_BANK = ('kas', 'bank', 'petty cash', 'giro', 'tabungan', 'deposito')

# [BARU -- sinkron dengan COA IFRS standar] Nilai sub_kategori dari sumber data
# (mis. sheet COA IFRS: kolom ACCOUNT SUB) yang artinya memang Kas & Bank.
# Semuanya dipetakan ke 'Kas' -- standar yang dibaca dropdown Bank Feed,
# laporan_keuangan.py, dan VIEW v_kas_bank_dari_jurnal. Ini termasuk akun
# kas/bank yang namanya TIDAK mengandung kata kunci di atas (mis. "BCA # 1234",
# "Pety Cash - Lokasi", "Money In Transit", "Setoran Dalam Perjalanan").
# Dibandingkan setelah upper() dan spasi berlebih dirapikan.
_SUB_KATEGORI_KAS_BANK_STANDAR = (
    'CASH & CASH EQUIVALENTS',
    'CASH AND CASH EQUIVALENTS',
    'KAS DAN SETARA KAS',
    'KAS & BANK',
    'KAS',
)

# [BARU] sub_kategori generik yang belum menunjukkan klasifikasi spesifik --
# hanya untuk nilai inilah kata kunci nama akun boleh menentukan 'Kas'.
_SUB_KATEGORI_UMUM_ASET = ('', 'ASET LANCAR', 'ASET', 'CURRENT ASSET', 'CURRENT ASSETS', 'LANCAR')


def _normalisasi_sub_kategori_kas_bank(
    nama_akun: Optional[str], kategori: Optional[str], sub_kategori: Optional[str]
) -> Optional[str]:
    """
    [BARU -- nomor 3, pencegahan] Auto-koreksi sub_kategori jadi 'Kas' untuk
    akun ASET Kas/Bank -- supaya standar yang sudah dipakai
    laporan_keuangan.py (perhitungan saldo Kas bulanan utk Neraca/Arus Kas)
    dan VIEW v_kas_bank_dari_jurnal (dasar halaman Cash & Bank) tidak rusak
    lagi kalau file import Excel/input manual COA sub_kategori-nya kosong,
    salah ketik, atau memakai istilah IFRS.

    Insiden sebelumnya (perbaikan manual, lihat migration
    standarisasi_sub_kategori_kas_bank_coa): 3 akun "Kas" di 3 client sempat
    ke-tag sub_kategori='Aset Lancar' padahal seharusnya 'Kas'. Perbaikan
    itu cuma membetulkan DATA YANG SUDAH ADA -- fungsi ini yang mencegah
    masalah yang sama muncul lagi tiap kali simpan_coa_bulk() dipanggil
    (import ulang dari Excel ATAUPUN input manual dari UI, lihat pemanggil
    di main.py).

    [DIUBAH -- sinkron dengan COA IFRS standar] Urutan aturan (hanya untuk
    akun kategori ASET/ASSET, dicek case-insensitive):
      1. sub_kategori sudah bernilai istilah Kas & Bank
         (_SUB_KATEGORI_KAS_BANK_STANDAR, mis. "CASH & CASH EQUIVALENTS")
         -> jadi 'Kas', TANPA melihat nama akun.
      2. sub_kategori kosong/generik (_SUB_KATEGORI_UMUM_ASET) DAN nama akun
         mengandung kata kunci Kas/Bank -> jadi 'Kas' (perilaku lama).
      3. selain itu -> sub_kategori asli dipakai apa adanya. Jadi "Deposito"
         ber-sub "SHORT-TERM FINANCIAL ASSETS" dan "Bank Transfer" ber-sub
         "TRADE RECEIVABLES" TIDAK lagi salah jadi Kas.
    Akun non-ASET (Liabilitas/Ekuitas/dst) TIDAK disentuh.
    """
    if not kategori or str(kategori).strip().upper() not in ('ASET', 'ASSET'):
        return sub_kategori
    sub_norm = ' '.join(str(sub_kategori or '').upper().split())
    if sub_norm in _SUB_KATEGORI_KAS_BANK_STANDAR:
        return 'Kas'
    if sub_norm in _SUB_KATEGORI_UMUM_ASET:
        nama = str(nama_akun or '').strip().lower()
        if any(kw in nama for kw in _KATA_KUNCI_AKUN_KAS_BANK):
            return 'Kas'
    return sub_kategori


_JENIS_KAS_VALID = ('bank', 'kas_tunai', 'kas_kecil', 'transit')

# [BARU] Kode standar IFRS (kolom STANDARD ACCOUNT CODE di Excel COA) -> jenis_kas.
_STD_CODE_KE_JENIS_KAS = {
    'std_asset_current_cash_bank': 'bank',
    'std_asset_current_cash_on_hand': 'kas_tunai',
    'std_asset_current_cash_petty': 'kas_kecil',
    'std_asset_current_cash_transit': 'transit',
}

# Nama bank yang lazim, dipakai hanya sebagai cadangan terakhir kalau
# keterangan/kode standar tidak ada (mis. nama akun "BCA # 1234").
_KATA_NAMA_BANK = (
    'bank', 'bca', 'bri', 'bni', 'mandiri', 'permata', 'ocbc', 'cimb', 'btn', 'bjb',
    'danamon', 'uob', 'niaga', 'bpd', 'maybank', 'panin', 'mega', 'wise', 'escrow',
)


def _tentukan_jenis_kas(
    sub_kategori: Optional[str],
    nama_akun: Optional[str],
    keterangan: Optional[str] = None,
    jenis_kas: Optional[str] = None,
    standard_code: Optional[str] = None,
) -> Optional[str]:
    """
    [BARU] Tentukan jenis akun Kas & Bank (bank / kas_tunai / kas_kecil /
    transit). Hanya untuk sub_kategori 'Kas'; selain itu None.
    Urutan: nilai eksplisit -> kode standar IFRS -> deskripsi IFRS di keterangan -> tebakan dari nama akun. Kalau tidak
    bisa ditentukan, hasilnya None (akun tidak muncul di dropdown bank,
    dan bisa diisi manual).
    """
    if str(sub_kategori or '').strip() != 'Kas':
        return None
    jk = str(jenis_kas or '').strip().lower()
    if jk in _JENIS_KAS_VALID:
        return jk
    nama = str(nama_akun or '').strip().lower()
    if 'transit' in nama or 'setoran dalam perjalanan' in nama:
        return 'transit'
    kode = str(standard_code or '').strip().lower()
    if kode in _STD_CODE_KE_JENIS_KAS:
        return _STD_CODE_KE_JENIS_KAS[kode]
    ket = str(keterangan or '').strip().lower()
    if ket.startswith('cash or bank funds in transit'):
        return 'transit'
    if ket.startswith('petty cash'):
        return 'kas_kecil'
    if ket.startswith('cash on hand'):
        return 'kas_tunai'
    if ket.startswith('cash held in bank'):
        return 'bank'
    if 'petty' in nama or 'pety' in nama or 'kas kecil' in nama:
        return 'kas_kecil'
    if any(k in nama.replace('#', ' ').split() or k in nama for k in _KATA_NAMA_BANK):
        return 'bank'
    if 'kas' in nama or 'cash' in nama:
        return 'kas_tunai'
    return None


def _jenis_kas_dari_akun(nama_akun: str, akun: Dict[str, Any]) -> Optional[str]:
    """[BARU] Turunkan jenis_kas dari satu dict akun import (setelah normalisasi sub_kategori)."""
    sub = _normalisasi_sub_kategori_kas_bank(nama_akun, akun.get("kategori"), akun.get("sub_kategori"))
    return _tentukan_jenis_kas(
        sub, nama_akun, akun.get("keterangan"), akun.get("jenis_kas"), akun.get("standard_account_code")
    )


def _angka(v) -> float:
    """
    [FIX] Konversi nilai ke float dengan aman -- None/NaN/inf semua
    dianggap 0.0. Kode lama di file ini pakai pola
    `float(x.get("jml_debet") or 0)`, yang TIDAK aman untuk NaN:
    `float('nan') or 0` mengembalikan `nan` itu sendiri (NaN dianggap
    truthy di Python, beda dari None/0/""), jadi fallback "or 0"-nya
    tidak pernah kepakai kalau nilainya NaN.

    Ini SANGAT penting di sini secara khusus: tarik_draf_jurnal_ke_posting()
    memakai fungsi ini untuk isi kolom jml_debet/jml_kredit di
    JurnalPosting -- yaitu jurnal yang SUDAH PERMANEN tersimpan di
    database dan jadi sumber Neraca/Laba Rugi (modules/laporan_keuangan.py).
    Tanpa fix ini, 1 baris dengan jml_debet/jml_kredit NaN akan
    TERSIMPAN sebagai NaN secara permanen (kolom Float di SQLite/Postgres
    menerima NaN tanpa error) -- lalu MERACUNI seluruh total saldo akun
    itu di setiap laporan yang dibuat setelahnya, tanpa ada error yang
    kelihatan sama sekali.
    """
    if v is None:
        return 0.0
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    if pd.isna(f) or f in (float("inf"), float("-inf")):
        return 0.0
    return f


def _kode_bank_dari_nama_lokal(nama_bank: str) -> str:
    """
    [Prioritas #7] Duplikat SENGAJA dari accounting_export._kode_bank_dari_nama()
    -- db_client.py tidak boleh import dari modules/ (risiko circular import,
    karena beberapa modules/*.py sudah import db_client). Kalau logika kode
    bank di accounting_export.py diubah, logika ini WAJIB diubah juga supaya
    voucher yang di-mint di sini (saat draft dibuat) tetap konsisten dengan
    prefix yang dipakai saat export (mis. "BRI-0726-1").

    KETERBATASAN (didokumentasikan, bukan bug baru): ambil KATA TERAKHIR
    saja. Bekerja baik untuk "BANK BRI" -> "BRI", tapi salah untuk nama
    sheet/bank yang tidak mengikuti pola itu, mis. "Rekening Utama Kantor"
    -> "KANTOR" (bukan nama bank sama sekali). Lihat
    _deteksi_kode_bank_robust() di bawah -- dipakai duluan oleh
    beri_nomor_voucher_draf_jurnal(), fungsi INI cuma jadi fallback
    TERAKHIR kalau deteksi robust & Claude sama-sama tidak bisa memutuskan.
    """
    kata = str(nama_bank).strip().upper().split()
    return kata[-1] if kata else "BANK"


# [BARU] Daftar bank umum Indonesia untuk deteksi kode bank yang lebih
# andal daripada _kode_bank_dari_nama_lokal() (yang cuma ambil kata
# terakhir). Urutan tidak penting -- dicocokkan sebagai substring ke nama
# bank/sheet apa adanya (huruf besar semua). Tambah entri baru di sini
# kalau ada bank lain yang sering muncul di rekening koran client.
_DAFTAR_BANK_DIKENAL = [
    "BCA", "MANDIRI", "BNI", "BRI", "CIMB", "PERMATA", "BTN", "BSI",
    "DANAMON", "PANIN", "OCBC", "MAYBANK", "UOB", "BUKOPIN", "MEGA",
    "SINARMAS", "COMMONWEALTH", "HSBC", "STANDARD CHARTERED", "CITIBANK",
    "DBS", "ARTHA GRAHA", "JAGO", "SEABANK", "NEO COMMERCE", "ALLO",
]


def _deteksi_kode_bank_robust(nama_bank: Optional[str]) -> Optional[str]:
    """
    [BARU] Coba cocokkan nama_bank (nama sheet/bank mentah dari file yang
    diupload) ke _DAFTAR_BANK_DIKENAL lewat substring match (mis. "Bank
    BCA Cabang Sudirman" -> "BCA", "PT XYZ - Rek. Mandiri" -> "MANDIRI").
    Ini yang dicoba PERTAMA sebelum _kode_bank_dari_nama_lokal() (ambil
    kata terakhir) -- jauh lebih tahan terhadap format nama sheet yang
    bervariasi.

    Return None kalau tidak ada satu pun nama bank dikenal yang cocok --
    caller (beri_nomor_voucher_draf_jurnal) akan lanjut coba Claude
    (kalau pakai_ai=True), baru kalau itu juga gagal jatuh ke
    _kode_bank_dari_nama_lokal() sebagai upaya terakhir.
    """
    n = str(nama_bank or "").strip().upper()
    if not n:
        return None
    for kandidat in _DAFTAR_BANK_DIKENAL:
        if kandidat in n:
            return kandidat
    return None


_SYSTEM_PROMPT_DETEKSI_BANK = (
    "Kamu membantu sistem akuntansi mengenali kode bank singkat dari nama "
    "sheet/label rekening koran yang tidak baku. Balas HANYA dengan kode "
    "bank singkat huruf besar tanpa spasi (contoh: BCA, MANDIRI, BNI, BRI, "
    "CIMB), tanpa penjelasan apa pun. Kalau teks yang diberikan sama "
    "sekali tidak mengandung petunjuk nama bank (mis. cuma nama cabang, "
    "nama file, atau nama kantor), balas persis dengan kata "
    "TIDAK_DIKETAHUI."
)


def _deteksi_kode_bank_dengan_claude(nama_bank: str, keterangan_contoh: Optional[str], client_id: Optional[str]) -> Optional[str]:
    """
    [BARU] Fallback Claude -- HANYA dipanggil kalau _deteksi_kode_bank_robust()
    gagal (nama bank tidak cocok ke daftar dikenal). Pakai
    modules.claude_client.panggil_claude_teks() (Claude API ASLI --
    BUKAN panggil_claude_terstruktur() yang sejak refactor lain sekarang
    selalu ke Groq, lihat catatan di claude_client.py). Import dilakukan
    DI DALAM fungsi (bukan di top-level file) supaya tidak menambah
    dependency wajib modules/ di db_client.py untuk kode yang tidak
    memanggil fallback ini sama sekali (mis. saat ANTHROPIC_API_KEY
    belum di-set/tidak dipakai).

    Return kode bank (string) kalau Claude yakin, atau None kalau Claude
    bilang TIDAK_DIKETAHUI / panggilan API gagal (exception APA PUN
    ditelan di sini -- pemanggil harus tetap dapat nomor voucher walau
    Claude down, lihat beri_nomor_voucher_draf_jurnal()).
    """
    try:
        from modules.claude_client import panggil_claude_teks, ClaudeError
    except Exception:
        return None

    prompt = f'Nama sheet/label rekening koran: "{nama_bank}"'
    if keterangan_contoh:
        prompt += f'\nContoh keterangan transaksi di sheet ini: "{keterangan_contoh}"'

    try:
        jawaban = panggil_claude_teks(
            prompt,
            modul_pemanggil="db_client_deteksi_kode_bank_voucher",
            client_id=str(client_id) if client_id is not None else None,
            system_prompt=_SYSTEM_PROMPT_DETEKSI_BANK,
            max_tokens=20,
        )
    except ClaudeError as e:
        print(f"[voucher] Claude gagal deteksi kode bank untuk '{nama_bank}': {e}")
        return None
    except Exception as e:
        print(f"[voucher] Error tak terduga saat deteksi kode bank via Claude: {e}")
        return None

    kode = jawaban.strip().upper().split()[0] if jawaban and jawaban.strip() else ""
    # Validasi ringan: kode bank wajar itu pendek & cuma huruf/angka --
    # tolak kalau Claude malah balas kalimat penuh (harusnya tidak terjadi
    # krn system prompt sudah tegas, tapi jangan percaya buta ke output AI).
    if not kode or kode == "TIDAK_DIKETAHUI" or len(kode) > 15 or not kode.replace("_", "").isalnum():
        return None
    return kode


def _periode_voucher_dari_tanggal(tanggal_str, default_bulan: int = None, default_tahun: int = None) -> str:
    """[Prioritas #7] Format "MMYY" dari tanggal baris (mis. "0726" utk Juli
    2026). Fallback ke default_bulan/tahun (mis. bulan file diupload) atau
    bulan berjalan kalau tanggal baris tidak bisa diparse -- baris TETAP
    dapat voucher (tidak boleh gagal cuma karena 1 tanggal aneh), hanya
    mungkin masuk periode yg sedikit meleset & perlu dicek manual."""
    import pandas as _pd
    t = _pd.to_datetime(tanggal_str, errors="coerce")
    if _pd.isna(t):
        bulan = default_bulan or datetime.now().month
        tahun = default_tahun or datetime.now().year
    else:
        bulan, tahun = t.month, t.year
    return f"{bulan:02d}{str(tahun)[-2:]}"


# ============================================================
# FUNGSI UPLOAD BATCH (dedup upload rekening koran)
# ============================================================

def _buat_transaction_hash_baris(baris: Dict[str, Any]) -> str:
    """
    [dedup upload] Duplikat SENGAJA dari
    modules/dedup_transaksi.buat_signature_baris() -- db_client.py
    tidak boleh import dari modules/ (risiko circular import, sama
    seperti alasan _kode_bank_dari_nama_lokal() di atas). KALAU FORMULA
    DI modules/dedup_transaksi.py DIUBAH, FORMULA DI SINI WAJIB DIUBAH
    JUGA -- kalau tidak, hash yang dihitung saat evaluasi (sebelum baris
    disimpan) tidak akan cocok dgn hash yang benar-benar tersimpan di
    kolom jurnal_posting.transaction_hash, dan deteksi duplikat jadi
    tidak berfungsi sama sekali (selalu menganggap semua baris baru).
    """
    import hashlib

    def _nominal(v):
        try:
            if v is None or (isinstance(v, float) and pd.isna(v)):
                return "0.00"
            return f"{float(v):.2f}"
        except (TypeError, ValueError):
            return "0.00"

    def _tanggal(v):
        t = pd.to_datetime(v, errors="coerce")
        if pd.isna(t):
            return str(v or "")
        return t.strftime("%Y-%m-%d")

    def _keterangan(v):
        if v is None:
            return ""
        import re
        return re.sub(r"\s+", " ", str(v).strip().lower())

    bagian = [
        _tanggal(baris.get("tanggal")),
        str(baris.get("bank") or "").strip().upper(),
        _keterangan(baris.get("keterangan")),
        _nominal(baris.get("jml_debet")),
        _nominal(baris.get("jml_kredit")),
        _nominal(baris.get("saldo")),
    ]
    return hashlib.sha256("|".join(bagian).encode("utf-8")).hexdigest()


# Nilai status jurnal_posting yang sah -- dijaga di satu tempat supaya
# update_jurnal_posting() & endpoint PATCH di main.py konsisten menolak
# nilai lain (mis. typo atau status lama 'Unposted'/'Reconciled'/'Voided'
# ala frontend yang TIDAK ADA representasinya di backend, lihat catatan di
# jurnalBridge.ts::STATUS_MAP).
STATUS_JURNAL_VALID = {"draft", "terposting", "ditolak"}


# ============================================================
# [BARU - export 14 sheet] RIWAYAT SALDO BULANAN
# ============================================================
# Snapshot saldo per akun per bulan, dipakai sheet "Ringkasan" untuk
# tren Piutang/Utang per bulan. Diisi tiap kali laporan bulanan
# digenerate (lihat endpoint generate laporan bulanan di main.py).


# ============================================================
# ACCOUNTING CORE / SECURITY HELPERS
# ============================================================

def user_has_client_access(user_id: Optional[str], client_id: str, role: Optional[str] = None) -> bool:
    """Return True jika user boleh mengakses client. tahap_5 & super_admin
    (lihat RBAC.md) = superuser, selalu lolos ke SEMUA client.

    Untuk role selain itu, production harus memiliki baris aktif di
    user_client_access. Development anonymous user (id=0, tahap_5) tetap bisa
    bekerja ketika ALLOW_ANONYMOUS_DEV aktif di modules/auth/core.py.

    user_id sekarang UUID (str) -- id user dev anonymous (0) SENGAJA bukan
    UUID valid, tapi tidak pernah dipakai untuk query di sini karena
    role-nya selalu "tahap_5" (short-circuit di baris pertama di atas).
    """
    if role in ("tahap_5", "super_admin"):
        return True
    if not user_id:
        return False
    session = SessionLocal()
    try:
        row = session.query(UserClientAccess).filter(
            UserClientAccess.user_id == user_id,
            UserClientAccess.client_id == client_id,
            UserClientAccess.active.is_(True),
        ).first()
        return row is not None
    except Exception:
        session.rollback()
        return False
    finally:
        session.close()


def set_user_client_access(user_id: str, client_id: str, active: bool = True,
                           access_role: Optional[str] = None) -> bool:
    session = SessionLocal()
    try:
        row = session.query(UserClientAccess).filter(
            UserClientAccess.user_id == user_id,
            UserClientAccess.client_id == client_id,
        ).first()
        if row is None:
            row = UserClientAccess(user_id=user_id, client_id=client_id, active=active, access_role=access_role)
            session.add(row)
        else:
            row.active = active
            row.access_role = access_role or row.access_role
        session.commit()
        return True
    except Exception:
        session.rollback()
        return False
    finally:
        session.close()


def get_user_client_access(user_id: Optional[str], client_id: str) -> Optional[Dict[str, Any]]:
    """Baris akses AKTIF milik 1 user ke 1 client tertentu, atau None kalau
    tidak ada -- dipakai modules/auth/core.py::require_client_level() untuk
    baca access_role (org_owner..viewer, lihat RBAC.md) user ini di client
    ini secara spesifik (beda dari user_has_client_access() yang cuma
    balikin True/False tanpa peduli access_role-nya apa)."""
    if not user_id:
        return None
    session = SessionLocal()
    try:
        row = session.query(UserClientAccess).filter(
            UserClientAccess.user_id == user_id,
            UserClientAccess.client_id == client_id,
            UserClientAccess.active.is_(True),
        ).first()
        if row is None:
            return None
        return {"access_role": row.access_role, "active": row.active}
    except Exception:
        session.rollback()
        return None
    finally:
        session.close()


def daftar_akses_client(client_id: str) -> List[Dict[str, Any]]:
    """Semua user (yang aksesnya masih aktif) yang punya akses ke 1 client
    tertentu -- kebalikan dari daftar_user_client_access() (yang per-user,
    dipakai company switcher). Dipakai GET /api/client/{client_id}/access
    untuk menampilkan siapa saja yang sudah diberi akses & access_role apa."""
    session = SessionLocal()
    try:
        rows = session.query(UserClientAccess, User).join(
            User, UserClientAccess.user_id == User.id_user
        ).filter(
            UserClientAccess.client_id == client_id,
            UserClientAccess.active.is_(True),
        ).all()
        return [
            {
                "user_id": access.user_id,
                "username": u.username,
                "nama": u.nama_user,
                "access_role": access.access_role,
            }
            for access, u in rows
        ]
    finally:
        session.close()


def daftar_user_client_access(user_id: str) -> List[Dict[str, Any]]:
    session = SessionLocal()
    try:
        rows = session.query(UserClientAccess, Client).join(
            Client, UserClientAccess.client_id == Client.id
        ).filter(UserClientAccess.user_id == user_id, UserClientAccess.active.is_(True)).all()
        return [
            {"client_id": access.client_id, "client_name": client.nama, "access_role": access.access_role}
            for access, client in rows
        ]
    finally:
        session.close()

# ============================================================
# MODUL TAX & COMPLIANCE (BARU) -- 2 tabel dibuat manual oleh user lewat
# Supabase, schema "5_Planning": fiscal_correction (rekonsiliasi
# akuntansi vs fiskal per kategori/bulan -- sumber TaxReconciliation.tsx)
# dan tax_compliance_task (checklist tugas kepatuhan pajak custom --
# sumber ComplianceTasks.tsx). Kewajiban pajak (PPN/PPh) ITU SENDIRI TETAP
# diturunkan dari jurnal transaksi (lihat taxBridge.ts di frontend,
# kategori transaksi 'Tax') -- dua tabel ini melengkapi bagian yang TIDAK
# bisa diturunkan dari jurnal: koreksi fiskal manual & checklist tugas.
# ============================================================


# ============================================================
# MODUL AUDIT (BARU) -- 4 tabel dibuat manual oleh user lewat Supabase,
# schema "6_Intelligence": audit_finding (temuan audit + risk/status/
# root cause/rekomendasi/tanggapan manajemen), audit_stage (progres
# tahapan audit tahunan), audit_activity (log aktivitas per finding/
# client -- auto-tercatat setiap ada perubahan finding/evidence), dan
# audit_evidence (lampiran file per finding -- disimpan sbg bytea
# LANGSUNG di Postgres, TIDAK pakai Supabase Storage, supaya tidak
# nambah dependency baru). Sumber src/app/audit/page.tsx -- sebelumnya
# findings/auditStages/auditActivities di halaman itu SENGAJA array
# statis kosong karena belum ada tabel. Lihat
# src/app/audit/lib/auditBridge.ts untuk sisi frontend.
# ============================================================


AUDIT_EVIDENCE_MAX_BYTES = 10 * 1024 * 1024  # [BARU] batas ukuran 1 file evidence


def _audit_num(v):
    return float(v) if v is not None else 0.0


def _audit_iso_date(d):
    return d.isoformat() if d else None


def _audit_iso_dt(dt):
    return dt.isoformat() if dt else None


class ManagementPayrollSetting(Base):
    """Payroll > Settings: tarif BPJS, batas upah, biaya jabatan, nama akun
    jurnal, dst. -- 1 baris per klien, isi fleksibel di kolom JSONB `settings`
    (kunci mengikuti PayrollSettings di src/app/payroll/lib/payrollTypes.ts).
    Lihat modules/management/payroll_v1.py & migrations/38-*.py."""
    __tablename__ = "management_payroll_settings"
    __table_args__ = (
        UniqueConstraint("client_id", name="uq_management_payroll_settings_client"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False)
    settings = Column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementPayrollEmployee(Base):
    """Payroll > Employees: master karyawan per klien (soft delete lewat
    deleted_at). NIP unik per klien (di antara yang belum dihapus)."""
    __tablename__ = "management_payroll_employees"

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False, index=True)
    nip = Column(String(50), nullable=False)
    name = Column(String(255), nullable=False)
    position = Column(String(255), nullable=True)
    department = Column(String(255), nullable=True)
    branch = Column(String(255), nullable=True)
    employment_type = Column(String(10), nullable=False, default="PKWTT", server_default=text("'PKWTT'"))
    join_date = Column(Date, nullable=True)
    npwp = Column(String(50), nullable=True)
    ptkp = Column(String(10), nullable=False, default="TK/0", server_default=text("'TK/0'"))
    base_salary = Column(Numeric(18, 2), nullable=False, default=0, server_default=text("0"))
    fixed_allowance = Column(Numeric(18, 2), nullable=False, default=0, server_default=text("0"))
    variable_allowance = Column(Numeric(18, 2), nullable=False, default=0, server_default=text("0"))
    bank_name = Column(String(100), nullable=True)
    bank_account = Column(String(100), nullable=True)
    bpjs_tk = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    bpjs_kes = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(PG_UUID(as_uuid=False), nullable=True)


class ManagementPayrollRun(Base):
    """Payroll > Payroll Run: 1 baris per klien per periode (YYYY-MM).
    `lines` (JSONB) = snapshot per karyawan (data master + input + hasil
    hitung) supaya payroll yang sudah disetujui tidak berubah walau master
    karyawan diedit. Kolom total_* dihitung server dari `lines`.
    Status: draft -> approved -> paid (lihat payroll_v1.py)."""
    __tablename__ = "management_payroll_runs"
    __table_args__ = (
        UniqueConstraint("client_id", "period", name="uq_management_payroll_runs_client_period"),
    )

    id = Column(PG_UUID(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    client_id = Column(PG_UUID(as_uuid=False), ForeignKey("management_clients.id"), nullable=False, index=True)
    period = Column(String(7), nullable=False)
    pay_date = Column(Date, nullable=False)
    status = Column(String(20), nullable=False, default="draft", server_default=text("'draft'"))
    lines = Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    headcount = Column(Integer, nullable=False, default=0, server_default=text("0"))
    total_gross = Column(Numeric(18, 2), nullable=False, default=0, server_default=text("0"))
    total_pph21 = Column(Numeric(18, 2), nullable=False, default=0, server_default=text("0"))
    total_bpjs = Column(Numeric(18, 2), nullable=False, default=0, server_default=text("0"))
    total_net = Column(Numeric(18, 2), nullable=False, default=0, server_default=text("0"))
    # Riwayat perubahan status [{at, by, from, to, reason}] -- termasuk buka kembali (migration 39).
    status_history = Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    approved_at = Column(DateTime(timezone=True), nullable=True)
    approved_by = Column(PG_UUID(as_uuid=False), nullable=True)
    paid_at = Column(DateTime(timezone=True), nullable=True)
    paid_by = Column(PG_UUID(as_uuid=False), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), nullable=False)
    created_by = Column(PG_UUID(as_uuid=False), nullable=True)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    edited_by = Column(PG_UUID(as_uuid=False), nullable=True)
