"""V6 accounting policy, independent of persistence."""
from decimal import Decimal
from datetime import date
ZERO=Decimal("0.00")
CENT=Decimal("0.01")
KINDS={"credit_note","debit_note","return","write_off","advance_apply","advance_refund","reallocate"}
def amount(v):
    n=Decimal(str(v))
    if not n.is_finite() or n.quantize(CENT)!=n or n<=0:raise ValueError("Use a positive amount with at most two decimals.")
    return n
def effects(kind,module,n):
    """Signed change to (source invoice, target invoice) outstanding, not cash receipts."""
    if module not in ("sales","purchase") or kind not in KINDS:raise ValueError("Invalid operation.")
    n=amount(n)
    if kind=="reallocate":return n,-n
    if kind=="advance_refund":return ZERO,ZERO
    if kind=="write_off" and module!="sales":raise ValueError("Write-off is for receivables only.")
    if kind=="credit_note":return (-n if module=="sales" else n),ZERO
    if kind=="debit_note":return (n if module=="sales" else -n),ZERO
    return -n,ZERO
def assert_capacity(balance,delta):
    if balance+delta<ZERO:raise ValueError("This operation would create a negative open-item balance.")
def as_of_delta(events,per):
    return sum((n for d,n in events if d<=per),ZERO)
def journal_sides(module,delta,control,offset):
    """A debit increases AR; a credit increases AP. Contra is the opposite."""
    if control==offset or delta==ZERO:raise ValueError("Select distinct accounts and a nonzero impact.")
    d=abs(delta)
    debit=(module=="sales")==(delta>0)
    return [(control,d if debit else ZERO,ZERO if debit else d),(offset,ZERO if debit else d,d if debit else ZERO)]
def refund_sides(module,n,advance,bank):
    n=amount(n)
    if advance==bank:raise ValueError("Advance and bank accounts must differ.")
    return [(advance,n,ZERO),(bank,ZERO,n)] if module=="sales" else [(bank,n,ZERO),(advance,ZERO,n)]
def reallocation_sides(module,n,source_control,target_control):
    if source_control==target_control:return []
    return journal_sides(module,amount(n),source_control,target_control)
