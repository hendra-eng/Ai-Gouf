"""Tes cache Buku laporan FS (fs_cache.py) dan pola deteksi penulisan di db_client."""
import re
import threading

import pytest

from modules.financial_statements.fs_cache import CacheBuku


class Jam:
    def __init__(self): self.t = 0.0
    def __call__(self): return self.t


def _cache():
    jam = Jam()
    return CacheBuku(jam=jam), jam


def test_hit_selama_generasi_sama_dan_belum_kedaluwarsa():
    c, jam = _cache(); n = []
    bangun = lambda: n.append(1) or object()
    a = c.ambil_atau_bangun("k", bangun, lambda: 1, ttl=30, maks_entri=6)
    jam.t = 29
    b = c.ambil_atau_bangun("k", bangun, lambda: 1, ttl=30, maks_entri=6)
    assert a is b and len(n) == 1


def test_generasi_berubah_membangun_ulang():
    c, _ = _cache(); n = []
    bangun = lambda: n.append(1) or object()
    c.ambil_atau_bangun("k", bangun, lambda: 1, ttl=30, maks_entri=6)
    c.ambil_atau_bangun("k", bangun, lambda: 2, ttl=30, maks_entri=6)
    assert len(n) == 2


def test_ttl_kedaluwarsa():
    c, jam = _cache(); n = []
    bangun = lambda: n.append(1) or object()
    c.ambil_atau_bangun("k", bangun, lambda: 1, ttl=30, maks_entri=6)
    jam.t = 31
    c.ambil_atau_bangun("k", bangun, lambda: 1, ttl=30, maks_entri=6)
    assert len(n) == 2


def test_ttl_nol_mematikan_cache():
    c, _ = _cache(); n = []
    bangun = lambda: n.append(1) or object()
    for _ in range(3):
        c.ambil_atau_bangun("k", bangun, lambda: 1, ttl=0, maks_entri=6)
    assert len(n) == 3


def test_penulisan_saat_membangun_membuat_entri_tidak_valid():
    # generasi naik SELAMA membangun -> entri tersimpan dengan generasi lama -> request berikut membangun ulang
    c, _ = _cache(); gen = [1]; n = []
    def bangun():
        n.append(1); gen[0] += 1  # ada commit saat build
        return object()
    c.ambil_atau_bangun("k", bangun, lambda: gen[0], ttl=30, maks_entri=6)
    c.ambil_atau_bangun("k", bangun, lambda: gen[0], ttl=30, maks_entri=6)
    assert len(n) == 2


def test_kunci_berbeda_tidak_tercampur_dan_lru():
    c, _ = _cache()
    a = c.ambil_atau_bangun("a", lambda: "A", lambda: 1, ttl=30, maks_entri=2)
    c.ambil_atau_bangun("b", lambda: "B", lambda: 1, ttl=30, maks_entri=2)
    c.ambil_atau_bangun("c", lambda: "C", lambda: 1, ttl=30, maks_entri=2)  # "a" terbuang
    n = []
    c.ambil_atau_bangun("a", lambda: n.append(1) or "A2", lambda: 1, ttl=30, maks_entri=2)
    assert a == "A" and n == [1]


def test_error_tidak_disimpan():
    c, _ = _cache()
    def rusak(): raise RuntimeError("db mati")
    with pytest.raises(RuntimeError):
        c.ambil_atau_bangun("k", rusak, lambda: 1, ttl=30, maks_entri=6)
    assert c.ambil_atau_bangun("k", lambda: "ok", lambda: 1, ttl=30, maks_entri=6) == "ok"


def test_request_bersamaan_hanya_membangun_sekali():
    c, _ = _cache(); n = []; mulai = threading.Event()
    def bangun():
        n.append(1); mulai.wait(0.2); return object()
    hasil = []
    ts = [threading.Thread(target=lambda: hasil.append(c.ambil_atau_bangun("k", bangun, lambda: 1, ttl=30, maks_entri=6))) for _ in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(n) == 1 and len({id(h) for h in hasil}) == 1


def test_pola_deteksi_penulisan():
    import db_client
    pola = db_client._POLA_TULIS
    for q in ["INSERT INTO t VALUES (1)", "  update t set a=1", "DELETE FROM t", "/* x */ UPDATE t SET a=1",
              "WITH x AS (SELECT 1) UPDATE t SET a=1", "truncate t", "ALTER TABLE t ADD c int"]:
        assert pola.match(q), q
    for q in ["SELECT * FROM t", "select update_at from t", "SELECT 1"]:
        assert not pola.match(q), q
