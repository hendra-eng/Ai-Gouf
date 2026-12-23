"""Regression tests for authorization lookup (without a database dependency)."""
import ast
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from uuid import UUID

MODULES = Path(__file__).resolve().parents[1] / "modules" / "transactions"
spec=importlib.util.spec_from_file_location("policy",MODULES/"final_access_policy.py")
policy=importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)

class HTTPException(Exception):
    def __init__(self,status_code,detail):
        self.status_code=status_code
        super().__init__(detail)
class Col:
    def __init__(self,key):self.key=key
    def __eq__(self,value):return (self.key,value)
    def is_(self,value):return (self.key,value)
def model(name,*columns):
    return SimpleNamespace(**{x:Col(name+"."+x) for x in columns})
db=SimpleNamespace(User=model("User","role","id_user","deleted_at","is_active"),Client=model("Client","id","deleted_at"),UserClientAccess=model("Access","client_id","user_id","active","access_role"))
def role_level(role):
    return {"tahap_3":3,"tahap_4":4,"tahap_5":5,"super_admin":999}.get(role,0)
def client_role_level(role):
    return {"client_lv_1":1,"client_lv_7":7,"client_lv_9":9}.get(role)
scope=dict(db=db,HTTPException=HTTPException,UUID=UUID,GLOBAL_ROLES=policy.GLOBAL_ROLES,company_level=policy.company_level,role_level=role_level,client_role_level=client_role_level)
tree=ast.parse((MODULES/"final_access.py").read_text())
fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="require_company")
exec(compile(ast.Module(body=[fn],type_ignores=[]),"<guard>","exec"),scope)
guard=scope["require_company"]
USER="00000000-0000-0000-0000-000000000001"
CID="00000000-0000-0000-0000-000000000002"
class Session:
    def __init__(self,live_role="tahap_5",company=True,member=None,no_mapping=False):
        self.rows={"User.role":SimpleNamespace(role=live_role) if live_role else None,"Client.id":(CID,) if company else None,"Access.access_role":SimpleNamespace(access_role=member) if member else None}
        self.no_mapping=no_mapping
        self.calls=[]
    def query(self,col):
        self.calls.append(col.key)
        if self.no_mapping and col.key=="Access.access_role":raise RuntimeError("Mapping table unavailable")
        return SimpleNamespace(filter=lambda *args:SimpleNamespace(first=lambda:self.rows[col.key]))
class Tests(unittest.TestCase):
    def test_admin_mapping_not_required(self):
        s=Session(no_mapping=True)
        self.assertEqual(guard({"id":USER,"role":"tahap_5"},CID,5,s),5)
        self.assertEqual(s.calls,["User.role","Client.id"])
    def test_stale_admin_token_still_requires_mapping(self):
        s=Session(live_role="tahap_3")
        with self.assertRaises(HTTPException) as ctx:guard({"id":USER,"role":"tahap_5"},CID,3,s)
        self.assertEqual(ctx.exception.status_code,403)
        self.assertIn("Access.access_role",s.calls)
    def test_viewer_no_write(self):
        s=Session(live_role="tahap_4",member="client_lv_9")
        with self.assertRaises(HTTPException) as ctx:guard({"id":USER,"role":"tahap_4"},CID,3,s)
        self.assertEqual(ctx.exception.status_code,403)
    def test_missing_live_user_denied(self):
        with self.assertRaises(HTTPException) as ctx:guard({"id":USER,"role":"tahap_5"},CID,1,Session(live_role=None))
        self.assertEqual(ctx.exception.status_code,403)
    def test_missing_company_denied(self):
        with self.assertRaises(HTTPException) as ctx:guard({"id":USER,"role":"tahap_5"},CID,1,Session(company=False))
        self.assertEqual(ctx.exception.status_code,404)
    def test_staff_is_scoped(self):
        self.assertEqual(guard({"id":USER,"role":"tahap_4"},CID,3,Session(live_role="tahap_4",member="client_lv_7")),3)
if __name__=="__main__":unittest.main()
