"""
modules/assets_and_equity/stock_import_v1.py
============================================
Inventory > Upload stock list: jumlah dan nilai semua barang pada satu tanggal, TANPA jurnal.

    GET    /api/v1/asset/inventory/stock-list/template   contoh file Excel
    POST   /api/v1/asset/inventory/stock-list/preview    baca file, bandingkan dengan Trial Balance (tidak menyimpan)
    POST   /api/v1/asset/inventory/stock-list            simpan
    GET    /api/v1/asset/inventory/stock-list            riwayat upload
    GET    /api/v1/asset/inventory/stock-list/accounts   nilai persediaan per akun per bulan, dari jurnal

Untuk perusahaan yang persediaannya sudah dijurnal lewat Journal Entry: kartu stok disamakan dengan daftarnya. Upload pertama menjadi
Opening Stock; upload berikutnya hanya mencatat perubahan jumlah dan nilainya.

Jumlah atau nilai yang kosong di file tetap diterima: barangnya masuk ke Item List dengan tanda (-). Saat daftar yang lebih lengkap diupload,
barang yang sama diganti; daftar yang lebih kosong atau bertanggal lebih lama tidak menimpa apa pun (data_versions, dipakai semua upload).
Barang di aplikasi yang tidak ada di daftar dibiarkan, kecuali pengguna memilih menganggapnya habis.
File yang ternyata buku besar persediaan (hanya nilai, tanpa jumlah barang) tidak disimpan: isinya dibandingkan dengan jurnal per akun.
Upload dibatalkan lewat void dokumennya (inventory_v1), per tanggal dokumen itu sendiri.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from ..auth.v1 import get_current_user_v1
from ..data_versions import pilih_versi
from ..finance import control_accounts, data_ai, ledger_items as li
from ..finance.opening_items_v1 import _semua_akun, baris_jurnal, buat_template, isi_file, kirim_template
from ..management.clients_v1 import _require_level_v1
from ..transactions import bank_cash_helpers as bc
from . import inventory_v1 as inv, stock_list as sl
from .asset_list import TidakTerbaca

router = APIRouter(prefix="/api/v1/asset/inventory/stock-list", tags=["inventory"])
_Gagal, NOL = bc._Gagal, inv.NOL
KODE_APLIKASI = re.compile(r"ITM-\d{4,}")
CATATAN = "Uploaded stock list. The value is already in the journals, so no journal was made."


@router.get("/template", summary="Contoh file daftar stok")
def template(_u: Dict[str, Any] = Depends(get_current_user_v1)):
    return kirim_template(buat_template("Stock list", [
        ("Item Code", 18, "FOOD-001", "PACK-010"), ("Item Name", 36, "Example item A", "Example item B"), ("Category", 20, "Food", "Packaging"), ("Quantity", 14, 12.5, 200),
        ("Unit", 10, "Kg", "Pcs"), ("Unit Cost", 16, 40000, 1500), ("Value", 18, 500000, 300000), ("Date", 14, date(2026, 11, 30), date(2026, 11, 30))],
        "List the items in stock on one date. Leave a cell empty if you do not have the data yet: the app shows (-), and a later upload fills it in.\n"
        "Value is the total value of the quantity. Delete the Value column to use Quantity x Unit Cost.\n"
        "Use the same item code in every upload, so changes are recorded on the same item. Delete the two example rows."), "stock-list-template.xlsx")


def _keadaan(session, kid: str, gudang: Optional[str], sampai: date) -> Dict[str, Any]:
    """Barang dan saldo per tanggal di gudang yang akan disamakan."""
    wh = inv._ambil(session, inv.WH, kid, gudang, "Warehouse") if gudang else session.query(inv.WH).filter(
        inv.WH.client_id == kid, inv.WH.deleted_at.is_(None), inv.WH.is_active.is_(True)).order_by(inv.WH.code).first()
    mvs = inv._muat_mv(session, kid)
    di_sini = [m for m in mvs if wh is not None and m.wh == wh.id]
    saldo, _ = inv._saldo(di_sini, sampai)
    semua, _ = inv._saldo(mvs, sampai)
    terkini, _ = inv._saldo(di_sini)
    items = session.query(inv.IT).filter(inv.IT.client_id == kid, inv.IT.deleted_at.is_(None)).order_by(inv.IT.code).all()
    return {"wh": wh, "saldo": saldo, "terkini": terkini, "nanti": {m.item for m in di_sini if m.tanggal > sampai}, "ada_kartu": bool(di_sini),
            "kat": {c.id: c.name for c in session.query(inv.CAT).filter(inv.CAT.client_id == kid).all()},
            "nilai_lain": sum((s.nilai for s in semua.values()), NOL) - sum((s.nilai for s in saldo.values()), NOL),
            "kode": {i.code.upper(): i for i in items}, "nama": {" ".join(i.name.casefold().split()): i for i in reversed(items)}, "items": {i.id: i for i in items}}


def _cari(k: Dict[str, Any], kode: str, nama: str) -> Any:
    per_nama = k["nama"].get(" ".join(nama.casefold().split()))
    if not kode:
        return per_nama
    # Barang yang dulu diupload tanpa kode memakai kode buatan aplikasi: daftar yang membawa kode aslinya menggantikannya, bukan menambah barang baru.
    return k["kode"].get(kode.upper()) or (per_nama if per_nama is not None and KODE_APLIKASI.fullmatch(per_nama.code) and kode.upper() not in k["kode"] else None)


def _punya(k: Dict[str, Any], it: Any, saldo: str = "saldo") -> Dict[str, Any]:
    """Data barang yang tersimpan. Jumlah atau nilai yang belum pernah diisi = None."""
    s = k[saldo].get(it.id) or inv.Saldo()
    return {"qty": s.qty if s.ada_qty else None, "value": s.nilai if s.ada_nilai else None, "name": it.name, "unit": it.unit, "category": k["kat"].get(it.category_id)}


_qty = lambda v: None if v is None else inv._fq(v)          # noqa: E731
_nilai = lambda v: None if v is None else bc._f(v)          # noqa: E731


def rencana(k: Dict[str, Any], barang: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Mengisi tiap barang di file: `item` (barang yang sama di aplikasi), `pakai` (isi yang dipakai), `action` (new, update, same, keep).
    Mengembalikan barang bersaldo yang tidak ada di file. Dipakai pratinjau dan simpan, jadi hasilnya sama."""
    dipakai = {}
    for b in barang:
        it = b["item"] = _cari(k, b["code"], b["name"])
        b["maju"] = False
        baru = {x: b[x] for x in ("qty", "value", "name", "unit", "category")}
        if baru["qty"] and not baru["value"]:         # ada barangnya tetapi nilainya 0: nilainya belum diketahui
            baru["value"] = None
        if it is None:
            b["pakai"], b["action"] = baru, "new"
            continue
        if it.id in dipakai:
            raise _Gagal(f"{it.code} {it.name} is listed twice: row {dipakai[it.id]} and row {b.get('row', '-')}. Keep one of them in the file.")
        dipakai[it.id] = b.get("row", "-")
        lama = _punya(k, it, "terkini" if it.id in k["nanti"] else "saldo")
        # Barang yang sudah punya catatan sesudah tanggal file ini: angka di file ini versi lama.
        b["maju"] = it.id in k["nanti"]
        if b["maju"]:
            baru = {x: None if lama[x] or x in ("qty", "value") else v for x, v in baru.items()}
        b["pakai"], b["action"] = pilih_versi(lama, baru, ("qty", "value"), ("name", "unit", "category"))
        if b["maju"] and b["action"] == "same":
            b["action"] = "keep"
        if b["action"] != "update" and b["code"] and it.code != b["code"]:         # kode buatan aplikasi diganti kode aslinya
            b["action"] = "update"
    return [{"id": i, "value": s.nilai} for i, s in k["saldo"].items() if i not in dipakai and i not in k["nanti"] and (s.qty or s.nilai)]


