"""Pure operations analytics. Counts and document amounts, not a financial statement."""
from collections import defaultdict
from datetime import date,timedelta
from decimal import Decimal,InvalidOperation
from hashlib import sha256
import json

MODULES=("sales","purchase","bank-cash","journal-entry","other")
GROUPS={
    "review":("draft","review","pending","pending_review","pending_approval","submitted"),
    "ready":("approved","pending_posting"),
    "posted":("posted","partial","paid"),
    "issues":("exception","rejected","error"),
    "terminal":("cancelled","void","reversed"),
}
BUCKETS=tuple(GROUPS)+("unknown",)
ACTIVE=("review","ready","issues","unknown")
AGES=("0–7","8–30","31–60","61+","undated")
MAX_DAYS=366
MAX_PORTFOLIO=10
def bounds(start,end,today):
    if not isinstance(start,date) or not isinstance(end,date) or start.year<1901 or end.year>9998 or end<start or end>today or (end-start).days>=MAX_DAYS:
        raise ValueError("Select a non-future range of 1–366 days (year 1901–9998).")
    days=(end-start).days+1
    return start-timedelta(days=days),start-timedelta(days=1)

def bucket(status):
    st=str(status or "").strip().lower()
    return next((k for k,v in GROUPS.items() if st in v),"unknown")

def age_band(day,today):
    if day is None:return "undated"
    days=max(0,(today-day).days)
    return "0–7" if days<=7 else "8–30" if days<=30 else "31–60" if days<=60 else "61+"

def money(v):
    try:
        n=Decimal(str(v if v is not None else 0))
        if not n.is_finite():raise ValueError("Nonfinite amount")
        return n.quantize(Decimal(".01"))
    except (InvalidOperation,TypeError) as e:raise ValueError("Invalid amount") from e

def empty_counts():return dict.fromkeys(BUCKETS,0)
def summarize(rows,mods=MODULES):
    """Input grouped records with accurate counts; amounts never combine currencies/modules."""
    result={m:dict(module=m,total=0,counts=empty_counts(),amounts={},statuses={},missing_posted_amount=0) for m in mods}
    for r in rows:
        mod=r["module"]
        if mod not in result:continue
        g=result[mod];status=str(r.get("status") or "").strip().lower() or "(missing)"
        key=bucket(status);n=int(r["count"])
        if n<0:raise ValueError("Negative count")
        g["total"]+=n;g["counts"][key]+=n
        g["statuses"][status]=g["statuses"].get(status,0)+n
        currency=str(r.get("currency") or "UNKNOWN")
        # Only current posted, non-reversed document amounts, not realized revenue/cash.
        if key=="posted":
            g["missing_posted_amount"]+=n-int(r.get("amount_count",n))
            g["amounts"][currency]=g["amounts"].get(currency,Decimal("0.00"))+money(r.get("amount"))
    for x in result.values():
        x["amounts"]=[dict(currency=k,amount=v) for k,v in sorted(x["amounts"].items())]
        x["posted_share"]=percentage(x["counts"]["posted"],x["total"])
        x["statuses"]=dict(sorted(x["statuses"].items()))
    return list(result.values())

def percentage(num,den):
    return round(100*num/den,1) if den else None

def change(current,previous):
    return dict(current=current,previous=previous,delta=current-previous,percent=round(100*(current-previous)/previous,1) if previous else None)

def totals(modules):
    t=empty_counts()
    for m in modules:
        for k in BUCKETS:t[k]+=m["counts"][k]
    total=sum(t.values())
    return dict(total=total,counts=t,posted_share=percentage(t["posted"],total))

def trend(start,end,document_rows,created_rows,posted_rows):
    """Daily for <=62 days, otherwise consecutive seven-day buckets anchored at start."""
    step=1 if (end-start).days<62 else 7
    bins=[]
    cursor=start
    while cursor<=end:
        last=min(end,cursor+timedelta(days=step-1))
        bins.append(dict(start=cursor,end=last,documents=0,posted_documents=0,created=0,posted_activity=0,modules=dict.fromkeys(MODULES,0)))
        cursor=last+timedelta(days=1)
    for rows,key in ((document_rows,"documents"),(created_rows,"created"),(posted_rows,"posted_activity")):
        for r in rows:
            day=r.get("day")
            if not day or not start<=day<=end:continue
            i=(day-start).days//step;n=int(r["count"])
            bins[i][key]+=n
            if key=="documents":
                if r["module"] in MODULES:bins[i]["modules"][r["module"]]+=n
                if bucket(r.get("status"))=="posted":bins[i]["posted_documents"]+=n
    return dict(granularity="daily" if step==1 else "7-day",rows=bins)

def normalized(value):
    def fallback(x):
        if isinstance(x,Decimal):return format(x,"f")
        if isinstance(x,date):return x.isoformat()
        return str(x)
    return json.loads(json.dumps(value,default=fallback,ensure_ascii=False))

def digest(value):
    return sha256(json.dumps(normalized(value),sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()

def safe_text(v):
    if not isinstance(v,str):return v
    return "'"+v if v.lstrip().startswith(("=","+","-","@")) or v.startswith(("\t","\n","\r")) else v

def evidence_state(required,verified,pending):
    req=set(required)
    if not req:return "not_configured"
    if req-set(verified)-set(pending):return "missing"
    if req-set(verified):return "awaiting_review"
    return "complete"

def snapshot_compare(saved,current):
    keys=("total","posted","review","ready","issues","unknown","backlog","bank_unmatched","task_overdue","evidence_missing")
    return {k:change(current.get(k,0),saved.get(k,0)) for k in keys}
