"""
modules/financial_statements/gl_ledger.py
===========================================
Buku besar permanen (`gl_entries`, migration 82).

Alur tulis
    trigger di tabel sumber  -> gl_posting_queue   (dokumen posted apa pun yang berubah, lewat jalur apa pun)
    sebelum COMMIT           -> proses_sebelum_commit: susun jurnal dokumen itu dengan rumus yang SAMA dengan laporan
                                (db_client.ambil_baris_jurnal_dari_sumber), bandingkan dengan yang tercatat, tambahkan
                                bila berbeda. Satu transaksi dengan dokumennya: keduanya tersimpan atau keduanya batal.
    Baris tidak pernah diubah / dihapus. Dokumen yang berubah mendapat baris 'cancel' (kebalikan baris lama, tanggal
    sama) + baris 'post' revisi baru. Baris BERLAKU = 'post' yang belum dibatalkan.

Mode per klien (gl_ledger_state)
    shadow  gl_entries ditulis; laporan tetap dari modul. Kegagalan menulis TIDAK menggagalkan transaksi pengguna:
            dokumennya tetap di antrean dan dicoba lagi.
    active  laporan Actual membaca gl_entries. Jurnal yang tidak seimbang / tanpa kode akun menggagalkan posting.

Pengaman baca: kalau masih ada antrean yang belum tercatat, laporan memakai cara lama untuk permintaan itu, jadi
tidak pernah menampilkan buku besar yang tertinggal.

Kunci: satu advisory lock per klien, dipegang hanya di ujung transaksi. Di bawah READ COMMITTED, dokumen selalu dibaca
SETELAH lock didapat, sehingga dua penulisan bersamaan untuk klien yang sama tidak bisa saling menimpa.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from sqlalchemy import text
from sqlalchemy.orm import Session

import db_client as dbc
from ..logging_config import get_module_logger

logger = get_module_logger("gl_ledger")

SEN = Decimal("0.01")
_PREFIX = {"je": "journal_entry", "sales": "sales", "purchase": "purchase", "cash_bank": "cash_bank",
           "fixed_asset": "fixed_asset", "inventory": "inventory", "other": "other"}
_URUT_SUMBER = "array_position(ARRAY['journal_entry','sales','purchase','cash_bank','fixed_asset','inventory','other'], e.source_kind)"
_BERLAKU = "e.entry_type = 'post' AND NOT EXISTS (SELECT 1 FROM gl_entries c WHERE c.cancels_entry_id = e.id)"
_DIMENSI = ("cost_center", "branch", "project", "department")

Dokumen = Tuple[str, str]  # (source_kind, source_id)


class JurnalDitolak(Exception):
    """Jurnal tidak boleh masuk buku besar (mode active)."""


# ============================================================
# KETERSEDIAAN
# ============================================================

_siap = {"ya": False, "cek": 0.0}


def siap(conn=None) -> bool:
    """True kalau migration 82 sudah dijalankan. Jawaban "belum" dicek ulang tiap menit."""
    if _siap["ya"]:
        return True
    if dbc.engine.dialect.name != "postgresql" or time.monotonic() - _siap["cek"] < 60 and _siap["cek"]:
        return False
    sql = text("SELECT to_regclass('gl_entries') IS NOT NULL AND to_regclass('gl_ledger_state') IS NOT NULL AND to_regclass('gl_posting_queue') IS NOT NULL")
    if conn is not None:
        ada = bool(conn.execute(sql).scalar())
    else:
        with dbc.engine.connect() as c:
            ada = bool(c.execute(sql).scalar())
    _siap.update(ya=ada, cek=time.monotonic())
    return ada


def _kunci_klien(s, client_id: str) -> None:
    s.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('gl:' || :c, 0))"), {"c": str(client_id)})


def status_klien(s, client_id: str) -> Optional[Dict[str, Any]]:
    r = s.execute(text("SELECT mode, backfilled_at, last_check_at, last_check, changed_at, changed_by_name FROM gl_ledger_state WHERE client_id = :c"),
                  {"c": client_id}).mappings().first()
    return dict(r) if r else None


# ============================================================
# MENYUSUN & MEMBANDINGKAN
# ============================================================

def _uang(v: Any) -> Decimal:
    return Decimal(str(v or 0)).quantize(SEN, rounding=ROUND_HALF_UP)


def _teks(v: Any) -> Optional[str]:
    return (str(v).strip() or None) if v is not None else None


def dokumen_dari_kunci(jurnal_id: str) -> Dokumen:
    awal, _, sid = jurnal_id.partition(":")
    return _PREFIX[awal[:-3] if awal.endswith("_rv") else awal], sid


def baris_ke_entri(b: Dict[str, Any]) -> Dict[str, Any]:
    kind, sid = dokumen_dari_kunci(b["jurnal_id"])
    seg = b.get("segmen") or {}
    return {
        "source_kind": kind, "source_id": sid, "journal_key": b["jurnal_id"], "line_key": str(b["detail_line_id"]),
        "line_no": b.get("detail_line_no"), "entry_date": b["tanggal"], "document_no": b.get("nomor"),
        "account_code": str(b.get("account_code") or "").strip(), "account_name": b.get("account_name"),
        "description": b.get("keterangan"), "party": b.get("pihak"),
        "debit": _uang(b.get("debit")), "credit": _uang(b.get("kredit")),
        **{d: _teks(seg.get(d)) for d in _DIMENSI},
        "is_adjustment": bool(b.get("is_adjustment")), "is_closing": b.get("sumber") == "year_end_closing",
    }


# Yang menentukan angka laporan. Perubahan teks (keterangan, pihak) saja tidak membuat revisi baru.
_KOLOM_ANGKA = ("entry_date", "account_code", "debit", "credit", *_DIMENSI, "is_adjustment", "is_closing")


def tanda(e: Dict[str, Any]) -> tuple:
    return tuple(e[k] for k in _KOLOM_ANGKA)


def kelompok_dokumen(entri: Iterable[Dict[str, Any]]) -> Dict[Dokumen, Dict[Tuple[str, str], Dict[str, Any]]]:
    hasil: Dict[Dokumen, Dict[Tuple[str, str], Dict[str, Any]]] = defaultdict(dict)
    for e in entri:
        hasil[(e["source_kind"], e["source_id"])][(e["journal_key"], e["line_key"])] = e
    return hasil


def sama(a: Dict[Tuple[str, str], Dict[str, Any]], b: Dict[Tuple[str, str], Dict[str, Any]]) -> bool:
    return a.keys() == b.keys() and all(tanda(a[k]) == tanda(b[k]) for k in a)


def masalah_jurnal(entri: Iterable[Dict[str, Any]]) -> Optional[str]:
    """Alasan jurnal 1 dokumen tidak sah (None = sah). Asal & pembalik diperiksa terpisah."""
    selisih: Dict[str, Decimal] = defaultdict(Decimal)
    nomor = ""
    for e in entri:
        nomor = e.get("document_no") or nomor
        if not e["account_code"]:
            return f"{nomor}: a journal line has no account."
        selisih[e["journal_key"]] += e["debit"] - e["credit"]
    beda = next((v for v in selisih.values() if v), None)
    return None if beda is None else f"{nomor}: debit and credit differ by {beda:,.2f}."


def _dari_sumber(s, client_id: str, dokumen: Optional[Iterable[Dokumen]] = None) -> Dict[Dokumen, Dict]:
    hanya = None
    if dokumen is not None:
        hanya = defaultdict(set)
        for kind, sid in dokumen:
            hanya[kind].add(sid)
    baris = dbc.ambil_baris_jurnal_dari_sumber(management_client_id=client_id, termasuk_penutup=True, session_override=s, hanya=hanya)
    return kelompok_dokumen(baris_ke_entri(b) for b in baris if b.get("tanggal"))


_KOLOM = ("id", "source_kind", "source_id", "journal_key", "line_key", "line_no", "revision", "entry_date", "document_no", "account_code",
          "account_name", "description", "party", "debit", "credit", *_DIMENSI, "is_adjustment", "is_closing")


def _tercatat(s, client_id: str, dokumen: Optional[Iterable[Dokumen]] = None) -> Dict[Dokumen, Dict]:
    syarat, param = "", {"c": client_id}
    if dokumen is not None:
        syarat = " AND e.source_id = ANY(CAST(:ids AS uuid[]))"
        param["ids"] = sorted({sid for _, sid in dokumen})
    rows = s.execute(text(f"SELECT {', '.join('e.' + k for k in _KOLOM)} FROM gl_entries e WHERE e.client_id = :c{syarat} AND {_BERLAKU}"), param)
    return kelompok_dokumen({**dict(zip(_KOLOM, r)), "source_id": str(r[2])} for r in rows)


# ============================================================
# MENULIS
# ============================================================

_KOLOM_TULIS = tuple(k for k in _KOLOM if k != "id")
# Satu perintah untuk banyak baris: trigger saldo bulanan (migration 85) cukup jalan sekali per kiriman.
_SQL_POST = text(f"INSERT INTO gl_entries (client_id, entry_type, reason, {', '.join(_KOLOM_TULIS)}) "
                 f"SELECT client_id, 'post', reason, {', '.join(_KOLOM_TULIS)} FROM jsonb_populate_recordset(NULL::gl_entries, CAST(:baris AS jsonb))")
_SALIN = ("client_id", "source_kind", "source_id", "journal_key", "line_key", "line_no", "revision", "entry_date", "document_no",
          "account_code", "account_name", "description", "party", *_DIMENSI, "is_adjustment", "is_closing")
_SQL_CANCEL = text(f"INSERT INTO gl_entries ({', '.join(_SALIN)}, entry_type, cancels_entry_id, debit, credit, reason) "
                   f"SELECT {', '.join(_SALIN)}, 'cancel', id, credit, debit, :reason FROM gl_entries WHERE id = ANY(:ids) ORDER BY id")


def _per_jurnal(d: Dict[Tuple[str, str], Dict[str, Any]]) -> Dict[str, Dict[Tuple[str, str], Dict[str, Any]]]:
    hasil: Dict[str, Dict] = defaultdict(dict)
    for k, e in d.items():
        hasil[k[0]][k] = e
    return hasil


def _catat(s, client_id: str, dokumen: Iterable[Dokumen], sumber: Dict, tercatat: Dict, alasan: str) -> int:
    """Samakan gl_entries dengan `sumber` untuk `dokumen`. Satuan koreksi = 1 jurnal: jurnal asal tidak disentuh saat
    dokumennya dibalik, pembaliknya (RV-) hanya ditambahkan. Return jumlah dokumen yang ditulis."""
    batal: List[int] = []
    ganti: List[Tuple[str, List[Dict[str, Any]], bool]] = []  # (journal_key, baris baru, ada yang dibatalkan)
    n_dokumen = 0
    for d in sorted(set(dokumen)):
        if sama(sumber.get(d, {}), tercatat.get(d, {})):
            continue
        n_dokumen += 1
        a, b = _per_jurnal(sumber.get(d, {})), _per_jurnal(tercatat.get(d, {}))
        for jk in sorted(set(a) | set(b)):
            if sama(a.get(jk, {}), b.get(jk, {})):
                continue
            batal += [e["id"] for e in b.get(jk, {}).values()]
            if a.get(jk):
                ganti.append((jk, list(a[jk].values()), jk in b))
    if not n_dokumen:
        return 0
    revisi = dict(s.execute(text("SELECT journal_key, max(revision) FROM gl_entries WHERE client_id = :c AND source_id = ANY(CAST(:ids AS uuid[])) GROUP BY 1"),
                            {"c": client_id, "ids": sorted({b["source_id"] for _, baris, _ in ganti for b in baris})}).all()) if ganti else {}
    if batal:
        s.execute(_SQL_CANCEL, {"ids": batal, "reason": "correction" if alasan == "posting" else alasan})
    baru = [{**{k: v for k, v in e.items() if k != "id"}, "client_id": client_id, "revision": revisi.get(jk, 0) + 1,
             "reason": "correction" if alasan == "posting" and dibatalkan else alasan}
            for jk, baris, dibatalkan in ganti for e in baris]
    for i in range(0, len(baru), 5000):
        s.execute(_SQL_POST, {"baris": json.dumps(baru[i:i + 5000], default=str)})
    return n_dokumen


def _isi_penuh(s, client_id: str, alasan: str, lewati_terkunci: bool = False) -> Dict[str, int]:
    """Samakan SELURUH buku besar klien dengan modul. Pemanggil sudah memegang kunci klien."""
    batas_antrean = s.execute(text("SELECT max(id) FROM gl_posting_queue WHERE client_id = :c"), {"c": client_id}).scalar()
    sumber, tercatat = _dari_sumber(s, client_id), _tercatat(s, client_id)
    dokumen: Set[Dokumen] = set(sumber) | set(tercatat)
    dilewati = 0
    if lewati_terkunci:
        terkunci = pemeriksa_kunci(s, client_id)
        aman = set()
        for d in dokumen:
            tgl = {e["entry_date"] for sisi in (sumber, tercatat) for e in sisi.get(d, {}).values()}
            if any(terkunci(t) for t in tgl) and not sama(sumber.get(d, {}), tercatat.get(d, {})):
                dilewati += 1
            else:
                aman.add(d)
        dokumen = aman
    n = _catat(s, client_id, dokumen, sumber, tercatat, alasan)
    if batas_antrean:
        s.execute(text("DELETE FROM gl_posting_queue WHERE client_id = :c AND id <= :b"), {"c": client_id, "b": batas_antrean})
    s.execute(text("INSERT INTO gl_ledger_state (client_id, backfilled_at) VALUES (:c, now()) "
                   "ON CONFLICT (client_id) DO UPDATE SET backfilled_at = COALESCE(gl_ledger_state.backfilled_at, now())"), {"c": client_id})
    return {"posted": n, "skipped_locked": dilewati}


def pemeriksa_kunci(s, client_id: str):
    tutup = s.query(dbc.func.max(dbc.ManagementClientFiscalClosing.period_end)).filter(
        dbc.ManagementClientFiscalClosing.client_id == client_id, dbc.ManagementClientFiscalClosing.status == "closed").scalar()
    bulan = {m for (m,) in s.query(dbc.JeMonthLock.month).filter(dbc.JeMonthLock.client_id == client_id, dbc.JeMonthLock.locked.is_(True)).all()}
    return lambda t: bool((tutup and t <= tutup) or t.replace(day=1) in bulan)


MAKS_SISA = 500  # sisa antrean transaksi lain yang ikut dibereskan saat pengguna menyimpan


def _proses_klien(s, client_id: str, maks_sisa: Optional[int] = None) -> None:
    """Catat antrean 1 klien. Mode active: jurnal tidak sah milik transaksi INI menggagalkan posting; yang datang dari
    transaksi lain (mis. SQL langsung) dibiarkan di antrean, sehingga laporan memakai cara lama & halaman Ledger Check
    menampilkannya -- pengguna lain tidak ikut terhambat."""
    _kunci_klien(s, client_id)
    antre = s.execute(text(
        "WITH q AS ((SELECT id, source_kind, source_id, true AS sendiri FROM gl_posting_queue WHERE client_id = :c AND txid = txid_current()) UNION ALL "
        "(SELECT id, source_kind, source_id, false FROM gl_posting_queue WHERE client_id = :c AND txid <> txid_current() ORDER BY id LIMIT :n)) "
        "SELECT q.*, st.client_id IS NOT NULL, st.backfilled_at IS NOT NULL, st.mode FROM q LEFT JOIN gl_ledger_state st ON st.client_id = :c"),
        {"c": client_id, "n": maks_sisa}).all()
    if not antre:
        return
    ada_status, terisi, mode = antre[0][4:7]
    antre = [r[:4] for r in antre]
    if not ada_status:  # klien dibuat setelah migration 82: isi langsung, dokumennya masih sedikit
        _isi_penuh(s, client_id, "posting")
        return
    if terisi:  # belum diisi -> cukup kosongkan; pengisian awal membaca semuanya
        dokumen = {(k, str(i)) for _, k, i, _ in antre}
        milik_sendiri = {(k, str(i)) for _, k, i, sendiri in antre if sendiri}
        sumber = _dari_sumber(s, client_id, dokumen)
        if mode == "active":
            for d in sorted(dokumen):
                alasan = masalah_jurnal(sumber.get(d, {}).values())
                if alasan and d in milik_sendiri:
                    raise JurnalDitolak(f"This journal cannot be posted. {alasan}")
                if alasan:
                    dokumen.discard(d)
            antre = [r for r in antre if (r[1], str(r[2])) in dokumen]
        _catat(s, client_id, dokumen, sumber, _tercatat(s, client_id, dokumen), "posting")
    s.execute(text("DELETE FROM gl_posting_queue WHERE id = ANY(:ids)"), {"ids": [r[0] for r in antre]})


def proses_sebelum_commit(session) -> None:
    """Hook SessionLocal before_commit (db_client). Hanya klien yang dokumennya diubah transaksi ini."""
    if session.in_nested_transaction():
        return  # commit savepoint; tunggu commit terluar
    session.flush()
    if not getattr(session.get_transaction(), "_connections", True):
        return  # tidak ada SQL sama sekali di sesi ini -> jangan membuka koneksi hanya untuk memeriksa
    conn = session.connection()
    if not conn.info.get("fs_tulis_belum_commit") or not siap(conn):
        return
    klien = [str(r[0]) for r in conn.execute(text("SELECT DISTINCT client_id FROM gl_posting_queue WHERE txid = txid_current() ORDER BY client_id"))]
    for client_id in klien:
        # Session terpisah di koneksi & transaksi yang sama: objek pengguna yang basi tidak ikut terbaca, dan kegagalan
        # hanya membatalkan savepoint ini.
        s = Session(bind=conn, autoflush=False, join_transaction_mode="create_savepoint")
        try:
            _proses_klien(s, client_id, MAKS_SISA)
            s.commit()
        except JurnalDitolak as e:
            s.rollback()
            wadah = dbc.WADAH_KUNCI_PERIODE.get()
            if wadah is not None:
                wadah.update(pesan=str(e), kode="JOURNAL_REJECTED")
            raise
        except Exception as e:  # noqa: BLE001
            s.rollback()
            # Antrean tetap ada. Mode active: laporan memakai cara lama sampai antrean tercatat, jadi angkanya tetap benar.
            logger.exception("Gagal mencatat ke gl_entries (klien %s), dicoba lagi pada penulisan / laporan berikutnya: %s", client_id, e)
        finally:
            s.close()


def _antrean(s, client_id: str) -> int:
    return s.execute(text("SELECT count(*) FROM (SELECT 1 FROM gl_posting_queue WHERE client_id = :c LIMIT 100000) x"), {"c": client_id}).scalar() or 0


def bereskan_antrean(client_id: str) -> None:
    """Catat sisa antrean di transaksi sendiri (penulisan dari luar aplikasi / percobaan yang gagal)."""
    with Session(dbc.engine) as s:
        _proses_klien(s, client_id)
        s.commit()


# ============================================================
# MEMBACA
# ============================================================

def baca(client_id: str, sampai: Optional[date], termasuk_penutup: bool, session=None, ringkas: bool = False,
         dari: Optional[date] = None) -> Optional[List[Dict[str, Any]]]:
    """Baris jurnal klien dari gl_entries, bentuknya sama dengan ambil_baris_jurnal_dari_sumber. None = pakai cara lama
    (belum active, atau ada antrean yang belum tercatat). ringkas=False melengkapi data tampilan (status, voucher,
    nomor pelunasan) dari modul; angka, akun, tanggal, dan dimensi selalu dari buku besar."""
    if not siap():
        return None
    s = session if session is not None else Session(dbc.engine)
    try:
        st = status_klien(s, client_id)
        if not st or st["mode"] != "active":
            return None
        if _antrean(s, client_id):
            if session is not None:
                return None
            s.rollback()
            try:
                bereskan_antrean(client_id)
            except Exception as e:  # noqa: BLE001
                logger.warning("Antrean buku besar klien %s belum bisa dicatat, laporan memakai cara lama: %s", client_id, e)
                return None
            if _antrean(s, client_id):
                return None
        syarat, param = "", {"c": client_id}
        if sampai:
            syarat, param["t"] = " AND e.entry_date <= :t", sampai
        if dari:
            syarat, param["d"] = syarat + " AND e.entry_date >= :d", dari
        if not termasuk_penutup:
            syarat += " AND NOT e.is_closing"
        rows = s.execute(text(
            "SELECT e.source_kind, e.journal_key, e.line_key, e.line_no, e.entry_date, e.document_no, e.account_code, e.account_name, e.description, "
            "e.party, e.debit, e.credit, e.cost_center, e.branch, e.project, e.department, e.is_adjustment, e.is_closing "
            f"FROM gl_entries e WHERE e.client_id = :c{syarat} AND {_BERLAKU} ORDER BY {_URUT_SUMBER}, e.entry_date, e.journal_key, e.line_no"), param).all()
        hasil = []
        for (kind, jk, lk, no, tgl, dok, kode, nama, ket, pihak, debit, kredit, cc, br, pj, dp, adj, tutup) in rows:
            b = {
                "sumber": "year_end_closing" if tutup else kind, "jurnal_id": jk, "detail_line_id": lk, "detail_line_no": no, "nomor": dok,
                "tanggal": tgl, "keterangan": ket, "pihak": pihak, "account_code": kode, "account_name": nama,
                "debit": float(debit), "kredit": float(kredit), "segmen": {"cost_center": cc, "branch": br, "project": pj, "department": dp},
                "status": "posted",
            }
            if kind == "journal_entry":
                b["is_adjustment"] = adj
            hasil.append(b)
        if ringkas:
            return hasil
        hidup = {(b["jurnal_id"], str(b["detail_line_id"])): b for b in dbc.ambil_baris_jurnal_dari_sumber(
            management_client_id=client_id, sampai_tanggal=sampai, termasuk_penutup=termasuk_penutup, session_override=s)}
        resmi = ("sumber", "jurnal_id", "detail_line_id", "tanggal", "account_code", "account_name", "debit", "kredit", "segmen", "is_adjustment")
        return [{**hidup.get((b["jurnal_id"], b["detail_line_id"]), b), **{k: b[k] for k in resmi if k in b}} for b in hasil]
    finally:
        if session is None:
            s.close()


# ============================================================
# PEMERIKSAAN & MODE
# ============================================================

def bandingkan(sumber: Dict, tercatat: Dict, maks: int = 50) -> Dict[str, Any]:
    """Selisih per dokumen & per akun antara modul dan buku besar."""
    beda, akun = [], defaultdict(lambda: [Decimal(0), Decimal(0)])
    for sisi, i in ((sumber, 0), (tercatat, 1)):
        for d in sisi.values():
            for e in d.values():
                akun[e["account_code"]][i] += e["debit"] - e["credit"]
    for d in sorted(set(sumber) | set(tercatat)):
        a, b = sumber.get(d, {}), tercatat.get(d, {})
        if sama(a, b):
            continue
        contoh = next(iter((a or b).values()))
        jumlah = lambda x: float(sum((e["debit"] for e in x.values()), Decimal(0)))  # noqa: E731
        beda.append({
            "source_kind": d[0], "source_id": d[1], "document_no": contoh["document_no"], "date": contoh["entry_date"].isoformat(),
            "issue": "not_recorded" if not b else "source_removed" if not a else "changed",
            "module_amount": jumlah(a), "ledger_amount": jumlah(b),
        })
    tidak_sah = [m for m in (masalah_jurnal(d.values()) for d in sumber.values()) if m]
    return {
        "matched": not beda, "module_documents": len(sumber), "ledger_documents": len(tercatat),
        "module_lines": sum(map(len, sumber.values())), "ledger_lines": sum(map(len, tercatat.values())),
        "different_documents": len(beda), "documents": beda[:maks],
        "accounts": [{"account_code": k, "module_balance": float(a), "ledger_balance": float(b), "difference": float(b - a)}
                     for k, (a, b) in sorted(akun.items()) if a != b][:maks],
        "unbalanced_documents": len(tidak_sah), "unbalanced": tidak_sah[:maks],
    }


def _simpan_cek(s, client_id: str, hasil: Dict[str, Any]) -> None:
    s.execute(text("UPDATE gl_ledger_state SET last_check_at = now(), last_check = CAST(:h AS jsonb) WHERE client_id = :c"),
              {"c": client_id, "h": json.dumps(hasil)})


def _bandingkan_semua(s, client_id: str) -> Dict[str, Any]:
    """Modul vs buku besar, lalu buku besar vs saldo bulanan (migration 85)."""
    from . import saldo_bulanan
    hasil = bandingkan(_dari_sumber(s, client_id), _tercatat(s, client_id))
    hasil["different_months"] = saldo_bulanan.periksa(client_id, s)
    hasil["matched"] = hasil["matched"] and not hasil["different_months"]
    return hasil


def periksa(client_id: str) -> Dict[str, Any]:
    with Session(dbc.engine) as s:
        _proses_klien(s, client_id)
        hasil = _bandingkan_semua(s, client_id)
        _simpan_cek(s, client_id, hasil)
        s.commit()
        return hasil


def sinkronkan(client_id: str, alasan: str = "resync") -> Dict[str, int]:
    """Samakan buku besar dengan modul. Mode active: dokumen di periode terkunci dilewati, angkanya sudah dilaporkan."""
    with Session(dbc.engine) as s:
        _kunci_klien(s, client_id)
        st = status_klien(s, client_id)
        hasil = _isi_penuh(s, client_id, alasan, lewati_terkunci=bool(st and st["mode"] == "active"))
        from . import saldo_bulanan
        if saldo_bulanan.periksa(client_id, s):
            saldo_bulanan.hitung_ulang(s, client_id)
        s.commit()
        return hasil


def ubah_mode(client_id: str, mode: str, user: Dict[str, Any]) -> Dict[str, Any]:
    """Pindah ke active hanya kalau, di bawah kunci yang sama, selisihnya nol dan semua jurnal seimbang."""
    with Session(dbc.engine) as s:
        _proses_klien(s, client_id)
        st = status_klien(s, client_id)
        if mode == "active":
            if not st or st["backfilled_at"] is None:
                raise JurnalDitolak("The ledger has not been filled for this company yet. Run Sync first.")
            hasil = _bandingkan_semua(s, client_id)
            _simpan_cek(s, client_id, hasil)
            if not hasil["matched"] or hasil["unbalanced_documents"]:
                s.commit()
                raise JurnalDitolak((f"{hasil['different_months']} monthly balances differ from the ledger. Run Sync first. " if hasil["different_months"] else "") +
                                    f"{hasil['different_documents']} documents differ and {hasil['unbalanced_documents']} are unbalanced. "
                                    "Reports keep using the current source until both are zero.")
        s.execute(text("UPDATE gl_ledger_state SET mode = :m, changed_at = now(), changed_by = CAST(:u AS uuid), changed_by_name = :n WHERE client_id = :c"),
                  {"m": mode, "c": client_id, "u": user.get("id") or None, "n": user.get("nama") or user.get("username")})
        s.commit()
    return ringkasan(client_id)


def ringkasan(client_id: str) -> Dict[str, Any]:
    if not siap():
        return {"available": False}
    with Session(dbc.engine) as s:
        st = status_klien(s, client_id) or {}
        n = s.execute(text(
            "SELECT count(*) FILTER (WHERE entry_type = 'post'), count(*) FILTER (WHERE entry_type = 'cancel'), "
            "count(DISTINCT (source_kind, source_id)), max(created_at) FROM gl_entries WHERE client_id = :c"), {"c": client_id}).one()
        iso = lambda v: v.isoformat() if v else None  # noqa: E731
        return {
            "available": True, "mode": st.get("mode", "shadow"), "filled_at": iso(st.get("backfilled_at")),
            "lines": n[0] - n[1], "cancelled_lines": n[1], "documents": n[2], "last_entry_at": iso(n[3]), "pending": _antrean(s, client_id),
            "last_check_at": iso(st.get("last_check_at")), "last_check": st.get("last_check"),
            "changed_at": iso(st.get("changed_at")), "changed_by": st.get("changed_by_name"),
        }


def koreksi_terbaru(client_id: str, batas: int = 50) -> List[Dict[str, Any]]:
    """Dokumen yang pernah dikoreksi: nilai yang dibatalkan vs nilai penggantinya."""
    with Session(dbc.engine) as s:
        rows = s.execute(text("""
            SELECT c.source_kind, c.source_id, c.revision, max(c.document_no) AS no, min(c.entry_date) AS tgl, max(c.reason) AS reason,
                   max(c.created_at) AS at, sum(c.credit) AS lama,
                   (SELECT sum(p.debit) FROM gl_entries p WHERE p.client_id = :c AND p.source_kind = c.source_kind AND p.source_id = c.source_id
                       AND p.entry_type = 'post' AND p.journal_key = c.journal_key AND p.revision = c.revision + 1) AS baru
              FROM gl_entries c WHERE c.client_id = :c AND c.entry_type = 'cancel'
             GROUP BY c.source_kind, c.source_id, c.journal_key, c.revision ORDER BY max(c.id) DESC LIMIT :n"""), {"c": client_id, "n": batas}).all()
        return [{"source_kind": r[0], "source_id": str(r[1]), "revision": r[2], "document_no": r[3], "date": r[4].isoformat(), "reason": r[5],
                 "corrected_at": r[6].isoformat(), "old_amount": float(r[7] or 0), "new_amount": float(r[8] or 0)} for r in rows]


def jejak_dokumen(client_id: str, source_kind: str, source_id: str) -> List[Dict[str, Any]]:
    with Session(dbc.engine) as s:
        rows = s.execute(text(
            "SELECT id, entry_type, revision, entry_date, account_code, account_name, debit, credit, reason, created_at FROM gl_entries "
            "WHERE client_id = :c AND source_kind = :k AND source_id = :i ORDER BY id"), {"c": client_id, "k": source_kind, "i": source_id}).mappings()
        return [{**r, "entry_date": r["entry_date"].isoformat(), "created_at": r["created_at"].isoformat(), "debit": float(r["debit"]), "credit": float(r["credit"])} for r in rows]


# ============================================================
# DIPAKAI MIGRATION 82
# ============================================================

def daftar_klien() -> List[Tuple[str, str]]:
    with Session(dbc.engine) as s:
        return [(str(r[0]), r[1] or "") for r in s.execute(text("SELECT id, nama_client FROM management_clients ORDER BY nama_client"))]


def siapkan_status(client_ids: Iterable[str]) -> None:
    ids = [{"c": c} for c in client_ids]
    if ids:
        with Session(dbc.engine) as s:
            s.execute(text("INSERT INTO gl_ledger_state (client_id) VALUES (:c) ON CONFLICT DO NOTHING"), ids)
            s.commit()
