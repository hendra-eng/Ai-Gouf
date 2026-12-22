"""V7 explainable transaction review rules; no I/O, model calls or posting."""
from collections import defaultdict, Counter
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
import json
from statistics import median
CENT=Decimal(".01")
ZERO=Decimal("0.00")
POSTED={"posted","partial","paid","reversed"}
REVIEW={"draft","pending","review","pending_review","submitted","approved","pending_posting"}
TERMINAL={"rejected","cancelled","void","reversed"}
FAIL={"exception","error"}
RANK={"blocker":0,"warning":1,"info":2}
MODULES=("sales","purchase","bank-cash","journal-entry","other","bank-feed")
def money(x):
    n=Decimal(str(x if x is not None else 0))
    if not n.is_finite():raise ValueError("Invalid monetary amount")
    return n.quantize(CENT,rounding=ROUND_HALF_UP)
def norm(x):return " ".join(str(x or "").casefold().split())
def stable(v):
    def fallback(x):
        if isinstance(x,Decimal):return format(x,"f")
        if isinstance(x,date):return x.isoformat()
        return str(x)
    return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":"),default=fallback)
def digest(v):return sha256(stable(v).encode()).hexdigest()
def ref(r):
    return {k:r.get(k) for k in ("module","id","number","day","party","currency","amount","status")}
def finding(rule,severity,scope,title,detail,action,refs=(),evidence=None):
    """Scope is stable identity; evidence and native source values are revision-sensitive."""
    references=sorted([ref(r) for r in refs],key=lambda r:(str(r["module"]),str(r["id"])))
    evidence=dict(evidence or {})
    if len(references)>250:
        evidence.update(reference_count=len(references),reference_digest=digest(references))
        references=references[:250]
    payload=dict(rule=rule,severity=severity,scope=str(scope),title=title,detail=detail,action=action,references=references,evidence=evidence)
    return {**payload,"key":digest([rule,str(scope)]),"fingerprint":digest(payload)}
def month_bounds(month):
    start=date.fromisoformat(month+"-01")
    nxt=date(start.year+(start.month==12),start.month%12+1,1)
    return start,nxt-timedelta(days=1)
def peer(r):
    # Blank parties cannot form a meaningful same-party historical cohort.
    # All V4 Sales/Purchase/Bank records use book IDR amount, not original FX units.
    party=norm(r.get("party"))
    return (r["module"],party,str(r.get("currency") or "IDR").upper(),str(r.get("peer_segment") or "")) if party and (r["module"] in {"sales","purchase"} or (r["module"] in {"bank-cash","other"} and r.get("peer_segment"))) else None
def eligible(r):return str(r.get("status") or "").lower() in POSTED-{"reversed"}
def current_rules(rows,history,start,end,as_of):
    """Current period + undated + past unresolved rows; prior history is comparison only."""
    out=[]
    peers=defaultdict(list)
    historical=defaultdict(list)
    for r in history:
        if str(r.get("status") or "").lower() in TERMINAL:continue
        if r["module"] in {"sales","purchase"} and norm(r.get("party")) and norm(r.get("reference")):
            historical[(r["module"],norm(r["party"]),norm(r["reference"]))].append(r)
        if not eligible(r):continue
        try:n=money(r.get("amount"))
        except (ValueError,InvalidOperation):continue
        if n<=0:continue
        key=peer(r)
        if key:peers[key].append(n)
    refgroups=defaultdict(list)
    for r in rows:
        module=r["module"];ident=module+":"+str(r["id"]);status=str(r.get("status") or "").lower();day=r.get("day")
        if module=="bank-feed":continue
        if status in TERMINAL:continue
        if not day:
            out.append(finding("UNDATED","blocker",ident,"Missing accounting date","Active transaction has no accounting date.","Open the native module and complete or cancel the record.",[r]));continue
        if day>as_of:continue
        if status in REVIEW:
            overdue=day<start or (as_of-day).days>=7
            out.append(finding("UNPOSTED","blocker",ident,"Unposted prior/period transaction" if overdue else "Unposted transaction","Current or earlier accounting date is still unposted.","Review/approve/post or formally cancel in the native workflow.",[r]))
        elif status in FAIL:
            out.append(finding("WORKFLOW_ERROR","blocker",ident,"Transaction exception","Native workflow reports an unresolved exception.","Inspect source, resolve the error and rerun.",[r]))
        elif status not in POSTED:
            out.append(finding("UNKNOWN_STATUS","blocker",ident,"Unclassified transaction status","Status is not recognised by the common transaction workflow.","Confirm the source lifecycle in the native module.",[r]))
        if not start<=day<=end:continue
        try:n=money(r.get("amount"))
        except (ValueError,InvalidOperation):
            out.append(finding("INVALID_AMOUNT","blocker",ident,"Invalid amount","Source amount cannot be interpreted as finite money.","Inspect native transaction.",[r]));continue
        if n<=0:
            out.append(finding("NONPOSITIVE_AMOUNT","warning",ident,"Non-positive source amount","The recorded source amount is zero or negative; legitimate adjustments may exist.","Check source and accounting treatment.",[r]));continue
        key=peer(r);values=peers.get(key,[])
        if len(values)>=5:
            m=median(values);mad=median([abs(x-m) for x in values])
            # Conservative threshold: >3x median AND >6 median absolute deviations.
            # Low/zero MAD still requires a 3x increase; no inference from a single peer.
            threshold=max(m*3,m+mad*6)
            if n>threshold:
                out.append(finding("AMOUNT_OUTLIER","warning",ident,"Unusually high amount",f"Amount exceeds 3× peer median and robust variation threshold ({len(values)} prior documents).","Check invoice, contract, denomination and whether amount is intended.",[r],dict(peer_count=len(values),median=money(m),mad=money(mad),threshold=money(threshold))))
        if module in {"sales","purchase"} and norm(r.get("party")) and norm(r.get("reference")):
            refgroups[(module,norm(r["party"]),norm(r["reference"]))].append(r)
    for key,group in refgroups.items():
        prior=historical.get(key,[])
        allrows=group+prior
        if len(allrows)>1:
            # Different amounts are also risky; identical invoice references do not prove duplication.
            out.append(finding("REPEATED_REFERENCE","warning",digest(key),"Repeated document reference",f"{len(allrows)} active records share the same document reference and counterparty in the comparison window.","Compare source invoices; cancel a duplicate only via permitted native workflows.",allrows))
    return out
