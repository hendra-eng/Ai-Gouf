"""Isolated policy tests, plus real GL/TB computation without application or DB."""
import ast, importlib.util, unittest
from pathlib import Path
from datetime import date
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Set

ROOT=Path(__file__).resolve().parents[1]/"modules"
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
p=load("integrity_policy",ROOT/"transactions"/"integrity_policy.py")
core=load("core",ROOT/"financial_statements"/"core.py")
tb=load("tb",ROOT/"financial_statements"/"trial_balance_core.py")
# Execute the actual GL calculation declarations, not router imports (which require DB).
tree=ast.parse((ROOT/"financial_statements"/"general_ledger_v1.py").read_text())
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name!="general_ledger" or isinstance(n,ast.Assign) and all(isinstance(t,ast.Name) and t.id not in {"router","logger"} for t in n.targets)]
namespace=dict(core=core,date=date,Any=Any,Dict=Dict,Iterable=Iterable,List=List,Optional=Optional,Set=Set)
exec(compile(ast.Module(body=nodes,type_ignores=[]),"<general-ledger computation>","exec"),namespace)
gl=namespace["susun_general_ledger"]
def row(j,code,d,c,source="sales",day=date(2026,1,3)):
    return dict(jurnal_id=j,sumber=source,nomor=j,tanggal=day,account_code=code,account_name=code,debit=d,kredit=c,status="posted",keterangan="test",pihak=None)
COA=[dict(acc_no="1100",account_name="Cash",account_classification="ASSET",normal_balance="DEBIT"),dict(acc_no="4100",account_name="Revenue",account_classification="REVENUE",normal_balance="CREDIT")]
class IntegrityTests(unittest.TestCase):
    def test_exact_balance(self):
        _,mods,issues=p.analyze_rows([row("A","1100",.1,0),row("A","1100",.2,0),row("A","4100",0,.3)],{"1100","4100"})
        self.assertEqual(mods["sales"]["debit"],Decimal(".30"));self.assertFalse(issues)
    def test_invalid_accounts_and_negative(self):
        _,_,issues=p.analyze_rows([row("A","X",-1,0),row("A","4100",0,2)],{"4100"})
        self.assertIn("NEGATIVE_AMOUNT",issues[0]["issues"]);self.assertIn("ACCOUNT_NOT_IN_COA",issues[0]["issues"]);self.assertIn("UNBALANCED",issues[0]["issues"])
    def test_no_aggregate_masking(self):
        _,_,issues=p.analyze_rows([row("A","1100",10,0),row("B","4100",0,10)],{"1100","4100"})
        self.assertEqual(len(issues),2)
    def test_duplicate_signature(self):
        rows=[row("A","1100",50,0),row("A","4100",0,50),row("B","1100",50,0,"journal_entry"),row("B","4100",0,50,"journal_entry")]
        self.assertEqual(len(p.duplicate_signatures(rows)),1)
        self.assertEqual(p.duplicate_signatures(rows[:2]),[])
    def test_vendor_counts_unique(self):
        self.assertEqual(p.rank_accounts([("one","a"),("one","a"),("two","a"),("two","b")]),(2,[("a",2),("b",1)]))
    def test_actual_gl_tb_across_five_modules(self):
        rows=[]
        for i,mod in enumerate(("sales","purchase","cash_bank","journal_entry","other"),1):
            rows.extend([row(mod,"1100",i*10,0,mod),row(mod,"4100",0,i*10,mod)])
        g=gl(rows,COA,date(2026,1,1),date(2026,1,31),"all");t=tb.susun_trial_balance(rows,COA,2026,1,"all")
        self.assertEqual(p.compare_activity(g,t),[])
        self.assertEqual(g["totals"]["debit"],150);self.assertTrue(t["balance_check"]["debit_equals_kredit"])
        self.assertEqual(t["totals"]["control_ytd"],0)
    def test_compare_mismatch(self):
        self.assertEqual(len(p.compare_activity({"accounts":[dict(account_code="1",total_debit=5,total_credit=0)]},{"groups":[]})),1)
    def test_nonfinite(self):
        _,_,issues=p.analyze_rows([row("A","1100",float("nan"),0)],{"1100"})
        self.assertIn("INVALID_AMOUNT",issues[0]["issues"])
if __name__=="__main__":unittest.main()
