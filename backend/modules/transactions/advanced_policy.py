"""Small deterministic helpers (no DB dependency)."""
from decimal import Decimal
from datetime import date
from calendar import monthrange

REVIEW = {"draft","review","pending","pending_review","pending_approval","submitted"}
READY = {"approved","pending_posting"}
ISSUES = {"exception","rejected","error"}
POSTED = {"posted","partial","paid"}

def next_occurrence(day, anchor):
    year, month = day.year + (day.month == 12), day.month % 12 + 1
    return date(year,month,min(anchor,monthrange(year,month)[1]))

def cash_match(bank_debit, bank_credit, book_debit, book_credit):
    """Bank statement credit = cash in; accounting debit = cash in."""
    bd,bc,jd,jc=map(lambda x:Decimal(str(x or 0)),(bank_debit,bank_credit,book_debit,book_credit))
    return all(x>=0 for x in (bd,bc,jd,jc)) and (bd>0)!=(bc>0) and (jd>0)!=(jc>0) and bc==jd and bd==jc

def duplicate_reason(a,b):
    if a["id"]==b["id"] and a["module"]==b["module"]: return None
    def norm(x): return str(x or "").strip().casefold()
    if a["currency"]!=b["currency"]: return None
    refs_a={norm(a.get("number")),norm(a.get("reference"))}-{""}
    refs_b={norm(b.get("number")),norm(b.get("reference"))}-{""}
    same_amount=Decimal(str(a["amount"] or 0))==Decimal(str(b["amount"] or 0)) and Decimal(str(a["amount"] or 0))>0
    if refs_a & refs_b and same_amount: return "Same document reference and amount"
    if refs_a & refs_b: return "Same document reference (amount differs)"
    party=norm(a.get("party"))
    if a["module"]==b["module"] and party and party==norm(b.get("party")) and same_amount and a.get("day") and b.get("day") and abs((a["day"]-b["day"]).days)<=7:
        return "Same party and amount within 7 days"
    return None

def canonical_pair(a_module,a_id,b_module,b_id):
    return tuple(sorted(((a_module,str(a_id)),(b_module,str(b_id)))))