def apply_review(f,review):
    """Acknowledgement affects warning triage only and never survives changed evidence."""
    if not review:return {**f,"review_status":"open","review":None}
    if review["fingerprint"]!=f["fingerprint"]:return {**f,"review_status":"changed","review":review}
    stage=review["status"]
    if stage=="acknowledged" and f["severity"]!="warning":stage="open"
    return {**f,"review_status":stage,"review":review}
def decision_allowed(severity,action):
    return action in {"investigate","reopen"} or (severity=="warning" and action=="acknowledge")
def readiness(findings,checks,period_ended,complete):
    counts=Counter(f["severity"] for f in findings)
    open_warnings=sum(f["severity"]=="warning" and f["review_status"]!="acknowledged" for f in findings)
    pending=sum(not c["done"] for c in checks)
    if not complete:status="incomplete"
    elif counts["blocker"]:status="blocked"
    elif open_warnings or pending or not period_ended:status="review_required"
    else:status="review_ready"
    return dict(status=status,blockers=counts["blocker"],warnings=counts["warning"],open_warnings=open_warnings,acknowledged=counts["warning"]-open_warnings,info=counts["info"],manual_pending=pending,period_ended=period_ended,complete=complete)
def csv_cell(value):
    txt=str(value if value is not None else "")
    # Untrusted imported document references/notes must not be Excel formulas.
    return "'"+txt if txt.lstrip().startswith(("=","+","-","@")) or txt.startswith(("\t","\r","\n")) else txt

def unusual_accounts(ledger,source,start,as_of,history_from):
    """New account usage for a module with >= 10 distinct historical posted journals."""
    prior=defaultdict(set);seen=defaultdict(set);now=defaultdict(set)
    for r in ledger:
        m=r.get("sumber");day=r.get("tanggal");ident=str(r.get("jurnal_id"));code=r.get("account_code")
        if m not in {"sales","purchase","cash_bank","journal_entry","other"} or not day or not code:continue
        try:
            if not (money(r.get("debit")) or money(r.get("kredit"))):continue
        except (ValueError,InvalidOperation):continue
        if history_from<=day<start:
            prior[m].add(ident);seen[m].add(code)
        elif start<=day<=as_of and ident in source:
            now[(m,ident)].add(code)
    result=[]
    for (m,ident),codes in now.items():
        new=sorted(codes-seen[m])
        if len(prior[m])>=10 and new:
            result.append(finding("UNUSUAL_ACCOUNT","warning",ident,"New account use in module","Posted journal uses account(s) not seen in the module's comparison window.","Verify account classification and source; new account use can be legitimate.",[source[ident]],dict(accounts=new,peer_journals=len(prior[m]),history_from=history_from)))
    return result
