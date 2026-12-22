"""Deterministic, decimal-based accounting diagnostics. No database dependency."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

CENT=Decimal("0.01")
ZERO=Decimal("0.00")
def money(value):
    x=Decimal(str(value if value is not None else 0))
    if not x.is_finite():raise ValueError("Non-finite amount")
    return x.quantize(CENT,rounding=ROUND_HALF_UP)

def analyze_rows(rows, known_codes):
    journals={}
    for b in rows:
        key=str(b["jurnal_id"])
        j=journals.setdefault(key,{"id":key,"module":b["sumber"],"number":b.get("nomor"),"date":b.get("tanggal"),"debit":ZERO,"credit":ZERO,"lines":0,"issues":set()})
        j["lines"]+=1
        code=str(b.get("account_code") or "").strip()
        if not code or code not in known_codes:j["issues"].add("ACCOUNT_NOT_IN_COA")
        try:d,c=money(b.get("debit")),money(b.get("kredit"))
        except (ValueError,InvalidOperation):j["issues"].add("INVALID_AMOUNT");continue
        if d<0 or c<0:j["issues"].add("NEGATIVE_AMOUNT")
        if d!=0 and c!=0:j["issues"].add("BOTH_SIDES")
        j["debit"]+=d;j["credit"]+=c
    modules=defaultdict(lambda:{"journals":0,"lines":0,"debit":ZERO,"credit":ZERO,"issues":0})
    issues=[]
    for j in journals.values():
        if j["debit"]!=j["credit"]:j["issues"].add("UNBALANCED")
        if j["lines"]<2 or not j["debit"] or not j["credit"]:j["issues"].add("INCOMPLETE_JOURNAL")
        t=modules[j["module"]];t["journals"]+=1;t["lines"]+=j["lines"];t["debit"]+=j["debit"];t["credit"]+=j["credit"]
        if j["issues"]:
            t["issues"]+=1;issues.append({**j,"issues":sorted(j["issues"])})
    return journals,dict(modules),issues

def compare_activity(gl,tb):
    g={str(a["account_code"]):(money(a["total_debit"]),money(a["total_credit"])) for a in gl["accounts"]}
    t={str(a["account_code"]):(money(a["total_debit"]),money(a["total_kredit"])) for group in tb["groups"] for a in group["accounts"]}
    result=[]
    for code in sorted(g.keys()|t.keys()):
        a,b=g.get(code,(ZERO,ZERO)),t.get(code,(ZERO,ZERO))
        if a!=b:result.append(dict(account_code=code,gl_debit=a[0],gl_credit=a[1],tb_debit=b[0],tb_credit=b[1]))
    return result

def rank_accounts(rows):
    """One vote per posted document/account, not per repeated item."""
    counts=defaultdict(set)
    for document,code in rows:
        if code:counts[code].add(document)
    total=len({document for document,_ in rows})
    return total,sorted([(k,len(v)) for k,v in counts.items()],key=lambda x:(-x[1],x[0]))

def duplicate_signatures(rows):
    """Cross-module duplicate candidates only; same day + same nonzero account totals."""
    by_journal={}
    for r in rows:
        if r.get("sumber") not in {"sales","purchase","cash_bank","journal_entry","other"}:continue
        if not r.get("tanggal") or not r.get("account_code"):continue
        j=by_journal.setdefault(r["jurnal_id"],{"module":r["sumber"],"number":r.get("nomor"),"day":r["tanggal"],"accounts":defaultdict(lambda:[ZERO,ZERO])})
        try:
            v=j["accounts"][r["account_code"]];v[0]+=money(r.get("debit"));v[1]+=money(r.get("kredit"))
        except (ValueError,InvalidOperation):continue
    by_signature=defaultdict(list)
    for ident,j in by_journal.items():
        sig=tuple(sorted((k,v[0],v[1]) for k,v in j["accounts"].items() if v[0] or v[1]))
        if len(sig)<2 or not sum(v[1] for v in sig) or sum(v[1] for v in sig)!=sum(v[2] for v in sig):continue
        by_signature[(j["day"],sig)].append({"id":ident,"module":j["module"],"number":j["number"],"day":j["day"]})
    return [group for group in by_signature.values() if len({j["module"] for j in group})>1]
