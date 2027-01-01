"""File apa pun yang berisi tabel -> .xlsx di memori, supaya pembaca Journal Entry cukup mengenal satu bentuk.

Jenis file dikenali dari ISINYA, bukan dari akhiran namanya: "laporan.xls" yang sebenarnya HTML atau CSV tetap terbaca.
  .xlsx .xlsm .xltx .xltm     dipakai apa adanya
  .xls (Excel lama), .xlsb    xlrd / python-calamine
  .ods .fods                  LibreOffice / Google Sheets
  .xml                        "XML Spreadsheet 2003" dari Excel atau program akuntansi
  .htm .html .mht             tabel HTML
  .csv .tsv .txt .prn .dat    teks dengan pemisah koma, titik koma, tab, |, atau kolom rata spasi
  .json                       daftar baris
  .docx .pdf                  tabel di dalam dokumen (PDF hasil scan tidak bisa)
  .zip .gz                    satu file di atas di dalamnya
Nilai tidak pernah ditebak atau dibulatkan. Yang tidak bisa dibaca menjadi ValueError dengan penjelasan untuk pengguna.
"""
from __future__ import annotations

import csv
import gzip
import json
import re
import zipfile
from datetime import date, datetime, time
from io import BytesIO, StringIO
from pathlib import PurePosixPath
from typing import Any, Dict, Iterable, List, Optional, Tuple
from xml.etree import ElementTree as ET

MAKS_BUKA = 600 * 1024 * 1024      # isi arsip setelah dibuka
MAKS_BUKA_XLSX = 3 * 1024 ** 3     # buku kerja .xlsx: hanya sheet jurnalnya yang dibuka, satu per satu
MAKS_BARIS = 1_000_000
MAKS_KOLOM = 300
MAKS_HALAMAN_PDF = 400
Sheet = Tuple[str, bool, List[List[Any]]]      # (nama, tersembunyi, baris)

_OLE2, _ZIP, _GZIP = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", b"PK\x03\x04", b"\x1f\x8b"
_TANPA_ARTI = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
JENIS = "Excel (.xlsx, .xls, .xlsb, .xlsm), OpenDocument (.ods), CSV, TSV, text, XML, HTML, JSON, Word (.docx), PDF or ZIP"


class TidakDidukung(ValueError):
    pass


def ke_xlsx(isi: bytes, nama: str, _dalam: int = 0) -> Tuple[bytes, str]:
    """(isi, nama) yang bisa dibaca sebagai .xlsx. File .xlsx dan .csv dikembalikan apa adanya."""
    if not isi:
        raise ValueError("This file is empty.")
    akhiran = PurePosixPath(nama).suffix.lower()
    if isi.startswith(_GZIP) and _dalam < 2:
        with gzip.GzipFile(fileobj=BytesIO(isi)) as g:
            buka = g.read(MAKS_BUKA + 1)
        if len(buka) > MAKS_BUKA:
            raise ValueError("This file is too large to open safely. Split it by month.")
        return ke_xlsx(buka, re.sub(r"\.gz$", "", nama, flags=re.I), _dalam + 1)
    if isi.startswith(_ZIP):
        return _dari_zip(isi, nama, _dalam)
    if isi.startswith(_OLE2):
        return _tulis(_xls(isi)), _ganti(nama)
    if isi.startswith(b"%PDF"):
        return _tulis(_pdf(isi)), _ganti(nama)
    if re.match(rb"\x89PNG|\xff\xd8\xff|GIF8|BM|II\*\x00|MM\x00\*|RIFF....WEBP", isi[:16], re.S) or akhiran in (".heic", ".heif"):
        raise TidakDidukung("This is a picture. A picture cannot be read exactly enough to become journals. Upload the Excel, CSV or PDF it came from.")
    teks = _teks(isi)
    if teks is None:
        raise TidakDidukung(f"This file type cannot become journals. Use {JENIS}.")
    awal = teks[:3000].lstrip("\ufeff \t\r\n")
    if awal[:1] == "<" or awal.lower().startswith("mime-version:"):
        if "urn:schemas-microsoft-com:office:spreadsheet" in awal:
            return _tulis(_xml_excel(teks)), _ganti(nama)
        if "office:document" in awal and "opendocument" in awal:
            return _tulis(_ods(teks.encode("utf-8"))), _ganti(nama)
        if re.search(r"<(table|html|body|!doctype)", teks[:200000], re.I):
            return _html(teks).encode("utf-8"), str(PurePosixPath(nama).with_suffix(".html"))
        return _tulis(_xml_bebas(teks)), _ganti(nama)
    if akhiran == ".json" or awal[:1] in "[{" and _json(teks) is not None:
        baris = _json(teks)
        if not baris:
            raise ValueError("This JSON file has no list of rows.")
        return _tulis([(PurePosixPath(nama).stem[:31] or "Data", False, baris)]), _ganti(nama)
    if not _berpemisah(teks) and (kolom := _rata_spasi(teks)):
        return _tulis([(PurePosixPath(nama).stem[:31] or "Data", False, kolom)]), _ganti(nama)
    return _csv_bersih(teks).encode("utf-8"), str(PurePosixPath(nama).with_suffix(".csv"))


