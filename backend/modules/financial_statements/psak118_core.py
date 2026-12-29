"""
modules/financial_statements/psak118_core.py
==============================================
PSAK 118 "Penyajian dan Pengungkapan dalam Laporan Keuangan" (adopsi IFRS 18), berlaku 1 Januari 2027. Murni Python, tanpa DB.

Angka tidak dihitung ulang: jurnal, saldo, dan laba tetap sama dengan Profit & Loss dan Trial Balance. Yang berubah hanya
PENGELOMPOKANNYA. Setiap akun laba rugi masuk tepat satu dari lima kategori (par. 47):

    operating      kategori sisa: semua yang bukan kategori lain, termasuk pos yang tidak biasa (par. 52)
    investing      hasil kas & setara kas, asosiasi / ventura bersama, dan aset yang menghasilkan imbalan sendiri (par. 53-54)
    financing      beban pinjaman; dan unsur bunga dari liabilitas lain seperti sewa dan imbalan kerja (par. 59-61)
    income_tax     pajak penghasilan PSAK 212 (par. 67)
    discontinued   operasi yang dihentikan PSAK 105 (par. 68)

Entitas yang aktivitas bisnis utamanya berinvestasi pada aset atau memberi pendanaan ke pelanggan memindahkan sebagian pos ke
operasi (par. 49-51, 55-58, 65-66). Itu jawaban pengguna di `profil`, bukan tebakan.

Selisih kurs mengikuti pos yang menimbulkannya (par. B65-B68), jadi satu akun kurs bisa terbagi ke beberapa kategori. Kelas Hitung
membaginya dari akun lawan di setiap jurnal, kecuali pengguna sudah memilih sendiri kategorinya.

Urutan penentuan kategori 1 akun: pilihan pengguna > aturan di bawah. Nama akun dibaca lebih dulu daripada kode standar COA,
karena kode standar hasil pencocokan otomatis sering meleset (mis. "Rounding" tercatat sebagai dividen).

Tanda angka di modul ini: + menambah laba, - mengurangi laba.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from . import mapped

KATEGORI: List[Tuple[str, str, str]] = [
    ("operating", "Operating", "Operasi"), ("investing", "Investing", "Investasi"), ("financing", "Financing", "Pendanaan"),
    ("income_tax", "Income tax", "Pajak penghasilan"), ("discontinued", "Discontinued operations", "Operasi yang dihentikan"),
]
# Lima beban yang wajib dirinci menurut sifatnya kalau beban disajikan menurut fungsi (par. 83).
SIFAT: List[Tuple[str, str, str]] = [
    ("depreciation", "Depreciation", "Penyusutan"), ("amortisation", "Amortisation", "Amortisasi"),
    ("employee", "Employee benefits", "Imbalan kerja"), ("impairment", "Impairment losses", "Rugi penurunan nilai"),
    ("inventory", "Write-down of inventories", "Penurunan nilai persediaan"),
]
KUNCI_KATEGORI = {k for k, _, _ in KATEGORI}
KUNCI_SIFAT = {k for k, _, _ in SIFAT}
DASAR_UKTM = {"operating_profit", "profit_before_financing_tax", "profit_before_tax", "profit"}

PROFIL_BAWAAN: Dict[str, Any] = {
    "framework": None,               # sak_indonesia | sak_ep | sak_emkm ; None = belum dijawab
    "invest_financial": False,       # aktivitas bisnis utama: berinvestasi pada aset keuangan
    "invest_property": False,        # aktivitas bisnis utama: menyewakan properti investasi
    "customer_financing": False,     # aktivitas bisnis utama: memberi pendanaan ke pelanggan
    "financing_policy": "related",   # related = hanya pinjaman untuk pelanggan yang di operasi; all = semua pinjaman (par. 65(a))
    "presentation": "function",      # beban operasi disajikan menurut fungsi (function) atau sifat (nature) (par. 78)
    "confirmed": False,              # pengguna sudah menjawab pertanyaan di atas
}
KERANGKA = {"sak_indonesia", "sak_ep", "sak_emkm"}


def _re(pola: str) -> "re.Pattern[str]":
    return re.compile(pola, re.I)


_PAJAK_FINAL = _re(r"final|4 ?\(2\)|4 ayat ?\(?2|umkm|pp ?(23|55)\b|0[.,]5 ?%")
_PAJAK_PENGHASILAN = _re(r"pajak penghasilan|income tax|pajak tangguhan|deferred tax|pajak kini|current tax|pph (pasal )?(25|29|badan)")
_PAJAK_LAIN = _re(r"pph (pasal )?(21|26)\b|\bppn\b|\bvat\b|\bpb ?1\b|\bpbb\b|\bpbjt\b")
_PAJAK = _re(r"\bpajak\b|\bpph\b|\btax\b")
_HENTI = _re(r"dihentikan|discontinued")
_ASOSIASI = _re(r"(laba|rugi|bagian|hasil|ekuitas|share|investasi|investment|pelepasan|penjualan|divide[nd]+|penurunan|impairment|income|loss|gain).*(asosiasi|associate|ventura bersama|joint venture|entitas anak|anak perusahaan|subsidiar)")
_BUNGA_KATA = _re(r"\bbunga\b|\binterest\b")
_BUNGA_BANK = _re(r"jasa giro|\bgiro\b|deposito|time deposit")
# "Bunga" juga berarti kembang: dekorasi restoran, hotel, dan acara.
_KEMBANG = _re(r"dekor|\bdecor|segar|karangan|rangkaian|\btaman|tanaman|florist|flower|papan|buket|bouquet|\bvas\b|\bhias|\bpot\b|kamar|\bmeja|altar|canang|sesaj|penjualan bunga|toko bunga")
_BUNGA_JELAS = _re(r"beban bunga|\binterest\b|pinjaman|\bloan|kredit|\bbank|leasing|\blease|\bsewa|hutang|\butang|obligasi|\bkpr\b|\bkmk\b|pemegang saham|afiliasi")
_BUNGA_USAHA = _re(r"pelanggan|customer|konsumen|piutang|receivable|tagihan|keterlambatan|late payment|overdue")
_ADMIN = _re(r"\badm(in)?\b|administrasi|\bbiaya bank|bank charge|bank fee|\bprovisi\b.*\badm|lain")
_DENDA = _re(r"denda|sanksi|penalt|\bfines?\b(?! dining)|\bskp|\bstp\b")
_SEWA = _re(r"\bsewa|\blease|leasing|guna usaha")
_IMBALAN = _re(r"imbalan (pasca)?kerja|pensiun|pension|defined benefit|provisi (purna|pembongkaran)|unwinding")
_DIVIDEN = _re(r"divide[nd]")
_EFEK = _re(r"\bsaham|reksa ?dana|obligasi|surat berharga|\bsecurit(y|ies) (investment|gain|loss|income)|marketable securit|\binvestasi|\binvestment|\bsukuk")
_EFEK_BUKAN = _re(r"penerbitan|emisi|pemegang saham|shareholder")
_PROPERTI_INV = _re(r"properti investasi|investment propert")
_PROPERTI = _re(r"properti investasi|investment propert|pendapatan sewa|penghasilan sewa|rental income|sewa (gedung|ruko|tanah|bangunan)")
_PINJAMAN = _re(r"biaya (pinjaman|kredit)|beban (keuangan|pendanaan|pinjaman)|borrowing|finance cost|financing cost|\bloan|kredit bank|pinjaman")
_PINJAMAN_JELAS = _re(r"(bunga|provisi|komitmen|commitment|biaya transaksi).*(bank|pinjaman|kredit|\bloan|fasilitas|leasing|\bkpr\b|\bkmk\b)|borrowing cost|finance cost|financing cost|(biaya|beban) pinjaman")
_PROVISI = _re(r"\bprovisi\b")
_PROVISI_USAHA = _re(r"garansi|warrant|bonus|karyawan|pegawai|klaim|claim|hukum|legal|cuti|retur|restruktur|piutang|persediaan|pajak|thr|diskon|komisi")
_MACET = _re(r"macet|tertagih|bad debt|doubtful|kerugian kredit|credit loss|ekspektasian|kartu kredit|credit card|(pinjaman|loan|kredit).*(karyawan|pegawai|staff?|pelanggan|customer|employee)")
_SYARIAH = _re(r"bagi hasil|murabahah|musyarakah|mudh?arabah|nisbah|qardh|margin pembiayaan")
_SYARIAH_JELAS = _re(r"pembiayaan|murabahah|musyarakah|mudh?arabah|\bbank|qardh")
_KURS = _re(r"\bkurs\b|foreign exchange|foreign currency|\bfx\b|\bforex\b|exchange (gain|loss|difference|rate)|mata uang asing")
_KURS_PINJAMAN = _re(r"pinjaman|\bloan|borrowing|(hutang|utang) (bank|leasing|sewa)|\blease|obligasi")
_KURS_KAS = _re(r"\bkas\b|\bbank\b|\bcash\b|deposito|rekening")
_KURS_USAHA = _re(r"piutang|(hutang|utang) (usaha|dagang)|receivable|payable|supplier|pemasok|pelanggan|customer|penjualan|pembelian")
_LEPAS = _re(r"pelepasan|penjualan (aset|aktiva)|dispos|sale of (fixed )?asset|(laba|rugi|keuntungan|kerugian|gain|loss).*(penjualan|jual|sale).*(aset|aktiva|kendaraan|mesin|tanah|bangunan|peralatan|asset|vehicle|equipment)")
_UMUM = _re(r"lain ?-? ?lain|\blainnya\b|\blain\b|\bother\b|\bmisc|\brupa-rupa\b|sundry")

_S_IMPAIR = _re(r"penurunan nilai|impairment")
_S_PIUTANG = _re(r"piutang|receivable|kredit ekspektasian|credit loss")
_S_SEDIA = _re(r"(persediaan|stok|stock|inventor|barang).*(rusak|usang|kadaluars?a|kedaluwarsa|penurunan|write.?down|obsolete|hapus|penyesuaian|selisih)|(penurunan|penyesuaian|selisih|write.?down|penghapusan|hapus buku).*(persediaan|stok|stock|inventor)")
_S_SUSUT = _re(r"penyusutan|depresiasi|depreciat")
_S_AMOR = _re(r"amorti[sz]")
# Pembebanan biaya dibayar di muka sering dinamai amortisasi, padahal bukan amortisasi aset takberwujud (PSAK 238).
_S_BUKAN_AMOR = _re(r"dibayar di ?muka|prepaid|\bsewa|\brent|asuransi|insurance|provisi|pinjaman|\bloan")
_S_KARYAWAN = _re(r"\bgaji|\bupah|salary|salaries|\bwage|lembur|overtime|\bthr\b|\bbonus|insentif|pesangon|severance|tunjangan|bpjs|jamsostek|karyawan|pegawai|payroll|imbalan kerja|employee|\bstaff?\b|pengobatan|pph 21")
_S_ORANG_LUAR = _re(r"pelanggan|customer|konsumen|pembeli|supplier|pemasok|vendor|\bagen\b|reseller|distributor")
_S_ORANG_DALAM = _re(r"karyawan|pegawai|employee|\bstaff?\b|\bgaji|\bupah")
_STD_SIFAT = [("std_expense_operating_depreciation", "depreciation"), ("std_expense_operating_amorti", "amortisation"), ("std_expense_operating_salary", "employee"),
              ("std_expense_operating_employee", "employee"), ("std_expense_operating_bonus", "employee"), ("std_expense_operating_severance", "employee")]


def tebak_sifat(info: Dict[str, Any]) -> Optional[str]:
    """Sifat beban untuk catatan par. 83. Penurunan nilai PIUTANG bukan rugi penurunan nilai PSAK 236, jadi tidak ditandai."""
    if info["section"] not in ("cost_of_sales", "operating_expenses", "other_expense"):
        return None
    nama = info["name"] or ""
    if _S_SEDIA.search(nama):
        return "inventory"
    if _S_IMPAIR.search(nama) and not _S_PIUTANG.search(nama):
        return "impairment"
    if _S_SUSUT.search(nama):
        return "depreciation"
    if _S_AMOR.search(nama):
        return None if _S_BUKAN_AMOR.search(nama) else "amortisation"
    if _S_ORANG_LUAR.search(nama) and not _S_ORANG_DALAM.search(nama):
        return None
    if _S_KARYAWAN.search(nama):
        return "employee"
    std = (info.get("standard_account_code") or "").lower()
    return next((s for awal, s in _STD_SIFAT if std.startswith(awal)), None)


def klasifikasi_aturan(info: Dict[str, Any], profil: Dict[str, Any]) -> Dict[str, Any]:
    """{category, kind, nature, reason, paragraph, review}. `review` = aturan tidak cukup yakin, perlu dilihat orang."""
    nama, seksi = info["name"] or "", info["section"]
    std = (info.get("standard_account_code") or "").lower()
    masuk = seksi in ("revenue", "other_income")
    lain = seksi in ("other_income", "other_expense")
    beban = seksi in ("cost_of_sales", "operating_expenses", "other_expense")
    bank = bool(_BUNGA_BANK.search(nama))
    kembang = bool(_BUNGA_KATA.search(nama) and _KEMBANG.search(nama) and not _BUNGA_JELAS.search(nama))
    bunga = bool(_BUNGA_KATA.search(nama)) and not kembang and not _DIVIDEN.search(nama)
    kas_di_operasi = profil["invest_financial"] or (profil["customer_financing"] and profil["financing_policy"] == "all")
    pinjaman_di_operasi = profil["customer_financing"] and profil["financing_policy"] == "all"

    def h(kategori: str, jenis: str, alasan: str, par: str, ragu: bool = False) -> Dict[str, Any]:
        return {"category": kategori, "kind": jenis, "nature": tebak_sifat(info), "reason": alasan, "paragraph": par, "review": ragu}

    if _HENTI.search(nama):
        return h("discontinued", "discontinued", "Result of an operation that has been discontinued.", "68")

    # Pajak
    if (bunga or bank) and _PAJAK.search(nama) and not masuk:
        return h("operating", "final_tax", "Tax withheld on interest is a final tax, not an income tax under PSAK 212. No other category fits it.", "52", True)
    if seksi == "income_tax" or (_PAJAK_PENGHASILAN.search(nama) and seksi != "revenue"):
        if _PAJAK_FINAL.search(nama):
            return h("operating", "final_tax", "Final tax is charged on gross income, not on profit, so it is not an income tax under PSAK 212.", "67", True)
        if _DENDA.search(nama):
            return h("operating", "operating", "A tax penalty is not income tax.", "52", True)
        if _PAJAK_LAIN.search(nama) and not _PAJAK_PENGHASILAN.search(nama):
            return h("operating", "operating", "This tax is not charged on the company's profit.", "67", True)
        return h("income_tax", "tax", "Income tax expense under PSAK 212.", "67", seksi != "income_tax")

    # Selisih kurs mengikuti kategori pos yang menimbulkannya. Tanpa petunjuk di nama, Hitung membaca jurnalnya.
    if _KURS.search(nama):
        if _KURS_PINJAMAN.search(nama):
            return h("operating" if pinjaman_di_operasi else "financing", "fx", "Exchange difference on borrowings, so it goes with the cost of borrowing.", "B65")
        if _KURS_USAHA.search(nama):
            return h("operating", "fx", "Exchange difference on sales or purchases.", "B65")
        if _KURS_KAS.search(nama):
            return h("operating" if kas_di_operasi else "investing", "fx", "Exchange difference on cash, so it goes with the income from cash.", "B65")
        return h("operating", "fx", "An exchange difference follows the item that caused it. It is not clear yet which item this was.", "B65", True)
    if lain and _ASOSIASI.search(nama):
        return h("investing", "associate", "Result of associates and joint ventures.", "53(a)")

    if masuk:
        if (bunga or bank) and not (seksi == "revenue" and _KEMBANG.search(nama)):
            if _BUNGA_USAHA.search(nama):
                return h("operating", "customer_interest", "Interest charged to customers comes from the main business.", "52")
            campur = bool(_ADMIN.search(nama))
            if kas_di_operasi:
                return h("operating", "interest_income", "Interest is part of this company's main business.", "56")
            return h("investing", "interest_income", "Interest on bank balances and deposits.", "53(b)", seksi == "revenue" or campur)
        if lain and _SYARIAH.search(nama):
            if _SYARIAH_JELAS.search(nama) or bank:
                return h("operating" if kas_di_operasi else "investing", "interest_income", "Profit sharing on bank balances works like interest.", "53(b)")
            return h("operating", "other", "It is not clear who shares the profit: a bank is investing, a business partner is operating.", "52", True)
        if seksi == "revenue" and _PROPERTI_INV.search(nama) and not profil["invest_property"]:
            return h("investing", "property_rent", "Income from investment property, while renting out property is not marked as the main business.", "53(c)", True)
        if lain and (_DIVIDEN.search(nama) or (_EFEK.search(nama) and not _EFEK_BUKAN.search(nama) and not _PROPERTI_INV.search(nama))):
            jenis = "dividend" if _DIVIDEN.search(nama) else "securities"
            if profil["invest_financial"]:
                return h("operating", jenis, "Investing in financial assets is this company's main business.", "58")
            return h("investing", jenis, "Return from an investment that earns income on its own.", "53(c)")
        if lain and _PROPERTI.search(nama):
            if profil["invest_property"]:
                return h("operating", "property_rent", "Renting out property is this company's main business.", "58")
            return h("investing", "property_rent", "Rent is investing when it comes from investment property. Rent from an asset the business uses is operating.", "53(c)", not _PROPERTI_INV.search(nama))
        if lain and std == "std_other_income_interest" and not kembang:
            return h("investing", "interest_income", "The Chart of Accounts marks this as interest income.", "53(b)", True)
    elif beban:
        if _DENDA.search(nama):
            if bunga and _PINJAMAN.search(nama):
                return h("financing", "borrowing", "Interest and penalties on a loan.", "60", True)
            return h("operating", "operating", "Fines and penalties do not come from raising finance.", "52")
        if _PROPERTI_INV.search(nama) and not profil["invest_property"]:
            susut = bool(_S_SUSUT.search(nama) or _S_IMPAIR.search(nama))
            if susut or _LEPAS.search(nama):
                return h("investing", "property_cost" if susut else "property_rent", "Depreciation, impairment and sale of investment property follow the rent it earns.", "54")
        if (bunga or lain) and _IMBALAN.search(nama):
            return h("financing", "other_interest", "Interest on a liability that did not come from raising finance.", "61", not bunga)
        if bunga and _SEWA.search(nama):
            return h("financing", "other_interest", "Interest on lease liabilities.", "61")
        if bunga and seksi == "cost_of_sales" and not _BUNGA_JELAS.search(nama):
            return h("operating", "operating", "In the cost of sales, this usually means flowers and not interest.", "52", True)
        syariah = bool(_SYARIAH.search(nama)) and (lain or bool(_SYARIAH_JELAS.search(nama)))
        provisi = bool(_PROVISI.search(nama)) and not _PROVISI_USAHA.search(nama) and lain
        pinjam = (lain and bool(_PINJAMAN.search(nama)) and not _MACET.search(nama)) or (bool(_PINJAMAN_JELAS.search(nama)) and not _MACET.search(nama) and not _PROVISI_USAHA.search(nama))
        std_bunga = lain and std == "std_other_expense_interest" and not kembang and not _MACET.search(nama)
        if bunga or pinjam or provisi or syariah or std_bunga:
            if pinjaman_di_operasi:
                return h("operating", "borrowing", "The company chose to show the cost of all its borrowings in operating.", "65(a)(ii)")
            if bunga and _ADMIN.search(nama):
                return h("financing", "borrowing", "This account mixes interest with bank charges. Bank charges are operating, so the two should have their own accounts.", "60", True)
            pasti = pinjam or (bunga and (lain or bool(_BUNGA_JELAS.search(nama)))) or (syariah and bool(_SYARIAH_JELAS.search(nama))) or (provisi and nama.strip().lower() in ("provisi", "beban provisi", "biaya provisi"))
            return h("financing", "borrowing", "Cost of borrowing." if pasti else "This looks like a cost of borrowing.", "60", profil["customer_financing"] or not pasti)
        if lain and _LEPAS.search(nama) and not _EFEK.search(nama):
            return h("operating", "disposal", "Gain or loss on an asset the business uses.", "B60")
        if lain and _EFEK.search(nama) and not _EFEK_BUKAN.search(nama):
            if profil["invest_financial"]:
                return h("operating", "securities", "Investing in financial assets is this company's main business.", "58")
            return h("investing", "securities", "Loss from an investment that earns income on its own.", "53(c)")

    if seksi == "other_income" and _LEPAS.search(nama):
        return h("operating", "disposal", "Gain or loss on an asset the business uses.", "B60")
    if lain:
        return h("operating", "other", "Operating is the category for everything that does not belong elsewhere.", "52", bool(_UMUM.search(nama)))
    if not info["in_coa"]:
        return h("operating", "operating", "This account is not in the Chart of Accounts.", "52", True)
    return h("operating", "operating", "Part of the main business.", "52", bool(kembang and lain))


def klasifikasi(peta: Dict[str, Dict[str, Any]], profil: Dict[str, Any], pilihan: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{kode akun: klasifikasi efektif}. `pilihan` = {kode: {category, nature, report_name, source, reason}} yang disimpan pengguna."""
    hasil = {}
    for kode, info in peta.items():
        if info["jenis"] != "PL":
            continue
        a = klasifikasi_aturan(info, profil)
        a.update(source="rule", rule_category=a["category"], rule_nature=a["nature"], report_name=None, chosen=False, auto=False)
        p = pilihan.get(kode)
        if p:
            if p.get("category") in KUNCI_KATEGORI:
                if p["category"] != a["category"]:
                    a["paragraph"] = None
                a["category"], a["review"], a["chosen"] = p["category"], False, True
                a["reason"] = p.get("reason") or ("Chosen by your team." if p["category"] != a["rule_category"] else a["reason"])
            if p.get("nature"):
                a["nature"] = None if p["nature"] == "none" else p["nature"]
            a["report_name"] = p.get("report_name") or None
            a["source"] = p.get("source") or "user"
        hasil[kode] = a
    return hasil


