"""Offline V9 policy and audit-pack tests; no database or external service."""
import importlib.util,sys,types,unittest,zipfile,json,csv
from datetime import date
from pathlib import Path
from hashlib import sha256
from io import BytesIO,StringIO
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[1]/"modules"/"transactions"
package=types.ModuleType("v9_evidence_test");package.__path__=[str(ROOT)];sys.modules[package.__name__]=package
def load(name):
    spec=importlib.util.spec_from_file_location(package.__name__+"."+name,ROOT/(name+".py"))
    mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod);return mod
p=load("evidence_policy_v9");export=load("evidence_export_v9")
PDF=b"%PDF-1.7\nfixture\n"
def doc(category,status):return dict(category=category,status=status)
def office(name="xl/workbook.xml",extra=None):
    buf=BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        z.writestr("[Content_Types].xml","<Types/>");z.writestr(name,"<root/>")
        if extra:z.writestr(extra,b"fixture")
    return buf.getvalue()
def fixture(raw=PDF,name="invoice.pdf"):
    ident=str(uuid4())
    return dict(files=[dict(id=ident,category="invoice",status="verified",revision=2,filename=name,sha256=sha256(raw).hexdigest(),size_bytes=len(raw),origin="upload",uploaded_by=str(uuid4()),uploaded_at="2026-12-22",events=[{"action":"verify","revision":2}])],record={"module":"sales","number":"INV-1"})
class PolicyTests(unittest.TestCase):
    def test_valid_pdf_and_checksum(self):
        name,mime,checksum=p.validate_file("invoice.PDF",PDF)
        self.assertEqual(name,"invoice.pdf");self.assertEqual(mime,"application/pdf");self.assertEqual(checksum,sha256(PDF).hexdigest())
    def test_safe_basename(self):
        self.assertEqual(p.safe_filename(r"..\private\invoice.pdf"),"invoice.pdf")
        self.assertEqual(p.safe_filename("a:b?.pdf"),"a_b_.pdf")
    def test_unknown_type(self):
        with self.assertRaises(ValueError):p.validate_file("file.exe",PDF)
    def test_mismatched_signature(self):
        with self.assertRaisesRegex(ValueError,"signature"):p.validate_file("file.pdf",b"<html>")
    def test_empty_file(self):
        with self.assertRaisesRegex(ValueError,"nonempty"):p.validate_file("file.pdf",b"")
    def test_limit(self):
        with self.assertRaisesRegex(ValueError,"10 MB"):p.validate_file("file.pdf",b"x"*(p.MAX_FILE+1))
    def test_png_and_jpeg(self):
        self.assertEqual(p.validate_file("picture.png",b"\x89PNG\r\n\x1a\n")[1],"image/png")
        self.assertEqual(p.validate_file("picture.jpg",b"\xff\xd8\xff")[1],"image/jpeg")
    def test_office_valid(self):
        self.assertEqual(p.validate_file("a.xlsx",office())[0],"a.xlsx")
        self.assertEqual(p.validate_file("a.docx",office("word/document.xml"))[0],"a.docx")
    def test_office_wrong_type(self):
        with self.assertRaises(ValueError):p.validate_file("a.docx",office())
    def test_office_macro(self):
        with self.assertRaisesRegex(ValueError,"macro"):p.validate_file("a.xlsx",office(extra="xl/vbaProject.bin"))
    def test_office_path_traversal(self):
        with self.assertRaisesRegex(ValueError,"unsafe"):p.validate_file("a.xlsx",office(extra="../danger"))
    def test_categories(self):
        self.assertEqual(p.category_set(["tax_document","invoice"]),["invoice","tax_document"])
        for bad in (["invoice","invoice"],["whatever"]):
            with self.assertRaises(ValueError):p.category_set(bad)
    def test_no_policy_not_complete(self):
        self.assertEqual(p.coverage([], [doc("invoice","verified")])["state"],"not_configured")
    def test_missing_before_pending(self):
        c=p.coverage(["invoice","contract"],[doc("invoice","pending")])
        self.assertEqual(c["state"],"missing");self.assertEqual(c["missing"],["contract"]);self.assertEqual(c["awaiting"],["invoice"])
    def test_pending_only(self):
        self.assertEqual(p.coverage(["invoice"],[doc("invoice","pending")])["state"],"awaiting_review")
    def test_complete(self):
        self.assertEqual(p.coverage(["invoice"],[doc("invoice","verified"),doc("invoice","pending")])["state"],"complete")
    def test_withdrawn_and_rejected_do_not_satisfy(self):
        c=p.coverage(["invoice"],[doc("invoice","rejected"),doc("invoice","withdrawn")])
        self.assertEqual(c["missing"],["invoice"]);self.assertEqual(c["counts"]["withdrawn"],1)
    def test_maker_checker(self):
        with self.assertRaises(PermissionError):p.transition("pending","verify","u1","u1",999,"checked invoice")
    def test_capture_original_uploader_independence(self):
        self.assertFalse(p.reviewable("pending","original","capturer","original",5))
        self.assertFalse(p.reviewable("pending","capturer","capturer","original",5))
        self.assertTrue(p.reviewable("pending","reviewer","capturer","original",4))
        self.assertFalse(p.reviewable("verified","reviewer","capturer","original",4))
    def test_level3_cannot_review(self):
        with self.assertRaises(PermissionError):p.transition("pending","verify","u2","u1",3,"checked invoice")
    def test_independent_manager(self):
        self.assertEqual(p.transition("pending","verify","u2","u1",4,"checked invoice"),"verified")
        self.assertEqual(p.transition("pending","reject","u2","u1",4,"wrong invoice"),"rejected")
    def test_reopen(self):
        self.assertEqual(p.transition("verified","reopen","u2","u1",4,"needs recheck"),"pending")
        with self.assertRaises(PermissionError):p.transition("rejected","reopen","u2","u1",3,"needs recheck")
    def test_withdraw(self):
        self.assertEqual(p.transition("pending","withdraw","u1","u1",3,"uploaded wrong"),"withdrawn")
        with self.assertRaises(PermissionError):p.transition("verified","withdraw","u1","u1",3,"uploaded wrong")
        self.assertEqual(p.transition("verified","withdraw","u2","u1",4,"uploaded wrong"),"withdrawn")
    def test_withdrawal_restore(self):
        with self.assertRaises(ValueError):p.transition("withdrawn","reopen","u2","u1",5,"restore please")
        self.assertEqual(p.transition("withdrawn","restore","u2","u1",4,"restore please"),"pending")
        with self.assertRaises(PermissionError):p.transition("withdrawn","restore","u2","u1",3,"restore please")
    def test_reclassification_resets_review(self):
        self.assertEqual(p.transition("verified","reclassify","u2","u1",4,"correct category"),"pending")
        with self.assertRaises(PermissionError):p.transition("pending","reclassify","u1","u1",3,"correct category")
    def test_bad_state_and_reason(self):
        with self.assertRaises(ValueError):p.transition("verified","verify","u2","u1",4,"already reviewed")
        with self.assertRaises(ValueError):p.transition("pending","verify","u2","u1",4," ")
    def test_date_limit(self):
        p.date_range(date(2024,1,1),date(2024,12,31))
        with self.assertRaises(ValueError):p.date_range(date(2024,1,1),date(2025,1,1))
        with self.assertRaises(ValueError):p.date_range(date(2024,2,1),date(2024,1,1))
    def test_csv_injection(self):
        for s in ("=1+2"," +1","@test","\tAB","-AB"):
            self.assertTrue(p.csv_safe(s).startswith("'"))
        self.assertEqual(p.csv_safe("INV-1"),"INV-1")
