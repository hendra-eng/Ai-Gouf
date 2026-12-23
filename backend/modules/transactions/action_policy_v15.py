"""V15 Daily Action Center queue definitions and pure validation."""
from datetime import date, timedelta

MODULES=("sales","purchase","bank-cash","journal-entry","other")
# Each queue is independent: a source may appear in multiple queues.
QUEUES={
    "review":("documents","review"),
    "ready":("documents","review"),
    "issues":("documents","correction"),
    "aging":("documents","follow_up"),
    "missing_evidence":("documents","evidence"),
    "awaiting_evidence":("documents","evidence"),
    "bank_unmatched":("bank",None),
    "bank_low":("bank",None),
    "bank_invalid":("bank",None),
    "my_tasks":("tasks",None),
    "overdue":("tasks",None),
    "due_today":("tasks",None),
    "unassigned":("tasks",None),
    "blocked":("tasks",None),
    "task_review":("tasks",None),
}
MAX_VIEWS=20
MAX_EXPORT=5000
PAGE_SIZE=30
AGE_DAYS=31
def period(mode,start,end,today):
    if mode=="month":return today.replace(day=1),today
    if mode=="last30":return today-timedelta(days=29),today
    if mode not in ("custom","header") or not isinstance(start,date) or not isinstance(end,date) or start.year<1901 or end<start or end>today or (end-start).days>=366:
        raise ValueError("Select a valid non-future custom period of up to 366 days.")
    return start,end

def validate_filters(queue,module,only_new,q):
    if queue not in QUEUES or module not in ("all",*MODULES):raise ValueError("Invalid queue or transaction module.")
    if only_new and QUEUES[queue][0]!="documents":raise ValueError("Unassigned follow-up filtering applies to document queues only.")
    if not isinstance(q,str) or len(q)>150 or "\x00" in q:raise ValueError("Search must contain at most 150 characters.")
    return q.strip()

def name(value):
    if not isinstance(value,str) or not 1<=len(value.strip())<=80 or any(ord(x)<32 for x in value):raise ValueError("Enter a view name of 1–80 characters.")
    return value.strip()

def aging(day,today):
    return day is None or (today-day).days>=AGE_DAYS

def task_due(status,due,today):
    if status not in ("open","in_progress","blocked","ready_for_review"):return "closed"
    if due is None:return "no_due"
    return "overdue" if due<today else "today" if due==today else "upcoming"

def safe_csv(value):
    if isinstance(value,str) and (value.lstrip().startswith(("=","+","-","@")) or value.startswith(("\t","\r","\n"))):return "'"+value
    return value

def view_payload(queue,module,mode,start,end,only_new,q,today):
    q=validate_filters(queue,module,only_new,q)
    start,end=period(mode,start,end,today)
    return dict(queue=queue,module=module,mode=mode,start=start.isoformat() if mode=="custom" else None,end=end.isoformat() if mode=="custom" else None,only_new=only_new,q=q)