def _banding_buku(session, kid: str, nama_file: str, isi: Dict[str, Any], akun_semua: Dict[str, Dict[str, str]]) -> Dict[str, Any]:
    """Buku besar persediaan dari klien vs jurnal di aplikasi, per akun. Tidak ada yang disimpan: nilainya sudah ada di jurnal, dan buku besar
    tidak memuat jumlah barang."""
    from ..financial_statements import fs_store
    akun = akun_semua["inventory"]
    if not any(k in akun for b in isi["buku"] for k in b["lines"]):
        lain = "Accounts Receivable" if any(k in akun_semua["ar"] for b in isi["buku"] for k in b["lines"]) else "Accounts Payable"
        raise _Gagal(f"This file is a ledger of the {'receivable' if lain.endswith('Receivable') else 'payable'} accounts. Open {lain} and upload it there.", kode="OTHER_MODULE")
    # Akun yang sama di beberapa sheet: pakai sheet dengan baris terbanyak.
    per_akun: Dict[str, Any] = {}
    for b in isi["buku"]:
        for k, l in b["lines"].items():
            if k in akun and len(l) > len(per_akun.get(akun[k], ("", []))[1]):
                per_akun[akun[k]] = (b["sheet"], l)
    semua = [x for _, l in per_akun.values() for x in l]
    dari, sampai = min(x.tanggal for x in semua).replace(day=1), max(x.tanggal for x in semua)
    buku, nama = fs_store.buat_buku(kid, pakai_cache=True), control_accounts.peta(session, kid)["roles"]["inventory"]
    besar = {k: baris for k, baris in ((k, []) for k in per_akun)}
    for x in baris_jurnal(session, kid, sorted(per_akun), dari, sampai, 1):
        besar[x[0]].append(x)
    hasil = []
    for k, (sheet, l) in sorted(per_akun.items()):
        file = [(k, x.tanggal, x.debit - x.kredit, x.nomor, x.ket) for x in l]
        kiri, kanan = li.beda_baris(file, besar[k])
        f, j = sum((x[2] for x in file), NOL), sum((x[2] for x in besar[k]), NOL)
        ringkas = lambda b: [{"date": t, "amount": bc._f(n), "number": no[:80], "description": ket[:160]} for _, t, n, no, ket in b[:30]]  # noqa: E731
        hasil.append({"code": k, "name": nama.get(k, ""), "sheet": sheet, "lines": len(l), "file": bc._f(f), "journals": bc._f(j), "difference": bc._f(f - j), "balance": bc._f(buku.saldo(k, sampai)),
                      "only_file": ringkas(kiri), "only_file_count": len(kiri), "only_journals": ringkas(kanan), "only_journals_count": len(kanan)})
    return {"kind": "ledger", "ai": bool(isi.get("ai")), "file_name": nama_file, "from": dari, "to": sampai, "accounts": hasil, "difference": bc._f(sum(a["difference"] for a in hasil)),
            "balance": bc._f(sum(a["balance"] for a in hasil))}


