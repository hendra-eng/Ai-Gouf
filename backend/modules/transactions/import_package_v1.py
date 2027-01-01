"""Import Center: satu file berisi semua transaksi, dibagi ke modulnya masing-masing.

Alur: inspect (baca file, usulkan tujuan tiap sheet) -> stage (validasi, belum ada transaksi) -> commit (draft di Sales,
Purchase, Cash & Bank, Journal Entry, Other). Setiap modul di dalam file tetap satu ImportBatch, jadi jejak asal data,
Workbench, Evidence, dan Task Hub bekerja seperti impor biasa. Tidak ada yang di-approve atau di-posting di sini.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import BytesIO,StringIO
from uuid import UUID
from urllib.parse import quote
import csv,json,logging,re
from difflib import SequenceMatcher
from types import SimpleNamespace
from fastapi import APIRouter,Depends,File,Form,HTTPException,Query,UploadFile
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel,Field
from sqlalchemy import or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import defer
import db_client as db
from ..api_response import sukses
from ..assets_and_equity import other_transactions_v1 as other
from ..finance import receivables_ar_v1 as ar
from ..management.clients_v1 import _require_level_v1
from . import bank_cash_willi as bc
from . import duplicate_guard as ganda
from . import import_center_native as native
from . import import_center_policy as p
from . import import_formats as fmt
from . import import_package_policy as k
from .advanced_v1 import utcnow
from .import_center_models import ImportBatch as B, ImportPackage as P, ImportTarget as Target
from .import_center_v1 import CancelIn,RevisionIn,create_drafts,edit_access,err,safe_filename,scope

router=APIRouter(prefix="/api/v1/transactions/advanced/import-center/packages",tags=["transaction-import-package"])
logger=logging.getLogger(__name__)
ZERO=Decimal(0)
BANK=fmt.BANK
MODUL=(*k.MODULES,BANK)
LABEL={**k.MODULE_LABEL,BANK:"Cash & Bank source data"}
MODEL={"sales":db.SalesInvoice,"purchase":db.PurchaseTransaction,"bank-cash":db.BankCashTransaction,"journal-entry":db.JournalEntryDraft,"other":db.OtherTransaction}

# ---------------------------------------------------------------- baca file
def _bytes(file):
    try:raw=file.file.read(k.MAX_BYTES+1)
    finally:file.file.close()
    if not raw or len(raw)>k.MAX_BYTES:err("Choose a file up to 20 MB.")
    return raw
def _baca(raw,filename,cid,segar=False):
    """Semua cara membaca file ini (lihat import_formats), yang paling cocok lebih dulu."""
    try:return fmt.baca(raw,filename,cid,segar)
    except fmt.SedangDibaca:raise HTTPException(503,"READING")
    except (ValueError,TypeError) as e:err(str(e))
def _bagian(b):
    return dict(id=b["id"],sheet=b["sheet"],split=b["split"],module=b["module"],reason=b["reason"],header_row=b["header_row"],headers=b["headers"],
                row_count=len(b["rows"]),kind="statement" if b["module"]==BANK else "entries" if b.get("entries") else "table",note=b.get("note"),bank_account=b.get("bank_account"),sample=[dict(row=r["row"],cells=r["cells"]) for r in b["rows"][:5]],
                remembered=b.get("remembered",False),mappings={**{m:_tampak(b["mapping"]) if m==b["module"] else k.cocokkan(m,b["headers"],b["kosong"]) for m in k.MODULES},**({b["module"]:_tampak(b["mapping"])} if b["module"] in k.MODULES else {})} if b["rows"] and b["module"]!=BANK else {})
def _tampak(m):return {f:h for f,h in m.items() if not f.startswith("reader_")}
def _bawaan(s,cid):
    """Isian untuk kolom yang tidak ada di file: akun Account Mapping, termin master customer, cabang satu-satunya."""
    akun={a:v["account_code"] for a,v in db.akun_mapping_setting(cid,session=s).items()}
    # Account Mapping belum diatur: pakai akunnya hanya bila perusahaan memang cuma punya satu.
    coa=s.query(db.ManagementClientCoa).filter_by(client_id=cid,deleted_at=None,is_active=True).all()
    for kunci,cocok in {"account_receivable":lambda a:native.standard(a)=="std_asset_current_receivable_trade","account_payable":lambda a:native.standard(a)=="std_liability_current_payable_trade",
                        "sales_revenue":lambda a:native.clas(a)=="REVENUE","sales_tax_payable":lambda a:_pajak(a,"ar"),"purchase_tax_receivable":lambda a:_pajak(a,"ap")}.items():
        if kunci not in akun:
            satu=[a.acc_no for a in coa if a.acc_no and cocok(a)]
            if len(satu)==1:akun[kunci]=satu[0]
    cu={}
    for c in s.query(db.ArCustomer).filter_by(client_id=cid,deleted_at=None).all():
        for x in (c.name,c.code):cu[" ".join((x or "").casefold().split())]=dict(terms=c.payment_terms)
    SI=db.SalesInvoice
    cabang=[x[0] for x in s.query(SI.cabang).filter(SI.management_client_id==cid,SI.deleted_at.is_(None),SI.cabang.isnot(None),SI.cabang!="").distinct().limit(2).all()]
    return dict(accounts=akun,customers=cu,branch=cabang[0] if len(cabang)==1 else None)

# ---------------------------------------------------------------- jurnal -> halaman yang sesuai
def _pajak(a,sisi):
    kode=native.standard(a)
    return native.clas(a)==("LIABILITY" if sisi=="ar" else "ASSET") and ("vat" in kode or "ppn" in (a.account_name or "").casefold())
def _usul(ctx,g):
    """[(modul, baris-baris)] atau alasan jurnal tetap di Journal Entry. Kosong = memang jurnal biasa."""
    b=[(ctx.account(r["values"]["account"]),r["values"],Decimal(r["values"]["debit"])-Decimal(r["values"]["credit"])) for r in g["rows"]]
    v=b[0][1];umum=dict(reference=v["reference"],date=v["date"])
    kas=[x for x in b if bc._jenis_kas(x[0])]
    if kas:
        if len(b)==2 and len(kas)==1:
            lain=next(x for x in b if x is not kas[0])
            if native.clas(lain[0]) in native.EXPENSE|native.INCOME:
                return [("bank-cash",[{**umum,**{d:lain[1].get(d) or kas[0][1].get(d) or "" for d in p.DIMENSIONS},"description":lain[1]["description"],"direction":"receipt" if kas[0][2]>0 else "payment",
                         "bank_account":kas[0][0].acc_no,"offset_account":lain[0].acc_no,"amount":str(abs(kas[0][2])),"counterparty":v.get("party","")}])],None
        return [],None
    for modul,sisi,kode,kelas,tanda in (("sales","ar","std_asset_current_receivable_trade",native.INCOME,1),("purchase","ap","std_liability_current_payable_trade",native.EXPENSE|{"ASSET"},-1)):
        utama=[x for x in b if native.standard(x[0])==kode]
        if len(utama)!=1 or utama[0][2]*tanda<=0:continue
        sisa=[x for x in b if x is not utama[0]]
        pajak=[x for x in sisa if _pajak(x[0],sisi)]
        isi=[x for x in sisa if x not in pajak]
        if len(pajak)>1 or not isi or any(native.clas(x[0]) not in kelas or x[2]*tanda>=0 for x in isi):continue
        if modul=="sales" and len({x[0].id for x in isi})>1:continue
        if not v.get("party"):return [],f"Looks like a {k.MODULE_LABEL[modul]} transaction, but the {'customer' if modul=='sales' else 'vendor'} name is empty."
        hasil=[]
        for kode_pajak in (("ppn_11","ppn_12") if pajak else ("non_ppn",)):
            baris=[]
            for a,r,n in isi:
                x=dict(umum,amount=str(abs(n)),tax_code=kode_pajak,tax_inclusive="no",tax_account=pajak[0][0].acc_no if pajak else "",due_date="",description=r["description"])
                if modul=="sales":x.update(customer_code="",customer_name=v["party"],branch=r.get("branch") or ctx.bawaan["branch"] or "Head Office",payment_terms="30 days",product=r["description"][:255] or "Sales",ar_account=utama[0][0].acc_no,revenue_account=a.acc_no)
                else:x.update(vendor=v["party"],invoice_number=v.get("invoice_number") or v["reference"],ap_account=utama[0][0].acc_no,expense_account=a.acc_no,**{d:v.get(d) or "" for d in p.DIMENSIONS})
                baris.append(x)
            hasil.append((modul,baris))
        return hasil,None
    return [],None
def _saldo(pasangan):
    t=defaultdict(lambda:ZERO)
    for ident,n in pasangan:t[ident]+=n
    return {a:n for a,n in t.items() if n}
def arahkan(ctx,g,ada):
    """(modul, dokumen). Jurnal hanya dipindah bila transaksi modul itu menghasilkan debit/kredit per akun yang PERSIS sama."""
    if g["errors"] or g["key"] in ada:return "journal-entry",g
    try:
        calon,alasan=_usul(ctx,g)
        if alasan:g["notes"].append(alasan+" Kept in Journal Entry.")
        if not calon:return "journal-entry",g
        asli=_saldo((str(ctx.account(r["values"]["account"]).id),Decimal(r["values"]["debit"])-Decimal(r["values"]["credit"])) for r in g["rows"])
    except (native.ValidationError,bc._Gagal):return "journal-entry",g
    for modul,baris in calon:
        # nomor baris sumber: baris item memakai barisnya sendiri; semua baris jurnal tetap tercatat di journal_rows
        baru=dict(key=g["key"],reference=g["reference"],entries=bool(g.get("entries")),errors=[],warnings=[],notes=[*g["notes"],"Sorted from the journal list."],journal_rows=[r["row"] for r in g["rows"]],
                  rows=[dict(row=g["rows"][min(i,len(g["rows"])-1)]["row"],values=x) for i,x in enumerate(baris)])
        try:hasil,rencana=ctx.prepare(modul,baru)
        except (native.ValidationError,ValueError,bc._Gagal) as e:
            if "already" in str(getattr(e,"pesan",None) or e):return modul,baru  # sudah pernah masuk ke modul ini: jangan dibuat lagi sebagai jurnal
            continue
        if _saldo((x["account_id"],Decimal(x["debit"])-Decimal(x["credit"])) for x in hasil["lines"])==asli:
            ctx.memo[id(baru)]=(hasil,rencana);return modul,baru
    return "journal-entry",g

# ---------------------------------------------------------------- validasi
def validasi(s,cid,isi,user,ctx=None):
    """isi=[(module, groups)] -> [(ctx, hasil, rencana)] dengan satu konteks, supaya dobel antar sheet ketahuan."""
    ctx=ctx or Konteks(s,cid,user,flexible=True);seen=({},set());out=[]
    for module,groups in isi:
        _,hasil,rencana=native.validate(s,cid,module,groups,user,ctx,seen)
        for g,r in zip(groups,hasil):
            if module==BANK:continue
            if g.get("journal_rows"):r["row_numbers"]=g["journal_rows"]
            for a in ("errors","warnings"):r[a]=[k.pesan(e) for e in r[a]]
            if g.get("notes"):r["details"]={**r["details"],"notes":g["notes"]}
        out.append((ctx,hasil,rencana))
    return out
def sudah_ada(r):return bool(r["errors"]) and all("already" in e for e in r["errors"])
def ringkas(batches):
    """Ringkasan per modul; disimpan di paket supaya daftar riwayat tidak perlu membuka isi tiap dokumen."""
    out={}
    for b in batches:
        m=out.setdefault(b.module,dict(module=b.module,documents=0,ready=0,warning=0,blocked=0,existing=0,amount=ZERO,created=0));dibuat={m_["reference"].casefold() for m_ in b.manifest or []}
        for r in b.preview:
            m["documents"]+=1
            if r["errors"]:m["existing" if sudah_ada(r) else "blocked"]+=1
            else:
                m["ready"]+=1;m["warning"]+=bool(r["warnings"])
                if not b.manifest or r["reference"].casefold() in dibuat:m["amount"]+=Decimal(r["debit"])
        m["created"]+=len(b.manifest or [])
    return [dict(out[m],amount=str(out[m]["amount"])) for m in MODUL if m in out]

# ---------------------------------------------------------------- tampilan
def _kepala(x,modules):
    return dict(id=x.id,filename=x.filename,status=x.status,revision=x.revision,created_by=x.created_by,created_by_name=x.created_by_name,created_at=x.created_at,
                committed_at=x.committed_at,cancel_reason=x.cancel_reason,modules=modules)
def _pihak(module,v):return v.get({"sales":"customer_name","purchase":"vendor","journal-entry":"party"}.get(module,"counterparty")) or v.get("customer_code") or ""
def tampil(x,batches):
    dok=[]
    for b in batches:
        nomor={m["reference"].casefold():m for m in b.manifest or []}
        for g,r in zip(b.groups,b.preview):
            v=g["rows"][0]["values"];m=nomor.get((r["reference"] or "").casefold()) if not r["errors"] else None
            dok.append(dict(batch_id=b.id,key=r["key"],module=b.module,sheet=b.sheet,reference=r["reference"],date=v.get("date"),party=(r["details"] or {}).get("customer") or _pihak(b.module,v),
              description=v.get("description") or v.get("product") or "",amount=r["debit"],rows=r["row_numbers"],entries=bool(g.get("entries")),errors=r["errors"],warnings=r["warnings"],sorted_from_journal=bool(g.get("journal_rows")),version_of=(r["details"] or {}).get("version_of"),
              state="existing" if sudah_ada(r) else "blocked" if r["errors"] else "created" if m else "left_out" if b.status!="staged" and x.status=="committed" else "warning" if r["warnings"] else "ready",id=m["id"] if m else None,number=m["number"] if m else None))
    lewat=x.skipped if isinstance(x,P) else [];opsi=x.options if isinstance(x,P) else {}
    return dict(unmatched=opsi.get("unmatched") or [],matched=opsi.get("matched") or [],period=opsi.get("period"),**_kepala(x,ringkas(batches)),digest=p.digest([b.preview_digest for b in batches]),skipped=lewat,documents=dok)
def muat(s,cid,ident,lock=False,ikuti=True):
    """Paket, atau impor lama per modul yang ditampilkan sebagai paket berisi satu modul."""
    q=s.query(P).options(defer(P.source_file)).filter_by(id=str(ident),client_id=cid)
    x=(q.with_for_update() if lock else q).one_or_none()
    qb=s.query(B).options(defer(B.source_file)).filter_by(client_id=cid)
    if x and ikuti and x.status=="cancelled" and (x.cancel_reason or "").startswith(DIGANTI):return muat(s,cid,x.cancel_reason[len(DIGANTI):],lock)
    if not x:
        b=qb.filter_by(id=str(ident)).one_or_none()
        if not b:err("Import not found.",404)
        if b.package_id:return muat(s,cid,b.package_id,lock)
        if lock:b=qb.filter_by(id=str(ident)).with_for_update().one()
        return b,[b]
    qb=qb.filter_by(package_id=x.id).order_by(B.id)
    return x,sorted((qb.with_for_update() if lock else qb).all(),key=lambda b:(MODUL.index(b.module),b.sheet or "",str(b.id)))

def _ingat(s,cid,bagian):
    """Pakai lagi tujuan & kolom yang dipilih pengguna untuk susunan kolom yang sama pada file sebelumnya."""
    dulu={}
    for (o,) in s.query(P.options).filter(P.client_id==cid).order_by(P.created_at.desc()).limit(40).all():
        for x in o.get("sections") or []:
            if x.get("changed"):dulu.setdefault((x.get("sig"),x["id"].rpartition("|")[2].partition(":")[2]),x)
    for b in bagian:
        x=dulu.get((b["sig"],b["id"].rpartition("|")[2].partition(":")[2])) if b["rows"] else None
        if x and x["module"] in k.MODULES and b["module"]!=BANK and {v for v in x["mapping"].values() if not v.startswith("=")}<=set(b["headers"]) and not k.kolom_kurang(x["module"],x["mapping"]):
            b["remembered"]=(b["module"],b["mapping"])!=(x["module"],x["mapping"])
            if b["remembered"]:b["module"],b["mapping"]=x["module"],x["mapping"]

# ---------------------------------------------------------------- endpoint
@router.post("/inspect")
def inspect(management_client_id:UUID=Form(...),file:UploadFile=File(...),user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3);filename=safe_filename(file.filename);raw=_bytes(file)
    bacaan=_baca(raw,filename,cid)
    with db.SessionLocal() as s:
        kas=[dict(acc_no=a.acc_no,name=a.account_name) for a in s.query(db.ManagementClientCoa).filter_by(client_id=cid,deleted_at=None,is_active=True).order_by(db.ManagementClientCoa.acc_no).all() if a.acc_no and bc._jenis_kas(a)]
        for r in bacaan:
            _ingat(s,cid,r["sections"])
            for b in r["sections"]:
                if b["module"]==BANK and not b.get("bank_account"):b["bank_account"]=_akun_bank(s,cid,b["statement"],kas)
    return sukses(data=dict(filename=filename,file_sha256=sha256(raw).hexdigest(),cash_accounts=kas,
        readings=[dict(id=r["id"],label=r["label"],note=r["note"],period=fmt.jangkauan(r),sections=[_bagian(b) for b in r["sections"]]) for r in bacaan],
        fields={m:dict(required=list(w),optional=list(t)) for m,(w,t) in k.FIELDS.items()}))
def _akun_bank(s,cid,h,kas):
    """Akun kas/bank untuk rekening koran: mapping bank yang tersimpan, lalu satu-satunya akun kas perusahaan."""
    m,_=bc._cari_mapping_bank(s,cid,h)
    if m is not None:
        a=s.query(db.ManagementClientCoa.acc_no).filter_by(id=str(m.bank_coa_id)).scalar()
        if a:return a
    return kas[0]["acc_no"] if len(kas)==1 else None

def _susun(s,cid,user,raw,filename,pilih,sort_journals,package_id=None,periode=None):
    """Baca ulang file -> dokumen per modul -> paket tersimpan. Dipakai saat unggah, Check again, dan setelah akun dicocokkan."""
    bagian={b["id"]:b for r in _baca(raw,filename,cid) for b in r["sections"]}
    try:
        isi_pilih=[(bagian[x["id"]],x["module"],x["mapping"]) for x in pilih]
        if any(m not in MODUL or not b["rows"] or (m==BANK)!=(b["module"]==BANK) for b,m,_ in isi_pilih) or len({b["id"].partition("|")[0] for b,_,_ in isi_pilih})>1:raise ValueError
    except (ValueError,TypeError,KeyError):err("The sheet selection is no longer valid. Choose the file again.")
    if not isi_pilih:err("Choose at least one sheet to import.")
    if len({b["id"] for b,_,_ in isi_pilih})!=len(isi_pilih):err("A sheet was selected twice.")
    if sum(len(b["rows"]) for b,_,_ in isi_pilih)>k.MAX_ROWS:err(f"The selected sheets have more than {k.MAX_ROWS:,} rows. Split the file by month.")
    dipakai={b["id"] for b,_,_ in isi_pilih}
    lewat=[dict(sheet=b["sheet"],split=b["split"],reason=b["reason"] or "Left out by the user.",rows=[]) for b in bagian.values() if b["id"] not in dipakai and b["id"].partition("|")[0]==next(iter(dipakai)).partition("|")[0]]
    ctx=Konteks(s,cid,user,flexible=True);ctx.bawaan=_bawaan(s,cid);isi=[];muncul={};akun={}
    nomor_je={x[0].strip().casefold() for x in s.query(db.JournalEntryDraft.je_number).filter_by(management_client_id=cid).all() if x[0]}
    for b,m,peta in isi_pilih:
        if m==BANK:
            isi.append((b,BANK,peta,[_dokumen_bank(b,peta,raw)]));continue
        # Kolom bantu pembaca (masalah & catatan per dokumen) tidak ikut ditampilkan sebagai pilihan kolom.
        peta_baca={**peta,**{f:h for f,h in b["mapping"].items() if f.startswith("reader_")}}
        try:groups,baris_lewat=k.susun_dokumen(m,b,peta_baca,{**ctx.bawaan,"tanpa_pajak":bool(b.get("entries"))})
        except (ValueError,TypeError) as e:err(str(e))
        if baris_lewat:lewat.append(dict(sheet=b["sheet"],split=b["split"],reason="Titles, totals or empty lines.",rows=baris_lewat))
        tujuan=defaultdict(list)
        if b.get("report"):
            for g in groups:g["warnings"].append("These are balances from a report. If the transactions are already in the app, importing them counts everything twice.")
        if periode:
            luar=[g for g in groups if k.TANGGAL.fullmatch(d:=g["rows"][0]["values"].get("date","")) and not (periode[0] or d)<=d<=(periode[1] or d)]
            if luar:
                lewat.append(dict(sheet=b["sheet"],split=b["split"],reason=f"{len(luar):,} documents outside the period you chose.",rows=[]))
                buang={id(g) for g in luar};groups=[g for g in groups if id(g) not in buang]
        for g in groups:
            if b.get("entries"):g["entries"]=True
            _catat_akun(ctx,m,g,akun)
            if m=="journal-entry" and sort_journals:mm,gg=arahkan(ctx,g,nomor_je)
            elif m=="bank-cash":mm,gg=_kas_ke_jurnal(ctx,g)
            else:mm,gg=m,g
            kunci=(mm,gg["key"])
            if kunci in muncul and not gg["key"].startswith("@missing"):gg["errors"].append(f"This document number is also on sheet {muncul[kunci]}.")
            muncul.setdefault(kunci,b["sheet"])
            tujuan[mm].append(gg)
        isi+=[(b,mm,peta,tujuan[mm]) for mm in k.MODULES if tujuan[mm]]
    if not isi:err("No transactions were found on the selected sheets"+(" in the period you chose." if periode else "."))
    if sum(len(g) for *_,g in isi)>k.MAX_DOCS:err(f"The file has more than {k.MAX_DOCS:,} documents. Choose a shorter period.")
    _tandai_pernah_masuk(s,cid,isi)
    tanggal=sorted(v for *_,gs in isi for g in gs for v in ([g["info"]["start"],g["info"]["end"]] if "info" in g else [g["rows"][0]["values"].get("date","")]) if k.TANGGAL.fullmatch(v))
    opsi=dict(sort_journals=sort_journals,date_range=list(periode) if periode else None,sections=[dict(id=b["id"],module=m,mapping=peta,sig=b["sig"],changed=bool(b.get("remembered")) or m!=b["module"] or m!=BANK and peta!=_tampak(b["mapping"])) for b,m,peta in isi_pilih],
              period=[tanggal[0],tanggal[-1]] if tanggal else None,**_ringkas_akun(ctx,akun))
    sha=sha256(raw).hexdigest()
    x=P(**({"id":str(package_id)} if package_id else {}),client_id=cid,filename=filename,file_sha256=sha,source_file=raw,options=opsi,skipped=lewat,summary=[],status="staged",created_by=user["id"],created_by_name=native.user_name(user),revision=1)
    s.add(x);s.flush()
    batches=[]
    for (b,m,peta,groups),(_,hasil,_r) in zip(isi,validasi(s,cid,[(m,g) for _,m,_,g in isi],user,ctx)):
        # Digest ditambah id paket: file yang diperbaiki sebagian boleh diunggah lagi, dokumen dobel dicegah oleh nomornya.
        canonical=p.digest([x.id,b["id"],p.canonical_digest(m,groups)])
        batches.append(B(client_id=cid,package_id=x.id,module=m,filename=filename,sheet=b["sheet"][:255],file_sha256=sha,source_file=b"",mapping=peta,groups=groups,canonical_digest=canonical,
            preview=hasil,preview_digest=p.preview_digest(canonical,hasil),status="staged",created_by=user["id"],created_by_name=native.user_name(user),revision=1))
    s.add_all(batches);x.summary=ringkas(batches);s.flush()
    return x
def _dokumen_bank(b,peta,raw):
    h=b["statement"];v=h.validasi;awal,akhir=fmt.jangkauan(dict(sections=[b])) or ("","")
    teks=lambda x:None if x is None else str(x)
    return dict(key=f"{b['sheet']} {awal}".casefold(),reference=f"{b['sheet']} {awal[:7]}".strip()[:100],errors=[],warnings=[p_ for p_ in h.peringatan if p_][:5],notes=[],
        info=dict(bank_account=str(peta.get("bank_account") or ""),bank=h.bank,account_number=h.no_rekening,file_type=h.file_type,method=h.metode,status=v.get("status"),opening=teks(v.get("opening_balance")),closing=teks(v.get("closing_balance")),
                  start=str(h.periode[0] or awal),end=str(h.periode[1] or akhir),hash=sha256(raw).hexdigest()),
        rows=[dict(row=n,values=dict(date=str(x.tanggal),description=(x.keterangan or "").strip(),debit=str(x.debit),credit=str(x.credit),balance=teks(x.saldo),confidence=x.confidence,notes=list(x.catatan),page=x.halaman)) for n,x in enumerate((x for x in h.baris if x.tanggal and (x.debit or x.credit)),1)])
class Konteks(native.NativeContext):
    """Hasil hitung jurnal yang sudah diuji saat pemilahan dipakai lagi oleh validasi (dokumennya objek yang sama)."""
    def __init__(self,*a,**kw):super().__init__(*a,**kw);self.memo={}
    def prepare(self,module,g):
        if id(g) in self.memo:return self.memo.pop(id(g))
        return self.rekening(g) if module==BANK else super().prepare(module,g)
    def rekening(self,g):
        """Rekening koran masuk ke Cash & Bank > Source Data (belum berupa jurnal), sama seperti unggah langsung di sana."""
        i=g["info"];s,cid=self.s,self.cid
        if not i["bank_account"]:native.fail("Choose the cash or bank account of this statement.")
        akun=self.account(i["bank_account"])
        if not bc._jenis_kas(akun):native.fail(f"Account {akun.acc_no} is not a cash or bank account.")
        if s.query(bc.ST.id).filter(bc.ST.client_id==cid,bc.ST.bank_coa_id==akun.id,bc.ST.file_hash==i["hash"],bc.ST.deleted_at.is_(None)).first():native.fail("This statement is already in Cash & Bank source data.")
        baris=[]
        for r in g["rows"]:
            v=r["values"];d,c=Decimal(v["debit"]),Decimal(v["credit"])
            for a,b in ([(d,ZERO),(ZERO,c)] if d>0 and c>0 else [(d,c)]):
                baris.append(dict(tanggal=date.fromisoformat(v["date"]),keterangan=v["description"] or None,debit=a,credit=b,saldo=None if v["balance"] is None else Decimal(v["balance"]),halaman=v["page"],confidence=v["confidence"],catatan=v["notes"]))
        baris.sort(key=lambda r:r["tanggal"]);ke=defaultdict(int)
        for r in baris:
            kunci=(r["tanggal"],bc._norm(r["keterangan"]),r["debit"],r["credit"]);ke[kunci]+=1;r["hash"]=bc._hash_baris(str(akun.id),r,ke[kunci])
        ada=set()
        for n in range(0,len(baris),1000):ada|={h for (h,) in s.query(bc.MU.row_hash).filter(bc.MU.client_id==cid,bc.MU.bank_coa_id==akun.id,bc.MU.deleted_at.is_(None),bc.MU.row_hash.in_([r["hash"] for r in baris[n:n+1000]])).all()}
        baru=[r for r in baris if r["hash"] not in ada]
        if not baru:native.fail("Every line of this statement is already in Cash & Bank source data.")
        keluar,masuk=sum((r["debit"] for r in baru),ZERO),sum((r["credit"] for r in baru),ZERO)
        warnings=list(g["warnings"])
        if ada:warnings.append(f"{len(baris)-len(baru):,} lines are already in the app and will be skipped.")
        if i["status"]!="verified":warnings.append("The running balance could not be fully checked. Compare the total with the statement.")
        rendah=sum(r["confidence"]=="low" for r in baru)
        if rendah:warnings.append(f"{rendah:,} lines need a manual check in Source Data.")
        hasil=dict(key=g["key"],reference=g["reference"],row_numbers=[],errors=[],warnings=warnings,debit=str(keluar+masuk),credit=str(keluar+masuk),lines=[],
            details=dict(bank_account=f"{akun.acc_no} {akun.account_name}",lines=len(baru),money_in=str(masuk),money_out=str(keluar),opening=i["opening"],closing=i["closing"]))
        return hasil,dict(module=BANK,akun=akun,baris=baru,dobel=len(baris)-len(baru),info=i,reference=g["reference"],masuk=masuk,keluar=keluar,warnings=warnings)
    def create(self,plan,batch_id):
        if plan["module"]!=BANK:return super().create(plan,batch_id)
        s,cid,user,i,akun=self.s,self.cid,self.user,plan["info"],plan["akun"]
        saldo=None if i["opening"] is None else Decimal(i["opening"])
        st=bc.ST(client_id=cid,bank_coa_id=akun.id,file_name=self.filename[:255],file_hash=i["hash"],period_start=date.fromisoformat(i["start"][:10]),period_end=date.fromisoformat(i["end"][:10]),opening_balance=saldo,
            closing_balance=None if i["closing"] is None else Decimal(i["closing"]),total_debit=plan["keluar"],total_credit=plan["masuk"],line_count=len(plan["baris"]),duplicate_count=plan["dobel"],warnings=plan["warnings"] or None,
            file_type=i["file_type"],extraction_method=i["method"],validation=dict(status=i["status"],bank_name=i["bank"],account_number=i["account_number"],import_batch=str(batch_id)),created_by=user["id"],created_by_name=native.user_name(user))
        s.add(st);s.flush()
        for n,r in enumerate(plan["baris"],1):
            # Saldo berjalan dari saldo awal hanya benar bila tidak ada baris yang dilewati.
            if saldo is not None and not plan["dobel"]:saldo+=r["credit"]-r["debit"];hitung=saldo
            else:hitung=r["saldo"]
            s.add(bc.MU(client_id=cid,statement_id=st.id,bank_coa_id=akun.id,line_no=n,mutation_date=r["tanggal"],description=r["keterangan"],debit=r["debit"],credit=r["credit"],balance_after=hitung,row_hash=r["hash"],status="unmatched",confidence=r["confidence"],confidence_notes=r["catatan"] or None,page_no=r["halaman"]))
        ns=SimpleNamespace(no_rekening=i["account_number"],bank=i["bank"],teks_judul="",template=None)
        if bc._cari_mapping_bank(s,cid,ns)[0] is None:bc._catat_mapping(s,cid,str(akun.id),ns,None,None,user)
        s.flush()
        return dict(module=BANK,id=str(st.id),number=plan["reference"],reference=plan["reference"],status="unmatched")
def _kas_ke_jurnal(ctx,g):
    """Cash & Bank hanya menerima akun lawan pendapatan / beban. Pelunasan, prive, transfer antar rekening, dsb. menjadi jurnal."""
    if g["errors"]:return "bank-cash",g
    v=g["rows"][0]["values"]
    try:bank,lawan=ctx.account(v["bank_account"]),ctx.account(v["offset_account"])
    except native.ValidationError:return "bank-cash",g
    if not bc._jenis_kas(bank) or bank.id==lawan.id or native.clas(lawan) in native.EXPENSE|native.INCOME:return "bank-cash",g
    masuk=v["direction"]=="receipt";n=v["amount"]
    baris=[dict(reference=v["reference"],date=v["date"],description=v["description"],account=a.acc_no,debit=n if d else "0.00",credit="0.00" if d else n,party=v.get("counterparty",""),invoice_number="",account_name="",**{x:v.get(x,"") for x in p.DIMENSIONS})
           for a,d in ((bank,masuk),(lawan,not masuk))]
    return "journal-entry",dict(key=g["key"],reference=g["reference"],errors=[],warnings=list(g["warnings"]),notes=[*g["notes"],f"Account {lawan.acc_no} is not income or expense, so this cash transaction goes to Journal Entry."],
        journal_rows=[g["rows"][0]["row"]],rows=[dict(row=g["rows"][0]["row"],values=x) for x in baris])
KOLOM_AKUN=("account","bank_account","offset_account","expense_account","revenue_account","ar_account","ap_account","tax_account","main_account","extra_account")
def _catat_akun(ctx,module,g,akun):
    for r in g["rows"]:
        v=r["values"]
        for f in KOLOM_AKUN:
            kode=v.get(f)
            if not kode:continue
            x=akun.setdefault(kode.casefold(),dict(code=kode,name="",documents=set(),amount=ZERO))
            x["documents"].add((module,g["key"]));x["name"]=x["name"] or (v.get("account_name") or "" if f=="account" else "")
            try:x["amount"]+=Decimal(v.get("amount") or 0)+Decimal(v.get("debit") or 0)+Decimal(v.get("credit") or 0)
            except ArithmeticError:pass
def _ringkas_akun(ctx,akun):
    """Kode akun file yang belum ada di COA (dengan saran dari nama akunnya) dan yang sudah dicocokkan."""
    aktif=[a for a in ctx.accounts if a.is_active and a.acc_no];belum=[];sudah=[]
    nama=[(a.acc_no,native.norm(a.account_name)) for a in aktif]
    for kode,x in akun.items():
        baris=dict(code=x["code"],name=x["name"],documents=len(x["documents"]),amount=str(x["amount"]))
        try:a=ctx.account(x["code"])
        except native.ValidationError as e:
            if "foreign currency" in str(e):continue
            cari=native.norm(x["name"] or x["code"])
            nilai=sorted(((SequenceMatcher(None,cari,n).ratio(),acc) for acc,n in nama),reverse=True)[:3] if re.search(r"[a-z]{3}",cari) else []
            belum.append({**baris,"suggestions":[acc for r,acc in nilai if r>=0.6],"sure":bool(nilai) and nilai[0][0]>=0.9 and (len(nilai)<2 or nilai[1][0]<0.9)});continue
        if kode in ctx.alias and ctx.alias[kode]==(a.acc_no or "").casefold() and kode!=(a.acc_no or "").casefold():sudah.append({**baris,"acc_no":a.acc_no,"account_name":a.account_name})
    belum.sort(key=lambda x:-x["documents"]);sudah.sort(key=lambda x:x["code"])
    return dict(unmatched=belum,matched=sudah)

@router.post("/stage")
def stage(management_client_id:UUID=Form(...),sections:str=Form(...),expected_file_sha256:str=Form(...),sort_journals:bool=Form(True),date_from:date|None=Form(None),date_to:date|None=Form(None),package_id:UUID|None=Form(None),file:UploadFile=File(...),user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3);filename=safe_filename(file.filename);raw=_bytes(file)
    if sha256(raw).hexdigest()!=expected_file_sha256:err("The file changed after it was read. Choose it again.",409)
    try:
        pilih=json.loads(sections)
        if not isinstance(pilih,list) or any(not isinstance(x,dict) for x in pilih):raise ValueError
    except ValueError:err("The sheet selection is no longer valid. Choose the file again.")
    with db.SessionLocal() as s:
        lama=_sudah(s,cid,package_id)
        if lama:return lama
        x=_susun(s,cid,user,raw,filename,pilih,sort_journals,package_id,(str(date_from or ""),str(date_to or "")) if date_from or date_to else None)
        jumlah=sum(m["documents"] for m in x.summary)
        if jumlah and jumlah==sum(m["existing"] for m in x.summary):  # tidak ada yang baru: file ditolak, tidak dicatat di riwayat
            s.rollback();raise ganda.DataGanda(f"{ganda.PESAN} Every document in this file already exists ({jumlah:,}).")
        ident=x.id;s.commit()
    with db.SessionLocal() as s:return sukses(data=tampil(*muat(s,cid,ident)))
def _sudah(s,cid,package_id):
    """Id dibuat halaman: bila koneksi putus saat file besar diperiksa, permintaan yang sama tidak membuat paket kedua."""
    if package_id and s.query(P.id).filter_by(id=str(package_id)).first():
        if s.query(P.id).filter_by(id=str(package_id),client_id=cid).first():return sukses(data=tampil(*muat(s,cid,package_id)))
        err("Choose the file again.",409)

DIGANTI="Replaced by "
def _ganti(s,cid,user,x,package_id):
    """Periksa ulang dari file aslinya, supaya akun, customer, dan pengaturan yang baru ikut terbaca. Paket lama ditutup."""
    baru=_susun(s,cid,user,x.source_file,x.filename,x.options["sections"],x.options["sort_journals"],package_id,x.options.get("date_range"))
    _,batches=muat(s,cid,x.id,ikuti=False)
    _simpan(x,batches,status="cancelled",cancel_reason=DIGANTI+str(baru.id),cancelled_by=user["id"])
    s.flush();return baru.id
class RecheckIn(RevisionIn):
    package_id:UUID|None=None
class AkunIn(BaseModel):
    code:str=Field(min_length=1,max_length=100)
    acc_no:str=Field(default="",max_length=50)
class CocokIn(RecheckIn):
    accounts:list[AkunIn]=Field(min_length=1,max_length=2000)
@router.post("/{ident}/match-accounts")
def cocokkan_akun(ident:UUID,q:CocokIn,user=Depends(_require_level_v1(3))):
    """Simpan pasangan kode akun file -> COA untuk perusahaan ini, lalu periksa ulang. acc_no kosong = lepas pasangan."""
    cid=scope(user,q.management_client_id,3)
    with db.SessionLocal() as s:
        lama=_sudah(s,cid,q.package_id)
        if lama:return lama
        x,_=muat(s,cid,ident);_siap(x,q,user)
        if not isinstance(x,P) or not x.options.get("sections"):err("Upload the file again to match its accounts.",409)
        aktif={a[0] for a in s.query(db.ManagementClientCoa.acc_no).filter_by(client_id=cid,deleted_at=None,is_active=True).all()}
        salah=[a.acc_no for a in q.accounts if a.acc_no and a.acc_no not in aktif]
        if salah:err(f"Account {salah[0]} is not active in the Chart of Accounts.")
        kenal={a["code"].casefold():a for a in [*x.options.get("unmatched",[]),*x.options.get("matched",[])]}
        if any(a.code.casefold() not in kenal for a in q.accounts):err("One of the accounts is not in this file. Reload the page.",409)
    alias=db.peta_alias_coa(cid)
    pasang=[dict(code=a.code,acc_no=a.acc_no,name=kenal[a.code.casefold()]["name"]) for a in q.accounts if a.acc_no]
    db.simpan_alias_coa(cid,pasang,user["id"])
    for a in q.accounts:
        if not a.acc_no and a.code.casefold() in alias:db.hapus_alias_coa(cid,alias[a.code.casefold()]["id"],deleted_by=user["id"])
    kini={a:v["acc_no"] for a,v in db.peta_alias_coa(cid).items()}
    if any(kini.get(a["code"].casefold())!=a["acc_no"] for a in pasang if a["code"].casefold()!=a["acc_no"].casefold()):err("The account matches could not be saved. Try again.",503)
    return periksa_ulang(ident,q,user)
def _tandai_pernah_masuk(s,cid,isi):
    """Nomor yang pernah diimpor ke modul LAIN dan dokumennya masih ada (mis. dulu tanpa pemilahan jurnal) tidak dibuat dua kali."""
    semua=defaultdict(list)
    for _,m,_,groups in isi:
        for g in groups:semua[g["reference"].casefold()].append((m,g))
    if not semua:return
    ada=defaultdict(list)
    for t in s.query(Target.module,Target.reference,Target.resource_id).join(B,B.id==Target.batch_id).filter(Target.client_id==cid,B.package_id.isnot(None)).all():
        if t.reference.casefold() in semua:ada[t.module].append(t)
    for m,ts in ada.items():
        if m not in MODEL:continue
        Q=MODEL[m];ids=[t.resource_id for t in ts]
        hidup={str(i[0]) for i in s.query(Q.id).filter(Q.id.in_(ids),Q.deleted_at.is_(None)).all()}
        for t in ts:
            for tujuan,g in semua[t.reference.casefold()]:
                if str(t.resource_id) in hidup and tujuan!=m and {tujuan,m}<={"journal-entry","sales","purchase","bank-cash"} and (tujuan=="journal-entry" or m=="journal-entry"):
                    g["errors"].append(f"This document was already imported to {LABEL[m]}.")

@router.get("")
def daftar(management_client_id:UUID,page:int=Query(1,ge=1,le=1000),user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3);n=page*10
    with db.SessionLocal() as s:
        qp=s.query(P).options(defer(P.source_file),defer(P.skipped),defer(P.options)).filter(P.client_id==cid,or_(P.cancel_reason.is_(None),~P.cancel_reason.startswith(DIGANTI)))
        qb=s.query(B).options(defer(B.source_file),defer(B.groups)).filter_by(client_id=cid,package_id=None)
        total=qp.count()+qb.count()
        semua=[*qp.order_by(P.created_at.desc()).limit(n).all(),*qb.order_by(B.created_at.desc()).limit(n).all()]
        semua.sort(key=lambda x:x.created_at,reverse=True)
        return sukses(data=dict(total=total,rows=[_kepala(x,x.summary if isinstance(x,P) else ringkas([x])) for x in semua[n-10:n]]))

@router.get("/template")
def template(management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    w=Workbook();r=w.active;r.title="Read me"
    r.append(["Sheet","Column","Required","What to fill in"])
    ket={"reference":"Document number. Repeat it on every line of the same document.","date":"Transaction date, for example 31/01/2026.","amount":"Amount in Rupiah, before VAT unless Tax Inclusive is yes.",
      "customer_name":"Customer name. New names are added to the customer list.","customer_code":"Optional when the name is filled in.","vendor":"Vendor name.","invoice_number":"Invoice number from the vendor. Empty = same as Reference.",
      "tax_code":"non_ppn, ppn_11 or ppn_12. Empty = no VAT.","tax_inclusive":"yes or no. Empty = no.","direction":"receipt (money in) or payment (money out).","amount_in":"Use In and Out columns instead of Direction and Amount if you prefer.",
      "amount_out":"See Amount In.","bank_account":"Cash or bank account code.","offset_account":"Income or expense account code.","account":"Account code. See the Accounts sheet.","debit":"Fill in debit or credit, not both.","credit":"Fill in debit or credit, not both.",
      "account_name":"Account name in the file. Used to suggest a match when the code is unknown.","party":"Customer or vendor name. With it, sales and purchase journals go straight to those pages.","type_key":"See the Other Types sheet.","subtype":"See the Other Types sheet.","payment_terms":"Empty = taken from the customer.",
      "ar_account":"Empty = the account in Settings > Account Mapping.","revenue_account":"Empty = the account in Settings > Account Mapping.","ap_account":"Empty = the account in Settings > Account Mapping.","expense_account":"Empty = the account in Settings > Account Mapping.","tax_account":"Empty = the account in Settings > Account Mapping."}
    for m,(wajib,tambahan) in k.FIELDS.items():
        ws=w.create_sheet(k.MODULE_LABEL[m]);ws.append([f.replace("_"," ").title() for f in wajib+tambahan])
        for f in wajib+tambahan:r.append([k.MODULE_LABEL[m],f.replace("_"," ").title(),"Yes" if f in wajib else "",ket.get(f,"")])
    with db.SessionLocal() as s:
        a=w.create_sheet("Accounts");a.append(["Account Code","Source Code","Name","Classification"])
        for x in s.query(db.ManagementClientCoa).filter_by(client_id=cid,deleted_at=None,is_active=True).order_by(db.ManagementClientCoa.acc_no).limit(10000).all():a.append([x.acc_no,getattr(x,"source_acc_no",None),x.account_name,x.account_classification])
        c=w.create_sheet("Customers");c.append(["Customer Code","Name","Payment Terms"])
        for x in s.query(db.ArCustomer).filter_by(client_id=cid,deleted_at=None).order_by(db.ArCustomer.code).limit(10000).all():c.append([x.code,x.name,x.payment_terms])
    o=w.create_sheet("Other Types");o.append(["Type Key","Subtype","Name","Accounts needed","Extra amount"])
    for a,j in other.JENIS.items():
        for sk,sub in j.sub.items():o.append([a,sk,sub.label,", ".join(sorted({x+"_account" for _,x,_ in sub.baris})),sub.extra_label or ""])
    for ws in w:
        ws.freeze_panes="A2"
        for c in ws[1]:c.font=Font(color="FFFFFF",bold=True);c.fill=PatternFill("solid",fgColor="262626")
        for i in range(1,ws.max_column+1):ws.column_dimensions[get_column_letter(i)].width=70 if ws.title=="Read me" and i==4 else 22
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value,str):c.data_type="s"
    out=BytesIO();w.save(out)
    return Response(out.getvalue(),media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",headers={"Content-Disposition":'attachment; filename="import-all-transactions.xlsx"'})

@router.get("/{ident}")
def detail(ident:UUID,management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    with db.SessionLocal() as s:return sukses(data=tampil(*muat(s,cid,ident)))

@router.get("/{ident}/document")
def dokumen(ident:UUID,management_client_id:UUID,batch_id:UUID,key:str=Query(...,max_length=200),user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    with db.SessionLocal() as s:
        _,batches=muat(s,cid,ident)
        for b in batches:
            if str(b.id)==str(batch_id):
                for g,r in zip(b.groups,b.preview):
                    if r["key"]==key:return sukses(data=dict(lines=r["lines"],details=r["details"],source=g["rows"]))
    err("Document not found.",404)

@router.get("/{ident}/source")
def sumber(ident:UUID,management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    with db.SessionLocal() as s:
        x,_=muat(s,cid,ident)
        return Response(x.source_file,media_type="application/octet-stream",headers={"Content-Disposition":"attachment; filename*=UTF-8''"+quote(x.filename),"X-Content-Type-Options":"nosniff"})

@router.get("/{ident}/problems.csv")
def masalah(ident:UUID,management_client_id:UUID,user=Depends(_require_level_v1(3))):
    cid=scope(user,management_client_id,3)
    def aman(v):
        a=str(v if v is not None else "")
        return "'"+a if a.lstrip().startswith(("=","+","-","@")) or a.startswith(("\t","\r","\n")) else a
    with db.SessionLocal() as s:
        x,batches=muat(s,cid,ident);out=StringIO();w=csv.writer(out);w.writerow(["Sheet","Rows","Page","Document","Status","What to fix"])
        for d in tampil(x,batches)["documents"]:
            for jenis,daftar_ in (("Cannot be imported",d["errors"]),("Check",d["warnings"])):
                for e in daftar_:w.writerow([aman(v) for v in (d["sheet"],", ".join(map(str,d["rows"])),LABEL[d["module"]],d["reference"],"Already in the app" if d["state"]=="existing" else jenis,e)])
        return Response("\ufeff"+out.getvalue(),media_type="text/csv; charset=utf-8",headers={"Content-Disposition":f'attachment; filename="import-problems.csv"'})

def _siap(x,q,user):
    edit_access(x,user)
    if x.status!="staged":err("This import is already finished.",409)
    if x.revision!=q.expected_revision:err("This import was changed in another window. Reload the page.",409)
def _kunci(s,cid,ident):
    # Urutan kunci sama dengan impor per modul supaya tidak saling menunggu.
    x,batches=muat(s,cid,ident)
    bc._kunci_klien(s,cid)
    if any(b.module=="other" for b in batches):other._kunci(s,cid)
    db.je_company_lock(s,cid)
    s.expire_all()
    return muat(s,cid,ident,True)
def _simpan(x,batches,**isi):
    for o in {id(o):o for o in (x,*batches)}.values():
        for a,v in isi.items():setattr(o,a,v)
        o.revision+=1;o.updated_at=utcnow()

@router.post("/{ident}/revalidate")
def periksa_ulang(ident:UUID,q:RecheckIn,user=Depends(_require_level_v1(3))):
    cid=scope(user,q.management_client_id,3)
    with db.SessionLocal() as s:
        lama=_sudah(s,cid,q.package_id)
        if lama:return lama
        x,batches=_kunci(s,cid,ident);_siap(x,q,user)
        if isinstance(x,P) and x.options.get("sections"):
            ident=_ganti(s,cid,user,x,q.package_id);s.commit()
            return sukses(data=tampil(*muat(s,cid,ident)))
        for b,(_,hasil,_r) in zip(batches,validasi(s,cid,[(b.module,b.groups) for b in batches],user)):
            b.preview=hasil;b.preview_digest=p.preview_digest(b.canonical_digest,hasil)
        if isinstance(x,P):x.summary=ringkas(batches)
        _simpan(x,batches);s.flush();ans=tampil(x,batches);s.commit();return sukses(data=ans)

@router.post("/{ident}/cancel")
def batal(ident:UUID,q:CancelIn,user=Depends(_require_level_v1(3))):
    cid=scope(user,q.management_client_id,3)
    if len(q.reason.strip())<5:err("Write a short reason for cancelling.")
    with db.SessionLocal() as s:
        x,batches=_kunci(s,cid,ident);_siap(x,q,user)
        _simpan(x,batches,status="cancelled",cancel_reason=q.reason.strip(),cancelled_by=user["id"])
        s.flush();ans=tampil(x,batches);s.commit();return sukses(data=ans)

class CommitIn(RevisionIn):
    digest:str=Field(pattern=r"^[a-f0-9]{64}$")
    accept_warnings:bool=False
    skip_blocked:bool=False
    exclude:list[str]=Field(default_factory=list,max_length=k.MAX_DOCS)  # "batch_id:key" dokumen yang tidak dicentang
    confirm:list[str]=Field(default_factory=list,max_length=k.MAX_DOCS)  # "batch_id:key" dokumen mirip yang sudah ada, tetapi dicentang pengguna
@router.post("/{ident}/commit")
def commit(ident:UUID,q:CommitIn,user=Depends(_require_level_v1(3))):
    """Semua dokumen yang siap dibuat sekaligus; bila satu gagal, tidak ada yang tersimpan."""
    cid=scope(user,q.management_client_id,3);sedang=None
    try:
        with db.SessionLocal() as s:
            x,batches=_kunci(s,cid,ident)
            if x.status=="committed":edit_access(x,user);return sukses(data=tampil(x,batches))  # klik dua kali: tidak membuat draft baru
            _siap(x,q,user)
            if q.digest!=p.digest([b.preview_digest for b in batches]):err("The check result changed. Reload the page.",409)
            periksa=validasi(s,cid,[(b.module,b.groups) for b in batches],user)
            if any(p.preview_digest(b.canonical_digest,h)!=b.preview_digest for b,(_,h,_r) in zip(batches,periksa)):
                err("Accounts, periods or transactions changed since this file was checked. Click Check again.",409)
            # Mirip dokumen yang sudah ada: tidak pernah dibuat kecuali dicentang sendiri oleh pengguna.
            buang=set(q.exclude)|({f"{b.id}:{r['key']}" for b,(_,h,_r) in zip(batches,periksa) for r in h if (r.get("details") or {}).get("version_of")}-set(q.confirm))
            periksa=[(ctx,h,[(r,pl) for r,pl in zip((r for r in h if not r["errors"]),rn) if f"{b.id}:{r['key']}" not in buang]) for b,(ctx,h,rn) in zip(batches,periksa)]
            semua=[r for _,h,_r in periksa for r in h];masuk=[r for *_,rn in periksa for r,_ in rn]
            if not masuk:err("No document is ready. Fix the file and upload it again.",409)
            if any(r["errors"] for r in semua) and not q.skip_blocked:err("Confirm that the documents with problems will be left out.")
            if any(r["warnings"] for r in masuk) and not q.accept_warnings:err("Confirm that you have read the warnings.")
            kini=utcnow()
            for b,(ctx,hasil,rencana) in zip(batches,periksa):
                sedang=b.module;ctx.filename=x.filename
                if rencana:
                    b.manifest=create_drafts(s,cid,b,ctx,[r for r,_ in rencana],[pl for _,pl in rencana],user);b.status="committed";b.committed_by=user["id"];b.committed_at=kini
                else:b.status="cancelled";b.cancel_reason="No document was created.";b.cancelled_by=user["id"]
                if b is not x:b.revision+=1;b.updated_at=kini
            x.status="committed";x.committed_by=user["id"];x.committed_at=kini;x.revision+=1;x.updated_at=kini
            if isinstance(x,P):x.summary=ringkas(batches)
            s.flush();ans=tampil(x,batches);s.commit();return sukses(data=ans)
    except HTTPException:raise
    except (native.ValidationError,bc._Gagal,SQLAlchemyError,ValueError) as e:
        logger.exception("Import package rolled back")
        ket=getattr(e,"pesan",None) or (str(e) if isinstance(e,native.ValidationError) else "")
        err(f"Creating drafts stopped at {LABEL.get(sedang,'the import')}. Nothing was saved. {ket or 'Click Check again, then retry.'}".strip(),409)
