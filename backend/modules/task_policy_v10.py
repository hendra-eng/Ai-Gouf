"""Deterministic work coordination policy; never changes accounting state."""
from datetime import date,datetime
from decimal import Decimal
from hashlib import sha256
from uuid import UUID
import json

MODULES=("sales","purchase","bank-cash","journal-entry","other")
ACTIVE=("open","in_progress","blocked","ready_for_review")
TERMINAL=("completed","cancelled")
STATUSES=ACTIVE+TERMINAL
PRIORITIES=("low","normal","high","urgent")
MAX_BULK=30
MAX_EXPORT=5000
TEMPLATES={
    "review":(
        ("source","Read source transaction and supporting reference"),
        ("accounts","Check date, amount, classification and account mapping"),
        ("controls","Check native approval and posting controls"),
        ("result","Record findings and required follow-up"),
    ),
    "correction":(
        ("identify","Identify the discrepancy and affected transaction"),
        ("support","Confirm correct treatment and supporting evidence"),
        ("native","Perform or request correction through the native workflow"),
        ("recheck","Recheck the result and document remaining issues"),
    ),
    "evidence":(
        ("requirements","Review company evidence policy and required categories"),
        ("register","Register available supporting documents or record missing evidence"),
        ("review","Request independent document review where required"),
        ("result","Document evidence coverage and remaining exceptions"),
    ),
    "reconciliation":(
        ("compare","Compare source record with statement or underlying schedule"),
        ("difference","Investigate and document timing or amount differences"),
        ("native","Use native reconciliation or settlement workflow when applicable"),
        ("result","Confirm remaining unmatched items and follow-up"),
    ),
    "follow_up":(
        ("request","Identify the required information or responsible party"),
        ("follow","Perform follow-up and record the response"),
        ("result","Record outcome, unresolved issues or next action"),
    ),
}
KINDS=tuple(TEMPLATES)

def effective_level(firm_level,client_level,global_user=False):
    """Firm role remains the upper bound; auditor/viewer and unknown mappings cannot work tasks."""
    if firm_level<3:return 0
    if global_user:return firm_level
    if not isinstance(client_level,int) or not 1<=client_level<=7:return 0
    return min(firm_level,4 if client_level<=4 else 3)

def normalize_sources(sources):
    if not 1<=len(sources)<=MAX_BULK:raise ValueError("Select 1–30 unique transaction sources.")
    normalized=[]
    for module,ident in sources:
        if module not in MODULES:raise ValueError("Unsupported transaction module.")
        try:ident=str(UUID(str(ident)))
        except (ValueError,TypeError):raise ValueError("Invalid transaction identity.")
        normalized.append((module,ident))
    if len(set(normalized))!=len(normalized):raise ValueError("Duplicate source selection.")
    return sorted(normalized)

def checklist(kind):
    if kind not in TEMPLATES:raise ValueError("Unknown task type.")
    return [{"key":key,"label":label,"done":False} for key,label in TEMPLATES[kind]]

def checked_items(items,keys):
    if not isinstance(keys,list) or any(not isinstance(x,str) for x in keys) or len(set(keys))!=len(keys):raise ValueError("Invalid checklist selection.")
    allowed={x["key"] for x in items}
    if not set(keys)<=allowed:raise ValueError("Unknown checklist item.")
    return [{**x,"done":x["key"] in keys} for x in items]

def progress(items):
    return {"done":sum(bool(x["done"]) for x in items),"total":len(items)}

def all_checked(items):
    return bool(items) and all(x["done"] for x in items)

def note_text(note):
    if not isinstance(note,str) or not 5<=len(note.strip())<=1000:raise ValueError("Provide a work note or reason of 5–1,000 characters.")
    return note.strip()

def actions(status,actor_id,assignee_id,creator_id,level,source_available=True):
    """Input users work on their own assignment; managers coordinate, independently close."""
    if level<3:return []
    manager=level>=4
    own=bool(assignee_id and str(actor_id)==str(assignee_id))
    creator=str(actor_id)==str(creator_id)
    if status in TERMINAL:
        return ["reopen"] if manager and source_available else []
    if status not in ACTIVE:return []
    if not source_available:return ["cancel"] if manager else []
    result=[]
    if manager:
        result+=["assign","cancel"]
        if status!="ready_for_review":result.append("plan")
    if not assignee_id and status=="open":result.append("claim")
    if own:
        if status in ("open","blocked"):result.append("start")
        if status in ("open","in_progress"):result.append("block")
        if status in ("open","in_progress","blocked"):result.append("checklist")
        if status=="in_progress":result.append("submit")
        if status=="ready_for_review":result.append("resume")
    if manager and status=="ready_for_review" and not own:result+=["complete","return"]
    if manager or own or creator:result.append("comment")
    return result

def due_state(status,due,day):
    if status in TERMINAL:return "closed"
    if due is None:return "no_due"
    if due<day:return "overdue"
    if due==day:return "today"
    return "upcoming"

def json_scalar(value):
    if isinstance(value,(date,datetime)):return value.isoformat()
    if isinstance(value,Decimal):return format(value,"f")
    if isinstance(value,UUID):return str(value)
    return value

def source_snapshot(record,edited=None,evidence=None):
    """Bounded header snapshot; not a fingerprint of the general ledger or all source lines."""
    snap={k:json_scalar(record.get(k)) for k in ("module","id","number","day","reference","party","description","amount","currency","status")}
    snap["edited_at"]=json_scalar(edited)
    if evidence is not None:snap["evidence"]=evidence
    return snap

def digest(snapshot):
    return sha256(json.dumps(snapshot,sort_keys=True,ensure_ascii=False,separators=(",",":"),default=str).encode()).hexdigest()

def verify_transition(state,action,actor_id,level,source_available,items,note,current_fingerprint=None):
    note_text(note)
    if action not in actions(state["status"],actor_id,state.get("assignee_id"),state["created_by"],level,source_available):
        raise PermissionError("This work action is not allowed for the current assignment or status.")
    if action in ("submit","complete") and not all_checked(items):raise ValueError("Complete the entire checklist before submitting or closing the task.")
    if action=="complete":
        if not state.get("submitted_fingerprint") or not current_fingerprint or state["submitted_fingerprint"]!=current_fingerprint:
            raise ValueError("Source header or evidence changed after submission. Return the task to its assignee for a fresh review.")
        if str(state.get("submitted_by"))==str(actor_id):raise PermissionError("A submitter cannot complete their own work review.")
    return {
        "claim":"open","assign":"open","start":"in_progress","block":"blocked","submit":"ready_for_review",
        "resume":"in_progress","return":"in_progress","complete":"completed","cancel":"cancelled","reopen":"open",
    }.get(action,state["status"])

def csv_safe(value):
    s="" if value is None else str(value)
    return "'"+s if s.lstrip().startswith(("=","+","-","@")) or s.startswith(("\t","\r","\n")) else s
