"""Shared live/as-of subledger effects (not cash paid cache)."""
from sqlalchemy import or_,func
from sqlalchemy.orm import defer
from .settlement_models import SettlementEvent as E
from decimal import Decimal
ZERO=Decimal("0")

def event_rows(session,cid,module,ids=None):
    q=session.query(E).options(defer(E.evidence)).filter(E.client_id==cid,E.module==module,E.status.in_(["posted","reversed"]))
    if ids is not None:q=q.filter(or_(E.invoice_id.in_(ids),E.target_invoice_id.in_(ids)))
    return q.all()

def live_effects(session,cid,module,ids=None):
    ans={}
    for e in event_rows(session,cid,module,ids):
        for ident,n in ((e.invoice_id,e.source_delta),(e.target_invoice_id,e.target_delta)):
            if not ident or (ids is not None and ident not in ids):continue
            a=ans.setdefault(str(ident),{"adjustment":ZERO,"last_event_date":None})
            if e.status=="posted":a["adjustment"]+=n
            day=e.reversal_date or e.event_date
            if not a["last_event_date"] or day>a["last_event_date"]:a["last_event_date"]=day
    return ans

def history(session,cid,module,ids=None):
    ans={}
    for e in event_rows(session,cid,module,ids):
        for ident,n in ((e.invoice_id,e.source_delta),(e.target_invoice_id,e.target_delta)):
            if not ident or not n:continue
            a=ans.setdefault(str(ident),[])
            a.append((e.event_date,n,str(e.id),e.kind))
            if e.reversal_date:a.append((e.reversal_date,-n,str(e.id),"reversal"))
    return ans
