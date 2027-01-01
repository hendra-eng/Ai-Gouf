"""
modules/transactions/journal_versions.py
========================================
Mengenali jurnal yang sama pada upload berikutnya, walau isinya sudah diubah penyusun file. Murni Python, tanpa database.
Dipakai journal_entry_import_v1._saring_sudah_masuk.

File kumulatif (Jan-Nov, lalu Jan-Des) memuat ulang jurnal lama. Setiap jurnal di file baru jatuh ke salah satu nasib ini:
  - sama   : isinya sama dengan yang tersimpan, dilewati.
  - ganti  : versi baru dari jurnal yang belum approved / posted, menggantikan versi lamanya.
  - tahan  : mirip jurnal yang sudah approved / posted / dikeluarkan pengguna, atau pasangannya tidak pasti. Pengguna yang memutuskan.
  - simpan : versi barunya lebih kosong, yang tersimpan tetap dipakai.
  - baru   : tidak ada pasangannya.

Kode akun disamakan dulu ke acc_no: jurnal tersimpan memakai 140008, file memakai kode klien 000.11005101 untuk akun yang sama.

Bukti yang dipakai: nomor voucher, baris yang sama persis, tanggal, akun, nilai, dan uraian. Satu jurnal lama hanya dipasangkan
dengan satu jurnal baru, mulai dari pasangan yang buktinya paling kuat.

"Dimuat ulang": file baru memuat ulang isi satu file lama untuk bulan itu kalau sedikitnya separuh jurnalnya ada lagi. Kalau
separuh isi file lama ada lagi, bulan yang jurnalnya banyak direvisi ikut dihitung. Hanya di bulan seperti itu jurnal lama yang tidak ditemukan berarti diubah atau dihapus, jadi bukti yang lebih lemah sudah cukup. File yang
isinya lain (cabang lain, rekening lain, bulan lain) tidak membuat jurnalnya saling tertahan.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from difflib import SequenceMatcher
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

JARAK_HARI = 31
BATAS_MUAT_ULANG = 0.5
MIRIP = 0.6
MAKS_CALON = 200          # pengaman file besar: kelompok bukti yang isinya terlalu banyak tidak membedakan apa pun


def rapi(v: Any) -> str:
    return " ".join(str(v or "").casefold().split())


def _tgl(v: Any) -> Optional[date]:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, str):
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None
    return v


@dataclass
class Jurnal:
    """Satu jurnal, dari file baru maupun yang tersimpan, dalam bentuk yang bisa dibandingkan."""
    asal: Any
    tanggal: Optional[date]
    baris: Tuple[Tuple[str, float, float, str], ...]
    voucher: str = ""
    sidik: Optional[str] = None
    seimbang: bool = True
    # hanya untuk jurnal tersimpan
    berkas: str = ""
    nomor: str = ""
    dipakai: bool = True            # valid atau sudah menjadi jurnal
    terkunci: bool = False          # approved / posted: tidak pernah diganti upload
    dikeluarkan: bool = False       # dikeluarkan pengguna (Leave out)
    punya_aset: bool = False        # barisnya sudah dihubungkan ke kartu aset
    disunting: bool = False         # draft-nya sudah dikoreksi orang di aplikasi
    luar: bool = False              # diketik atau dari halaman lain: tidak diharapkan ada di file, jadi tidak pernah dilaporkan hilang
    gugur: bool = False             # sudah dibalik / dibatalkan: tidak lagi menghalangi versi barunya
    akun: Tuple[str, ...] = field(init=False)
    nilai: Tuple[Tuple[float, float], ...] = field(init=False)
    uraian: Tuple[str, ...] = field(init=False)

    def __post_init__(self) -> None:
        self.akun = tuple(sorted(b[0] for b in self.baris))
        self.nilai = tuple(sorted((b[1], b[2]) for b in self.baris))
        self.uraian = tuple(sorted({b[3] for b in self.baris} - {""}))

    @property
    def bulan(self) -> Optional[Tuple[int, int]]:
        return (self.tanggal.year, self.tanggal.month) if self.tanggal else None


def buat(asal: Any, tanggal: Any, lines: Iterable[Dict[str, Any]], akun: Callable[[Dict[str, Any]], str], **lain: Any) -> Jurnal:
    """akun(baris) -> kode akun yang sudah disamakan."""
    baris = tuple(sorted((akun(l), round(float(l.get("debit") or 0), 2), round(float(l.get("credit") or 0), 2), rapi(l.get("description"))) for l in lines or []))
    return Jurnal(asal, _tgl(tanggal), baris, **{**lain, "voucher": rapi(lain.get("voucher"))})


@dataclass
class Hasil:
    sama: List[Jurnal] = field(default_factory=list)
    ganti: List[Tuple[Jurnal, Jurnal]] = field(default_factory=list)             # (baru, lama)
    tahan: List[Tuple[Jurnal, Jurnal]] = field(default_factory=list)
    simpan: List[Tuple[Jurnal, Jurnal]] = field(default_factory=list)
    hilang: List[Jurnal] = field(default_factory=list)                            # ada di aplikasi, tidak ada lagi di file yang memuat ulang bulannya
    susunan: Dict[int, str] = field(default_factory=dict)                         # id(jurnal baru) -> "split into 3 journals" / "combines JE-1, JE-2"


def _uraian_mirip(a: Jurnal, b: Jurnal) -> float:
    """1 = sama, 0 = tidak ada hubungannya."""
    if not a.uraian or not b.uraian:
        return 0.0
    if a.uraian == b.uraian:
        return 1.0
    x, y = " ".join(a.uraian), " ".join(b.uraian)
    kx, ky = set(x.split()), set(y.split())
    if len(kx & ky) / len(kx | ky) < 0.4:
        return 0.0
    return min(SequenceMatcher(None, x[:400], y[:400], autojunk=False).ratio(), 0.99)


def _bukti(baru: Jurnal, lama: Jurnal, dimuat_ulang: bool) -> Optional[Tuple[float, bool]]:
    """(skor, kuat) kalau keduanya transaksi yang sama, None kalau tidak. Kuat = cukup pasti untuk mengganti draft tanpa bertanya."""
    a, b = baru.tanggal, lama.tanggal
    setanggal = a is not None and a == b
    jarak = abs((a - b).days) if a and b else 0
    if jarak > JARAK_HARI:
        return None
    if not setanggal and a and b and lama.dipakai and baru.seimbang and not dimuat_ulang and not (baru.voucher and baru.voucher == lama.voucher):
        return None
    akun, nilai, mirip = baru.akun == lama.akun, baru.nilai == lama.nilai, _uraian_mirip(baru, lama)
    uraian = mirip >= MIRIP
    sebaris = sum((Counter(baru.baris) & Counter(lama.baris)).values())
    voucher = bool(baru.voucher) and baru.voucher == lama.voucher and baru.bulan == lama.bulan
    skor = 6 * voucher + 4 * setanggal + 3 * akun + 4 * nilai + 3 * mirip + 2 * sebaris / max(len(baru.baris), len(lama.baris), 1) - jarak / JARAK_HARI
    n = setanggal + akun + nilai + uraian

    if voucher and (n or sebaris):                                # nomor sama saja tidak cukup: nomor urut bergeser kalau ada baris disisipkan
        return skor, n >= 2 or sebaris > 0
    if setanggal and sebaris:
        return skor, n >= 2
    if a is None or b is None or not lama.dipakai or not baru.seimbang:      # tanggal atau akunnya kosong di salah satu versi
        kunci = lambda j: {(b_[1], b_[2], b_[3]) for b_ in j.baris if len(b_[3]) >= 4}  # noqa: E731
        if kunci(baru) & kunci(lama):
            return skor, True
        if a is None or b is None:
            return None
    if dimuat_ulang:
        if baru.bulan == lama.bulan:
            return (skor, n >= 3) if n >= 2 else None
        return (skor, False) if akun and nilai and uraian else None       # pindah bulan: semuanya selain tanggal harus cocok
    return (skor, False) if setanggal and akun and (nilai or uraian) else None


def _kunci_bukti(j: Jurnal) -> List[Tuple[Any, ...]]:
    """Kelompok tempat pasangannya dicari, supaya tidak semua jurnal dibandingkan dengan semua jurnal."""
    k: List[Tuple[Any, ...]] = [("a", j.akun, j.nilai), ("b", j.tanggal, j.akun), ("c", j.tanggal, j.nilai), ("d", j.akun, j.uraian), ("e", j.nilai, j.uraian), ("f", j.tanggal, j.uraian),
                               ("t", j.tanggal), ("m", j.bulan, j.akun)]                         # uraiannya hanya mirip, jadi tidak bisa dijadikan kunci
    if j.voucher:
        k.append(("v", j.voucher, j.bulan))
    for akun, d, c, u in set(j.baris):
        k.append(("g", j.tanggal, akun, d, c, u))
        if len(u) >= 4:
            k.append(("h", u, d, c))
    return k


def _menyusun(utuh: Jurnal, calon: List[Jurnal], wajib: Optional[Jurnal]) -> Optional[List[Jurnal]]:
    """Jurnal-jurnal di `calon` yang kalau digabung isinya sama dengan `utuh`: akun dan nilainya, uraiannya boleh berbeda. `wajib` harus ikut.
    None kalau tidak ada, atau hanya satu (itu bukan pecahan)."""
    kunci = lambda j: Counter((b[0], round(b[1], 2), round(b[2], 2)) for b in j.baris)  # noqa: E731
    calon = [j for j in calon if j is not wajib and set(j.akun) <= set(utuh.akun)]
    if wajib is not None and not set(wajib.akun) <= set(utuh.akun) or len(calon) + (wajib is not None) < 2 or len(calon) > MAKS_CALON:
        return None
    sisa, dipakai = kunci(utuh), []
    for j in ([wajib] if wajib is not None else []) + calon:      # baris demi baris
        k = kunci(j)
        if k and not k - sisa:
            sisa -= k
            dipakai.append(j)
    if not sisa and len(dipakai) >= 2 and (wajib is None or dipakai[0] is wajib):
        return dipakai

    def jumlah(js: List[Jurnal]) -> Dict[str, Tuple[float, float]]:
        t: Dict[str, List[float]] = defaultdict(lambda: [0.0, 0.0])
        for j in js:
            for b in j.baris:
                t[b[0]][0] += b[1]
                t[b[0]][1] += b[2]
        return {a: (round(d, 2), round(c, 2)) for a, (d, c) in t.items()}
    semua = ([wajib] if wajib is not None else []) + calon        # satu baris dipecah nilainya: semua calon hari itu harus pas
    return semua if jumlah(semua) == jumlah([utuh]) else None


def cocokkan(baru: List[Jurnal], lama: List[Jurnal], terjawab: Iterable[str] = ()) -> Hasil:
    """terjawab = nomor jurnal lama yang versi barunya sudah ada di Source Data: tidak dilaporkan hilang lagi."""
    hasil = Hasil()
    ada = {l.sidik for l in lama if l.sidik}
    sekarang = {b.sidik for b in baru if b.sidik}
    hasil.sama = [b for b in baru if b.sidik and b.sidik in ada]
    sisa = [b for b in baru if not (b.sidik and b.sidik in ada)]
    tinggal = [l for l in lama if not (l.sidik and l.sidik in sekarang)]

    # 1) Bulan yang dimuat ulang, per file lama. Nomor voucher tidak dilihat di sini: nomor urutnya bisa bergeser semua.
    jumlah, ketemu = Counter((l.berkas, l.bulan) for l in lama), Counter()
    stok = Counter((b.tanggal, b.baris) for b in sisa)
    for l in lama:
        if l.sidik and l.sidik in sekarang:
            ketemu[(l.berkas, l.bulan)] += 1
        elif stok[(l.tanggal, l.baris)] > 0:
            stok[(l.tanggal, l.baris)] -= 1
            ketemu[(l.berkas, l.bulan)] += 1
    bulan_baru = {b.bulan for b in baru}
    per_berkas, ketemu_berkas = Counter(), Counter()              # hanya bulan yang memang ada di file baru
    for (berkas, bulan), n in jumlah.items():
        if bulan in bulan_baru:
            per_berkas[berkas] += n
            ketemu_berkas[berkas] += ketemu[(berkas, bulan)]
    dimuat = {k for k, n in jumlah.items() if k[1] is not None and k[1] in bulan_baru
              and (ketemu[k] >= n * BATAS_MUAT_ULANG or ketemu_berkas[k[0]] >= per_berkas[k[0]] * BATAS_MUAT_ULANG)}
    ulang: Callable[[Jurnal], bool] = lambda l: not l.luar and (l.berkas, l.bulan) in dimuat  # noqa: E731

    # 2) Isi sama persis setelah kode akun disamakan. Voucher yang sama didahulukan; voucher yang berbeda hanya diterima di bulan yang dimuat ulang.
    per_isi: Dict[Any, List[Jurnal]] = defaultdict(list)
    for l in tinggal:
        per_isi[(l.tanggal, l.baris)].append(l)
    hilang_id: Set[int] = {id(l) for l in tinggal}
    for putaran in ("voucher", "lainnya"):
        berikut = []
        for b in sisa:
            calon = [l for l in per_isi.get((b.tanggal, b.baris), ()) if id(l) in hilang_id and (
                l.voucher == b.voucher if putaran == "voucher" else not l.voucher or not b.voucher or ulang(l))]
            if calon and b.baris:
                hilang_id.discard(id(calon[0]))
                hasil.sama.append(b)
            else:
                berikut.append(b)
        sisa = berikut
    tinggal = [l for l in tinggal if id(l) in hilang_id and not l.gugur]

    # 3) Isi berubah: semua pasangan yang punya bukti, dari yang terkuat.
    rak: Dict[Any, List[Jurnal]] = defaultdict(list)
    for l in tinggal:
        for k in _kunci_bukti(l):
            rak[k].append(l)
    pasangan: List[Tuple[float, bool, int, Jurnal, Jurnal]] = []
    for i, b in enumerate(sisa):
        calon = {id(l): l for k in _kunci_bukti(b) if len(rak.get(k, ())) <= MAKS_CALON for l in rak.get(k, ())}
        for l in calon.values():
            x = _bukti(b, l, ulang(l))
            if x is not None:
                pasangan.append((x[0], x[1], i, b, l))
    pasangan.sort(key=lambda p: (-p[0], p[2], p[4].nomor))
    dapat: Dict[int, Tuple[float, bool, Jurnal, Jurnal]] = {}
    terambil: Set[int] = set()
    sisa_klaim: Dict[int, Jurnal] = {}                            # satu jurnal lama dipecah: pecahan lainnya tidak lolos diam-diam
    for skor, kuat, _, b, l in pasangan:
        if id(b) in dapat:
            continue
        if id(l) not in terambil:
            dapat[id(b)] = (skor, kuat, b, l)
            terambil.add(id(l))
        elif kuat:
            sisa_klaim.setdefault(id(b), l)
    dipecah = {id(l) for i, l in sisa_klaim.items() if i not in dapat}
    # Dua pilihan yang sama kuat tetapi isinya berbeda: tidak ditebak.
    milik = {id(l): (skor, b, l) for skor, _, b, l in dapat.values()}
    ragu: Set[int] = set()
    for skor, _, _, b, l in pasangan:
        d, m = dapat.get(id(b)), milik.get(id(l))
        if d and d[3] is not l and abs(d[0] - skor) < 0.01 and (d[3].tanggal, d[3].baris) != (l.tanggal, l.baris):
            ragu.add(id(b))
        if m and m[1] is not b and abs(m[0] - skor) < 0.01 and (m[1].tanggal, m[1].baris) != (b.tanggal, b.baris):
            ragu.add(id(m[1]))
    # Satu jurnal lama dipecah menjadi beberapa jurnal, atau beberapa jurnal lama digabung menjadi satu. Uraian pecahannya bisa sama sekali
    # lain (tiap pecahan kode billing sendiri), jadi dikenali dari jumlahnya: gabungannya persis sama, di tanggal yang sama.
    bebas = [b for b in sisa if id(b) not in dapat and id(b) not in sisa_klaim and b.seimbang and b.baris and b.tanggal]
    lama_bebas = [l for l in tinggal if ulang(l) and l.dipakai and l.baris and l.tanggal]
    hari_baru: Dict[Any, List[Jurnal]] = defaultdict(list)
    hari_lama: Dict[Any, List[Jurnal]] = defaultdict(list)
    for b in bebas:
        hari_baru[b.tanggal].append(b)
    for l in lama_bebas:
        if id(l) not in terambil and not l.dikeluarkan:
            hari_lama[l.tanggal].append(l)
    paksa: Dict[int, Jurnal] = {}
    for l in lama_bebas:
        calon = [b for b in hari_baru.get(l.tanggal, ()) if id(b) not in paksa]
        m = milik.get(id(l))
        mitra = m[1] if m and m[1].tanggal == l.tanggal and m[1].seimbang else None
        pecahan = _menyusun(l, calon, mitra) if calon else None
        if not pecahan:
            continue
        terambil.add(id(l))
        if mitra is not None and dapat[id(mitra)][1] and id(mitra) not in ragu and not (l.terkunci or l.dikeluarkan or l.punya_aset or l.disunting):
            continue                                              # draft lamanya diganti pecahan pertama, pecahan lainnya memang jurnal tambahan
        for b in pecahan:
            paksa[id(b)] = l
            hasil.susunan[id(b)] = f"split into {len(pecahan)} journals"
    for b in sisa:
        if id(b) in paksa or id(b) in sisa_klaim or not b.seimbang or not b.baris:
            continue
        calon_lama = [l for l in hari_lama.get(b.tanggal, ()) if id(l) not in terambil]
        mitra_lama = dapat[id(b)][3] if id(b) in dapat and dapat[id(b)][3].tanggal == b.tanggal else None
        bagian = _menyusun(b, calon_lama, mitra_lama) if calon_lama else None
        if bagian:
            paksa[id(b)] = bagian[0]
            terambil.update(id(l) for l in bagian)
            nomor = [l.nomor for l in bagian if l.nomor]
            hasil.susunan[id(b)] = f"combines {', '.join(nomor[:4])}" + (f" and {len(nomor) - 4} more" if len(nomor) > 4 else "")
    for b in sisa:
        if id(b) in paksa:
            hasil.tahan.append((b, paksa[id(b)]))
            continue
        if id(b) not in dapat:
            if id(b) in sisa_klaim:
                hasil.tahan.append((b, sisa_klaim[id(b)]))
            continue
        skor, kuat, _, l = dapat[id(b)]
        pasti = kuat and id(l) not in dipecah and id(b) not in ragu
        if not b.seimbang and l.dipakai and not l.dikeluarkan and pasti:
            hasil.simpan.append((b, l))
        elif l.terkunci or l.dikeluarkan or l.punya_aset or l.disunting or not pasti:
            hasil.tahan.append((b, l))
        else:
            hasil.ganti.append((b, l))

    # 4) Jurnal yang hilang dari file yang memuat ulang bulannya.
    terjawab = set(terjawab)
    hasil.hilang = sorted((l for l in tinggal if id(l) not in terambil and l.dipakai and not l.dikeluarkan and l.nomor not in terjawab and ulang(l)),
                          key=lambda l: (l.tanggal or date.min, l.nomor))
    return hasil


def kembar(baru: List[Jurnal], lama: List[Jurnal]) -> List[Tuple[List[Jurnal], List[Jurnal]]]:
    """Jurnal baru yang isinya sama persis dengan jurnal lain di file ini atau di aplikasi: [(yang baru, yang sudah ada)], nilai terbesar dulu.
    Bisa memang terjadi dua kali, jadi hanya ditunjukkan, tidak ditahan."""
    isi = lambda j: (j.tanggal, j.baris)  # noqa: E731
    a: Dict[Any, List[Jurnal]] = defaultdict(list)
    b: Dict[Any, List[Jurnal]] = defaultdict(list)
    for j in baru:
        if j.baris:
            a[isi(j)].append(j)
    for j in lama:
        if isi(j) in a and not j.dikeluarkan and not j.gugur:
            b[isi(j)].append(j)
    return sorted(((x, b.get(k, [])) for k, x in a.items() if len(x) + len(b.get(k, [])) > 1), key=lambda p: -sum(n[0] for n in p[0][0].nilai))


def perubahan(baru: Jurnal, lama: Jurnal) -> str:
    """Apa yang berbeda, untuk ditampilkan ke pengguna."""
    beda = []
    if baru.tanggal != lama.tanggal:
        beda.append(f"date {lama.tanggal:%d %b %Y} to {baru.tanggal:%d %b %Y}" if baru.tanggal and lama.tanggal else "date")
    if baru.nilai != lama.nilai:
        a, b = (sum(x[0] for x in j.nilai) for j in (lama, baru))
        rp = lambda n: f"{n:,.2f}".replace(",", "#").replace(".", ",").replace("#", ".").removesuffix(",00")  # noqa: E731
        beda.append(f"amount {rp(a)} to {rp(b)}" if a != b else "line amounts")
    if baru.akun != lama.akun:
        beda.append("accounts")
    if baru.uraian != lama.uraian:
        beda.append("description")
    if baru.voucher != lama.voucher:
        beda.append("voucher")
    return ", ".join(beda) or "order of the lines"