def _ganti(nama: str) -> str:
    return str(PurePosixPath(nama).with_suffix(".xlsx")) if PurePosixPath(nama).suffix else nama + ".xlsx"


def _teks(isi: bytes) -> Optional[str]:
    if isi.startswith((b"\xff\xfe", b"\xfe\xff")):
        return isi.decode("utf-16", errors="replace")
    if isi[:4000].count(b"\x00") > len(isi[:4000]) // 5:      # UTF-16 tanpa penanda
        try:
            t = isi.decode("utf-16-le" if isi[1:2] == b"\x00" else "utf-16-be")
            return t if sum(c.isprintable() or c in "\r\n\t" for c in t[:2000]) > 0.95 * len(t[:2000]) else None
        except UnicodeDecodeError:
            return None
    try:
        return isi.decode("utf-8-sig")
    except UnicodeDecodeError:
        t = isi.decode("cp1252", errors="replace")
        return t if sum(c.isprintable() or c in "\r\n\t" for c in t[:4000]) > 0.95 * len(t[:4000]) else None


def _csv_bersih(teks: str) -> str:
    """Baris "sep=;" dari Excel dibuang, akhir baris disamakan."""
    teks = teks.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"\Asep=.\n", "", teks, flags=re.I)


def _berpemisah(teks: str) -> bool:
    """Ada tanda yang memisahkan minimal 3 kolom di sebagian besar baris. Koma di dalam keterangan saja tidak cukup."""
    baris = [b for b in teks[:40000].splitlines() if b.strip()][:40]
    return any(sum(b.count(p) >= 2 for b in baris) >= 0.6 * len(baris) for p in (";", ",", "\t", "|"))