# ============================================================
# NILAI AKUN PER KATEGORI
# ============================================================

Periode = Tuple[date, date]
_REVALUASI = _re(r"revalua|penilaian kembali|unrealized")


class Hitung:
    """Nilai tiap akun laba rugi per kategori untuk periode apa pun di dalam `rentang`. Hampir semua akun hanya punya satu kategori.
    Pengecualiannya akun selisih kurs: nilainya dibagi menurut akun yang menimbulkan selisihnya, dibaca dari jurnalnya:
      pinjaman / sewa di jurnalnya -> pendanaan; hanya kas dan bank -> investasi; selain itu -> operasi.
    Bagian yang jurnalnya tidak bisa dibaca tetap di operasi, jadi jumlah semua bagian selalu sama dengan saldo akunnya."""

    def __init__(self, buku: mapped.Buku, klas: Dict[str, Dict[str, Any]], profil: Dict[str, Any], rentang: Iterable[Optional[Periode]]):
        self.buku, self.profil = buku, profil
        self.klas = dict(klas)
        periode = [p for p in rentang if p]
        self._kurs: Dict[str, List[Tuple[date, str, float]]] = {}
        kode = {k for k, i in buku.akun("PL") if klas[k]["kind"] == "fx" and klas[k]["review"] and not klas[k]["chosen"]}
        kode = {k for k in kode if any(abs(buku.mutasi(k, *p)) >= 0.005 for p in periode)}
        if kode:
            self._baca_kurs(kode, min(p[0] for p in periode), max(p[1] for p in periode))

    def _golongan(self, kode: str) -> Optional[str]:
        """Kategori selisih kurs yang ditimbulkan akun neraca ini; None = bukan akun neraca."""
        i = self.buku.peta.get(kode)
        if not i or i["jenis"] != "BS":
            return None
        p = self.profil
        semua = p["customer_financing"] and p["financing_policy"] == "all"
        if i["cash_flow_category"] == "CASH":
            return "operating" if p["invest_financial"] or semua else "investing"
        if i["section"] in mapped.SEKSI_LIABILITAS and (i["cash_flow_category"] == "FINANCING" or _KURS_PINJAMAN.search(i["name"] or "")):
            return "operating" if semua else "financing"
        return "operating"

    def _baca_kurs(self, kode: Set[str], dari: date, sampai: date) -> None:
        jelas: Set[str] = set()
        ragu: Set[str] = set()
        hasil: Dict[str, List[Tuple[date, str, float]]] = {k: [] for k in kode}
        for baris in self.buku.jurnal_kas(dari, sampai, kode).values():
            lawan = [(self._golongan(k), k, v) for k, _, _, v in baris if k not in kode]
            lawan = [x for x in lawan if x[0]]
            for k, tgl, ket, v in baris:
                if k not in kode or abs(v) < 0.005:
                    continue
                (jelas if lawan else ragu).add(k)
                if not lawan:
                    hasil[k].append((tgl, "operating", -v))
                elif _REVALUASI.search(ket or ""):
                    # Revaluasi: setiap baris neraca adalah selisih kursnya sendiri. Dibagi menurut baris yang searah.
                    searah = [(g, abs(x)) for g, _, x in lawan if x * v < 0] or [("operating", 1.0)]
                    tot = sum(x for _, x in searah)
                    per: Dict[str, float] = defaultdict(float)
                    for g, x in searah:
                        per[g] += -v * x / tot
                    hasil[k].extend((tgl, g, x) for g, x in per.items())
                else:
                    # Pelunasan: yang menimbulkan selisih adalah utang / piutang yang dilunasi, bukan kas pembayarnya.
                    ada = {g for g, _, _ in lawan}
                    non_kas = {g for g, x, _ in lawan if self.buku.peta[x]["cash_flow_category"] != "CASH"}
                    hasil[k].append((tgl, "financing" if "financing" in ada else next(iter(ada)) if not non_kas else "operating", -v))
        for k in kode:
            if not hasil[k]:
                continue
            self._kurs[k] = hasil[k]
            asal = self.klas[k]
            self.klas[k] = {**asal, "auto": True, "review": k in ragu, "paragraph": "B65", "reason":
                            "Some of its journals do not show what caused the difference, so that part is in operating." if k in ragu else
                            "Divided by what caused the difference in each journal: loans are financing, cash is investing, the rest is operating."}

    def nilai(self, kode: str, p: Optional[Periode]) -> Dict[str, float]:
        """{kategori: nilai}; + menambah laba. Jumlahnya sama dengan nilai akun."""
        v = nilai_akun(self.buku, kode, p)
        if v is None:
            return {}
        if kode not in self._kurs:
            return {self.klas[kode]["category"]: v}
        per: Dict[str, float] = defaultdict(float)
        for tgl, g, x in self._kurs[kode]:
            if p[0] <= tgl <= p[1]:
                per[g] += x
        r = {g: round(x, 2) + 0.0 for g, x in per.items() if g != "operating" and abs(x) >= 0.005}
        sisa = round(v - sum(r.values()), 2) + 0.0
        return {**r, **({"operating": sisa} if abs(sisa) >= 0.005 or not r else {})}

    def pasangan(self, kode: str, kini: Periode, banding: Optional[Periode]) -> List[Tuple[Dict[str, Any], float, Optional[float]]]:
        """[(klasifikasi bagian, nilai periode ini, nilai pembanding)], urut kategori."""
        a, b = self.nilai(kode, kini), self.nilai(kode, banding)
        utama = self.klas[kode]
        return [(utama if g == utama["category"] else {**utama, "category": g}, a.get(g, 0.0), None if banding is None else b.get(g, 0.0))
                for g, _, _ in KATEGORI if g in a or g in b]


