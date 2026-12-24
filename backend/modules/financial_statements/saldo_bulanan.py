"""
modules/financial_statements/saldo_bulanan.py
===============================================
Buku besar yang dibaca dari saldo bulanan (`gl_monthly_balances`, migration 85).

`BukuBulanan` menjawab pertanyaan yang sama dengan `mapped.Buku` (dan hasilnya wajib sama, lihat test_fs_saldo_bulanan),
tetapi tidak memuat semua jurnal ke memori:
    saldo akhir bulan                  -> jumlah saldo bulanan
    tanggal di tengah bulan            -> + mutasi harian bulan itu saja
    per cabang / proyek / ...          -> saldo bulanan per dimensi
    arus kas langsung, cakupan segmen  -> SQL untuk rentang yang diminta
Yang tidak langsung dibutuhkan baru diambil saat diminta, lalu diingat selama objeknya hidup (fs_cache).

Konsisten walau ada posting di tengah pemakaian: objek mencatat id baris terakhir saat dibuat (`batas`), dan semua
pengambilan berikutnya hanya membaca baris sampai id itu. gl_entries tidak pernah diubah / dihapus dan penulisannya antre
per klien, jadi "sampai id X" adalah potret yang tetap.
"""

from __future__ import annotations

import threading
import time
from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import text
from sqlalchemy.orm import Session

import db_client as dbc
from . import gl_ledger, mapped

_siap = {"ya": False, "cek": 0.0}


def siap() -> bool:
    if _siap["ya"]:
        return True
    if not gl_ledger.siap() or (_siap["cek"] and time.monotonic() - _siap["cek"] < 60):
        return False
    with dbc.engine.connect() as c:
        ada = bool(c.execute(text("SELECT to_regclass('gl_monthly_balances') IS NOT NULL")).scalar())
    _siap.update(ya=ada, cek=time.monotonic())
    return ada


def periksa(client_id: str, s=None) -> int:
    """Jumlah saldo bulanan yang tidak sama dengan jumlah gl_entries (0 = cocok)."""
    if not siap():
        return 0
    q = text("""
        SELECT count(*) FROM (
            SELECT date_trunc('month', entry_date)::date AS month, account_code, is_closing, COALESCE(cost_center, '') AS cc, COALESCE(branch, '') AS br,
                   COALESCE(project, '') AS pj, COALESCE(department, '') AS dp, SUM(CASE WHEN entry_type = 'post' THEN debit ELSE -credit END) AS d,
                   SUM(CASE WHEN entry_type = 'post' THEN credit ELSE -debit END) AS k, SUM(CASE WHEN entry_type = 'post' THEN 1 ELSE -1 END) AS n
              FROM gl_entries WHERE client_id = :c GROUP BY 1, 2, 3, 4, 5, 6, 7) a
          FULL JOIN (SELECT * FROM gl_monthly_balances WHERE client_id = :c) m
            ON (m.month, m.account_code, m.is_closing, m.cost_center, m.branch, m.project, m.department) = (a.month, a.account_code, a.is_closing, a.cc, a.br, a.pj, a.dp)
         WHERE COALESCE(a.d, 0) <> COALESCE(m.debit, 0) OR COALESCE(a.k, 0) <> COALESCE(m.credit, 0) OR COALESCE(a.n, 0) <> COALESCE(m.entries, 0)""")
    if s is not None:
        return s.execute(q, {"c": client_id}).scalar()
    with Session(dbc.engine) as baru:
        return baru.execute(q, {"c": client_id}).scalar()


def hitung_ulang(s, client_id: str) -> None:
    """Pemanggil memegang kunci klien."""
    if siap():
        s.execute(text("SELECT gl_monthly_rebuild(CAST(:c AS uuid))"), {"c": client_id})


