"""Editable XLSX management pack; textual cells protected against formulas."""
from io import BytesIO
from decimal import Decimal
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from . import analytics_policy_v14 as p

def make_workbook(data,observation=None):
    w=Workbook();w.remove(w.active)
    def sheet(name,headers,rows,number_cols=()):
        ws=w.create_sheet(name);ws.append(headers)
        for row in rows:
            vals=list(row)
            for i in number_cols:
                if vals[i] is not None:
                    n=Decimal(str(vals[i]))
                    vals[i]=format(n,"f") if abs(n)>=Decimal("10000000000000") else n
            ws.append([x if i in number_cols else p.safe_text(x) for i,x in enumerate(vals)])
        ws.freeze_panes="A2";ws.auto_filter.ref=ws.dimensions
        for cell in ws[1]:
            cell.font=Font(bold=True,color="FFFFFF");cell.fill=PatternFill("solid",fgColor="17334B");cell.alignment=Alignment(wrap_text=True)
        ws.row_dimensions[1].height=30
        for i,col in enumerate(ws.columns,1):
            width=max((len(str(c.value or "")) for c in col),default=12)
            ws.column_dimensions[get_column_letter(i)].width=min(max(width+2,14),65)
        for row in ws.iter_rows(min_row=2):
            for c in row:
                if isinstance(c.value,str):c.data_type="s"
                if c.column-1 in number_cols:c.number_format='#,##0.00;[Red](#,##0.00);-'
        return ws
    period=data["period"]
    definitions=[
        ("Company ID",data["company_id"]),("Period start",period["start"]),("Period end",period["end"]),("Module",period["module"]),
        ("Observed on (Asia/Makassar)",data["observed_on"]),("Prior comparison start",period["previous_start"]),("Prior comparison end",period["previous_end"]),
        ("Cohort","Current source status, transaction/document date in selected interval. Not historical point-in-time status."),
        ("Comparison","Immediately preceding equal-length interval, current source state."),
        ("Amount","Current posted, partial, paid document header amounts by module and currency. Not revenue, expenses, profit, cash flow or consolidated amounts."),
        ("Large numbers","Values at or above 10 trillion are kept as exact text to avoid Excel 15-digit precision loss."),
        ("Activity","Stored created_at / posted_at in interval for surviving non-opening records; timestamp may be missing or overwritten. Not full event history."),
        ("Backlog","Current attention records through observed_on including undated; includes rejected/unknown. Age based on document date, not staff turnaround."),
        ("Evidence","Current V9 requirements and verified registered files; not evidence validity certification."),
        ("Bank","Company-wide raw native bank feed statuses; matched is not necessarily valid reconciliation."),
        ("Tasks","Current tasks, selected module if filtered; due relative to observed_on."),
        ("Tax / closing","Company-wide whole months intersecting interval; recorded observations only, not compliance or close certification."),
        ("Other controls","Correction, settlement and import register statuses current; import targets and feedback by activity timestamp."),
        ("Intercompany","Omitted from shared snapshots/export because cross-company access differs per user."),
    ]
    if observation:definitions.extend([("Snapshot ID",observation["id"]),("Captured by",observation["captured_by_name"]),("Captured at",str(observation["created_at"])),("Review note",observation["note"])])
    sheet("Read me",["Definition","Value"],definitions)
    sheet("KPIs",["Metric","Value"],data["summary"].items(),(1,))
    sheet("Modules",["Module","Total",*p.BUCKETS,"Posted share %","Prior count","Count change"],([x["module"],x["total"],*[x["counts"][k] for k in p.BUCKETS],x["posted_share"],x["comparison"]["previous"],x["comparison"]["delta"]] for x in data["modules"]),tuple(range(1,11)))
    sheet("Document amounts",["Module","Currency","Posted document amount","Posted rows without amount (module)"],([x["module"],a["currency"],a["amount"],x.get("missing_posted_amount",0)] for x in data["modules"] for a in x["amounts"]),(2,3))
    sheet("Native statuses",["Module","Native status","Count"],([x["module"],k,v] for x in data["modules"] for k,v in x["statuses"].items()),(2,))
    sheet("Trend",["From","To","Documents","Posted documents (current)","Created activity","Posted timestamp activity",*p.MODULES],([x["start"],x["end"],x["documents"],x["posted_documents"],x["created"],x["posted_activity"],*[x["modules"][m] for m in p.MODULES]] for x in data["trend"]["rows"]),tuple(range(2,11)))
    sheet("Backlog",["Module","Total",*p.ACTIVE,*p.AGES],([x["module"],x["total"],*[x["buckets"][k] for k in p.ACTIVE],*[x["ages"][k] for k in p.AGES]] for x in data["backlog"]),tuple(range(1,11)))
    sheet("Evidence",["Module","Complete","Missing","Awaiting review","Not configured","Configured","Complete %"],([x["module"],x["complete"],x["missing"],x["awaiting_review"],x["not_configured"],x["configured"],x["coverage_share"]] for x in data["evidence"]),tuple(range(1,7)))
    sheet("Bank",["Metric","Count"],list(data["bank"]["counts"].items())+[(k,v) for k,v in data["bank"].items() if k!="counts"],(1,))
    sheet("Tasks",["Metric","Count"],list(data["tasks"]["counts"].items())+[(k,data["tasks"][k]) for k in ("active","overdue","due_today","unassigned","ready_for_review")],(1,))
    sheet("Team workload",["Assignee ID","Assignee","Active","Overdue","Ready for review"],([x["assignee_id"],x["assignee_name"],x["active"],x["overdue"],x["review"]] for x in data["tasks"]["workload"]),(2,3,4))
    sup=data["support"]
    controls=[]
    for k in ("corrections","settlements","imports","feedback","review_cases","tax_exceptions","filings"):
        controls.extend((k,st,n) for st,n in sup[k].items())
    controls.extend(("summary",k,sup[k]) for k in ("import_targets_period","active_rules","tax_entries"))
    sheet("Workflow controls",["Register","Status or metric","Count"],controls,(2,))
    sheet("Closing months",["Month","Monthly lock","Fiscal locked","Fiscal partial","Last close snapshot status","Last close observation","Last tax checkpoint"],([x["month"],x["monthly_locked"],x["fiscal_locked"],x["fiscal_partial"],(x["close_snapshot"] or {}).get("status"),(x["close_snapshot"] or {}).get("created_at"),x["tax_checkpoint"]] for x in sup["months"]))
    out=BytesIO();w.save(out);return out.getvalue()
