"""Pure helpers for transaction workspace and journal entry input."""
from decimal import Decimal, InvalidOperation
FINAL = {"posted", "paid", "partial"}
REVIEW = {"draft", "review", "pending", "pending_review", "pending_approval", "submitted"}
READY = {"approved", "pending_posting"}
ISSUES = {"exception", "rejected", "error"}

TERMINAL = {"cancelled", "void", "reversed"}

def summarize_statuses(counts):
    groups = {"review": REVIEW, "ready": READY, "issues": ISSUES, "posted": FINAL, "terminal": TERMINAL}
    raw = {}
    for k,v in counts.items():
        key=str(k or "").strip().lower()
        raw[key]=raw.get(key,0)+int(v)
    result = {label: sum(raw.get(s,0) for s in statuses) for label,statuses in groups.items()}
    result["total"] = sum(raw.values())
    result["other"] = result["total"] - sum(result[k] for k in groups)
    return result

def validate_je_lines(lines):
    """Exact cents, at least 2 rows, one positive side per row, balanced."""
    if len(lines)<2:
        return "At least two journal lines are required."
    debit=credit=Decimal(0)
    for i,line in enumerate(lines,1):
        if not str(line.get("account_code") or "").strip():
            return f"Line {i}: account code is required."
        try:
            d,c=(Decimal(str(line.get(k,0))) for k in ("debit","credit"))
            if any(not n.is_finite() or n<0 or n != n.quantize(Decimal(".01")) for n in (d,c)):
                return f"Line {i}: amounts must be non-negative with at most two decimals."
        except (InvalidOperation,ValueError,TypeError):
            return f"Line {i}: invalid amount."
        if (d>0)==(c>0):
            return f"Line {i}: enter one positive debit or credit."
        debit+=d;credit+=c
    if debit!=credit or debit<=0:
        return f"Journal is not balanced: debit {debit}, credit {credit}."
    return None
