"""Translate normalized V8 rows to native draft structures; never approve/post."""
from decimal import Decimal
from datetime import date
from sqlalchemy import func,or_
import db_client as db
from ..finance import receivables_ar_v1 as ar
from ..assets_and_equity import other_transactions_v1 as other
from . import purchase_bill_v1 as purchase
from . import bank_cash_willi as bc
from .je_controls import lock_reason
from . import import_center_policy as p
from .import_center_policy import DIMENSIONS
ZERO=Decimal("0")
EXPENSE={"EXPENSE","OTHER EXPENSE","COST OF SALES"}
INCOME={"REVENUE","OTHER INCOME"}
class ValidationError(ValueError):pass

def fail(msg):raise ValidationError(msg)
def serial(x):
    import json
    return json.loads(json.dumps(x,default=str,ensure_ascii=False))
def user_name(user):return user.get("nama") or user.get("username") or ""
def norm(v):return " ".join((v or "").strip().casefold().split())
def _lower(col):return func.lower(func.trim(col))
def duplicate(s,model,owner,cid,col,value,extra=()):
    return s.query(model.id).filter(owner==cid,_lower(col)==value.strip().lower(),*extra).first() is not None
def preview_line(account,d=ZERO,c=ZERO,description=None):
    return dict(account=account.acc_no,account_name=account.account_name,account_id=str(account.id),debit=str(d.quantize(Decimal(".01"))),credit=str(c.quantize(Decimal(".01"))),description=description or "")
def clas(a):return (a.account_classification or "").upper()
def standard(a):return (a.standard_account_code or "").lower()

