"""V8 bounded CSV/XLSX parser, explicit column mapping and normalized document grouping."""
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO,StringIO
from pathlib import Path
import csv,json,re,zipfile
from openpyxl import load_workbook

MAX_BYTES=3*1024*1024
MAX_ROWS=1000
MAX_DOCS=300
MAX_COLS=60
MAX_CELL=2000
MAX_MONEY=Decimal("999999999999.99")
ZERO=Decimal("0.00")
TAX_CODES={"non_ppn","ppn_11","ppn_12"}
# Required and optional field names; do not silently guess tax or accounts.
# Optional segment fields; purchase and cash & bank carry them on the document, journal entry on each line.
DIMENSIONS=("branch","department","project","cost_center")
SCHEMAS={
 "sales":(("reference","date","customer_code","branch","payment_terms","product","amount","tax_code","tax_inclusive","ar_account","revenue_account"),("tax_account","due_date","description")),
 "purchase":(("reference","invoice_number","date","vendor","description","amount","tax_code","tax_inclusive","ap_account","expense_account"),("tax_account","due_date")+DIMENSIONS),
 "bank-cash":(("reference","date","description","direction","bank_account","offset_account","amount"),("counterparty",)+DIMENSIONS),
 "journal-entry":(("reference","date","description","account","debit","credit"),DIMENSIONS),
 "other":(("reference","date","type_key","subtype","description","amount"),("counterparty","extra_amount","main_account","bank_account","offset_account","extra_account")),
}
ALIASES={
 "reference":("document_no","document_number","nomor","no_transaksi","journal_no","invoice_no","purchase_no","ref"),
 "date":("tanggal","transaction_date","entry_date","journal_date","purchase_date","invoice_date"),
 "customer_code":("kode_customer","customer_id_code","kode_pelanggan"),
 "branch":("cabang",),"payment_terms":("term_of_payment","termin"),"product":("product_name","item","item_name","barang_jasa"),
 "amount":("nominal","line_amount","nilai","jumlah"),"tax_code":("kode_pajak","tax_type"),"tax_inclusive":("termasuk_pajak","inclusive"),
 "ar_account":("piutang_account","akun_piutang"),"revenue_account":("pendapatan_account","akun_pendapatan"),"tax_account":("akun_pajak","vat_account"),
 "due_date":("jatuh_tempo",),"description":("keterangan","uraian","memo"),"invoice_number":("vendor_invoice","vendor_invoice_no","nomor_invoice_vendor"),
 "vendor":("vendor_name","supplier","nama_vendor"),"ap_account":("akun_utang","payable_account"),"expense_account":("akun_beban","expense_code"),
 "direction":("arah","receipt_payment"),"bank_account":("akun_bank","bank_code"),"offset_account":("akun_lawan","offset_code"),"counterparty":("pihak","party"),
 "account":("account_code","coa","kode_akun"),"debit":("debet",),"credit":("kredit",),"cost_center":("pusat_biaya",),"department":("departemen","dept"),"project":("proyek","project_name"),
 "type_key":("type","jenis"),"subtype":("sub_type","subjenis"),"main_account":("akun_utama",),"extra_account":("akun_tambahan",),"extra_amount":("nominal_tambahan",)
}
LENGTHS={"reference":100,"date":10,"customer_code":30,"branch":100,"payment_terms":50,"product":255,"tax_code":20,"tax_inclusive":10,"ar_account":50,"revenue_account":50,"tax_account":50,"due_date":10,"description":1000,"invoice_number":100,"vendor":255,"ap_account":50,"expense_account":50,"direction":10,"bank_account":50,"offset_account":50,"counterparty":255,"account":50,"cost_center":100,"department":150,"project":150,"type_key":40,"subtype":40,"main_account":50,"extra_account":50}
GROUP_HEADER={
 "sales":("date","customer_code","branch","payment_terms","tax_inclusive","ar_account","revenue_account","tax_account","due_date"),
 "purchase":("date","invoice_number","vendor","tax_inclusive","ap_account","tax_account","due_date")+DIMENSIONS,
 "journal-entry":("date",),
}
def digest(value):
    return sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),default=str).encode()).hexdigest()
def norm(x):return re.sub(r"[^a-z0-9]+","_",str(x).strip().casefold()).strip("_")
def cell(v):
    if v is None:return ""
    if isinstance(v,datetime):
        if v.time()!=datetime.min.time():raise ValueError("Excel date-time cells must contain a date only.")
        return v.date().isoformat()
    if isinstance(v,date):return v.isoformat()
    if isinstance(v,bool):return "yes" if v else "no"
    if isinstance(v,(int,float,Decimal)):
        d=Decimal(str(v))
        if not d.is_finite():raise ValueError("Non-finite numeric cell.")
        return format(d,"f")
    t=str(v).strip()
    if len(t)>MAX_CELL:raise ValueError("Cell exceeds 2,000 characters.")
    if "\x00" in t:raise ValueError("Invalid null byte in cell.")
    return t