def _rata_spasi(teks: str) -> Optional[List[List[str]]]:
    """Laporan cetak (.prn / .txt): kolomnya dipisah dua spasi atau lebih, dan posisinya sama di setiap baris."""
    baris = [b.rstrip().expandtabs() for b in teks.splitlines()]
    isi = [b for b in baris if b.strip()]
    if len(isi) < 3:
        return None
    lebar = max(map(len, isi))
    pakai = [0] * (lebar + 1)
    for b in isi:
        for i, c in enumerate(b):
            pakai[i] += c != " "
    batas, i = [], 0
    while i < lebar:
        if pakai[i] <= len(isi) * 0.02:
            j = i
            while j < lebar and pakai[j] <= len(isi) * 0.02:
                j += 1
            if j - i >= 2 and 0 < i and j < lebar:
                batas.append((i + j) // 2)
            i = j
        i += 1
    if len(batas) < 2:
        return None
    tepi = [0, *batas, lebar + 1]
    return [[b[a:z].strip() for a, z in zip(tepi, tepi[1:])] for b in baris]


# ------------------------------------------------------------------ arsip
def _dari_zip(isi: bytes, nama: str, dalam: int) -> Tuple[bytes, str]:
    try:
        with zipfile.ZipFile(BytesIO(isi)) as z:
            daftar = {x.filename: x for x in z.infolist() if not x.is_dir()}
            if sum(x.file_size for x in daftar.values()) > (MAKS_BUKA_XLSX if "xl/workbook.xml" in daftar else MAKS_BUKA):
                raise ValueError("This file is too large to open safely. Split it by month.")
            if any(x.flag_bits & 1 for x in daftar.values()):
                raise ValueError("This file has a password. Remove the password, then upload it again.")
            if "xl/workbook.xml" in daftar:
                return isi, nama if nama.lower().endswith((".xlsx", ".xlsm")) else _ganti(nama)
            if "xl/workbook.bin" in daftar:
                return _tulis(_calamine(isi, ".xlsb")), _ganti(nama)
            if "word/document.xml" in daftar:
                return _tulis(_docx(z.read("word/document.xml"))), _ganti(nama)
            if "content.xml" in daftar:
                return _tulis(_ods(z.read("content.xml"))), _ganti(nama)
            if any(n.endswith(".iwa") for n in daftar) or "Index.zip" in daftar:
                raise TidakDidukung("Numbers files cannot be read directly. In Numbers choose File > Export To > Excel, then upload that file.")
            berisi = [n for n in daftar if not re.search(r"(^|/)(\.|__MACOSX|~\$|thumbs\.db)", n, re.I)
                      and re.search(r"\.(xlsx|xlsm|xls|xlsb|ods|csv|tsv|txt|prn|dat|xml|html?|json|docx|pdf|gz|zip)$", n, re.I)]
            if dalam >= 2 or not berisi:
                raise TidakDidukung(f"No file in this ZIP can become journals. Use {JENIS}.")
            if len(berisi) > 1:
                raise ValueError(f"This ZIP has {len(berisi)} files. Upload them one by one, so each one can be checked on its own.")
            return ke_xlsx(z.read(berisi[0]), PurePosixPath(berisi[0]).name, dalam + 1)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as e:
        raise ValueError("This file is damaged or has a password. Open it in Excel, save it again as .xlsx, then retry.") from e


def _tulis(sheets: Iterable[Sheet]) -> bytes:
    from openpyxl import Workbook
    wb, pakai, ada = Workbook(write_only=True), set(), False
    for nama, sembunyi, baris in sheets:
        dasar = re.sub(r"[\[\]:*?/\\]", " ", str(nama)).strip()[:28] or "Sheet"
        n, k = dasar, 2
        while n.lower() in pakai:
            n, k = f"{dasar[:26]} {k}", k + 1
        pakai.add(n.lower())
        ws = wb.create_sheet(n)
        if sembunyi:
            ws.sheet_state = "hidden"
        for i, r in enumerate(baris):
            if i >= MAKS_BARIS:
                raise ValueError(f"A sheet has more than {MAKS_BARIS:,} rows. Split the file by month.")
            ws.append([_TANPA_ARTI.sub("", v)[:32000] if isinstance(v, str) else v for v in r[:MAKS_KOLOM]])
        ada = True
    if not ada:
        raise ValueError("No table was found in this file.")
    keluar = BytesIO()
    wb.save(keluar)
    return keluar.getvalue()


# ------------------------------------------------------------------ Excel lama, .xlsb
def _xls(isi: bytes) -> List[Sheet]:
    try:
        import xlrd
        buku = xlrd.open_workbook(file_contents=isi)
    except Exception as e:  # noqa: BLE001 -- xlrd melempar banyak jenis
        if re.search("encrypt|password", str(e), re.I) or b"E\x00n\x00c\x00r\x00y\x00p\x00t" in isi[:20000]:
            raise ValueError("This file has a password. Remove the password, then upload it again.") from e
        raise ValueError("This Excel file could not be opened. Open it in Excel, save it again as .xlsx, then retry.") from e
    hasil = []
    for sh in buku.sheets():
        baris = []
        for r in range(sh.nrows):
            sel = []
            for t, v in zip(sh.row_types(r), sh.row_values(r)):
                if t == xlrd.XL_CELL_DATE:
                    try:
                        v = xlrd.xldate.xldate_as_datetime(v, buku.datemode)
                    except Exception:  # noqa: BLE001
                        pass
                elif t in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR) or t == xlrd.XL_CELL_TEXT and not str(v).strip():
                    v = None
                elif t == xlrd.XL_CELL_BOOLEAN:
                    v = bool(v)
                elif isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
                    v = int(v)
                sel.append(v)
            baris.append(sel)
        hasil.append((sh.name, sh.visibility != 0, baris))
    return hasil