# ============================================================
# LAPORAN LABA RUGI
# ============================================================

# Nama baris untuk akun yang tidak lagi dikelompokkan menurut sub COA-nya: (Inggris, Indonesia).
_BARIS: Dict[Tuple[str, str], Tuple[str, str]] = {
    ("investing", "interest_income"): ("Interest income", "Penghasilan bunga"),
    ("investing", "dividend"): ("Dividend income", "Penghasilan dividen"),
    ("investing", "securities"): ("Income from investments", "Penghasilan investasi"),
    ("investing", "associate"): ("Share of profit of associates and joint ventures", "Bagian laba entitas asosiasi dan ventura bersama"),
    ("investing", "property_rent"): ("Rental income from investment property", "Penghasilan sewa properti investasi"),
    ("investing", "fx"): ("Exchange differences on cash", "Selisih kurs atas kas dan setara kas"),
    ("investing", "property_cost"): ("Depreciation and impairment of investment property", "Penyusutan dan penurunan nilai properti investasi"),
    ("financing", "fx"): ("Exchange differences on borrowings", "Selisih kurs atas pinjaman"),
    ("financing", "borrowing"): ("Interest expense on borrowings", "Beban bunga atas pinjaman"),
    ("financing", "other_interest"): ("Interest expense on lease and other liabilities", "Beban bunga atas liabilitas sewa dan liabilitas lain"),
}
_BARIS_LAIN = {
    "investing": ("Other investing income and expenses", "Penghasilan dan beban investasi lain"),
    "financing": ("Other financing income and expenses", "Penghasilan dan beban pendanaan lain"),
    "income_tax": ("Income tax expense", "Beban pajak penghasilan"),
    "discontinued": ("Profit or loss from discontinued operations", "Laba (rugi) dari operasi yang dihentikan"),
}
_BLOK_OPERASI = [("revenue", "Revenue", "Pendapatan"), ("cost_of_sales", "Cost of sales", "Beban pokok penjualan"),
                 ("operating_expenses", "Operating expenses", "Beban operasi"), ("other_operating", "Other operating income and expenses", "Penghasilan dan beban operasi lain")]