class NativeContext:
    def __init__(self,s,cid,user):
        self.s=s;self.cid=cid;self.user=user
        self.accounts=s.query(db.ManagementClientCoa).filter_by(client_id=cid,deleted_at=None).all()
        self.byid={str(a.id):a for a in self.accounts}
        self.customers=s.query(db.ArCustomer).filter_by(client_id=cid,deleted_at=None).all()
        self.locks={}
        self.foreign_accounts={str(x[0]) for x in s.query(db.FxBankAccount.coa_id).filter_by(client_id=cid).all()}
    def account(self,code,classes=None):
        if not code:fail("Account code is required.")
        exact=[a for a in self.accounts if (a.acc_no or "").casefold()==code.casefold()]
        hits=exact or [a for a in self.accounts if (getattr(a,"source_acc_no",None) or "").casefold()==code.casefold()]
        if len(hits)!=1:fail(f"Account {code} is missing or ambiguous in the selected company.")
        a=hits[0]
        if not a.is_active:fail(f"Account {code} is inactive.")
        if str(a.id) in self.foreign_accounts:fail(f"Account {code} tracks foreign currency. Use the native FX workflow.")
        if classes and clas(a) not in classes:fail(f"Account {code} has unexpected classification {clas(a)}.")
        return a
    def control(self,code,side,warnings):
        a=self.account(code,{"ASSET" if side=="ar" else "LIABILITY"})
        if bc._jenis_kas(a):fail("Trade control account cannot be cash/bank.")
        expected="std_asset_current_receivable_trade" if side=="ar" else "std_liability_current_payable_trade"
        if standard(a)!=expected:warnings.append(f"Confirm {a.acc_no} is the intended {side.upper()} control account (standard trade mapping differs or is missing).")
        return a
    def period(self,d):
        if d>bc._hari_ini():fail("Future accounting dates are not allowed in this import.")
        if d not in self.locks:self.locks[d]=lock_reason(self.s,self.cid,d)
        if self.locks[d]:fail(self.locks[d])
    def customer(self,code):
        hits=[a for a in self.customers if norm(a.code)==norm(code)]
        if len(hits)!=1:fail(f"Customer code {code} is missing or ambiguous. Create/verify the customer master first.")
        return hits[0]
    def prepare(self,module,g):
        s,cid,user=self.s,self.cid,self.user
        rows=[x["values"] for x in g["rows"]];v=rows[0];ref=v["reference"];day=p.parse_date(v["date"]);self.period(day)
        warnings=[];lines=[];extra={};plan={}
        if module=="sales":
            Q=db.SalesInvoice
            if duplicate(s,Q,Q.management_client_id,cid,Q.invoice_no,ref):fail("Sales invoice number already exists (including removed documents).")
            # Native sales helper also checks legacy per-user uniqueness. Avoid exposing another company's records.
            if s.query(Q.id).filter(Q.client_id==user["id"],Q.invoice_no==ref).first():fail("Invoice number is already reserved by native numbering; choose another number.")
            customer=self.customer(v["customer_code"]);ar_account=self.control(v["ar_account"],"ar",warnings)
            revenue=self.account(v["revenue_account"],INCOME)
            if ar_account.id==revenue.id:fail("Receivable and revenue accounts must differ.")
            tax=self.account(v["tax_account"],{"LIABILITY"}) if v["tax_account"] else None
            if tax and (tax.id in {ar_account.id,revenue.id} or bc._jenis_kas(tax)):fail("Use a distinct output tax liability account.")
            tax_types={r["tax_code"] for r in rows}
            if len(tax_types)!=1:fail("One tax code per invoice in V8; split mixed tax invoices or use native entry.")
            payload=ar.InvoiceEntryRequest(client_id=cid,invoice_no=ref,invoice_date=day,due_date=p.parse_date(v["due_date"]) if v["due_date"] else None,payment_terms=v["payment_terms"],branch=v["branch"],customer_id=customer.id,customer_name=customer.name,currency="IDR",tax_type=v["tax_code"],tax_inclusive=p.parse_bool(v["tax_inclusive"]),notes=f"V8 batch import · {ref}",lines=[ar.BarisInvoiceIn(product_name=r["product"],description=r["description"] or None,quantity=1,unit_price=float(Decimal(r["amount"])),tax_code=r["tax_code"]) for r in rows],submit=False)
            values=[ar.hitung_baris(x,payload.tax_inclusive) for x in payload.lines]
            dpp=sum((x["dpp"] for x in values),ZERO);vat=sum((x["tax"] for x in values),ZERO);total=dpp+vat
            if vat and not tax:fail("Output tax account required.")
            lines=[preview_line(ar_account,total),preview_line(revenue,c=dpp)]
            if vat:lines.append(preview_line(tax,c=vat))
            extra=dict(customer=customer.name,customer_id=str(customer.id),customer_code=customer.code,branch=v["branch"],due_date=ar._jatuh_tempo(day,payload.due_date,v["payment_terms"]),tax_code=v["tax_code"],tax_inclusive=payload.tax_inclusive,dpp=str(dpp),tax=str(vat))
            plan=dict(payload=payload,ar=ar_account,revenue=revenue,tax=tax,total=total)
        elif module=="purchase":
            Q=db.PurchaseTransaction
            if s.query(Q.id).filter(Q.management_client_id==cid,Q.purchase_no==ref,db.purchase_number_reserved()).first():fail("Purchase number already exists.")
            if purchase._duplikat_invoice(s,cid,v["vendor"],v["invoice_number"],None):fail("Vendor invoice number already exists.")
            ap=self.control(v["ap_account"],"ap",warnings);tax=self.account(v["tax_account"],{"ASSET"}) if v["tax_account"] else None
            if tax and (tax.id==ap.id or bc._jenis_kas(tax)):fail("Use a distinct input tax asset account.")
            expenses=[self.account(r["expense_account"],EXPENSE) for r in rows]
            tax_types={r["tax_code"] for r in rows}
            if len(tax_types)!=1:fail("One tax code per bill in V8; split mixed tax bills or use native entry.")
            payload=purchase.BillIn(management_client_id=cid,purchase_no=ref,purchase_date=day,invoice_date=day,invoice_number=v["invoice_number"],vendor_name=v["vendor"],source_doc_type="Invoice",source_ref=ref,description=f"V8 batch import · {ref}",currency="IDR",due_date=p.parse_date(v["due_date"]) if v["due_date"] else None,tax_inclusive=p.parse_bool(v["tax_inclusive"]),ap_account_code=ap.acc_no,tax_account_code=tax.acc_no if tax else None,submit=False,lines=[purchase.BillLineIn(description=r["description"],account_code=a.acc_no,quantity=1,unit_price=float(Decimal(r["amount"])),tax_code=r["tax_code"]) for r,a in zip(rows,expenses)])
            built=purchase._validasi_dan_susun(s,payload,None,owner_id=user["id"])
            if "errors" in built:fail("; ".join(x["message"] for x in built["errors"]))
            header=built["header"];total=header["total"];vat=header["tax_amount"]
            if vat and not tax:fail("Input tax account required.")
            for a,b in zip(expenses,built["lines"]):lines.append(preview_line(a,b["total"]-b["tax_amount"],description=b["description"]))
            if vat:lines.append(preview_line(tax,vat))
            lines.append(preview_line(ap,c=total))
            extra=dict(vendor=v["vendor"],invoice_number=v["invoice_number"],tax=str(vat),tax_code=v["tax_code"],tax_inclusive=payload.tax_inclusive)
            plan=dict(header=header,lines=built["lines"],total=total)
        elif module=="bank-cash":
            bank=self.account(v["bank_account"]);offset=self.account(v["offset_account"],EXPENSE|INCOME)
            if not bc._jenis_kas(bank) or bc._jenis_kas(offset) or bank.id==offset.id:fail("Choose a cash/bank account and distinct income/expense contra account.")
            Q=db.BankCashTransaction
            if duplicate(s,Q,Q.client_id,cid,Q.reference,ref,(Q.bank_coa_id==bank.id,)):fail("Bank reference already exists for the selected account.")
            direction=v["direction"];total=Decimal(v["amount"])
            same=s.query(Q.id).filter(Q.client_id==cid,Q.bank_coa_id==bank.id,Q.tx_date==day,Q.direction==direction,Q.amount==total,Q.deleted_at.is_(None),Q.status!="reversed").first()
            if same:warnings.append("Another cash transaction has same bank, date, direction and amount; check for duplicates.")
            if (direction=="receipt" and clas(offset) in EXPENSE) or (direction=="payment" and clas(offset) in INCOME):warnings.append("Unusual cash direction for contra-account class; confirm refund/recovery treatment.")
            b=bc.BarisIn(type="account",coa_id=offset.id,amount=float(total),description=v["description"])
            native,nominal,kind,party=bc._susun_baris(s,cid,direction,[b],tgl=day)
            if nominal!=total or kind!="non_invoice":fail("Native cash preview differs from import amount.")
            lines=[preview_line(bank,total if direction=="receipt" else ZERO,total if direction=="payment" else ZERO),preview_line(offset,native[0]["debit"],native[0]["credit"],v["description"])]
            extra=dict(direction=direction,bank=bank.acc_no,party=v["counterparty"],source="manual cash entry, no bank-feed match")
            plan=dict(bank=bank,lines=native,amount=nominal,kind=kind)
        elif module=="journal-entry":
            Q=db.JournalEntryDraft
            if ref.strip().upper()=="AUTO":fail("Provide a real journal reference, not AUTO.")
            if duplicate(s,Q,Q.management_client_id,cid,Q.je_number,ref):fail("Journal number already exists (including removed documents).")
            accounts=[self.account(r["account"]) for r in rows]
            for a,r in zip(accounts,rows):
                if standard(a) in ("std_asset_current_receivable_trade","std_liability_current_payable_trade"):warnings.append(f"Journal uses trade control {a.acc_no}; it does not allocate a customer/vendor open item. Prefer native settlement.")
                lines.append(preview_line(a,Decimal(r["debit"]),Decimal(r["credit"]),r["description"]))
            total=sum((Decimal(x["debit"]) for x in lines),ZERO)
            plan=dict(accounts=accounts,total=total)
        elif module=="other":
            Q=db.OtherTransaction
            if duplicate(s,Q,Q.client_id,cid,Q.journal_no,ref):fail("Other journal number already exists (including removed documents).")
            sub=other._sub(v["type_key"],v["subtype"])
            accounts={k:self.account(v[k+"_account"]) for k in other.PERAN if v[k+"_account"]}
            if "bank" in accounts and not bc._jenis_kas(accounts["bank"]):fail("Other bank role must be cash/bank.")
            used={role for _,role,_ in sub.baris}
            if set(accounts)-used:fail("Provided account role is not used by the selected Other subtype.")
            if len({a.id for a in accounts.values()})!=len(accounts):fail("Other debit/credit roles must use distinct accounts.")
            if Decimal(v["extra_amount"]) and not sub.extra_label:fail("Selected Other subtype does not accept extra amount.")
            if Decimal(v["extra_amount"])>Decimal(v["amount"]):fail("Extra amount exceeds total.")
            tpl=s.query(other.TPL).filter_by(client_id=cid,type_key=v["type_key"],is_system=True,deleted_at=None).first()
            if tpl is not None and not tpl.is_active:fail("Native Other template is inactive.")
            payload=other.TransaksiRequest(client_id=cid,template_id=tpl.id if tpl else None,type_key=v["type_key"],subtype=v["subtype"],journal_no=ref.upper(),journal_date=day,reference_no=ref,counterparty=v["counterparty"] or None,description=v["description"],amount=float(Decimal(v["amount"])),extra_amount=float(Decimal(v["extra_amount"])),currency="IDR",requires_approval=True,action="draft",**{k+"_coa_id":a.id for k,a in accounts.items()})
            native,issues=other._susun(payload.type_key,payload.subtype,payload.model_dump(),self.byid)
            issues+=other._cek_akun(native,self.byid)
            if any(x["level"]=="error" for x in issues):fail("; ".join(x["message"] for x in issues if x["level"]=="error"))
            warnings.extend(x["message"] for x in issues if x["level"]=="warning")
            for b in native:
                a=self.byid[str(b["coa_id"])]
                lines.append(preview_line(a,b["debit"],b["credit"],b["description"]))
            total=sum((Decimal(x["debit"]) for x in lines),ZERO)
            extra=dict(type=v["type_key"],subtype=v["subtype"],template_id=str(tpl.id) if tpl else None,party=v["counterparty"])
            plan=dict(payload=payload,total=total)
        else:fail("Unsupported module.")
        deb=sum((Decimal(x["debit"]) for x in lines),ZERO);cre=sum((Decimal(x["credit"]) for x in lines),ZERO)
        if len(lines)<2 or deb!=cre or deb<=0:fail("Native preview does not balance.")
        if module in ("sales","purchase") and any(r["tax_code"]!="non_ppn" for r in rows):
            warnings.append("Tax amounts calculated using existing native invoice rules. Confirm the supplied tax code and inclusive/exclusive setting before native approval.")
        plan.update(module=module,day=day,reference=ref,rows=rows)
        result=dict(key=g["key"],reference=ref,row_numbers=[r["row"] for r in g["rows"]],errors=[],warnings=list(dict.fromkeys(warnings)),debit=str(deb),credit=str(cre),lines=lines,details=serial(extra))
        return result,plan

    def create(self,plan,batch_id):
        """One DB session owned by batch commit; all parents/lines are native drafts."""
        s,cid,user=self.s,self.cid,self.user
        db.set_journal_voucher_origin(s, "IMP")
        module=plan["module"];ref=plan["reference"];day=plan["day"];v=plan["rows"][0];uid=user["id"]
        if module=="sales":
            obj=ar._simpan_invoice(s,cid,plan["payload"],user)
            a,r,t=plan["ar"],plan["revenue"],plan["tax"]
            s.add(db.SalesAccountMapping(client_id=cid,invoice_id=obj.id,piutang_account_code=a.acc_no,piutang_account_name=a.account_name,pendapatan_account_code=r.acc_no,pendapatan_account_name=r.account_name,ppn_account_code=t.acc_no if t else None,ppn_account_name=t.account_name if t else None,is_ai_suggested=False,mapped_by=uid,created_by=uid))
            if obj.gross_amount!=plan["total"]:fail("Sales native total differs from validated preview.")
            number=obj.invoice_no
        elif module=="purchase":
            purchase._lock_bill_company(s,cid)
            Q=db.PurchaseTransaction
            if s.query(Q.id).filter(Q.management_client_id==cid,Q.purchase_no==ref,db.purchase_number_reserved()).first():
                fail("Purchase number already exists. Refresh validation and retry.")
            if purchase._duplikat_invoice(s,cid,v["vendor"],v["invoice_number"],None):
                fail("Vendor invoice number already exists. Refresh validation and retry.")
            obj=db.PurchaseTransaction(**plan["header"],**{k:v.get(k) or None for k in DIMENSIONS},status="draft",payment_status="unpaid",created_by_name=user_name(user),created_by=uid)
            s.add(obj);s.flush()
            for i,b in enumerate(plan["lines"],1):s.add(db.PurchaseTransactionLine(**b,transaction_id=obj.id,client_id=obj.client_id,line_no=i,created_by=uid))
            number=obj.purchase_no
        elif module=="bank-cash":
            a=plan["bank"];direction=v["direction"]
            obj=db.BankCashTransaction(client_id=cid,tx_number=bc._nomor_baru(s,cid,direction,day),direction=direction,tx_date=day,bank_coa_id=a.id,bank_account_code=a.acc_no,bank_account_name=a.account_name,amount=plan["amount"],kind=plan["kind"],category="Other",counterparty=v["counterparty"] or None,description=v["description"],reference=ref,source="manual",status="draft",currency="IDR",**{k:v.get(k) or None for k in DIMENSIONS},created_by=uid,created_by_name=user_name(user))
            s.add(obj);s.flush();bc._tulis_baris(s,obj,plan["lines"]);number=obj.tx_number
        elif module=="journal-entry":
            obj=db.JournalEntryDraft(client_id=cid,management_client_id=cid,je_number=ref,entry_date=day,period_label=day.strftime("%Y-%m"),description=v["description"],source_type="Import",source_reference=str(batch_id),total_debit=plan["total"],total_credit=plan["total"],currency="IDR",status="draft",created_by=uid,created_by_name=user_name(user),notes="V8 import batch "+str(batch_id),is_adjustment=False,auto_reverse=False)
            s.add(obj);s.flush()
            for i,(a,r) in enumerate(zip(plan["accounts"],plan["rows"]),1):
                s.add(db.JournalEntryDraftLine(draft_id=obj.id,client_id=cid,line_no=i,account_code=a.acc_no,account_name=a.account_name,description=r["description"],debit=Decimal(r["debit"]),credit=Decimal(r["credit"]),**{k:r.get(k) or None for k in DIMENSIONS},created_by=uid))
            db._log_je(s,obj,"Created","Draft created by V8 import center",user_name(user),uid);number=obj.je_number
        else:
            obj=other._simpan(s,cid,plan["payload"],user);obj.source="import"
            if obj.total_debit!=plan["total"] or obj.total_credit!=plan["total"]:fail("Other native total differs from validated preview.")
            number=obj.journal_no
        s.flush()
        return dict(module=module,id=str(obj.id),number=number,reference=ref,status="draft")