def _calamine(isi: bytes, jenis: str) -> List[Sheet]:
    try:
        from python_calamine import CalamineWorkbook, SheetVisibleEnum
    except ImportError as e:
        raise TidakDidukung(f"{jenis} files are not switched on yet on this server. Open the file in Excel, save it as .xlsx, then upload it again.") from e
    try:
        wb = CalamineWorkbook.from_filelike(BytesIO(isi))
        return [(m.name, m.visible != SheetVisibleEnum.Visible, [[_calamine_sel(v) for v in r] for r in wb.get_sheet_by_name(m.name).to_python(skip_empty_area=False)]) for m in wb.sheets_metadata]
    except Exception as e:  # noqa: BLE001
        raise ValueError("This Excel file could not be opened. Open it in Excel, save it again as .xlsx, then retry.") from e


def _calamine_sel(v: Any) -> Any:
    if v == "":
        return None
    return int(v) if isinstance(v, float) and v.is_integer() and abs(v) < 1e15 else v


# ------------------------------------------------------------------ XML
def _pohon(isi: Any) -> ET.Element:
    awal = isi[:5000] if isinstance(isi, str) else isi[:5000].decode("utf-8", errors="ignore")
    if "<!ENTITY" in awal.upper():
        raise ValueError("This XML file could not be read.")
    try:
        return ET.fromstring(isi.encode("utf-8") if isinstance(isi, str) else isi)
    except (ET.ParseError, ValueError, LookupError) as e:
        try:
            return ET.fromstring(re.sub(r"\A\s*<\?xml[^>]*\?>", "", isi).strip().encode("utf-8")) if isinstance(isi, str) else ET.fromstring(isi)
        except (ET.ParseError, ValueError, LookupError):
            raise ValueError("This XML file could not be read.") from e


def _tag(e: ET.Element) -> str:
    return e.tag.rsplit("}", 1)[-1]


def _atr(e: ET.Element, nama: str) -> Optional[str]:
    return next((v for k, v in e.attrib.items() if k.rsplit("}", 1)[-1] == nama), None)


def _iso(v: str) -> Any:
    try:
        return datetime.fromisoformat(v.strip().rstrip("Z")).replace(tzinfo=None)
    except ValueError:
        return v


def _angka(v: str) -> Any:
    try:
        f = float(v)
    except ValueError:
        return v
    return int(f) if f.is_integer() and abs(f) < 1e15 else f


def _ods(isi: bytes) -> List[Sheet]:
    akar, hasil = _pohon(isi), []
    sembunyi = {_atr(s, "name") for s in akar.iter() if _tag(s) == "style" and any(_tag(p) == "table-properties" and _atr(p, "display") == "false" for p in s)}
    for t in (x for x in akar.iter() if _tag(x) == "table"):
        baris: List[List[Any]] = []
        kosong = 0
        for r in (x for x in t.iter() if _tag(x) == "table-row"):
            sel: List[Any] = []
            jeda = 0
            for c in r:
                if _tag(c) not in ("table-cell", "covered-table-cell"):
                    continue
                n = int(_atr(c, "number-columns-repeated") or 1)
                v = _ods_sel(c)
                if v is None:
                    jeda += n
                    continue
                sel += [None] * min(jeda, MAKS_KOLOM - len(sel)) + [v] * min(n, MAKS_KOLOM)
                jeda = 0
            ulang = int(_atr(r, "number-rows-repeated") or 1)
            if not sel:
                kosong += ulang
                continue
            baris += [[] for _ in range(min(kosong, 5000))]
            kosong = 0
            baris += [sel] * min(ulang, 5000)
        hasil.append((_atr(t, "name") or "Sheet", _atr(t, "style-name") in sembunyi, baris))
    return hasil


def _ods_sel(c: ET.Element) -> Any:
    jenis = _atr(c, "value-type")
    if jenis in ("float", "currency", "percentage"):
        return _angka(_atr(c, "value") or "")
    if jenis == "date":
        return _iso(_atr(c, "date-value") or "")
    if jenis == "boolean":
        return _atr(c, "boolean-value") == "true"
    teks = "\n".join("".join(p.itertext()) for p in c if _tag(p) == "p").strip()
    return teks or None