_BARIS_ID = {
    "Sales Revenue": "Pendapatan penjualan", "Food & Beverage Revenue": "Pendapatan makanan dan minuman", "Service Revenue": "Pendapatan jasa",
    "Hospitality Revenue": "Pendapatan perhotelan", "Sales Deductions": "Potongan dan retur penjualan", "Other Operating Revenue": "Pendapatan usaha lain",
    "Food Cost": "Beban pokok makanan", "Beverage Cost": "Beban pokok minuman", "Other Cost Of Sales": "Beban pokok lain", "Freight / Delivery Cost": "Beban pengiriman",
    "Production Cost": "Beban produksi", "Merchandise Cost": "Beban pokok barang dagang", "Purchase Discount": "Potongan pembelian", "Purchase Return": "Retur pembelian",
    "Selling Expenses": "Beban penjualan", "General & Administrative Expenses": "Beban umum dan administrasi", "Accounts not in COA": "Akun di luar bagan akun",
    "Commission / Other Investment Income": "Komisi dan penghasilan investasi lain", "Dividend Income": "Penghasilan dividen", "Interest Income": "Penghasilan bunga", "Interest Expense": "Beban bunga",
    "Other Income": "Penghasilan lain", "Other Expense": "Beban lain", "Foreign Exchange Gain": "Laba selisih kurs", "Foreign Exchange Loss": "Rugi selisih kurs", "Gain On Disposal": "Laba pelepasan aset",
    "Loss On Disposal": "Rugi pelepasan aset", "Income Tax": "Pajak penghasilan", "Income Tax Expense": "Beban pajak penghasilan",
}
# Beban menurut sifat (par. 78 & 80): kunci, Inggris, Indonesia, pola nama akun. Urutan = prioritas; lima sifat par. 83 lebih dulu.
_SIFAT_LAIN: List[Tuple[str, str, str, "re.Pattern[str]"]] = [
    ("rent", "Rent", "Beban sewa", _re(r"\bsewa|\brent")), ("utilities", "Electricity, water, phone and internet", "Listrik, air, telepon, dan internet", _re(r"listrik|\bair\b|\bpam\b|pdam|\bgas\b|telepon|telp|internet|electric|\bwater|utilit|communication")),
    ("marketing", "Advertising and promotion", "Iklan dan promosi", _re(r"iklan|promo|marketing|pemasaran|\bads\b|advert|endorse|entertain|hiburan")),
    ("commission", "Commissions and payment charges", "Komisi dan biaya pembayaran", _re(r"komisi|commission|\bmdr\b|\bedc\b|\bqris\b|payment|administrasi bank|bank charge|admin bank|biaya bank|merchant")),
    ("transport", "Travel, transport and delivery", "Perjalanan, transportasi, dan pengiriman", _re(r"perjalanan|transport|\btravel|pengiriman|pengangkutan|\bbbm\b|bensin|parkir|\btol\b|freight|courier|kurir|delivery|ongkir")),
    ("repairs", "Repairs and maintenance", "Perbaikan dan pemeliharaan", _re(r"perbaikan|pemeliharaan|maintenance|repair|renovasi|kebersihan|keamanan|cleaning|laundry|linen")),
    ("professional", "Professional and software fees", "Jasa profesional dan perangkat lunak", _re(r"profesional|professional|hukum|legal|audit|konsult|consult|notaris|software|langganan|subscription|lisensi")),
    ("tax_licence", "Taxes and licences", "Pajak dan perizinan", _re(r"pajak|\bpph\b|\btax|perizinan|\bizin|licen[cs]e|retribusi|\bpbb\b|materai|meterai")),
    ("insurance", "Insurance", "Asuransi", _re(r"asuransi|insurance")), ("credit_loss", "Credit losses", "Kerugian kredit ekspektasian", _re(r"tertagih|macet|bad debt|credit loss|penghapusan piutang|penurunan nilai piutang")),
    ("supplies", "Supplies", "Perlengkapan", _re(r"perlengkapan|supplies|\balat\b|\batk\b|material|percetakan|kemasan|pengemasan|packag|kantor")),
]