def _akhir_bulan(bulan: date) -> date:
    return (bulan.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def _awal_bulan_berikut(bulan: date) -> date:
    return (bulan.replace(day=28) + timedelta(days=4)).replace(day=1)


class _Deret:
    """Mutasi per tanggal kunci (bulan / hari), dijumlah sebagai Decimal lalu disimpan kumulatif."""

    __slots__ = ("kunci", "kum")

    def __init__(self, isi: List[Tuple[date, Decimal]]):
        isi.sort(key=lambda x: x[0])
        self.kunci, self.kum, jalan = [], [], Decimal(0)
        for k, v in isi:
            jalan += v
            self.kunci.append(k)
            self.kum.append(jalan)

    def sampai(self, k: date) -> Decimal:
        i = bisect_right(self.kunci, k)
        return self.kum[i - 1] if i else Decimal(0)


_KOSONG = _Deret([])
_NOL = Decimal(0)


def _kelompok(rows) -> Dict[Any, _Deret]:
    isi: Dict[Any, List[Tuple[date, Decimal]]] = defaultdict(list)
    for kunci, tgl, v in rows:
        isi[kunci].append((tgl, v))
    return {k: _Deret(v) for k, v in isi.items()}


class BukuBulanan(mapped.Buku):
    """`peta` = mapping akun COA. Jurnal penutup tahun buku tidak ikut (sama dengan Financial Statements)."""

    def __init__(self, client_id: str, peta: Dict[str, Dict[str, Any]], batas: int, bulanan: List[tuple], nama_akun: Dict[str, str], awal: Optional[date]):
        self.client_id, self.batas = client_id, batas
        self.peta = dict(peta)
        for kode in {r[0] for r in bulanan}:
            if kode not in self.peta:
                self.peta[kode] = mapped.info_akun_luar_coa(kode, nama_akun.get(kode))
        self._bulan = _kelompok((kode, bulan, v) for kode, bulan, v, _ in bulanan)
        self._bulan_aktif = sorted({bulan for _, bulan, _, n in bulanan if n})
        self.awal_pembukuan, self.ada_data = awal, awal is not None
        # Dipakai bersama semua salinan (untuk / dengan_peta) dan antar-permintaan.
        self._ingat: Dict[Any, Any] = {}
        self._kunci = threading.RLock()
        self._siapkan_versi()

    @property
    def baris(self):
        raise AttributeError("BukuBulanan tidak menyimpan baris jurnal; pakai metode Buku.")

    # --- pengambilan sesuai permintaan ---
    def _ambil(self, kunci: Any, sql: str, olah, **param) -> Any:
        with self._kunci:
            if kunci not in self._ingat:
                with Session(dbc.engine) as s:
                    self._ingat[kunci] = olah(s.execute(text(sql), {"c": self.client_id, "x": self.batas, **param}))
            return self._ingat[kunci]

    def _harian(self, bulan: date) -> Dict[str, _Deret]:
        """Mutasi per hari dalam 1 bulan. Baris yang dibatalkan saling menghapus (tanggal & akunnya sama)."""
        return self._ambil(("hari", bulan),
                           "SELECT account_code, entry_date, SUM(debit - credit) FROM gl_entries WHERE client_id = :c AND id <= :x AND NOT is_closing "
                           "AND entry_date BETWEEN :a AND :b GROUP BY 1, 2", _kelompok, a=bulan, b=_akhir_bulan(bulan))

    def _bulanan_segmen(self, tipe: str) -> Dict[Tuple[str, str], _Deret]:
        kunci = ("bulan_segmen", tipe)
        with self._kunci:
            if kunci in self._ingat:
                return self._ingat[kunci]
            with Session(dbc.engine) as s:
                s.connection(execution_options={"isolation_level": "REPEATABLE READ"})
                # Saldo bulanan hanya menyimpan keadaan terakhir. Ada posting setelah objek ini dibuat -> jumlahkan sendiri.
                kini = s.execute(text("SELECT max(id) FROM gl_entries WHERE client_id = :c"), {"c": self.client_id}).scalar() or 0
                sumber = ("SELECT account_code, lower(btrim({d})), month, SUM(debit - credit) FROM gl_monthly_balances WHERE client_id = :c AND NOT is_closing AND {d} <> '' GROUP BY 1, 2, 3"
                          if kini == self.batas else
                          "SELECT account_code, lower(btrim({d})), date_trunc('month', entry_date)::date, SUM(debit - credit) FROM gl_entries "
                          "WHERE client_id = :c AND id <= :x AND NOT is_closing AND {d} IS NOT NULL GROUP BY 1, 2, 3")
                rows = s.execute(text(sumber.format(d=tipe)), {"c": self.client_id, "x": self.batas}).all()
            self._ingat[kunci] = _kelompok(((kode, seg), bulan, v) for kode, seg, bulan, v in rows)
            return self._ingat[kunci]

    def _harian_segmen(self, bulan: date, tipe: str) -> Dict[Tuple[str, str], _Deret]:
        return self._ambil(("hari_segmen", bulan, tipe),
                           f"SELECT account_code, lower(btrim({tipe})), entry_date, SUM(debit - credit) FROM gl_entries WHERE client_id = :c AND id <= :x AND NOT is_closing "
                           f"AND {tipe} IS NOT NULL AND entry_date BETWEEN :a AND :b GROUP BY 1, 2, 3",
                           lambda rows: _kelompok(((kode, seg), tgl, v) for kode, seg, tgl, v in rows), a=bulan, b=_akhir_bulan(bulan))

    # --- dasar ---
    def _saldo(self, deret_bulan: Dict[Any, _Deret], harian, kunci: Any, sampai: date) -> Decimal:
        bulan = sampai.replace(day=1)
        d = deret_bulan.get(kunci, _KOSONG)
        if sampai == _akhir_bulan(bulan):
            return d.sampai(bulan)
        sebelum = d.sampai(bulan - timedelta(days=1))
        return sebelum if d.sampai(bulan) == sebelum and bulan not in d.kunci else sebelum + harian(bulan).get(kunci, _KOSONG).sampai(sampai)

    def saldo(self, kode: str, sampai: Optional[date]) -> float:
        return float(self._saldo(self._bulan, self._harian, kode, sampai)) if sampai is not None else 0.0

    def mutasi(self, kode: str, dari: date, sampai: date, segmen: Optional[Tuple[str, str]] = None) -> float:
        if sampai < dari:
            return 0.0
        kemarin = dari - timedelta(days=1)
        if segmen is None:
            return float(self._saldo(self._bulan, self._harian, kode, sampai) - self._saldo(self._bulan, self._harian, kode, kemarin))
        tipe, nilai = segmen
        if tipe not in gl_ledger._DIMENSI:
            return 0.0
        bulanan, harian, kunci = self._bulanan_segmen(tipe), lambda b: self._harian_segmen(b, tipe), (kode, nilai.strip().lower())
        return float(self._saldo(bulanan, harian, kunci, sampai) - self._saldo(bulanan, harian, kunci, kemarin))

    def bulan_terakhir_berjurnal(self, dari: date, sampai: date) -> Optional[date]:
        for bulan in reversed(self._bulan_aktif):
            if bulan > sampai or _akhir_bulan(bulan) < dari:
                continue
            if bulan >= dari and _akhir_bulan(bulan) <= sampai:
                return bulan
            ada = self._berlaku(f"SELECT 1 FROM gl_entries e WHERE {{syarat}} AND e.entry_date BETWEEN :a AND :b LIMIT 1", a=max(dari, bulan), b=min(sampai, _akhir_bulan(bulan)))
            if ada:
                return bulan
        return None

    def _berlaku(self, sql: str, **param) -> List[tuple]:
        """Baris yang berlaku PADA `batas`: pembatalan yang dicatat sesudahnya tidak dihitung."""
        syarat = ("e.client_id = :c AND e.id <= :x AND NOT e.is_closing AND e.entry_type = 'post' "
                  "AND NOT EXISTS (SELECT 1 FROM gl_entries z WHERE z.cancels_entry_id = e.id AND z.id <= :x)")
        kunci = ("sql", sql, tuple(sorted((k, tuple(sorted(v)) if isinstance(v, (set, list)) else v) for k, v in param.items())))
        return self._ambil(kunci, sql.format(syarat=syarat), lambda r: r.all(), **{k: sorted(v) if isinstance(v, set) else v for k, v in param.items()})

    def jurnal_tidak_seimbang(self, sampai: date) -> List[Dict[str, Any]]:
        rows = self._berlaku("SELECT max(e.document_no), max(e.entry_date), max(e.source_kind), sum(e.debit), sum(e.credit) FROM gl_entries e "
                             "WHERE {syarat} AND e.entry_date <= :b GROUP BY e.journal_key HAVING sum(e.debit) <> sum(e.credit)", b=sampai)
        hasil = [{"number": no or "", "date": tgl.isoformat(), "source": sumber, "debit": mapped._r(float(d)), "credit": mapped._r(float(k)), "difference": mapped._r(float(d - k))}
                 for no, tgl, sumber, d, k in rows]
        return sorted(hasil, key=lambda j: (j["date"], j["number"]))

    def jurnal_kas(self, dari: date, sampai: date, kas: Set[str]) -> Dict[str, List[Tuple[str, date, Optional[str], float]]]:
        if not kas:
            return {}
        rows = self._berlaku("SELECT e.journal_key, e.account_code, e.entry_date, e.description, e.debit - e.credit FROM gl_entries e WHERE {syarat} "
                             "AND e.entry_date BETWEEN :a AND :b AND e.journal_key IN (SELECT journal_key FROM gl_entries WHERE client_id = :c AND id <= :x "
                             "AND entry_date BETWEEN :a AND :b AND account_code = ANY(:kas)) ORDER BY e.account_code, e.entry_date, e.document_no, e.id", a=dari, b=sampai, kas=set(kas))
        hasil: Dict[str, List[Tuple[str, date, Optional[str], float]]] = defaultdict(list)
        for jk, kode, tgl, ket, v in rows:
            hasil[jk].append((kode, tgl, ket, float(v)))
        # Jurnal yang baris kasnya sudah dibatalkan tidak menyentuh kas lagi.
        return {k: b for k, b in hasil.items() if any(x[0] in kas for x in b)}

    def tanpa_segmen(self, dari: date, sampai: date, tipe: str) -> List[Tuple[str, str, float, float]]:
        kolom = f"e.{tipe} IS NULL" if tipe in gl_ledger._DIMENSI else "true"
        return [(kode, sumber, float(v), float(a)) for kode, sumber, v, a in self._berlaku(
            f"SELECT e.account_code, e.source_kind, sum(e.debit - e.credit), sum(abs(e.debit - e.credit)) FROM gl_entries e WHERE {{syarat}} "
            f"AND e.entry_date BETWEEN :a AND :b AND {kolom} GROUP BY 1, 2", a=dari, b=sampai)]

    def segmen_tersedia(self) -> Dict[str, List[str]]:
        rows = self._ambil(("segmen",), " UNION ALL ".join(f"SELECT '{d}', {d} FROM gl_entries WHERE client_id = :c AND id <= :x AND NOT is_closing AND {d} IS NOT NULL "
                                                           f"GROUP BY {d} HAVING sum(CASE WHEN entry_type = 'post' THEN 1 ELSE -1 END) > 0" for d in gl_ledger._DIMENSI), lambda r: r.all())
        return mapped.rapikan_segmen(rows)


def buat(client_id: str, peta: Dict[str, Dict[str, Any]]) -> Optional[BukuBulanan]:
    """None = pakai cara lama: migration 85 belum ada, klien belum active, atau ada antrean yang belum tercatat."""
    if not siap():
        return None
    for percobaan in range(2):
        with Session(dbc.engine) as s:
            # Satu potret untuk status, antrean, id terakhir, dan saldo.
            s.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            st = gl_ledger.status_klien(s, client_id)
            if not st or st["mode"] != "active":
                return None
            if not gl_ledger._antrean(s, client_id):
                p = {"c": client_id}
                batas = s.execute(text("SELECT max(id) FROM gl_entries WHERE client_id = :c"), p).scalar() or 0
                bulanan = s.execute(text("SELECT account_code, month, SUM(debit - credit), SUM(entries) FROM gl_monthly_balances WHERE client_id = :c AND NOT is_closing "
                                         "GROUP BY 1, 2 HAVING SUM(entries) > 0 OR SUM(debit - credit) <> 0"), p).all()
                luar = sorted({r[0] for r in bulanan} - peta.keys())
                nama = dict(s.execute(text("SELECT DISTINCT ON (account_code) account_code, account_name FROM gl_entries e WHERE client_id = :c AND account_code = ANY(:k) "
                                           f"AND NOT is_closing AND {gl_ledger._BERLAKU} ORDER BY account_code, entry_date, document_no COLLATE \"C\", id"), {**p, "k": luar}).all()) if luar else {}
                awal = None
                aktif = [r[1] for r in bulanan if r[3] > 0]
                if aktif:
                    awal = s.execute(text(f"SELECT min(entry_date) FROM gl_entries e WHERE client_id = :c AND NOT is_closing AND entry_date BETWEEN :a AND :b AND {gl_ledger._BERLAKU}"),
                                     {**p, "a": min(aktif), "b": _akhir_bulan(min(aktif))}).scalar()
                return BukuBulanan(client_id, peta, batas, [tuple(r) for r in bulanan], nama, awal)
        if percobaan:
            return None
        try:
            gl_ledger.bereskan_antrean(client_id)
        except Exception as e:  # noqa: BLE001
            gl_ledger.logger.warning("Antrean buku besar klien %s belum bisa dicatat, laporan memakai cara lama: %s", client_id, e)
            return None
    return None


def total_per_akun(client_id: str, sampai: Optional[date]) -> Optional[List[Tuple[str, float, float]]]:
    """[(kode akun, total debit, total kredit)] s.d. `sampai` untuk halaman Chart of Accounts. None = pakai cara lama."""
    if not siap():
        return None
    with Session(dbc.engine) as s:
        s.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        st = gl_ledger.status_klien(s, client_id)
        if not st or st["mode"] != "active" or gl_ledger._antrean(s, client_id):
            return None
        rows = s.execute(text(
            "SELECT account_code, sum(d), sum(k) FROM ("
            "  SELECT account_code, debit AS d, credit AS k, entries AS n FROM gl_monthly_balances WHERE client_id = :c AND NOT is_closing AND (CAST(:t AS date) IS NULL OR month < date_trunc('month', CAST(:t AS date))) "
            "  UNION ALL SELECT account_code, CASE WHEN entry_type = 'post' THEN debit ELSE -credit END, CASE WHEN entry_type = 'post' THEN credit ELSE -debit END, "
            "         CASE WHEN entry_type = 'post' THEN 1 ELSE -1 END FROM gl_entries "
            "   WHERE client_id = :c AND NOT is_closing AND entry_date BETWEEN date_trunc('month', CAST(:t AS date))::date AND CAST(:t AS date)"
            ") x GROUP BY account_code HAVING sum(n) > 0 ORDER BY account_code"), {"c": client_id, "t": sampai}).all()
        return [(kode, float(d), float(k)) for kode, d, k in rows]