def validate(s,cid,module,groups,user):
    ctx=NativeContext(s,cid,user);results=[];plans=[]
    seen_vendor={};seen_cash=set()
    for g in groups:
        errors=list(g["errors"]);warnings=list(g["warnings"])
        v=g["rows"][0]["values"]
        if module=="purchase" and v["invoice_number"] and v["vendor"]:
            key=(norm(v["vendor"]),norm(v["invoice_number"]))
            if key in seen_vendor:errors.append("Duplicate vendor invoice reference within this batch.")
            seen_vendor[key]=True
        if errors:
            results.append(dict(key=g["key"],reference=g["reference"],row_numbers=[x["row"] for x in g["rows"]],errors=errors,warnings=warnings,lines=[],debit=None,credit=None,details={}))
            continue
        try:
            result,plan=ctx.prepare(module,g)
            if module=="bank-cash":
                signature=(str(plan["bank"].id),plan["day"],v["direction"],plan["amount"])
                if signature in seen_cash:result["warnings"].append("Another row in this batch has the same bank, date, direction and amount; confirm distinct receipts/payments.")
                seen_cash.add(signature)
            results.append(result);plans.append(plan)
        except (ValidationError,ValueError,bc._Gagal) as e:
            msg=getattr(e,"pesan",None) or str(e)
            results.append(dict(key=g["key"],reference=g["reference"],row_numbers=[x["row"] for x in g["rows"]],errors=[str(msg)],warnings=[],lines=[],debit=None,credit=None,details={}))
    return ctx,results,plans
