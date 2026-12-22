"""Pure decision support. Nothing here creates or posts an accounting entry."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import heapq
import json
import re

MODULE_PREFIX = {"sales":"sales", "purchase":"purchase", "je":"journal-entry", "cash_bank":"bank-cash", "other":"other"}
MODULES = tuple(MODULE_PREFIX.values())
ZERO = Decimal("0.00")

def money(value):
    try:
        v=Decimal(str(value if value is not None else 0))
        if not v.is_finite(): raise ValueError("Non-finite amount")
        return v.quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError) as e:
        raise ValueError("Invalid amount") from e

def norm(value):
    return " ".join(re.findall(r"[^\W_]+",str(value or "").casefold(),re.UNICODE))

def terms(value):
    return {x for x in norm(value).split() if len(x)>=3 and not x.isdigit()}

def overlap(a,b):
    a,b=terms(a),terms(b)
    return len(a&b)/len(a|b) if a and b else 0

def match_pattern(pattern,value):
    return bool(norm(pattern)) and (" "+norm(pattern)+" ") in (" "+norm(value)+" ")

def module_for(journal):
    return MODULE_PREFIX.get(str(journal).split(":",1)[0])

def posted_eligible(status):
    return str(status).lower() in {"posted","partial","paid"}

def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,default=str,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()

def rank_history(source, lines, active_codes, rules, limit=12):
    """Distinct posted transactions, not line count; rules are hints and never overrides."""
    hits=defaultdict(set); samples={}
    for l in lines:
        jid=str(l.get("jurnal_id",""))
        if module_for(jid)!=source["module"] or jid.split(":",1)[-1]==str(source["id"]) or not posted_eligible(l.get("status")): continue
        code=l.get("account_code")
        if code not in active_codes:continue
        party=bool(norm(source.get("party"))) and norm(source.get("party"))==norm(l.get("pihak"))
        similar=overlap(source.get("description"),l.get("keterangan"))>=.5
        if not (party or similar):continue
        hits[code].add(jid)
        samples.setdefault(code,[])
        if len(samples[code])<5 and l.get("nomor") not in samples[code]:samples[code].append(l.get("nomor"))
    matched=defaultdict(list)
    for r in rules:
        if r["account_code"] in active_codes and match_pattern(r["pattern"],source.get(r["field"])):
            matched[r["account_code"]].append(r["id"])
    total=len(set().union(*hits.values())) if hits else 0
    result=[]
    for code in set(hits)|set(matched):
        count=len(hits[code]); ids=matched[code]
        # Score is explainable support, not probability.
        score=min(100, (round(70*count/total) if total else 0)+min(count,10)+ (20 if ids else 0))
        result.append(dict(account_code=code,support=count,sample_size=total,examples=samples.get(code,[]),rule_ids=ids,score=score))
    return sorted(result,key=lambda r:(-r["score"],-r["support"],r["account_code"]))[:limit]

def bank_rank(movement, invoices):
    debit,credit=money(movement["debit"]),money(movement["credit"])
    if movement.get("status")!="unmatched" or movement.get("transaction_id") or debit<ZERO or credit<ZERO or (debit>ZERO)==(credit>ZERO):return []
    if movement.get("currency")!="IDR":return []
    nominal=abs(credit-debit); direction="sales" if credit>ZERO else "purchase"
    text=" ".join(str(movement.get(k) or "") for k in ("reference","description"))
    out=[]
    for inv in invoices:
        if inv.get("type")!=direction or inv.get("currency")!="IDR" or not inv.get("date") or inv["date"]>movement["day"]:continue
        remaining=money(inv.get("outstanding"))
        if remaining<nominal or remaining<=ZERO:continue
        refs=[inv.get("no"),inv.get("invoice_number"),inv.get("purchase_no")]
        ref=any(len(norm(x))>=4 and match_pattern(x,text) for x in refs)
        party=bool(norm(inv.get("party"))) and match_pattern(inv["party"],text)
        exact=remaining==nominal
        if not (exact or ref or party):continue
        score=(45 if exact else 10)+(35 if ref else 0)+(15 if party else 0)+(5 if (movement["day"]-inv["date"]).days<=30 else 0)
        out.append(dict(id=inv["id"],module=direction,number=inv["no"],party=inv.get("party"),day=inv["date"],outstanding=str(remaining),suggested_amount=str(nominal),remaining_after=str(remaining-nominal),exact=exact,reference_match=ref,party_match=party,score=score))
    return sorted(out,key=lambda x:(-x["score"],str(x["day"]),str(x["id"])))[:20]

def month_range(month):
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])",month):raise ValueError("Use YYYY-MM.")
    start=date.fromisoformat(month+"-01")
    if not 1900<=start.year<=9998:raise ValueError("Unsupported year.")
    end=(start.replace(day=28)+timedelta(days=4)).replace(day=1)-timedelta(days=1)
    return start,end

def source_key(module,ident):
    return f"{module}:{ident}"

def tax_flags(row, source, duplicate=False):
    out=[]
    if not row.get("tax_document_no") and row.get("tax_type") in {"vat_output","vat_input","pph_credit","pph21","pph22","pph23","pph26","pph4_2","pph15"}:out.append("document_number_missing")
    if row.get("dpp") is None or row.get("dpp_estimated"):out.append("dpp_needs_review")
    if not row.get("is_manual"):
        if not source:out.append("source_unavailable")
        elif not posted_eligible(source.get("status")):out.append("source_not_posted")
    if duplicate:out.append("document_number_repeated")
    return out

def filing_flags(status,receipt,filing_date):
    flags=[]
    if status=="filed":
        if not receipt:flags.append("receipt_missing")
        if not filing_date:flags.append("filed_date_missing")
    elif status in ("draft","not_recorded"):flags.append("filing_not_recorded_as_filed")
    return flags

def review_transition(status,action,level,actor,creator,live_state):
    if action=="confirm":
        if status!="proposed" or level<4 or actor==creator:raise PermissionError("Independent manager on both companies must confirm a proposed pair.")
        if live_state!="proposed":raise ValueError("Source changed; reject and propose a fresh pair.")
        return "confirmed"
    if action=="reject":
        if status!="proposed" or level<4 or actor==creator:raise PermissionError("Independent manager on both companies must reject a proposed pair.")
        return "rejected"
    if action=="cancel":
        if status not in ("proposed","confirmed") or (level<4 and not(status=="proposed" and actor==creator)):raise PermissionError("Cancellation requires manager access or own pending proposal.")
        return "cancelled"
    raise ValueError("Unknown action.")

def aggregate_movements(lines, account_code, start, end):
    items={}
    for l in lines:
        if l.get("account_code")!=account_code or not l.get("tanggal") or not start<=l["tanggal"]<=end:continue
        jid=l["jurnal_id"]
        if jid not in items:
            items[jid]=dict(journal_id=jid,module=module_for(jid),resource_id=jid.split(":",1)[-1],number=l.get("nomor"),day=l["tanggal"],party=l.get("pihak"),description=l.get("keterangan"),status=l.get("status"),account_code=account_code,debit=ZERO,credit=ZERO)
        r=items[jid];r["debit"]+=money(l.get("debit"));r["credit"]+=money(l.get("kredit"))
    for r in items.values():
        r["net"]=r["debit"]-r["credit"]
        r["eligible"]=bool(r["module"] and posted_eligible(r["status"]) and r["net"]!=ZERO and (r["debit"]==ZERO or r["credit"]==ZERO))
    return sorted(items.values(),key=lambda r:(r["day"],r["journal_id"]))

def opposites(a,b):
    return bool(a and b and a["eligible"] and b["eligible"] and a["net"]==-b["net"])

def pair_state(status,a,b,stored):
    if status not in ("proposed","confirmed"):return status
    if not opposites(a,b) or fingerprint([a,b])!=stored:return "stale"
    return status

def candidate_pairs(left,right,claimed_left,claimed_right,window=7):
    """Only opposite signed exact book movements; no automatic acceptance."""
    by_amount=defaultdict(list)
    for r in right:
        if r["eligible"] and r["journal_id"] not in claimed_right:by_amount[r["net"]].append(r)
    lc=Counter();rc=Counter()
    def scan():
        for a in left:
            if not a["eligible"] or a["journal_id"] in claimed_left:continue
            for b in by_amount[-a["net"]]:
                days=abs((a["day"]-b["day"]).days)
                if days<=window:
                    ref=bool(norm(a.get("number"))) and norm(a["number"])==norm(b.get("number"))
                    lc[a["journal_id"]]+=1;rc[b["journal_id"]]+=1
                    yield dict(left=a["journal_id"],right=b["journal_id"],days=days,score=60+(15 if days==0 else 0)+(25 if ref else 0))
    results=heapq.nsmallest(200,scan(),key=lambda x:(-x["score"],x["days"],x["left"],x["right"]))
    for x in results:x["ambiguous"]=lc[x["left"]]>1 or rc[x["right"]]>1
    return results

def csv_safe(value):
    if value is None:return ""
    if isinstance(value,(int,Decimal)):return str(value)
    s=str(value)
    return "'"+s if s.lstrip().startswith(("=","+","-","@")) or s.startswith(("\t","\r","\n")) else s
