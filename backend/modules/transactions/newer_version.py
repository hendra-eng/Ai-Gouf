"""
modules/transactions/newer_version.py
=====================================
Upload ulang di Journal Entry, Sales, dan Purchase: versi baru menggantikan versi lama yang belum di-post.

    - Versi baru yang selengkap atau lebih lengkap menggantikan: baris Source Data lama dan draft-nya dihapus (soft delete), versi baru masuk.
    - Versi baru yang lebih kosong dilewati, yang tersimpan tetap dipakai (aturannya di modules/data_versions.py).
    - Yang sudah approved atau posted tidak pernah diganti di sini: angkanya sudah masuk laporan, jadi harus dikoreksi orang.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from calendar import monthrange
from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from sqlalchemy import func

import db_client as dbc
from ..data_versions import lebih_sedikit

UTAMA = ("date", "party", "total")
JARAK_HARI = 62                      # nomor yang sama dengan tanggal lebih jauh dari ini dianggap nomor yang dipakai lagi
BISA_DIGANTI = ("draft", "pending", "exception", "rejected")


CATATAN_NOMOR = "Same transaction as"                   # awalan catatan baris yang ditahan karena nomornya berganti
CATATAN_DIBUAT = "Kept as a separate transaction"


@dataclass
class Rencana:
    lewati: Dict[int, str] = field(default_factory=dict)                 # {urutan: keep | same}
    ganti: Dict[int, List[Tuple[str, Optional[str]]]] = field(default_factory=dict)    # {urutan: [(id baris Source Data, id draft)]}

    terkunci: List[str] = field(default_factory=list)                     # nomor yang isinya berubah, tetapi sudah approved / posted

    @property
    def disimpan(self) -> int:
        return sum(1 for v in self.lewati.values() if v == "keep")


def _sumber(modul: str) -> Tuple[Any, Any, Any, Any, Any]:
    """(file, baris, dokumen, kolom pihak, syarat penghubung baris -> dokumen)."""
    if modul == "sales":
        F, R, D = dbc.SalesSourceFile, dbc.SalesSourceRow, dbc.SalesInvoice
        return F, R, D, R.nama_customer, (D.source_row_id == R.id) & D.deleted_at.is_(None)
    if modul == "purchase":
        F, R, D = dbc.PurchaseSourceFile, dbc.PurchaseSourceRow, dbc.PurchaseTransaction
        return F, R, D, R.nama_vendor, (D.id == R.transaction_id) & D.deleted_at.is_(None)
    F, R, D = dbc.JournalEntrySourceFile, dbc.JournalEntrySourceRow, dbc.JournalEntryDraft
    return F, R, D, R.description, D.id == R.draft_id


def _status(modul: str) -> Any:
    return dbc.SalesInvoice.posting_status if modul == "sales" else _sumber(modul)[2].status


def kunci_nomor(no: Any) -> str:
    """INV-001 dan "inv-001 " adalah nomor yang sama. Tanda bacanya tetap dibedakan: A-11 bukan A1-1."""
    return "".join(str(no or "").split()).lower()


def nomor_berganti(baru: List[Dict[str, Any]], lama: List[Dict[str, Any]], nomor_file: Iterable[Any] = ()) -> List[Tuple[int, Dict[str, Any], bool]]:
    """Transaksi yang isinya sama tetapi nomornya diganti: [(urutan di baru, versi lamanya, pasti)]. Murni Python.

    baru / lama = [{no, date, isi, berkas}], isi = pihak dan nilainya. Hanya berlaku kalau filenya memuat ulang bulan itu: sedikitnya separuh
    transaksi lama (per file lama) ada lagi, dikenali dari nomor atau isinya. Tanpa itu, dua penjualan senilai sama di hari yang sama
    dari outlet lain akan ikut tertahan. nomor_file = semua nomor di file, termasuk yang sudah dilewati karena isinya sama. Satu transaksi lama hanya dipasangkan dengan satu transaksi baru."""
    nomor_baru, nomor_lama = {b["no"] for b in baru if b["no"]} | {kunci_nomor(x) for x in nomor_file if x}, {l["no"] for l in lama if l["no"]}
    kunci = lambda x: (x["date"], x["isi"])  # noqa: E731
    sisa: Dict[Any, List[Dict[str, Any]]] = defaultdict(list)
    asing: Dict[Any, List[int]] = defaultdict(list)
    for l in lama:
        if l["no"] not in nomor_baru and l["date"] is not None:
            sisa[kunci(l)].append(l)
    for i, b in enumerate(baru):
        if b["no"] and b["no"] not in nomor_lama and b["date"] is not None:
            asing[kunci(b)].append(i)
    calon = [(i, l, len(urut) == len(sisa[k]) == 1) for k, urut in asing.items() for i, l in zip(urut, sisa.get(k, ()))]
    blok = lambda l: (l["berkas"], l["date"].year, l["date"].month)  # noqa: E731
    jumlah = Counter(blok(l) for l in lama if l["date"] is not None)
    ketemu = Counter(blok(l) for l in lama if l["date"] is not None and l["no"] in nomor_baru) + Counter(blok(l) for _, l, _ in calon)
    return [(i, l, pasti) for i, l, pasti in calon if ketemu[blok(l)] * 2 >= jumlah[blok(l)]]


def catatan_nomor(l: Dict[str, Any]) -> str:
    return f"{CATATAN_NOMOR} {l['nomor']} (same date, name and amount), only the number changed. Not created, so it is not counted twice."


def periksa_nomor(modul: str, company: str, baru: List[Dict[str, Any]], hasil: "Rencana", nomor_file: Iterable[Any]) -> Dict[int, Dict[str, Any]]:
    """{urutan: transaksi lama} yang harus ditahan. Yang versi lamanya masih draft dan pasangannya pasti, langsung masuk hasil.ganti."""
    F, R, D, pihak, hubung = _sumber(modul)
    bulan = {(b["date"].year, b["date"].month) for b in baru if b["date"] is not None and b["valid"]}
    if not bulan:
        return {}
    a, z = date(*min(bulan), 1), date(*max(bulan), monthrange(*max(bulan))[1])
    tgl_dok, nilai_dok = _kolom_dok(modul)
    with dbc.SessionLocal() as s:
        rows = s.query(R.id, R.source_file_id, R.no_invoice, R.tanggal, pihak.label("pihak"), R.total, D.id.label("dok"), _status(modul).label("status"), tgl_dok.label("tgl_dok"), nilai_dok.label("nilai_dok")).join(
            F, F.id == R.source_file_id).outerjoin(D, hubung).filter(F.management_client_id == company, F.deleted_at.is_(None), R.deleted_at.is_(None), R.is_valid.is_(True), R.tanggal.between(a, z),
                                                                    ~func.coalesce(R.validation_notes, "").startswith(CATATAN_NOMOR)).all()
    sudah = {x for l in hasil.ganti.values() for x, _ in l}
    lama = [dict(no=kunci_nomor(r.no_invoice), nomor=r.no_invoice, date=r.tanggal, isi=(_rapi(r.pihak), round(float(r.total or 0), 2)), berkas=str(r.source_file_id), row=str(r.id), doc=str(r.dok) if r.dok else None,
                 kunci=bool(r.dok) and ((r.status or "").lower() not in BISA_DIGANTI or _disunting(r))) for r in rows if (r.tanggal.year, r.tanggal.month) in bulan]
    isi = [dict(no=kunci_nomor(b["no"]) if b["valid"] else "", date=b["date"], isi=(_rapi(b["party"]), round(float(b["total"] or 0), 2))) for b in baru]
    tahan: Dict[int, Dict[str, Any]] = {}
    for i, l, pasti in nomor_berganti(isi, lama, nomor_file):
        if i in hasil.lewati or i in hasil.ganti or not isi[i]["isi"][1] or l["row"] in sudah:
            continue
        if pasti and not l["kunci"]:
            hasil.ganti[i] = [(l["row"], l["doc"])]
        else:
            tahan[i] = l
    return tahan


def _rapi(v: Any) -> str:
    return " ".join(str(v or "").casefold().split()).strip(" -")


def _kolom_dok(modul: str) -> Tuple[Any, Any]:
    """Tanggal dan nilai dokumennya, untuk mengenali draft yang sudah dikoreksi orang."""
    if modul == "sales":
        return dbc.SalesInvoice.invoice_date, dbc.SalesInvoice.gross_amount
    return dbc.PurchaseTransaction.purchase_date, dbc.PurchaseTransaction.total


def _disunting(r: Any) -> bool:
    return r.tgl_dok != r.tanggal or abs(float(r.nilai_dok or 0) - float(r.total or 0)) >= 0.01


def _isi(tgl: Any, pihak: Any, total: Any) -> Dict[str, Any]:
    n = round(float(total or 0), 2)
    return {"date": tgl, "party": str(pihak or "").strip() or None, "total": n or None}


def pilih(lama: List[Dict[str, Any]], baru: Dict[str, Any]) -> Optional[str]:
    """Nasib satu transaksi baru terhadap versi-versi lamanya yang masih bisa diganti: keep, same, atau replace. Murni Python."""
    if any(lebih_sedikit(x, baru, UTAMA) or (x["valid"] and not baru["valid"]) for x in lama):
        return "keep"
    if any(all(x[k] == baru[k] for k in (*UTAMA, "valid")) for x in lama):
        return "same" if not baru["valid"] else "replace"
    return "replace"


def rencana(modul: str, company: str, baru: List[Dict[str, Any]]) -> Rencana:
    """baru = [{no, date, party, total, valid}]. Nomor yang muncul lebih dari sekali di file dibiarkan ke pemeriksaan yang sudah ada."""
    baru = [{**b, "nomor_asli": str(b["no"] or "").strip(), "no": kunci_nomor(b["no"])} for b in baru]
    hasil, jumlah = Rencana(), Counter(b["no"] for b in baru if b["no"])
    dicari = {b["no"] for b in baru if b["no"] and jumlah[b["no"]] == 1}
    if not dicari:
        return hasil
    F, R, D, pihak, hubung = _sumber(modul)
    no_dok = D.invoice_no if modul == "sales" else D.purchase_no
    tgl_dok, nilai_dok = _kolom_dok(modul)
    di_db = lambda kolom: func.lower(func.regexp_replace(kolom, r"\s+", "", "g"))  # noqa: E731
    lama: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    terkunci: Set[str] = set()
    with dbc.SessionLocal() as s:
        semua = sorted(dicari)
        for i in range(0, len(semua), 1000):
            potong = semua[i:i + 1000]
            for r in s.query(R.id, R.no_invoice, R.tanggal, pihak.label("pihak"), R.total, R.is_valid, R.validation_notes, D.id.label("dok"), _status(modul).label("status"), tgl_dok.label("tgl_dok"), nilai_dok.label("nilai_dok")).join(F, F.id == R.source_file_id).outerjoin(D, hubung).filter(
                    F.management_client_id == company, F.deleted_at.is_(None), R.deleted_at.is_(None), di_db(R.no_invoice).in_(potong)).all():
                lama[kunci_nomor(r.no_invoice)].append({**_isi(r.tanggal, r.pihak, r.total), "valid": bool(r.is_valid), "row": str(r.id), "doc": str(r.dok) if r.dok else None, "ditahan": (r.validation_notes or "").startswith(CATATAN_NOMOR)})
                if r.dok and ((r.status or "").lower() not in BISA_DIGANTI or _disunting(r)):
                    terkunci.add(kunci_nomor(r.no_invoice))
            # Dokumen bernomor sama yang tidak berasal dari Source Data (diketik, atau file sumbernya sudah dihapus) tidak diganti.
            asal = {x["doc"] for l in lama.values() for x in l}
            terkunci |= {kunci_nomor(no) for i_, no in s.query(D.id, no_dok).filter(D.management_client_id == company, D.deleted_at.is_(None), di_db(no_dok).in_(potong)).all() if str(i_) not in asal}
    for n, b in enumerate(baru):
        if b["no"] not in dicari:
            continue
        isi = {**_isi(b["date"], b["party"], b["total"]), "valid": b["valid"]}
        dekat = [x for x in lama.get(b["no"], ()) if x["date"] is None or b["date"] is None or abs((x["date"] - b["date"]).days) <= JARAK_HARI]
        if b["no"] in terkunci:
            if dekat and not any(all(x[k] == isi[k] for k in UTAMA) for x in dekat):
                hasil.terkunci.append(b["nomor_asli"])
            continue
        if not dekat:
            continue
        if any(x["ditahan"] and all(x[k] == isi[k] for k in UTAMA) for x in dekat):   # sudah ditahan di file sebelumnya: tidak ditanya lagi
            hasil.lewati[n] = "same"
            continue
        t = pilih(dekat, isi)
        if t == "replace":
            hasil.ganti[n] = [(x["row"], x["doc"]) for x in dekat]
        else:
            hasil.lewati[n] = t
    return hasil


def terapkan(modul: str, ganti: List[Tuple[str, Optional[str]]], user_id: Optional[str], nama: Optional[str], file_baru: Optional[str] = None) -> int:
    """Hapus (soft delete) versi lama sesudah versi barunya tersimpan. Status draft diperiksa lagi: yang sudah diproses orang tidak disentuh.
    Mengembalikan jumlah versi lama yang diganti. file_baru = file yang membawa versi barunya: kalau barisnya gagal tersimpan, tidak ada yang dihapus."""
    if not ganti:
        return 0
    F, R, D, _, _ = _sumber(modul)
    waktu, n, berkas = datetime.now(timezone.utc), 0, set()
    with dbc.SessionLocal() as s:
        if file_baru and s.query(R.id).filter(R.source_file_id == file_baru, R.deleted_at.is_(None)).first() is None:
            return 0
        for i in range(0, len(ganti), 1000):
            potong = dict(ganti[i:i + 1000])
            dok = {str(d.id): d for d in s.query(D).filter(D.id.in_([x for x in potong.values() if x])).with_for_update().all()} if any(potong.values()) else {}
            for r in s.query(R).filter(R.id.in_(list(potong)), R.deleted_at.is_(None)).all():
                d = dok.get(potong[str(r.id)] or "")
                if d is not None and d.deleted_at is None:
                    if (getattr(d, "posting_status" if modul == "sales" else "status") or "").lower() not in BISA_DIGANTI:
                        continue
                    d.deleted_at, d.deleted_by = waktu, user_id
                    if modul == "sales":         # nomor invoice unik termasuk yang sudah dihapus: nomornya dilepas untuk versi baru
                        d.invoice_no = f"{d.invoice_no[:80]} (replaced {str(d.id)[:8]})"
                    elif modul == "journal-entry":
                        dbc._log_je(s, d, "Deleted", f"Journal {d.je_number} replaced by a newer version from an uploaded file.", nama, user_id)
                r.deleted_at, r.deleted_by = waktu, user_id
                berkas.add(r.source_file_id)
                n += 1
        s.flush()
        _hitung_berkas(s, F, R, berkas, waktu, user_id)
        s.commit()
    return n


def _hitung_berkas(s: Any, F: Any, R: Any, berkas: Set[Any], waktu: Any, user_id: Optional[str]) -> None:
    # Angka di daftar file: hanya baris yang masih berlaku. File yang seluruh isinya sudah diganti tidak lagi ditampilkan.
    for f in s.query(F).filter(F.id.in_(list(berkas))).all():
        total, sah = s.query(func.count(R.id), func.count(R.id).filter(R.is_valid.is_(True))).filter(R.source_file_id == f.id, R.deleted_at.is_(None)).one()
        f.rows_detected, f.rows_valid, f.rows_invalid = total, sah, total - sah
        for kolom, asal in (("dpp_total", "dpp"), ("ppn_total", "ppn"), ("grand_total", "total"), ("debit_total", "debit_total"), ("credit_total", "credit_total")):
            if hasattr(F, kolom) and hasattr(R, asal):
                setattr(f, kolom, s.query(func.coalesce(func.sum(getattr(R, asal)), 0)).filter(R.source_file_id == f.id, R.deleted_at.is_(None)).scalar())
        f.deleted_at, f.deleted_by = (None, None) if total else (waktu, user_id)


def pulihkan_berkas(s: Any, modul: str, source_file_id: str, user_id: Optional[str]) -> List[str]:
    """File Sales / Purchase yang dihapus: versi lama yang digantikannya dikembalikan, supaya transaksinya tidak ikut hilang. Return nomornya."""
    F, R, D, _, _ = _sumber(modul)
    f = s.query(F).filter(F.id == source_file_id).first()
    waktu, berkas, hasil = datetime.now(timezone.utc), set(), []
    for rid, did in ((f.mapping_rules or {}).get("replaced_rows") or []) if f is not None else []:
        r = s.query(R).filter(R.id == rid, R.deleted_at.isnot(None)).with_for_update().first()
        if r is None:
            continue
        d = s.query(D).filter(D.id == did).with_for_update().first() if did else None
        if d is not None and d.deleted_at is not None:
            kolom = "invoice_no" if modul == "sales" else "purchase_no"
            if s.query(D.id).filter(D.management_client_id == d.management_client_id, getattr(D, kolom) == r.no_invoice, D.deleted_at.is_(None)).first():
                continue                                          # nomornya sudah dipakai transaksi lain
            setattr(d, kolom, r.no_invoice)
            d.deleted_at = d.deleted_by = None
        r.deleted_at = r.deleted_by = None
        berkas.add(r.source_file_id)
        hasil.append(r.no_invoice or "")
    s.flush()
    _hitung_berkas(s, F, R, berkas, waktu, user_id)
    return hasil


def catat_penggantian(modul: str, source_file_id: str, ganti: List[Tuple[str, Optional[str]]]) -> None:
    """Disimpan di file yang membawa versi barunya, untuk pulihkan_berkas."""
    if not ganti:
        return
    F = _sumber(modul)[0]
    with dbc.SessionLocal() as s:
        f = s.query(F).filter(F.id == source_file_id).first()
        if f is not None:
            f.mapping_rules = {**(f.mapping_rules or {}), "replaced_rows": [list(x) for x in ganti]}
            s.commit()


def putuskan_nomor(modul: str, source_file_id: str, row_ids: List[str], nama: str, user_id: Optional[str]) -> int:
    """"Create it" pada baris yang ditahan karena nomornya berganti: memang transaksi lain, jadi boleh dibuat."""
    F, R, D, _, _ = _sumber(modul)
    with dbc.SessionLocal() as s:
        rows = s.query(R).filter(R.source_file_id == source_file_id, R.id.in_(row_ids), R.deleted_at.is_(None), R.validation_notes.startswith(CATATAN_NOMOR)).with_for_update().all()
        for r in rows:
            r.is_valid, r.is_duplicate_candidate = True, False
            r.validation_notes = f"{CATATAN_DIBUAT} by {nama}. {r.validation_notes.partition(', only')[0].replace(CATATAN_NOMOR, 'Looks like', 1)}."
            r.edited_at, r.edited_by = datetime.now(timezone.utc), user_id
        s.flush()
        _hitung_berkas(s, F, R, {source_file_id}, datetime.now(timezone.utc), user_id)
        f = s.query(F).filter(F.id == source_file_id).first()
        if rows and f is not None:
            f.duplicate_count = s.query(func.count(R.id)).filter(R.source_file_id == source_file_id, R.deleted_at.is_(None), R.is_duplicate_candidate.is_(True)).scalar() or 0
        s.commit()
        return len(rows)


def pakai_versi_baru(s: Any, rows: List[Any], user_id: Optional[str], nama: Optional[str]) -> List[str]:
    """"Use this version": versi lama yang belum approved / posted dihapus, yang ditahan menggantikannya. Dikerjakan di transaksi pemanggil.
    Return nomor versi lama yang tidak bisa diganti karena sudah diproses orang; baris penggantinya tetap ditahan."""
    F, R, D = dbc.JournalEntrySourceFile, dbc.JournalEntrySourceRow, dbc.JournalEntryDraft
    waktu, berkas, ditolak = datetime.now(timezone.utc), set(), []
    for x in rows:
        v = (x.payload or {}).get("version_of") or {}
        r = s.query(R).filter(R.id == v["row_id"], R.deleted_at.is_(None)).with_for_update().first() if v.get("row_id") else None
        did = r.draft_id if r is not None else v.get("draft_id")
        d = s.query(D).filter(D.id == did, D.deleted_at.is_(None)).with_for_update().first() if did else None
        if d is not None and (d.status or "").lower() not in BISA_DIGANTI:
            ditolak.append(d.je_number)
            continue
        if d is not None:
            d.deleted_at, d.deleted_by = waktu, user_id
            dbc._log_je(s, d, "Deleted", f"Journal {d.je_number} replaced by {x.je_number} from an uploaded file.", nama, user_id)
        if r is not None:
            r.deleted_at, r.deleted_by = waktu, user_id
            berkas.add(r.source_file_id)
        x.payload = {**{k: n for k, n in x.payload.items() if k not in ("version_of", "version_ok", "left_out")},
                     "replaced": {"row_id": v.get("row_id") if r is not None else None, "draft_id": str(did) if did else None, "number": v.get("number")}}
    s.flush()
    _hitung_berkas(s, F, R, berkas, waktu, user_id)
    return ditolak


def pulihkan_jurnal(s: Any, rows: List[Any], user_id: Optional[str], nama: Optional[str]) -> Dict[str, Dict[str, Any]]:
    """Versi penggantinya batal dipakai (file dihapus, atau jurnalnya di-Leave out): versi lamanya dikembalikan, supaya transaksinya tidak hilang.
    rows = baris Source Data pengganti (payload.replaced). Dikerjakan di transaksi pemanggil. Return {id baris pengganti: {number, row_id, status}}."""
    F, R, D = dbc.JournalEntrySourceFile, dbc.JournalEntrySourceRow, dbc.JournalEntryDraft
    waktu, berkas, hasil = datetime.now(timezone.utc), set(), {}
    for x in rows:
        v = (x.payload or {}).get("replaced") or {}
        r = s.query(R).filter(R.id == v["row_id"], R.deleted_at.isnot(None)).with_for_update().first() if v.get("row_id") else None
        did = r.draft_id if r is not None else None if v.get("row_id") else v.get("draft_id")     # tanpa baris: jurnal yang diketik
        d = s.query(D).filter(D.id == did).with_for_update().first() if did else None
        if r is None and (d is None or d.deleted_at is None):
            continue
        if d is not None:
            if d.deleted_at is not None and s.query(D.id).filter(D.management_client_id == d.management_client_id, D.je_number == d.je_number, D.deleted_at.is_(None)).first():
                continue                                          # nomornya sudah dipakai jurnal lain
            d.deleted_at = d.deleted_by = None
            dbc._log_je(s, d, "Restored", f"Journal {d.je_number} restored because its newer version was not used.", nama, user_id)
        if r is not None:
            r.deleted_at = r.deleted_by = None
            berkas.add(r.source_file_id)
        hasil[str(x.id)] = {"number": r.je_number if r is not None else d.je_number, "row_id": str(r.id) if r is not None else None, "draft_id": str(did) if did else None, "changes": "", "status": (d.status or "draft").lower() if d is not None else "not created"}
    s.flush()
    _hitung_berkas(s, F, R, berkas, waktu, user_id)
    return hasil


def catatan(diganti: int, disimpan: int, terkunci: Sequence[str] = (), ditahan: int = 0) -> str:
    """Kalimat tambahan di pesan upload."""
    n = len(terkunci)
    return ((f" {diganti:,} older version{'' if diganti == 1 else 's'} replaced." if diganti else "")
            + (f" {disimpan:,} not replaced, because the data already in the app is more complete." if disimpan else "")
            + (f" {n:,} changed in the file but already approved, posted or edited in the app, so nothing was changed: {', '.join(terkunci[:5])}{f' and {n - 5:,} more' if n > 5 else ''}. Correct them in the app." if n else "")
            + (f" {ditahan:,} {'has' if ditahan == 1 else 'have'} a new number but the same date, name and amount as one already in the app. Not created until you decide." if ditahan else ""))
