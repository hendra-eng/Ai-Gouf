"""Optional authenticated, read-only staging smoke check. Never posts tasks.
Usage: python tests/smoke_action_center_v15.py --base http://localhost:8000 --company UUID
Set GOUF_V15_COOKIE or GOUF_V15_BEARER in the environment, not as CLI arguments.
Run against a quiet staging dataset to avoid concurrent queue changes.
"""
import argparse
import csv
import io
import os
import time
from uuid import UUID
import requests

DOCS=("review","ready","issues","aging","missing_evidence","awaiting_evidence")
BANK=("bank_unmatched","bank_low","bank_invalid")
TASKS=("my_tasks","overdue","due_today","unassigned","blocked","task_review")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base",required=True)
    parser.add_argument("--company",required=True,type=UUID)
    parser.add_argument("--module",default="all",choices=("all","sales","purchase","bank-cash","journal-entry","other"))
    args=parser.parse_args()
    session=requests.Session()
    cookie=os.environ.get("GOUF_V15_COOKIE")
    bearer=os.environ.get("GOUF_V15_BEARER")
    if cookie:session.headers["Cookie"]=cookie
    if bearer:session.headers["Authorization"]="Bearer "+bearer
    if not cookie and not bearer:parser.error("Set an authorized staging cookie or bearer token in the environment.")
    base=args.base.rstrip("/")+"/api/v1/transactions/advanced/action-center"
    common=dict(management_client_id=str(args.company),module=args.module,mode="month")
    def get(path,**extra):
        t=time.monotonic()
        # Never forward authentication to a different origin.
        r=session.get(base+path,params={**common,**extra},timeout=90,allow_redirects=False)
        if not r.ok or r.is_redirect:raise RuntimeError(f"{path}: HTTP {r.status_code}")
        print(f"{path} {time.monotonic()-t:.2f}s")
        return r
    def data(path,**extra):
        payload=get(path,**extra).json()
        if payload.get("status")!="success":raise RuntimeError(f"{path}: API returned error")
        return payload["data"]
    before=data("/summary")
    totals={}
    for queue in (*DOCS,*BANK,*TASKS):
        page=data("/queue",queue=queue,page=1)
        assert page["queue"]==queue and page["page"]==1
        assert len(page["rows"])<=30 and len(page["rows"])<=page["total"]
        assert bool(page["task_kind"])==(queue in DOCS)
        totals[queue]=page["total"]
        if queue in DOCS:
            fresh=data("/queue",queue=queue,only_new="true")
            assert fresh["total"]<=page["total"] and all(not r.get("task_id") for r in fresh["rows"])
            assert all(r["module"]!="bank-feed" for r in page["rows"])
        if queue in BANK:assert all(r["module"]=="bank-feed" for r in page["rows"])
        if queue in TASKS:assert all(r.get("resource_id") for r in page["rows"])
    after=data("/summary")
    if before["counts"]!=after["counts"] or before["today"]!=after["today"]:
        raise RuntimeError("Live counts changed during smoke check. Retry on quiet staging data.")
    assert totals==before["counts"], "Queue/card mismatch: "+str({q:(n,before["counts"].get(q)) for q,n in totals.items() if n!=before["counts"].get(q)})
    # Check a manageable export without printing any client data.
    q=min(totals,key=totals.get)
    if totals[q]<=5000:
        response=get("/queue.csv",queue=q)
        reader=csv.reader(io.StringIO(response.content.decode("utf-8-sig")))
        header=next(reader)
        assert header[0]=="queue" and "id" in header
        assert sum(1 for _ in reader)==totals[q]
    print("V15 read-only smoke check passed. 15 queue totals match cards.")
if __name__=="__main__":main()