def _baris_sifat(info: Dict[str, Any], k: Dict[str, Any]) -> Tuple[str, str]:
    """(Inggris, Indonesia) baris beban operasi menurut sifat."""
    if k["nature"]:
        return next((en, i) for kunci, en, i in SIFAT if kunci == k["nature"])
    nama = info["name"] or ""
    for _, en, idn, pola in _SIFAT_LAIN:
        if pola.search(nama) and not (info["section"] == "cost_of_sales" and en in ("Electricity, water, phone and internet", "Supplies")):
            return en, idn
    if info["section"] == "cost_of_sales":
        return "Materials and goods used", "Bahan dan barang yang digunakan"
    return "Other operating expenses", "Beban operasi lain"


def _tempat(info: Dict[str, Any], k: Dict[str, Any], sifat: bool = False) -> Tuple[str, str, str]:
    """(blok, label Inggris, label Indonesia) baris tempat akun ini berada. `sifat` = beban operasi disajikan menurut sifat."""
    kat, s, nama = k["category"], info["section"], k.get("report_name")
    if kat != "operating":
        en, idn = _BARIS.get((kat, k["kind"])) or _BARIS_LAIN[kat]
        blok = kat
    elif s == "revenue":
        blok, en, idn = s, info["line"], _BARIS_ID.get(info["line"], info["line"])
    elif k["kind"] == "fx":
        blok, en, idn = "other_operating", "Foreign exchange differences", "Selisih kurs"
    elif s == "other_income":
        blok, en, idn = "other_operating", *(("Gain or loss on disposal of assets", "Laba (rugi) pelepasan aset") if k["kind"] == "disposal" else ("Other operating income", "Penghasilan operasi lain"))
    elif k["kind"] == "disposal":
        blok, en, idn = "other_operating", "Gain or loss on disposal of assets", "Laba (rugi) pelepasan aset"
    elif s == "income_tax" or k["kind"] == "final_tax":
        blok, en, idn = "other_operating", "Final tax", "Pajak final"
    elif sifat:
        blok = "operating_expenses"
        en, idn = _baris_sifat(info, k)
    elif s in ("cost_of_sales", "operating_expenses"):
        blok, en, idn = s, info["line"], _BARIS_ID.get(info["line"], info["line"])
    else:
        blok, en, idn = "other_operating", "Other operating expenses", "Beban operasi lain"
    return (blok, nama, nama) if nama else (blok, en, idn)


def nilai_akun(buku: mapped.Buku, kode: str, periode: Optional[Tuple[date, date]]) -> Optional[float]:
    return None if periode is None else round(-buku.mutasi(kode, *periode), 2) + 0.0


def _jumlah(daftar: Iterable[Dict[str, Any]], kunci: str) -> float:
    return round(sum(x[kunci] or 0.0 for x in daftar), 2) + 0.0


def tanpa_subtotal_pendanaan(profil: Dict[str, Any]) -> bool:
    """Par. 73: subtotal 'sebelum pendanaan dan pajak' tidak disajikan kalau semua beban pinjaman berada di operasi."""
    return bool(profil["customer_financing"] and profil["financing_policy"] == "all")


def susun_laba_rugi(h: Hitung, kini: Periode, banding: Optional[Periode], sifat: bool = False, selalu: Iterable[str] = ()) -> Dict[str, Any]:
    """Baris laporan siap tampil + ringkasan subtotal. Nilai bertanda (+ menambah laba). `sifat` = beban operasi menurut sifat, bukan
    menurut fungsi. `selalu` = akun yang barisnya tetap ditulis walau nilainya nol (dipakai laporan per bulan)."""
    buku, klas, profil, selalu = h.buku, h.klas, h.profil, set(selalu)
    blok: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for kode, info in buku.akun("PL"):
        for k, a, b in h.pasangan(kode, kini, banding):
            if mapped._nol(a, b) and kode not in selalu:
                continue
            nama_blok, en, idn = _tempat(info, k, sifat)
            baris = blok.setdefault(nama_blok, {}).setdefault(en, {"type": "line", "key": f"{nama_blok}:{mapped._slug(en)}", "category": k["category"], "label": en, "label_id": idn, "accounts": []})
            baris["accounts"].append({"code": kode, "name": info["name"], "amount": a, "compare": b, "review": k["review"]})
    if sifat:   # beban menurut sifat: yang terbesar di atas, "lain" selalu paling bawah
        beban = blok.get("operating_expenses", {})
        blok["operating_expenses"] = dict(sorted(beban.items(), key=lambda x: (bool(_UMUM.search(x[0])), _jumlah(x[1]["accounts"], "amount"))))

    ada = banding is not None
    rows: List[Dict[str, Any]] = []
    jalan = {"amount": 0.0, "compare": 0.0}
    ringkas: Dict[str, Dict[str, Optional[float]]] = {}

    def tulis(nama_blok: str) -> None:
        for baris in blok.get(nama_blok, {}).values():
            baris["amount"] = _jumlah(baris["accounts"], "amount")
            baris["compare"] = _jumlah(baris["accounts"], "compare") if ada else None
            jalan["amount"] += baris["amount"]
            jalan["compare"] += baris["compare"] or 0.0
            rows.append(baris)

    def subtotal(kunci: str, en: str, idn: str, wajib: bool, tampil: bool = True) -> None:
        nilai = {"amount": round(jalan["amount"], 2) + 0.0, "compare": round(jalan["compare"], 2) + 0.0 if ada else None}
        ringkas[kunci] = nilai
        if tampil:
            rows.append({"type": "subtotal", "key": kunci, "label": en, "label_id": idn, "required": wajib, **nilai})

    def judul(kunci: str) -> None:
        en, idn = next((e, i) for k, e, i in KATEGORI if k == kunci)
        rows.append({"type": "category", "key": kunci, "label": en, "label_id": idn})

    def jumlah_blok(kunci: str, en: str, idn: str) -> None:
        """Pendapatan (par. 75) dan beban pokok penjualan (par. 82) wajib terbaca sebagai satu angka kalau barisnya lebih dari satu."""
        daftar = list(blok.get(kunci, {}).values())
        if len(daftar) > 1:
            rows.append({"type": "sum", "key": f"sum:{kunci}", "label": en, "label_id": idn, "of": [x["key"] for x in daftar], "amount": _jumlah(daftar, "amount"), "compare": _jumlah(daftar, "compare") if ada else None})

    judul("operating")
    tulis("revenue")
    jumlah_blok("revenue", "Total revenue", "Jumlah pendapatan")
    ringkas["revenue"] = {"amount": round(jalan["amount"], 2) + 0.0, "compare": round(jalan["compare"], 2) + 0.0 if ada else None}
    tulis("cost_of_sales")
    jumlah_blok("cost_of_sales", "Total cost of sales", "Jumlah beban pokok penjualan")
    subtotal("gross_profit", "Gross profit", "Laba bruto", False, bool(blok.get("cost_of_sales")))
    if sifat:   # beban menurut sifat tidak punya beban pokok penjualan, jadi tidak ada laba bruto
        ringkas.pop("gross_profit")
    tulis("operating_expenses")
    tulis("other_operating")
    subtotal("operating_profit", "Operating profit or loss", "Laba (rugi) operasi", True)
    judul("investing")
    tulis("investing")
    subtotal("profit_before_financing_tax", "Profit or loss before financing and income taxes", "Laba (rugi) sebelum pendanaan dan pajak penghasilan", True, not tanpa_subtotal_pendanaan(profil))
    judul("financing")
    tulis("financing")
    subtotal("profit_before_tax", "Profit or loss before income taxes", "Laba (rugi) sebelum pajak penghasilan", False)
    judul("income_tax")
    tulis("income_tax")
    henti = bool(blok.get("discontinued"))
    subtotal("profit_continuing", "Profit or loss from continuing operations", "Laba (rugi) dari operasi yang dilanjutkan", False, henti)
    if henti:
        judul("discontinued")
        tulis("discontinued")
    subtotal("profit", "Profit or loss", "Laba (rugi)", True)

    # Laba operasi sebelum penyusutan, amortisasi, dan penurunan nilai: boleh dipakai tanpa menjadi UKTM (par. 118(c)).
    tambah = {"amount": 0.0, "compare": 0.0}
    for baris in rows:
        for a in baris.get("accounts", []) if baris.get("category") == "operating" else []:
            if klas[a["code"]]["nature"] in ("depreciation", "amortisation", "impairment"):
                tambah["amount"] -= a["amount"]
                tambah["compare"] -= a["compare"] or 0.0
    op = ringkas["operating_profit"]
    ringkas["opdai"] = {"amount": round(op["amount"] + tambah["amount"], 2) + 0.0, "compare": round(op["compare"] + tambah["compare"], 2) + 0.0 if ada else None}
    return {"rows": rows, "summary": ringkas}