def _xml_excel(teks: str) -> List[Sheet]:
    hasil = []
    for w in (x for x in _pohon(teks).iter() if _tag(x) == "Worksheet"):
        baris: List[List[Any]] = []
        for r in (x for x in w.iter() if _tag(x) == "Row"):
            ke = int(_atr(r, "Index") or len(baris) + 1)
            baris += [[] for _ in range(min(max(ke - 1 - len(baris), 0), 5000))]
            sel: List[Any] = []
            for c in (x for x in r if _tag(x) == "Cell"):
                kol = int(_atr(c, "Index") or len(sel) + 1)
                sel += [None] * min(max(kol - 1 - len(sel), 0), MAKS_KOLOM)
                d = next((x for x in c if _tag(x) == "Data"), None)
                v: Any = "".join(d.itertext()).strip() if d is not None else ""
                jenis = _atr(d, "Type") if d is not None else ""
                sel.append(None if v == "" else _angka(v) if jenis == "Number" else _iso(v) if jenis == "DateTime" else v)
                sel += [None] * int(_atr(c, "MergeAcross") or 0)
            baris.append(sel)
        sembunyi = any(_tag(x) == "Visible" and (x.text or "").startswith("Sheet") for x in w.iter())
        hasil.append((_atr(w, "Name") or "Sheet", sembunyi, baris))
    return hasil


def _xml_bebas(teks: str) -> List[Sheet]:
    """Ekspor XML biasa: <Row><Date>..</Date><Debit>..</Debit></Row> yang berulang."""
    akar, terbaik = _pohon(teks), []
    for induk in akar.iter():
        per: Dict[str, List[ET.Element]] = {}
        for a in induk:
            per.setdefault(a.tag, []).append(a)
        for isi in per.values():
            if len(isi) > len(terbaik) and all(len(x) or x.attrib for x in isi):
                terbaik = isi
    if len(terbaik) < 2:
        raise ValueError("No list of rows was found in this XML file.")
    return [("Data", False, _dari_kamus([{**x.attrib, **{_tag(c): (c.text or "").strip() for c in x}} for x in terbaik]))]


def _html(teks: str) -> str:
    if teks[:3000].lower().lstrip().startswith("mime-version:"):      # .mht dari "Save as Web Page"
        import email
        surat = email.message_from_string(teks)
        bagian = next((p for p in surat.walk() if p.get_content_type() == "text/html"), None)
        if bagian is None:
            raise ValueError("No table was found in this file.")
        teks = (bagian.get_payload(decode=True) or b"").decode(bagian.get_content_charset() or "utf-8", errors="replace")
    i = teks.find("<")
    return teks[max(i, 0):]


# ------------------------------------------------------------------ JSON, Word, PDF
def _dari_kamus(baris: List[Dict[str, Any]]) -> List[List[Any]]:
    judul = list(dict.fromkeys(k for b in baris for k in b))
    rata = lambda v: v if v is None or isinstance(v, (str, int, float, bool)) else json.dumps(v, ensure_ascii=False)  # noqa: E731
    return [judul, *([rata(b.get(k)) for k in judul] for b in baris)]


def _json(teks: str) -> Optional[List[List[Any]]]:
    try:
        d = json.loads(teks)
    except ValueError:
        try:      # satu objek per baris (.jsonl)
            d = [json.loads(b) for b in teks.splitlines() if b.strip()]
        except ValueError:
            return None
    antre, terbaik = [d], []
    while antre:
        x = antre.pop(0)
        if isinstance(x, list):
            if len(x) > len(terbaik) and x and all(isinstance(i, (dict, list)) for i in x):
                terbaik = x
            continue
        if isinstance(x, dict):
            antre += list(x.values())
    if not terbaik:
        return []
    if all(isinstance(i, list) for i in terbaik):
        return terbaik
    datar = []
    for i in (i for i in terbaik if isinstance(i, dict)):      # {"date":.., "lines":[{account, debit, credit}]}
        isi = next((v for v in i.values() if isinstance(v, list) and v and all(isinstance(z, dict) for z in v)), None)
        luar = {k: v for k, v in i.items() if v is not isi}
        datar += [{**luar, **{(f"line_{k}" if k in luar else k): v for k, v in z.items()}} for z in isi] if isi else [i]
    return _dari_kamus(datar)


def _docx(isi: bytes) -> List[Sheet]:
    hasil = []
    for t in (x for x in _pohon(isi).iter() if _tag(x) == "tbl"):
        baris = [["".join(z.text or "" for z in c.iter() if _tag(z) == "t").strip() for c in r if _tag(c) == "tc"] for r in t if _tag(r) == "tr"]
        if baris:
            hasil.append((f"Table {len(hasil) + 1}", False, baris))
    if not hasil:
        raise ValueError("This Word file has no table, so there are no journals to read.")
    return _sambung(hasil)


