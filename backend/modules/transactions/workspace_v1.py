"""Read-only, company-scoped transaction and closing work queue."""
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
import db_client as db
from ..auth.v1 import get_current_user_v1
from ..api_response import sukses
from .je_controls import company_access

router = APIRouter(prefix="/api/v1/transactions/workspace", tags=["transaction-workspace"])
from .workflow_policy import summarize_statuses

@router.get("/summary")
def summary(management_client_id: str, month: str = Query(..., pattern=r"^\d{4}-\d{2}$"), user=Depends(get_current_user_v1)):
    company_access(user, management_client_id)
    try:
        start = date.fromisoformat(month + "-01")
        end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    except ValueError:
        raise HTTPException(422, "Invalid month.")
    with db.SessionLocal() as session:
        S,P,B,J,O = db.SalesInvoice,db.PurchaseTransaction,db.BankCashTransaction,db.JournalEntryDraft,db.OtherTransaction
        specs = [
            ("sales",S,S.management_client_id,S.invoice_date,S.posting_status,[S.is_opening_balance.is_(False)]),
            ("purchase",P,P.management_client_id,P.purchase_date,P.status,[P.is_opening_balance.is_(False)]),
            ("bank-cash",B,B.client_id,B.tx_date,B.status,[]),
            ("journal-entry",J,J.management_client_id,J.entry_date,J.status,[]),
            ("other",O,O.client_id,O.journal_date,O.status,[]),
        ]
        modules = []
        for key,model,company,day,status,extra in specs:
            base = session.query(func.lower(func.trim(status)),func.count(model.id)).filter(company==management_client_id, model.deleted_at.is_(None),*extra)
            grouped = dict(base.filter(day>=start,day<end).group_by(func.lower(func.trim(status))).all())
            undated = dict(base.filter(day.is_(None)).group_by(func.lower(func.trim(status))).all())
            counts = {k: int(v) for k,v in grouped.items()}
            modules.append({"key":key,**summarize_statuses(counts),"undated":sum(undated.values()),"statuses":counts})
        M=db.BankCashMutation
        unmatched=session.query(func.count(M.id)).filter(M.client_id==management_client_id,M.deleted_at.is_(None),M.mutation_date>=start,M.mutation_date<end,M.status=="unmatched").scalar()
        lock=session.get(db.JeMonthLock,(management_client_id,start))
        legacy=session.query(func.count(J.id)).filter(J.management_client_id==management_client_id,J.deleted_at.is_(None),J.source_type=="Other",J.entry_date>=start,J.entry_date<end).scalar()
        return sukses(data={"month":month,"modules":modules,"unmatched":unmatched,"legacy_other":legacy,"monthly_locked":bool(lock and lock.locked)})