_BAGIAN_OPERASI_LAMA = ("revenue", "cost_of_sales", "operating_expenses")


def jembatan(h: Hitung, kini: Periode) -> Dict[str, Any]:
    """Dari laba operasi di Profit & Loss sekarang (pendapatan - beban pokok - beban operasional) ke laba operasi PSAK 118."""
    lama, pindah = 0.0, []
    for kode, info in h.buku.akun("PL"):
        dulu = info["section"] in _BAGIAN_OPERASI_LAMA
        for k, v, _ in h.pasangan(kode, kini, None):
            kini_op = k["category"] == "operating"
            lama += v if dulu else 0.0
            if dulu != kini_op and abs(v) >= 0.005:
                pindah.append({"code": kode, "name": info["name"], "from": info["section"], "to": k["category"], "effect": round(v if kini_op else -v, 2), "reason": k["reason"]})
    pindah.sort(key=lambda x: -abs(x["effect"]))
    return {"old": round(lama, 2) + 0.0, "new": round(lama + sum(x["effect"] for x in pindah), 2) + 0.0, "moved": pindah}


# ============================================================
# CATATAN: BEBAN MENURUT SIFAT & UKTM
# ============================================================

def beban_menurut_sifat(h: Hitung, kini: Periode, banding: Optional[Periode]) -> Dict[str, Any]:
    """Lima beban par. 83, dirinci ke baris laporan kategori operasi. Nilai positif = beban."""
    kolom: Dict[str, Dict[str, str]] = {}
    baris = {k: {"key": k, "label": en, "label_id": idn, "columns": {}, "compare_columns": {}, "amount": 0.0, "compare": 0.0 if banding else None, "accounts": []} for k, en, idn in SIFAT}
    for kode, info in h.buku.akun("PL"):
        k = h.klas[kode]
        a, b = nilai_akun(h.buku, kode, kini), nilai_akun(h.buku, kode, banding)
        if not k["nature"] or k["category"] != "operating" or mapped._nol(a, b):
            continue
        blok, en, idn = _tempat(info, k)
        if blok == "cost_of_sales" and not k.get("report_name"):
            en, idn = "Cost of sales", "Beban pokok penjualan"
        kunci = mapped._slug(en)
        kolom.setdefault(kunci, {"key": kunci, "label": en, "label_id": idn, "order": str([x[0] for x in _BLOK_OPERASI].index(blok)) + en})
        r = baris[k["nature"]]
        r["columns"][kunci] = round(r["columns"].get(kunci, 0.0) - a, 2) + 0.0
        r["amount"] = round(r["amount"] - a, 2) + 0.0
        if banding:
            r["compare"] = round(r["compare"] - (b or 0.0), 2) + 0.0
            r["compare_columns"][kunci] = round(r["compare_columns"].get(kunci, 0.0) - (b or 0.0), 2) + 0.0
        r["accounts"].append({"code": kode, "name": info["name"], "amount": -a + 0.0})
    urut = sorted(kolom.values(), key=lambda c: c["order"])
    return {"columns": [{k: c[k] for k in ("key", "label", "label_id")} for c in urut], "rows": list(baris.values())}


def susun_uktm(h: Hitung, ukuran: List[Dict[str, Any]], ringkas: Dict[str, Any], kini: Periode, banding: Optional[Periode]) -> List[Dict[str, Any]]:
    """Rekonsiliasi tiap ukuran kinerja tetapan manajemen ke subtotal terdekatnya (par. 122-123). Penyesuaian = akun yang dikeluarkan."""
    def nilai(kode: List[str], p: Optional[Tuple[date, date]]) -> Optional[float]:
        # Akun yang dikeluarkan: beban menambah ukuran, penghasilan menguranginya.
        return None if p is None else round(-sum(nilai_akun(h.buku, k, p) or 0.0 for k in kode if k in h.klas), 2) + 0.0

    hasil = []
    for u in ukuran:
        dasar = ringkas[u["base"]]
        baris = []
        for s in u["adjustments"]:
            a, b = nilai(s["codes"], kini), nilai(s["codes"], banding)
            t = (s.get("tax_rate") or 0.0) / 100
            baris.append({"label": s["label"], "codes": s["codes"], "tax_rate": s.get("tax_rate") or 0.0, "amount": a, "compare": b,
                          "tax_effect": round(-a * t, 2) + 0.0, "compare_tax_effect": None if b is None else round(-b * t, 2) + 0.0})
        sesudah_pajak = u["base"] == "profit"  # hanya laba bersih yang sudah dikurangi pajak
        tot = _jumlah(baris, "amount") + (_jumlah(baris, "tax_effect") if sesudah_pajak else 0.0)
        tot_b = _jumlah(baris, "compare") + (_jumlah(baris, "compare_tax_effect") if sesudah_pajak else 0.0)
        hasil.append({"id": u["id"], "name": u["name"], "reason": u.get("reason") or "", "base": u["base"], "base_amount": dasar["amount"], "base_compare": dasar["compare"],
                      "after_tax": sesudah_pajak, "adjustments": baris, "amount": round(dasar["amount"] + tot, 2) + 0.0,
                      "compare": None if banding is None else round((dasar["compare"] or 0.0) + tot_b, 2) + 0.0})
    return hasil


# ============================================================
# ARUS KAS (PSAK 207 sesudah diubah oleh PSAK 118)
# ============================================================

_AK_BUNGA = _re(r"\bbunga\b|\binterest\b")
_AK_AKUMULASI = _re(r"akumulasi|akum\.?\s|accumulated")
_AK_PAJAK = _re(r"pajak penghasilan|income tax|pph (pasal )?(25|29|badan)")