def _sambung(tabel: List[Sheet]) -> List[Sheet]:
    """Tabel lanjutan di halaman berikutnya (jumlah kolom sama, judulnya diulang atau tidak ada) disatukan."""
    hasil: List[Sheet] = []
    for nama, s, baris in tabel:
        if hasil and baris and len(baris[0]) == len(hasil[-1][2][0]):
            sama = [str(x or "").strip().lower() for x in baris[0]] == [str(x or "").strip().lower() for x in hasil[-1][2][0]]
            bertanggal = any(re.search(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}", str(x or "")) for x in baris[0])
            if sama or bertanggal:
                hasil[-1][2].extend(baris[1:] if sama else baris)
                continue
        hasil.append((nama, s, list(baris)))
    return hasil


def _pdf(isi: bytes) -> List[Sheet]:
    import pdfplumber
    tabel: List[Sheet] = []
    ada_teks = False
    try:
        with pdfplumber.open(BytesIO(isi)) as pdf:
            if len(pdf.pages) > MAKS_HALAMAN_PDF:
                raise ValueError(f"This PDF has more than {MAKS_HALAMAN_PDF} pages. Upload the Excel or CSV version, or split it by month.")
            for h in pdf.pages:
                ada_teks = ada_teks or bool(h.chars)
                ketemu = [t for t in h.extract_tables() if len(t) > 1 and len(t[0]) >= 4]
                if not ketemu and h.chars:
                    t = _pdf_kolom(h)
                    ketemu = [t] if t else []
                for t in ketemu:
                    tabel.append((f"Table {len(tabel) + 1}", False, [[" ".join(str(c).split()) if c else None for c in r] for r in t]))
                h.close()
    except ValueError:
        raise
    except Exception as e:  # noqa: BLE001
        raise ValueError("This PDF could not be opened. If it has a password, remove it, then upload it again.") from e
    if not ada_teks:
        raise TidakDidukung("This PDF is a scan, so its numbers cannot be read exactly. Upload the Excel, CSV or original PDF.")
    if not tabel:
        raise ValueError("No table with date, account, debit and credit was found in this PDF. Upload the Excel or CSV version.")
    return _sambung(tabel)


_JUDUL_PDF = re.compile(r"^(date|tanggal|tgl|account|akun|kode|no|description|keterangan|uraian|debit|debet|credit|kredit|voucher|ref|reference|balance|saldo)$", re.I)


def _pdf_kolom(h: Any) -> Optional[List[List[Optional[str]]]]:
    """Tabel tanpa garis: letak kolom dibaca dari baris judulnya. Angka rata kanan ikut kolom yang tepi kanannya paling dekat."""
    garis: Dict[int, List[Dict[str, Any]]] = {}
    for w in h.extract_words(keep_blank_chars=False, use_text_flow=False):
        garis.setdefault(round(w["top"] / 3), []).append(w)
    urut = [sorted(garis[k], key=lambda w: w["x0"]) for k in sorted(garis)]
    judul = next((i for i, b in enumerate(urut) if {"debit"} & {x.lower().replace("debet", "debit") for x in (w["text"] for w in b)} and sum(bool(_JUDUL_PDF.match(w["text"])) for w in b) >= 4), None)
    if judul is None:
        return None
    kol: List[List[Any]] = []      # [teks, kiri, kanan]
    for w in urut[judul]:
        if kol and w["x0"] - kol[-1][2] < 6:
            kol[-1][0] += " " + w["text"]
            kol[-1][2] = w["x1"]
        else:
            kol.append([w["text"], w["x0"], w["x1"]])
    hasil: List[List[Optional[str]]] = [[k[0] for k in kol]]
    for b in urut[judul + 1:]:
        sel: List[Optional[str]] = [None] * len(kol)
        for w in b:
            angka = re.fullmatch(r"\(?-?[\d.,]+\)?-?", w["text"]) is not None
            i = min(range(len(kol)), key=lambda i: min(abs(w["x1"] - kol[i][2]), abs(w["x0"] - kol[i][1])) if angka else 0 if kol[i][1] - 3 <= w["x0"] and (i + 1 == len(kol) or w["x0"] < kol[i + 1][1] - 3) else 1 + abs(w["x0"] - kol[i][1]))
            sel[i] = f"{sel[i]} {w['text']}" if sel[i] else w["text"]
        hasil.append(sel)
    return hasil if len(hasil) > 2 else None