def _bounded_rows(rows):
    result=[]
    for n,r in enumerate(rows,1):
        if n>MAX_ROWS+1:raise ValueError("Maximum 1,000 physical data rows plus header per sheet.")
        if len(r)>MAX_COLS:raise ValueError("Maximum 60 columns.")
        values=[cell(v) for v in r]
        if n==1:
            while values and not values[-1]:values.pop()
            if not values or any(not h for h in values):raise ValueError("First row must contain nonblank headers.")
            if len(set(norm(h) for h in values))!=len(values) or any(not norm(h) for h in values):raise ValueError("Duplicate or invalid header names.")
            result.append((n,values))
        elif any(values):
            width=len(result[0][1])
            if any(values[width:]):raise ValueError(f"Row {n} has data beyond the header.")
            result.append((n,(values+[""]*width)[:width]))
    if len(result)<2:raise ValueError("File requires a header and at least one nonblank row.")
    return result
def parse_file(raw,filename,sheet=None,delimiter=","):
    if not raw or len(raw)>MAX_BYTES:raise ValueError("Choose a nonempty CSV/XLSX file, maximum 3 MB.")
    ext=Path(filename).suffix.lower()
    if ext==".csv":
        if delimiter not in (",",";","\t"):raise ValueError("Unsupported CSV delimiter.")
        try:
            rows=_bounded_rows(csv.reader(StringIO(raw.decode("utf-8-sig"),newline=""),delimiter=delimiter,strict=True))
        except (UnicodeDecodeError,csv.Error) as e:raise ValueError("Use a valid UTF-8 CSV and matching delimiter.") from e
        sheets=[];selected=None
    elif ext==".xlsx":
        try:
            with zipfile.ZipFile(BytesIO(raw)) as z:
                if len(z.infolist())>1000 or sum(x.file_size for x in z.infolist())>30*1024*1024:raise ValueError("Workbook archive exceeds safety limit.")
        except zipfile.BadZipFile as e:raise ValueError("Invalid XLSX workbook.") from e
        try:w=load_workbook(BytesIO(raw),read_only=True,data_only=False,keep_links=False)
        except Exception as e:raise ValueError("Unable to read XLSX workbook.") from e
        try:
            sheets=w.sheetnames;selected=sheet or (("Data" if "Data" in sheets else sheets[0]) if sheets else None)
            if selected not in sheets:raise ValueError("Select a valid worksheet.")
            ws=w[selected]
            if ws.max_column and ws.max_column>MAX_COLS:raise ValueError("Worksheet has more than 60 columns. Remove unused formatted columns.")
            if ws.max_row and ws.max_row>MAX_ROWS+1:raise ValueError("Worksheet exceeds 1,000 data rows. Remove unused formatted rows.")
            def values():
                for r in ws.iter_rows():
                    if any(c.data_type in ("f","e") for c in r):raise ValueError("Formula/error cells are not accepted. Paste verified values first.")
                    yield [c.value for c in r]
            rows=_bounded_rows(values())
        except ValueError:raise
        except Exception as e:raise ValueError("Invalid worksheet data. Save a clean XLSX with pasted values.") from e
        finally:w.close()
    else:raise ValueError("Only .csv and .xlsx files are supported.")
    return dict(headers=rows[0][1],rows=[{"row":n,"cells":r} for n,r in rows[1:]],sheets=sheets,sheet=selected)
def suggestions(module,headers):
    req,opt=SCHEMAS[module];out={};used=set()
    for field in req+opt:
        exact=[h for h in headers if norm(h)==field and h not in used]
        candidate=exact or [h for h in headers if norm(h) in ALIASES.get(field,()) and h not in used]
        if len(candidate)==1:out[field]=candidate[0];used.add(candidate[0])
    return out
def parse_money(v,allow_zero=False):
    if not v and allow_zero:return ZERO
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?",str(v)):raise ValueError("Use plain non-negative decimal with max 12 integer digits and 2 decimals.")
    x=Decimal(str(v)).quantize(Decimal(".01"))
    if x>MAX_MONEY or (not allow_zero and x<=0):raise ValueError("Amount must be positive and within the supported limit.")
    return x
def parse_date(v):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",v):raise ValueError("Use YYYY-MM-DD.")
    d=date.fromisoformat(v)
    if not 1900<=d.year<=9998:raise ValueError("Date outside supported range.")
    return d
def parse_bool(v):
    val=v.casefold()
    if val in ("yes","true","1","ya"):return True
    if val in ("no","false","0","tidak"):return False
    raise ValueError("Use yes or no explicitly.")