def susun_arus_kas(h: Hitung, kini: Periode) -> Dict[str, Any]:
    """Metode tidak langsung mulai dari LABA OPERASI. Bunga & dividen diterima = investasi, bunga dibayar = pendanaan (par. 33A-34D).
    Hasil bersihnya selalu sama dengan halaman Cash Flow: yang dipindah hanya tempatnya. Pos di kategori investasi dan pendanaan
    dianggap dibayar / diterima tunai, disesuaikan dengan akun bunga yang masih harus dibayar / diterima kalau akunnya terpisah.
    Yang bukan uang tidak ditampilkan sebagai uang: selisih kurs pinjaman dikurangkan dari mutasi pinjamannya, selisih kurs kas menjadi
    baris sendiri (par. 28), dan laba (rugi) pelepasan aset dipindah ke hasil penjualan asetnya di investasi."""
    buku, klas = h.buku, h.klas
    ak = mapped.susun_arus_kas(buku, *kini)
    op = kurs_kas = susut = 0.0
    akun_kurs: List[Dict[str, Any]] = []
    lepas: List[Dict[str, Any]] = []
    kurs_pinjaman: List[Dict[str, Any]] = []
    seksi: Dict[str, List[Dict[str, Any]]] = {"adjustments": [], "working_capital": [], "tax": [], "investing": [], "financing": []}
    kumpul: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def tambah(s: str, en: str, idn: str, akun: Dict[str, Any]) -> None:
        b = kumpul.get((s, en))
        if b is None:
            b = kumpul[(s, en)] = {"key": f"{s}:{mapped._slug(en)}", "label": en, "label_id": idn, "amount": 0.0, "accounts": []}
            seksi[s].append(b)
        b["amount"] = round(b["amount"] + akun["amount"], 2) + 0.0
        b["accounts"].append(akun)

    pinjaman = "Proceeds from/(repayment of) borrowings"
    label_inv = {"interest_income": ("Interest received", "Bunga yang diterima"), "dividend": ("Dividends received", "Dividen yang diterima"),
                 "securities": ("Placement of investments", _ARUS_ID["Placement of investments"]), "associate": ("Placement of investments", _ARUS_ID["Placement of investments"])}
    for kode, info in buku.akun("PL"):
        for k, v, _ in h.pasangan(kode, kini, None):
            if abs(v) < 0.005:
                continue
            kat, jenis = k["category"], k["kind"]
            a = {"code": kode, "name": info["name"], "amount": v}
            if kat == "operating":
                op += v
                if jenis == "disposal":
                    tambah("adjustments", "Gain or loss on disposal of assets", "Laba (rugi) pelepasan aset", {**a, "amount": -v})
                    lepas.append(a)
            elif kat == "discontinued":
                tambah("adjustments", "Result of discontinued operations", "Hasil operasi yang dihentikan", a)
            elif jenis == "fx" and kat == "investing":
                kurs_kas += v
                akun_kurs.append(a)
            elif jenis == "fx" and kat == "financing":
                kurs_pinjaman.append(a)
            elif jenis == "property_cost":
                tambah("adjustments", "Depreciation and amortisation", "Penyusutan dan amortisasi", a)
            elif kat == "investing":
                tambah("investing", *label_inv.get(jenis, ("Other investment income received", "Penghasilan investasi lain yang diterima")), a)
            elif kat == "financing":
                tambah("financing", "Interest paid", "Bunga yang dibayar", a)
            else:
                tambah("tax", "Income taxes paid", "Pajak penghasilan yang dibayar", a)

    o = ak["operating"]
    for asal, daftar in (("adjustments", o["non_cash_adjustments"]), ("working_capital", o["working_capital"] + o["unmapped"]),
                         ("investing", ak["investing"]["lines"]), ("financing", ak["financing"]["lines"])):
        for b in daftar:
            for x in b["accounts"]:
                akun = {"code": x["code"], "name": x["name"], "amount": x["amount"]}
                if asal == "working_capital" and _AK_BUNGA.search(x["name"] or ""):
                    if x["section"] in mapped.SEKSI_LIABILITAS:
                        tambah("financing", "Interest paid", "Bunga yang dibayar", akun)
                    else:
                        tambah("investing", "Interest received", "Bunga yang diterima", akun)
                elif asal == "working_capital" and _AK_PAJAK.search(x["name"] or ""):
                    tambah("tax", "Income taxes paid", "Pajak penghasilan yang dibayar", akun)
                elif asal == "investing" and x["section"] == "non_current_assets" and _AK_AKUMULASI.search(x["name"] or ""):
                    # Akumulasi penyusutan yang belum dipetakan: penyusutan bukan uang masuk dari investasi.
                    tambah("adjustments", "Depreciation and amortisation", "Penyusutan dan amortisasi", akun)
                    susut += akun["amount"]
                else:
                    tambah(asal, b["label"], _ARUS_ID.get(b["label"], b["label"]), akun)
    if kurs_pinjaman:   # dikurangkan dari mutasi pinjamannya, supaya barisnya berisi uang yang benar-benar masuk / keluar
        baris = next((b for b in seksi["financing"] if b["label"] == pinjaman), None) or next((b for b in seksi["financing"] if re.search("borrowing|lease", b["label"])), None)
        for a in kurs_pinjaman:
            tambah("financing", baris["label"] if baris else pinjaman, baris["label_id"] if baris else _ARUS_ID[pinjaman], a)
    if lepas:
        aset = next((b for b in seksi["investing"] if b["label"] == "Acquisition of property, plant and equipment"), None)
        en, idn = ("Acquisition of property, plant and equipment, net of sales", "Perolehan aset tetap, dikurangi hasil penjualan") if aset else ("Proceeds from sale of assets", "Hasil penjualan aset")
        if aset:
            aset.update(label=en, label_id=idn)
            kumpul[("investing", en)] = aset
        for a in lepas:
            tambah("investing", en, idn, a)
    seksi = {k: [b for b in v if abs(b["amount"]) >= 0.005 or any(abs(a["amount"]) >= 0.005 for a in b["accounts"])] for k, v in seksi.items()}
    tot = {k: _jumlah(v, "amount") for k, v in seksi.items()}
    kurs_kas = round(kurs_kas, 2) + 0.0
    dari_operasi = round(op + tot["adjustments"] + tot["working_capital"], 2) + 0.0
    operasi = round(dari_operasi + tot["tax"], 2) + 0.0
    sebelum_kurs = round(operasi + tot["investing"] + tot["financing"], 2) + 0.0
    bersih = round(sebelum_kurs + kurs_kas, 2) + 0.0
    return {
        "operating_profit": round(op, 2) + 0.0, **seksi, "cash_from_operations": dari_operasi,
        "operating_total": operasi, "investing_total": tot["investing"], "financing_total": tot["financing"],
        "net_before_fx": sebelum_kurs, "fx_on_cash": kurs_kas, "fx_accounts": akun_kurs, "net_change": bersih, "opening_cash": ak["opening_cash"], "ending_cash": round(ak["opening_cash"] + bersih, 2) + 0.0,
        "matches": abs(bersih - ak["net_change"]) < 1, "reconciled": ak["check"]["reconciled"], "cash_accounts_mapped": ak["check"]["cash_accounts_mapped"],
        "unmapped_depreciation": round(susut, 2) + 0.0,   # di halaman Cash Flow masih di investasi
        "before": {"operating": o["total"], "investing": ak["investing"]["total"], "financing": ak["financing"]["total"]},
    }


_TOTAL_ARUS = ("operating_profit", "cash_from_operations", "operating_total", "investing_total", "financing_total", "net_before_fx", "fx_on_cash", "net_change", "opening_cash", "ending_cash")


def arus_kas_dengan_pembanding(h: Hitung, kini: Periode, banding: Optional[Periode]) -> Dict[str, Any]:
    """Arus kas periode ini + kolom pembanding di setiap baris, akun, dan jumlah (`compare`)."""
    a = susun_arus_kas(h, kini)
    b = susun_arus_kas(h, banding) if banding else None
    a["compare"] = {k: b[k] for k in _TOTAL_ARUS} if b else None
    for s in ("adjustments", "working_capital", "tax", "investing", "financing"):
        lalu = {x["key"]: x for x in b[s]} if b else {}
        for x in a[s]:
            y = lalu.pop(x["key"], None)
            x["compare"] = (y["amount"] if y else 0.0) if b else None
            akun = defaultdict(float)
            for z in (y or {}).get("accounts", []):
                akun[z["code"]] += z["amount"]
            for z in x["accounts"]:
                z["compare"] = round(akun.pop(z["code"], 0.0), 2) + 0.0 if b else None
            nama = {z["code"]: z["name"] for z in (y or {}).get("accounts", [])}
            x["accounts"] += [{"code": k, "name": nama[k], "amount": 0.0, "compare": round(v, 2) + 0.0} for k, v in akun.items()]
        a[s] += [{**y, "amount": 0.0, "compare": y["amount"], "accounts": [{**z, "amount": 0.0, "compare": z["amount"]} for z in y["accounts"]]} for y in lalu.values()]
    return a


