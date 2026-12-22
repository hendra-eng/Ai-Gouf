"""V7 XLSX closing evidence pack (live or immutable snapshot), no accounting writes."""
from datetime import date,datetime
from decimal import Decimal,InvalidOperation
from io import BytesIO
import json
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment,Font,PatternFill
from openpyxl.utils import get_column_letter
from .intelligence_policy import stable
LIMIT=200000
NUMFMT='#,##0.00;[Red](#,##0.00);-'
def _numeric(x):
    if x is None:return None
    try:n=Decimal(str(x))
    except (InvalidOperation,ValueError):return str(x)
    if not n.is_finite():return str(x)
    # Excel has 15 significant digits. Preserve longer exact Decimal as text.
    return float(n) if len(n.normalize().as_tuple().digits)<=15 else format(n,"f")
def _cell(ws,value,money=False,header=False):
    value=_numeric(value) if money else value
    if isinstance(value,str):value=ILLEGAL_CHARACTERS_RE.sub("",value)
    c=WriteOnlyCell(ws,value=value)
    if isinstance(c.value,str):c.data_type="s" # even formula-looking imported text stays literal.
    if header:
        c.font=Font(color="FFFFFF",bold=True);c.fill=PatternFill("solid",fgColor="18334B");c.alignment=Alignment(vertical="center")
    elif money and isinstance(c.value,(float,int)):c.number_format=NUMFMT
    return c
def _sheet(wb,name,headers,widths,rows,money_cols=()):
    ws=wb.create_sheet(name);ws.freeze_panes="A2"
    for i,w in enumerate(widths,1):ws.column_dimensions[get_column_letter(i)].width=w
    ws.append([_cell(ws,h,header=True) for h in headers]);n=1
    for row in rows:
        if n>=LIMIT:raise ValueError("Export row limit reached; use CSV or review a smaller month.")
        ws.append([_cell(ws,v,j in money_cols) for j,v in enumerate(row)]);n+=1
    ws.auto_filter.ref=f"A1:{get_column_letter(len(headers))}{n}"
def _chunks(x):
    t=stable(x)
    return [t[i:i+28000] for i in range(0,len(t),28000)] or [""]
def workbook_bytes(report,meta=None):
    fs=report["findings"];r=report["readiness"]
    if sum(len(f["references"]) for f in fs)>LIMIT-1:raise ValueError("Evidence reference export exceeds safe row limit. Use findings CSV.")
    wb=Workbook(write_only=True)
    summary=[("Report month",report["month"]),("Accounting cutoff",str(report["as_of"])),("Readiness",r["status"]),("Complete scan",str(r["complete"])),("Period ended",str(r["period_ended"])),("Live blockers",r["blockers"]),("Warnings to review",r["open_warnings"]),("Warnings acknowledged",r["acknowledged"]),("Manual check pending",r["manual_pending"]),("Source rows",report["source_rows"]),("History rows",report["history_rows"]),("Official journals",report["ledger_journal_count"]),("Period lock",report.get("period_lock") or "Open"),("Scan digest",report["digest"]),("Source digest",report["source_digest"]),("Ledger digest",report["ledger_digest"]),("Open-item digest",report.get("open_item_digest","")),("Bank digest",report.get("bank_digest","")),("Mode","Saved evidence" if meta else "Live scan"),("Snapshot ID",str(meta["id"]) if meta else ""),("Snapshot reviewer",str(meta.get("actor_name") or meta.get("actor_id") or "") if meta else ""),("Snapshot note",meta.get("note") if meta else ""),("Scope","Current workflow status; accounting values dated through cutoff. Historical comparison approximately six months."),("Limit","This is review evidence, not a statutory return, approval to close or independent audit."),("Numeric precision","Amounts over 15 significant digits are exported as exact text.")]
    _sheet(wb,"Summary",["Measure","Value"],[28,90],summary)
    _sheet(wb,"Exceptions",["Severity","Rule","Finding","Detail","Recommended action","State","Reviewer","Review note","Key","Fingerprint"],[12,26,38,65,70,20,30,65,68,68],(
        (f["severity"],f["rule"],f["title"],f["detail"],f["action"],f["review_status"],(f.get("review") or {}).get("actor_name") or (f.get("review") or {}).get("actor_id"),(f.get("review") or {}).get("note"),f["key"],f["fingerprint"]) for f in fs))
    _sheet(wb,"Sources",["Finding key","Module","Source ID","Number","Date","Counterparty","Book amount","Currency","Status"],[68,19,42,32,14,34,22,12,19],(
        (f["key"],x["module"],str(x["id"]),x.get("number"),str(x["day"]) if x.get("day") else None,x.get("party"),x.get("amount"),x.get("currency"),x.get("status")) for f in fs for x in f["references"]),{6})
    _sheet(wb,"Rule Evidence",["Finding key","Part","Evidence JSON (join parts)"],[68,12,100],(
        (f["key"],i,c) for f in fs for i,c in enumerate(_chunks(f.get("evidence",{})),1)))
    _sheet(wb,"AR AP",["Side","Control account","Documents","Open items","GL","Difference","Shared control"],[16,25,14,22,22,22,18],(
        (x["module"],x["account"],x["count"],x["subledger"],x["ledger"],x["difference"],str(x["shared"])) for x in report["arap"]),{3,4,5})
    _sheet(wb,"Bank",["Account","Name","GL","Statement closing","Difference","Statements"],[24,38,22,22,22,14],(
        (x["account"],x["name"],x["ledger"],x["statement_balance"],x["difference"],x["statements"]) for x in report["bank_balances"]),{2,3,4})
    _sheet(wb,"Checklist",["Check","Reviewed","Note","Reviewer ID","Updated"],[30,14,70,42,32],(
        (x["key"],"Yes" if x["done"] else "No",x.get("note"),str(x["actor_id"]) if x.get("actor_id") else None,str(x["updated_at"]) if x.get("updated_at") else None) for x in report["manual_checks"]))
    _sheet(wb,"Ledger Activity",["Source","Journals","Lines","Debit","Credit","Issues"],[25,16,16,22,22,16],(
        (k,v["journals"],v["lines"],v["debit"],v["credit"],v["issues"]) for k,v in sorted(report["ledger_module_totals"].items())),{3,4})
    buf=BytesIO();wb.save(buf);return buf.getvalue()
