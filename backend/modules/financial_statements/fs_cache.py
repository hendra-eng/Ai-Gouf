"""
modules/financial_statements/fs_cache.py
=========================================
Cache in-memory untuk objek `mapped.Buku` (buku besar klien) yang dibangun fs_store.buat_buku.

Masalah: tiap request laporan (Balance Sheet, P&L, Cash Flow, Notes) membangun ulang SEMUA jurnal klien dari
7 sumber (query besar). Halaman Balance Sheet bahkan bisa menembak beberapa request berturutan.

Aturan keamanan (laporan keuangan tidak boleh basi setelah user menyimpan/posting sesuatu):
  1. Entri hanya dipakai kalau "generasi data" saat ini sama dengan generasi saat entri dibangun. Generasi naik
     setiap proses ini COMMIT penulisan apa pun ke DB (lihat db_client.generasi_data), jadi posting jurnal,
     edit COA/mapping, dll. langsung membuang cache.
  2. Entri juga kedaluwarsa setelah TTL (env FS_CACHE_DETIK, default 30; 0 = cache mati). TTL ini jaring pengaman
     untuk penulisan dari PROSES LAIN (script impor, worker lain) yang tidak terlihat oleh generasi.
  3. Generasi dicatat SEBELUM membangun, sehingga penulisan yang ter-commit saat pembangunan berlangsung
     membuat entri itu langsung tidak valid (tidak pernah menyajikan data lama sebagai data baru).
  4. Request bersamaan untuk kunci yang sama menunggu satu pembangunan (tidak membangun dobel).
  5. Jumlah entri dibatasi (env FS_CACHE_MAKS_ENTRI, default 6, LRU) agar memori terjaga.
"""

from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict
from typing import Any, Callable, Dict, Hashable, Optional


def _env_angka(nama: str, bawaan: float) -> float:
    try:
        return float(os.getenv(nama, str(bawaan)))
    except ValueError:
        return bawaan


class CacheBuku:
    def __init__(self, jam: Callable[[], float] = time.monotonic):
        self._jam = jam
        self._data: "OrderedDict[Hashable, tuple]" = OrderedDict()  # kunci -> (generasi, waktu_bangun, nilai)
        self._kunci_global = threading.Lock()
        self._kunci_per_entri: Dict[Hashable, threading.Lock] = {}
        self.hit = 0
        self.miss = 0

    def kosongkan(self) -> None:
        with self._kunci_global:
            self._data.clear()

    def ambil_atau_bangun(
        self, kunci: Hashable, bangun: Callable[[], Any], generasi: Callable[[], int],
        ttl: Optional[float] = None, maks_entri: Optional[int] = None,
    ) -> Any:
        ttl = _env_angka("FS_CACHE_DETIK", 30.0) if ttl is None else ttl
        if ttl <= 0:
            return bangun()
        maks_entri = int(_env_angka("FS_CACHE_MAKS_ENTRI", 6)) if maks_entri is None else maks_entri

        with self._kunci_global:
            kunci_bangun = self._kunci_per_entri.setdefault(kunci, threading.Lock())
        with kunci_bangun:  # satu pembangun per kunci; yang lain menunggu lalu memakai hasilnya
            sekarang = self._jam()
            g_kini = generasi()
            with self._kunci_global:
                e = self._data.get(kunci)
                if e is not None and e[0] == g_kini and sekarang - e[1] < ttl:
                    self._data.move_to_end(kunci)
                    self.hit += 1
                    return e[2]
            self.miss += 1
            nilai = bangun()  # error dilempar apa adanya & tidak disimpan
            with self._kunci_global:
                self._data[kunci] = (g_kini, sekarang, nilai)  # g_kini diambil SEBELUM bangun (aturan 3)
                self._data.move_to_end(kunci)
                while len(self._data) > max(1, maks_entri):
                    lama, _ = self._data.popitem(last=False)
                    self._kunci_per_entri.pop(lama, None)
            return nilai


_cache = CacheBuku()


def ambil_atau_bangun(kunci: Hashable, bangun: Callable[[], Any], generasi: Callable[[], int]) -> Any:
    return _cache.ambil_atau_bangun(kunci, bangun, generasi)


def kosongkan() -> None:
    """Buang semua entri (untuk tes / operasi manual)."""
    _cache.kosongkan()
