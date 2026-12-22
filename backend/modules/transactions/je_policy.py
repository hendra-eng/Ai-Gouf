"""Pure accounting-control calculations, independently testable without a DB."""
from datetime import date
from calendar import monthrange
from decimal import Decimal
from statistics import median

def next_month(d, day=1):
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return date(y, m, min(day, monthrange(y, m)[1]))

def signature(lines):
    return sorted((x.account_code, Decimal(x.debit or 0), Decimal(x.credit or 0)) for x in lines)

def amount_outlier(amount, amounts):
    samples = [Decimal(a) for a in amounts if a and a > 0]
    if len(samples) < 5:
        return None
    base = median(samples)
    return base if base > 0 and amount > 3 * base else None

def reversal_amounts(debit, credit):
    return credit, debit

def independent_approval(creator, approver):
    return bool(creator and approver and str(creator) != str(approver))