@router.get("/accounts", summary="Nilai persediaan per akun per akhir bulan, dari jurnal")
def nilai_akun(client_id: UUID = Query(...), as_of: Optional[date] = Query(None), _u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid, per = str(client_id), as_of or date.today()

    def aksi(session):
        from ..financial_statements import fs_store
        buku, akun = fs_store.buat_buku(kid, pakai_cache=True), control_accounts.peta(session, kid)["roles"]["inventory"]
        ujung = [min(inv._akhir_bulan(date(per.year, b, 1)), per) for b in range(1, per.month + 1)]
        awal = date(per.year, 1, 1) - timedelta(days=1)
        baris = [{"code": k, "name": n, "opening": bc._f(buku.saldo(k, awal)), "months": [bc._f(buku.saldo(k, t)) for t in ujung]} for k, n in sorted(akun.items())]
        baris = [b for b in baris if b["opening"] or any(b["months"])]
        kartu = inv._muat_mv(session, kid, per)
        return {"as_of": per, "months": ujung, "accounts": baris, "total": bc._f(sum(b["months"][-1] for b in baris)), "items_value": bc._f(sum((m.vin - m.vout for m in kartu), NOL)), "has_items": bool(kartu),
                "first_items": min((m.tanggal for m in kartu), default=None)}
    return inv._respon(aksi)


@router.post("/preview", summary="Baca daftar stok tanpa menyimpan (Supervisor+)")
async def pratinjau(client_id: UUID = Form(...), file: UploadFile = File(...), sheet: Optional[str] = Form(None), as_of: Optional[date] = Form(None),
                    warehouse_id: Optional[UUID] = Form(None), ai: bool = Form(False), _u: Dict[str, Any] = Depends(_require_level_v1(inv.LEVEL_INPUT))):
    kid = str(client_id)

    def baca(raw: bytes) -> Dict[str, Any]:
        if ai:
            s = data_ai.susunan_file(raw, ["stock", "ledger"])
            if s["kind"] == "stock":
                return {**sl.baca_susunan(raw, s), "ai": True}
            return {"buku": li.baca_buku(raw, [k for d in akun_semua.values() for k in d], kolom=s), "ai": True}
        try:
            return sl.baca(raw, sheet)
        except TidakTerbaca:
            if buku := li.baca_buku(raw, [k for d in akun_semua.values() for k in d]):
                return {"buku": buku}
            return sl.baca(raw, sheet, longgar=True)
    try:
        raw = await isi_file(file)
        akun_semua = await run_in_threadpool(bc._jalankan, lambda s: _semua_akun(s, kid))
        isi = await run_in_threadpool(baca, raw)
    except _Gagal as e:
        return bc._respon_gagal(e)
    except data_ai.AiGagal as e:
        return bc._respon_gagal(_Gagal(str(e), kode="AI_FAILED", status_code=502))
    except TidakTerbaca as e:
        return bc._respon_gagal(_Gagal(str(e), kode="NO_LIST", data={"ai": data_ai.siap()}))
    if "buku" in isi:
        return await run_in_threadpool(inv._respon, lambda s: _banding_buku(s, kid, file.filename, isi, akun_semua))

    def aksi(session):
        from ..financial_statements import fs_store
        bc._wajib_klien(kid)
        sampai = as_of or isi["as_of"]
        k = _keadaan(session, kid, str(warehouse_id) if warehouse_id else None, sampai or date.today())
        lain = rencana(k, isi["items"])
        jumlah = Counter(b["action"] for b in isi["items"])
        kosong = Counter(x for b in isi["items"] for x in ("qty", "value") if b["pakai"][x] is None)
        akun = control_accounts.peta(session, kid)["roles"]["inventory"]
        buku = fs_store.buat_buku(kid, pakai_cache=True) if sampai else None
        besar = Decimal(str(round(sum(buku.saldo(a, sampai) for a in akun), 2))) if buku else None
        total = sum(((k["saldo"].get(b["item"].id) or inv.Saldo()).nilai if b["maju"] else b["pakai"]["value"] or NOL for b in isi["items"]), NOL)
        nilai_lain = sum((x["value"] for x in lain), NOL)
        selisih = besar - total - k["nilai_lain"] if besar is not None else None
        return {
            "kind": "list", "ai": bool(isi.get("ai")), "file_name": file.filename, "sheet": isi["sheet"], "sheets": isi["sheets"] if not sheet else None, "as_of": sampai, "as_of_detected": isi["as_of"] is not None,
            "warehouse": inv._wh_dict(k["wh"]) if k["wh"] is not None else None, "older": sum(1 for b in isi["items"] if b["maju"]), "total": bc._f(total), "other_warehouses": bc._f(k["nilai_lain"]),
            "ledger": bc._f(besar) if besar is not None else None, "difference": bc._f(selisih) if selisih is not None else None,
            "counts": {x: jumlah[x] for x in ("new", "update", "same", "keep")}, "empty": {x: kosong[x] for x in ("qty", "value")}, "not_listed": len(lain), "not_listed_value": bc._f(nilai_lain),
            # Kalau daftarnya sendiri sudah sama dengan Trial Balance, barang yang tidak disebut memang sudah habis.
            "zero_suggested": bool(lain) and selisih is not None and total > 0 and abs(selisih) < 1,
            "problems": [{**p, "value": bc._f(p["value"])} for p in isi["problems"][:200]], "problem_count": len(isi["problems"]), "problem_value": bc._f(sum((p["value"] for p in isi["problems"]), NOL)),
            "items": [{"row": b["row"], "code": b["code"], **{x: b[x] for x in ("name", "unit", "category")}, "action": b["action"], "qty": _qty(b["qty"]), "value": _nilai(b["value"]),
                       "use": {"qty": _qty(b["pakai"]["qty"]), "value": _nilai(b["pakai"]["value"]), "unit": b["pakai"]["unit"] or "", "category": b["pakai"]["category"] or ""}} for b in isi["items"]],
        }
    return await run_in_threadpool(inv._respon, aksi)


class BarisStok(BaseModel):
    code: str = Field("", max_length=50)
    name: str = Field(..., min_length=1, max_length=255)
    unit: str = Field("", max_length=30)
    category: str = Field("", max_length=150)
    qty: Optional[Decimal] = Field(None, gt=0, max_digits=18, decimal_places=4)
    value: Optional[Decimal] = Field(None, ge=0, max_digits=22, decimal_places=2)


class SimpanStok(BaseModel):
    client_id: UUID
    file_name: str = Field(..., max_length=255)
    as_of: date
    warehouse_id: Optional[UUID] = None
    zero_missing: bool = Field(False, description="Barang di aplikasi yang tidak ada di daftar dianggap habis")
    items: List[BarisStok] = Field(..., min_length=1, max_length=20000)


def simpan(session, kid: str, p: SimpanStok, user: Dict[str, Any]) -> Dict[str, Any]:
    if p.as_of > inv._akhir_bulan(date.today()):
        raise _Gagal("The stock date cannot be in the future.")
    k = _keadaan(session, kid, str(p.warehouse_id) if p.warehouse_id else None, p.as_of)
    wh = k["wh"] or inv._simpan_gudang(session, kid, inv.GudangRequest(client_id=kid, name="Main Warehouse"), user)
    daftar = [{"code": b.code.strip().upper(), "name": " ".join(b.name.split()), "unit": b.unit.strip(), "category": " ".join(b.category.split()), "qty": b.qty, "value": b.value} for b in p.items]
    lain = rencana(k, daftar)
    kat = {c.name.upper(): c for c in session.query(inv.CAT).filter(inv.CAT.client_id == kid, inv.CAT.deleted_at.is_(None)).all()}
    urut = inv._kode_berikut(session, inv.IT, inv.IT.code, kid, "ITM", 4)
    nomor, akhir, baru_di_file = int(urut.rsplit("-", 1)[1]), {}, {}
    n = Counter(b["action"] for b in daftar)
    n["codes"] = 0
    for b in daftar:
        isi, it = b["pakai"], b["item"]
        nama_kat = (isi["category"] or "").upper()
        if nama_kat and nama_kat not in kat:
            c = inv.CAT(client_id=kid, name=isi["category"], created_by=user.get("id"))
            session.add(c)
            session.flush()
            kat[nama_kat] = c
        if it is None:
            kunci = b["code"] or b["name"].casefold()
            if kunci in baru_di_file:
                raise _Gagal(f"{b['code']} {b['name']} is listed twice.")
            kode = b["code"] or f"ITM-{nomor:04d}"
            nomor += 0 if b["code"] else 1
            # Satuan yang kosong di file disimpan "-", bukan ditebak.
            it = baru_di_file[kunci] = inv.IT(client_id=kid, code=kode, name=b["name"], unit=isi["unit"] or "-", category_id=kat[nama_kat].id if nama_kat else None,
                                              default_warehouse_id=wh.id, created_by=user.get("id"))
            session.add(it)
            session.flush()
        elif b["action"] == "update":
            it.name, it.unit = isi["name"], isi["unit"] or it.unit
            if nama_kat:
                it.category_id = kat[nama_kat].id
            if b["code"] and it.code != b["code"]:
                it.code = b["code"]
                n["codes"] += 1
            it.edited_at, it.edited_by = inv._sekarang(), user.get("id")
        if not b["maju"]:
            akhir[it.id] = (isi["qty"] or NOL, isi["value"] or NOL)
    session.flush()
    habis = {x["id"]: (NOL, NOL) for x in lain} if p.zero_missing else {}
    akhir.update(habis)
    ubah = {i: (q - s.qty, v - s.nilai) for i, (q, v) in akhir.items() for s in (k["saldo"].get(i) or inv.Saldo(),) if (q, v) != (s.qty, s.nilai)}
    hasil = {"document_id": None, "document_no": None, "items": len(ubah), "created": n["new"], "updated": n["update"], "unchanged": n["same"], "kept": n["keep"], "codes": n["codes"], "zeroed": len(habis),
             "empty": sum(1 for b in daftar if b["pakai"]["qty"] is None or b["pakai"]["value"] is None), "warehouse": wh.name, "as_of": p.as_of}
    if not ubah:
        if n["new"] or n["update"]:
            return hasil
        raise _Gagal("The stock in the app is already the same as this list, or more complete.", kode="NOTHING_TO_SAVE", status_code=409)
    jenis = "adjustment" if k["ada_kartu"] else "opening"
    waktu = inv._sekarang()
    d = inv.DOC(client_id=kid, doc_no=inv._nomor_dok(session, kid, jenis, p.as_of), doc_type=jenis, doc_date=p.as_of, warehouse_id=wh.id, reason="system_correction" if jenis == "adjustment" else None,
                source_ref=p.file_name[:100], notes=CATATAN, post_journal=False, status="posted", created_by=user.get("id"), created_by_name=inv._nama(user),
                posted_at=waktu, posted_by=user.get("id"), posted_by_name=inv._nama(user))
    session.add(d)
    session.flush()
    tq = tv = NOL
    for n, (i, (dq, dv)) in enumerate(sorted(ubah.items(), key=lambda x: x[0]), 1):
        harga = inv._uang(abs(dv / dq)) if dq else NOL
        baris = None
        if dq:
            baris = inv.DL(document_id=d.id, line_no=n, item_id=i, quantity=dq, unit_cost=harga, amount=abs(dv))
            session.add(baris)
            session.flush()
        session.add(inv.MV(client_id=kid, item_id=i, warehouse_id=wh.id, movement_date=p.as_of, movement_type=jenis, document_id=d.id, document_line_id=baris.id if baris is not None else None,
                           reference_no=d.doc_no, source_ref=p.file_name[:100], qty_in=max(dq, NOL), qty_out=max(-dq, NOL), value_in=max(dv, NOL), value_out=max(-dv, NOL), unit_cost=harga, created_by=user.get("id")))
        tq += abs(dq)
        tv += dv
    d.total_qty, d.total_value = tq, tv
    session.flush()
    return {**hasil, "document_id": d.id, "document_no": d.doc_no}


@router.post("", summary="Simpan daftar stok tanpa jurnal (Manager+)")
def simpan_daftar(payload: SimpanStok, u: Dict[str, Any] = Depends(_require_level_v1(inv.LEVEL_POST))):
    kid = str(payload.client_id)

    def aksi(session):
        bc._wajib_klien(kid)
        inv._kunci_klien(session, kid)
        return simpan(session, kid, payload, u)
    return inv._respon(aksi, "Stock list saved.")


@router.get("", summary="Riwayat upload daftar stok")
def riwayat(client_id: UUID = Query(...), _u: Dict[str, Any] = Depends(get_current_user_v1)):
    kid, D = str(client_id), inv.DOC
    return inv._respon(lambda s: [
        {"id": d.id, "document_no": d.doc_no, "file_name": d.source_ref, "as_of": d.doc_date, "value": bc._f(d.total_value), "created_at": d.created_at, "created_by_name": d.created_by_name}
        for d in s.query(D).filter(D.client_id == kid, D.deleted_at.is_(None), D.status == "posted", D.notes == CATATAN).order_by(D.doc_date.desc(), D.created_at.desc()).limit(20).all()])
