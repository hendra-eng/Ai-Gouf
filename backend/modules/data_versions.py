"""
modules/data_versions.py
========================
Satu aturan untuk semua upload: data yang sama dibandingkan satu per satu, dan data yang lebih lengkap yang dipakai.

    - Isian yang kosong di file (sel kosong, "-", "n/a") tetap diterima dan ditampilkan sebagai (-).
    - File baru yang isian UTAMANYA selengkap atau lebih lengkap menggantikan data yang tersimpan.
    - File baru yang isian utamanya lebih sedikit tidak menggantikan apa pun: hanya mengisi yang masih kosong.
    - Isian PELENGKAP (kategori, satuan, catatan) tidak ikut menentukan: diperbarui kalau file baru mengisinya, tidak pernah dikosongkan.

Murni Python, tanpa database.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, Tuple

_KOSONG = {"", "-", "--", "–", "—", "n/a", "na", "n.a.", "#n/a", "null", "none", "nan", "?", "tbd", "belum ada"}


def kosong(v: Any) -> bool:
    """Isian yang tidak diisi. Angka 0 adalah isian: stok 0 berarti habis, bukan belum diketahui."""
    return v is None or (isinstance(v, str) and " ".join(v.split()).casefold() in _KOSONG) or (isinstance(v, float) and v != v)


def _seteks(a: Any, b: Any) -> bool:
    """Hanya beda huruf besar atau spasi: bukan versi baru."""
    return isinstance(a, str) and isinstance(b, str) and " ".join(a.split()).casefold() == " ".join(b.split()).casefold()


def pilih_versi(lama: Dict[str, Any], baru: Dict[str, Any], utama: Iterable[str], pelengkap: Iterable[str] = ()) -> Tuple[Dict[str, Any], str]:
    """(isi yang dipakai, tindakan): same = tidak berubah, update = diganti atau dilengkapi, keep = data lama lebih lengkap."""
    utama, pelengkap = list(utama), list(pelengkap)
    kalah = [k for k in utama if not kosong(lama.get(k)) and kosong(baru.get(k))]
    hasil = {k: (lama.get(k) if (kalah and not kosong(lama.get(k))) else None if kosong(baru.get(k)) else baru[k]) for k in utama}
    hasil.update({k: lama.get(k) if kosong(baru.get(k)) or _seteks(lama.get(k), baru[k]) else baru[k] for k in pelengkap})
    berubah = any((None if kosong(lama.get(k)) else lama.get(k)) != (None if kosong(v) else v) for k, v in hasil.items())
    return hasil, "update" if berubah else "keep" if kalah else "same"


def lebih_sedikit(lama: Dict[str, Any], baru: Dict[str, Any], utama: Iterable[str]) -> bool:
    """Ada isian utama yang tersimpan tetapi kosong di data baru."""
    return any(not kosong(lama.get(k)) and kosong(baru.get(k)) for k in utama)