def mapped_groups(module,parsed,mapping,max_docs=MAX_DOCS,max_lines=300):
    required,optional=SCHEMAS[module];allowed=set(required+optional)
    if not isinstance(mapping,dict) or set(mapping)-allowed:raise ValueError("Invalid mapping fields.")
    if any(not isinstance(v,str) or v not in parsed["headers"] for v in mapping.values()):raise ValueError("Mapping references a missing source header.")
    if len(set(mapping.values()))!=len(mapping):raise ValueError("A source column cannot be mapped to two target fields.")
    missing=[x for x in required if x not in mapping]
    if missing:raise ValueError("Required field mapping missing: "+", ".join(missing))
    indices={h:i for i,h in enumerate(parsed["headers"])}
    groups=defaultdict(list)
    for r in parsed["rows"]:
        vals={k:r["cells"][indices[mapping[k]]].strip() if k in mapping else "" for k in required+optional}
        key=vals["reference"].casefold() or "@missing:"+str(r["row"])
        groups[key].append({"row":r["row"],"values":vals})
    if len(groups)>max_docs:raise ValueError(f"Maximum {max_docs:,} documents per import. Split the file.")
    output=[]
    for key,rows in groups.items():
        errs=[];warnings=[];first=rows[0]["values"]
        if module in ("bank-cash","other") and len(rows)!=1:errs.append("One row per reference for this module.")
        if len(rows)>max_lines:errs.append(f"Maximum {max_lines:,} lines for a document.")
        for r in rows:
            v=r["values"];n=r["row"]
            def check(k,fn):
                try:return fn(v[k])
                except (ValueError,InvalidOperation) as e:errs.append(f"Row {n} {k}: {e}");return None
            for k in required:
                if not v[k] and k not in ("debit","credit"):errs.append(f"Row {n}: {k} is required.")
            for k,value in v.items():
                if len(value)>LENGTHS.get(k,MAX_CELL):errs.append(f"Row {n}: {k} exceeds maximum length.")
            if v["reference"]!=first["reference"]:errs.append(f"Row {n}: reference case/spelling differs within group.")
            check("date",parse_date)
            if v.get("due_date"):
                due=check("due_date",parse_date)
                if due:
                    try:
                        if due<parse_date(v["date"]):errs.append(f"Row {n}: due date precedes transaction date.")
                    except ValueError:pass
            if module=="journal-entry":
                d=check("debit",lambda x:parse_money(x,True));c=check("credit",lambda x:parse_money(x,True))
                if d is not None and c is not None:
                    if (d>0)==(c>0):errs.append(f"Row {n}: exactly one debit or credit must be positive.")
                    v["debit"],v["credit"]=str(d),str(c)
            else:
                a=check("amount",parse_money)
                if a is not None:v["amount"]=str(a)
            if module in ("sales","purchase"):
                v["tax_code"]=v["tax_code"].casefold()
                if v["tax_code"] not in TAX_CODES:errs.append(f"Row {n}: explicitly use non_ppn, ppn_11 or ppn_12.")
                tax=check("tax_inclusive",parse_bool)
                if tax is not None:v["tax_inclusive"]="yes" if tax else "no"
                if v["tax_code"] in {"ppn_11","ppn_12"} and not v["tax_account"]:errs.append(f"Row {n}: tax account required for taxable line.")
            if module=="bank-cash":
                v["direction"]=v["direction"].casefold()
                if v["direction"] not in ("receipt","payment"):errs.append(f"Row {n}: direction must be receipt or payment.")
            if module=="other":
                if len(v["reference"])>40:errs.append(f"Row {n}: Other journal number max 40 characters.")
                a=check("extra_amount",lambda x:parse_money(x,True))
                if a is not None:v["extra_amount"]=str(a)
        for k in GROUP_HEADER.get(module,()):
            if any(r["values"][k]!=first[k] for r in rows):errs.append(f"Header field {k} must be repeated consistently on every line.")
        if module=="journal-entry" and not errs:
            d=sum(Decimal(r["values"]["debit"]) for r in rows);c=sum(Decimal(r["values"]["credit"]) for r in rows)
            if len(rows)<2 or d!=c or d<=0:errs.append("Journal must contain at least two rows and balance exactly.")
        if module=="other" and len(first["reference"])>40:errs.append("Other document number max 40 characters.")
        output.append(dict(key=key,reference=first["reference"],rows=rows,errors=list(dict.fromkeys(errs)),warnings=warnings))
    return output
def canonical_digest(module,groups):
    return digest([module,[{"key":g["key"],"rows":[r["values"] for r in g["rows"]]} for g in sorted(groups,key=lambda x:x["key"])]])
def preview_digest(canonical,results):return digest([canonical,results])
def all_ready(results):return bool(results) and all(not x["errors"] for x in results)