class ExportTests(unittest.TestCase):
    def test_archive_checksums_and_original_bytes(self):
        data=fixture();ident=data["files"][0]["id"]
        result=export.build_audit_pack(data,lambda i:PDF)
        with zipfile.ZipFile(BytesIO(result)) as z:
            self.assertIsNone(z.testzip());path=f"evidence/{ident}/invoice.pdf";self.assertEqual(z.read(path),PDF)
            manifest=json.loads(z.read("manifest.json"));self.assertEqual(manifest["files"][0]["archive_path"],path)
            for line in z.read("SHA256SUMS.txt").decode().splitlines():
                digest,name=line.split("  ",1);self.assertEqual(sha256(z.read(name)).hexdigest(),digest)
            self.assertIn("evidence-index.csv",z.namelist())
        self.assertNotIn("archive_path",data["files"][0])
    def test_corrupt_file_refuses(self):
        with self.assertRaisesRegex(ValueError,"mismatch"):export.build_audit_pack(fixture(),lambda i:b"bad")
    def test_duplicate_id_refuses(self):
        data=fixture();data["files"].append(data["files"][0].copy())
        with self.assertRaisesRegex(ValueError,"Duplicate"):export.build_audit_pack(data,lambda i:PDF)
    def test_zip_filename_safe(self):
        data=fixture(name="../=invoice.pdf")
        result=export.build_audit_pack(data,lambda i:PDF)
        with zipfile.ZipFile(BytesIO(result)) as z:
            self.assertTrue(all(".." not in Path(n).parts for n in z.namelist()))
            self.assertIn("=invoice.pdf",z.read("evidence-index.csv").decode())
    def test_archive_empty(self):
        result=export.build_audit_pack({"files":[]},lambda i:self.fail("must not read files"))
        with zipfile.ZipFile(BytesIO(result)) as z:self.assertEqual(set(z.namelist()),{"manifest.json","evidence-index.csv","SHA256SUMS.txt"})
if __name__=="__main__":unittest.main()