_ARUS_ID = {
    "(Increase)/decrease in trade receivables": "(Kenaikan)/penurunan piutang usaha", "(Increase)/decrease in other receivables": "(Kenaikan)/penurunan piutang lain",
    "(Increase)/decrease in inventories": "(Kenaikan)/penurunan persediaan", "(Increase)/decrease in inventory": "(Kenaikan)/penurunan persediaan",
    "(Increase)/decrease in prepaid taxes": "(Kenaikan)/penurunan pajak dibayar di muka", "(Increase)/decrease in prepayments and advances": "(Kenaikan)/penurunan biaya dibayar di muka dan uang muka",
    "Increase/(decrease) in trade payables": "Kenaikan/(penurunan) utang usaha", "Increase/(decrease) in other payables": "Kenaikan/(penurunan) utang lain",
    "Increase/(decrease) in accrued expenses": "Kenaikan/(penurunan) beban akrual", "Increase/(decrease) in contract liabilities": "Kenaikan/(penurunan) liabilitas kontrak",
    "Increase/(decrease) in taxes payable": "Kenaikan/(penurunan) utang pajak", "Acquisition of property, plant and equipment": "Perolehan aset tetap", "Other non-current assets": "Aset tidak lancar lain",
    "(Increase)/decrease in other current assets": "(Kenaikan)/penurunan aset lancar lain", "Increase/(decrease) in other current liabilities": "Kenaikan/(penurunan) liabilitas jangka pendek lain",
    "Acquisition of intangible assets": "Perolehan aset takberwujud", "Capital injection": "Setoran modal", "Impairment losses": "Rugi penurunan nilai", "Other comprehensive income": "Penghasilan komprehensif lain",
    "Other equity movements": "Perubahan ekuitas lain", "Other non-current liabilities": "Liabilitas jangka panjang lain", "Payment of lease liabilities": "Pembayaran liabilitas sewa",
    "Placement of investments": "Penempatan investasi", "Proceeds from/(repayment of) borrowings": "Penerimaan/(pembayaran) pinjaman",
    "Proceeds from/(repayment of) related party borrowings": "Penerimaan/(pembayaran) pinjaman pihak berelasi", "Provision for employee benefits": "Provisi imbalan kerja", "Retained earnings adjustments": "Penyesuaian saldo laba",
    "Depreciation and amortisation": "Penyusutan dan amortisasi", "Depreciation and amortization": "Penyusutan dan amortisasi", "Other non-cash items": "Pos nonkas lain",
    "Changes in other operating assets and liabilities": "Perubahan aset dan liabilitas operasi lain", "Other investing activities": "Aktivitas investasi lain",
    "Other financing activities": "Aktivitas pendanaan lain", "Accounts without cash flow mapping": "Akun tanpa pemetaan arus kas", mapped.LABEL_DIVIDEN: "Prive dan dividen yang dibayar",
}


# ============================================================
# PEMERIKSAAN KESIAPAN
# ============================================================

_BELUM = {   # judul selama belum selesai: apa yang harus dikerjakan
    "profit": "Profit differs from the Profit & Loss page", "framework": "Choose the accounting standard", "business": "Answer the main business questions",
    "review": "Check the unclear accounts", "labels": "Give large “other” amounts a clear name", "nature": "Mark depreciation and employee costs",
    "cash": "Make the cash flow agree with the bank balance", "compare": "Add last year’s figures", "mixed": "Split accounts with mixed contents", "position": "Assets and liabilities do not balance",
}


def periksa(h: Hitung, akun: List[Dict[str, Any]], laba: Dict[str, Any], laba_buku: float, arus: Dict[str, Any], sifat: Dict[str, Any],
            ada_pembanding: bool, campuran: Iterable[Dict[str, Any]] = (), posisi: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Daftar kesiapan: ok = selesai, todo = perlu dikerjakan, error = angkanya salah."""
    profil = h.profil
    aktif = [a for a in akun if abs(a["amount"]) >= 0.005 or abs(a["compare"] or 0.0) >= 0.005]
    ragu = [a for a in aktif if a["review"]]
    op = max(abs(laba["summary"]["operating_profit"]["amount"]), abs(laba["summary"]["revenue"]["amount"]) * 0.05, 1.0)
    # Dua hal: akun besar yang namanya sendiri "lain-lain", dan akun besar yang tenggelam di baris laporan bernama "Other ...".
    di_baris_lain = {a["code"] for r in laba["rows"] if r["type"] == "line" and _UMUM.search(r["label"]) for a in r["accounts"] if abs(a["amount"]) > op * 0.1}
    umum = [a for a in aktif if not a.get("report_name") and (a["code"] in di_baris_lain or (abs(a["amount"]) > op * 0.05 and _UMUM.search(a["name"] or "")))]
    nama_umum = [n for n in dict.fromkeys(a["report_name"] for a in aktif if a.get("report_name")) if _UMUM.search(n)]
    campur = [c for c in campuran if abs(c["amount"]) > op * 0.01]
    laba_118 = laba["summary"]["profit"]["amount"]
    c = []

    def tambah(kunci: str, ok: bool, judul: str, isi: str, lihat: str, status: str = "todo") -> None:
        c.append({"key": kunci, "status": "ok" if ok else status, "title": judul if ok else _BELUM[kunci], "text": isi, "view": lihat})

    tambah("profit", abs(laba_118 - laba_buku) < 1, "Profit is unchanged", "The same as the Profit & Loss page." if abs(laba_118 - laba_buku) < 1 else "The total differs from the Profit & Loss page.", "statement", "error")
    if posisi is not None:
        tambah("position", posisi["balanced"], "Financial position balances", "Assets equal liabilities plus equity." if posisi["balanced"] else "Assets do not equal liabilities plus equity. Open the Balance Sheet page to find the journal.", "position", "error")
    tambah("framework", profil["framework"] is not None, "Accounting standard chosen", "Decides whether PSAK 118 is required for this company." if profil["framework"] is None else
           {"sak_indonesia": "SAK Indonesia: PSAK 118 is required from 1 January 2027.", "sak_ep": "SAK EP has its own presentation rules, so PSAK 118 is not required.",
            "sak_emkm": "SAK EMKM has its own presentation rules, so PSAK 118 is not required."}[profil["framework"]], "rules")
    tambah("business", profil["confirmed"], "Main business questions answered", "They decide where interest, rent and borrowing costs belong.", "rules")
    tambah("review", not ragu, "Every account in a clear category", "All accounts in use have a clear place." if not ragu else f"{len(ragu)} account{'s' if len(ragu) > 1 else ''} should be checked by a person.", "rules")
    if campur:
        tambah("mixed", False, "", ", ".join(x["name"] for x in campur[:3]) + (" holds" if len(campur) == 1 else " hold") + " amounts that belong in different categories.", "rules")
    else:
        tambah("mixed", True, "No accounts with mixed contents", "No large amount of interest or bank charges was found in the wrong account.", "rules")
    tambah("labels", not umum and not nama_umum, "No large amounts called “other”", "PSAK 118 asks for names that say what an amount is." if not umum and not nama_umum else
           ", ".join([a["name"] for a in umum] + nama_umum if len(umum) + len(nama_umum) < 4 else [a["name"] for a in umum][:3]) + (" is" if len(umum) + len(nama_umum) == 1 else " are") + " large enough to deserve a clearer name. Type one under “Name in the report”.", "rules")
    ada_sifat = any(abs(r["amount"]) >= 0.005 for r in sifat["rows"])
    tambah("nature", ada_sifat, "Expenses by nature identified", "Depreciation, employee benefits and similar costs are ready for the note." if ada_sifat else "No depreciation or employee cost was found in this period.", "notes")
    tambah("cash", arus["matches"] and arus["reconciled"], "Cash flow agrees with the bank balance", "Starts from operating profit and ends at the same cash balance." if arus["matches"] and arus["reconciled"] else
           "No account is mapped as cash yet." if not arus["cash_accounts_mapped"] else "The cash flow does not agree with the Balance Sheet.", "cash", "todo" if not arus["cash_accounts_mapped"] else "error")
    tambah("compare", ada_pembanding, "Comparative figures available", "The first report needs last year restated in the same way, with a reconciliation line by line." if not ada_pembanding else "Last year is shown in the same layout. The reconciliation is under Notes.", "statement")
    return c
