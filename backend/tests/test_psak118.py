"""PSAK 118: aturan kategori, subtotal, arus kas mulai dari laba operasi, UKTM, dan pemeriksaan jawaban AI. Tanpa DB."""

from datetime import date

import pytest

from modules.financial_statements import mapped, psak118_ai as ai, psak118_core as pc, psak118_reports as pr

KINI, LALU = (date(2027, 1, 1), date(2027, 12, 31)), (date(2026, 1, 1), date(2026, 12, 31))


def coa(no, nama, klas, std=None, sub=None, head=None):
    return {"id": no, "acc_no": no, "account_name": nama, "account_classification": klas, "account_head": head or klas, "account_sub": sub or klas, "standard_account_code": std, "is_active": True}


COA = [
    coa("1101", "Kas Bank", "ASSET", "std_asset_current_cash", head="CURRENT ASSET"), coa("1201", "Aset Tetap", "ASSET", "std_asset_noncurrent_ppe", head="NON-CURRENT ASSET"),
    coa("1202", "Akumulasi Penyusutan", "ASSET", "std_asset_noncurrent_ppe_accumulated_depreciation", head="NON-CURRENT ASSET"),
    coa("2101", "Utang Bank", "LIABILITY", "std_liability_current_borrowing", head="CURRENT LIABILITY"), coa("2102", "Utang Bunga", "LIABILITY", "std_liability_current_accrued", head="CURRENT LIABILITY"),
    coa("2103", "Utang PPh Badan", "LIABILITY", "std_liability_current_tax", head="CURRENT LIABILITY"), coa("3101", "Modal", "EQUITY", "std_equity_share_capital", head="EQUITY"),
    coa("4101", "Penjualan", "REVENUE", sub="SALES REVENUE"), coa("5101", "HPP Makanan", "COST OF SALES", sub="FOOD COST"),
    coa("6101", "Gaji", "EXPENSE", sub="GENERAL & ADMINISTRATIVE EXPENSES"), coa("6102", "Penyusutan Peralatan", "EXPENSE", sub="GENERAL & ADMINISTRATIVE EXPENSES"),
    coa("7101", "Pendapatan Bunga - Bank", "OTHER INCOME", "std_other_income_commission", "COMMISSION"), coa("7102", "Rounding", "OTHER INCOME", "std_other_income_dividend", "DIVIDEND INCOME"),
    coa("7103", "Dividen Saham", "OTHER INCOME"), coa("8101", "Beban Bunga Pinjaman", "OTHER EXPENSE", "std_other_expense_interest"), coa("8102", "Administrasi Bank", "OTHER EXPENSE"),
    coa("8103", "Bunga Liabilitas Sewa", "OTHER EXPENSE"), coa("8104", "Rugi Selisih Kurs", "OTHER EXPENSE"), coa("8105", "Rugi Pelepasan Aset Tetap", "OTHER EXPENSE"),
    coa("9101", "Beban Pajak Kini", "INCOME TAX"), coa("9102", "PPh Final 0,5%", "INCOME TAX"),
]
ATURAN = [{"standard_account_code": s, "cash_flow_category": k, "cash_flow_line": None, "equity_component": e, "note_key": None} for s, k, e in (
    ("std_asset_current_cash", "CASH", None), ("std_asset_noncurrent_ppe", "INVESTING", None), ("std_asset_noncurrent_ppe_accumulated_depreciation", "NON_CASH", None),
    ("std_liability_current_borrowing", "FINANCING", None), ("std_liability_current_accrued", "OPERATING", None), ("std_liability_current_tax", "OPERATING", None), ("std_equity_share_capital", "FINANCING", "share_capital"))]


def j(tgl, debit, kredit, nilai):
    return [{"tanggal": tgl, "jurnal_id": f"{tgl}{debit}{kredit}{nilai}", "nomor": "J", "account_code": k, "account_name": k, "debit": nilai if s == "d" else 0, "kredit": nilai if s == "k" else 0} for k, s in ((debit, "d"), (kredit, "k"))]


T = date(2027, 6, 30)
BARIS = sum((j(*x) for x in (
    (date(2026, 5, 1), "1101", "3101", 5000), (date(2026, 6, 1), "1101", "4101", 100), (T, "1101", "4101", 1000), (T, "5101", "1101", 400), (T, "6101", "1101", 150), (T, "6102", "1202", 50),
    (T, "1101", "7101", 10), (T, "1101", "7102", 1), (T, "1101", "7103", 20), (T, "8101", "2102", 60), (T, "2102", "1101", 45), (T, "8102", "1101", 5), (T, "8103", "1101", 8),
    (T, "8104", "1101", 3), (T, "8105", "1201", 7), (T, "9101", "2103", 70), (T, "2103", "1101", 30), (T, "9102", "1101", 5), (T, "1101", "2101", 500), (T, "1201", "1101", 900))), [])
PROFIL = dict(pc.PROFIL_BAWAAN)


def siapkan(profil=PROFIL, pilihan=None):
    buku = mapped.Buku(BARIS, mapped.susun_peta_akun(COA, {}, ATURAN))
    return buku, pc.klasifikasi(buku.peta, profil, pilihan or {})


def hitung(profil=PROFIL, pilihan=None, tambahan=(), rentang=(KINI, LALU)):
    buku = mapped.Buku(BARIS + list(tambahan), mapped.susun_peta_akun(COA, {}, ATURAN))
    return pc.Hitung(buku, pc.klasifikasi(buku.peta, profil, pilihan or {}), profil, rentang)


def test_kategori_dari_nama_bukan_dari_kode_standar_yang_keliru():
    _, k = siapkan()
    kat = {x: v["category"] for x, v in k.items()}
    assert kat["7101"] == "investing" and kat["7102"] == "operating" and kat["7103"] == "investing"
    assert kat["8101"] == kat["8103"] == "financing" and kat["8102"] == kat["8104"] == kat["8105"] == "operating"
    assert kat["9101"] == "income_tax" and kat["9102"] == "operating" and k["9102"]["review"] and k["8104"]["review"]
    assert k["6101"]["nature"] == "employee" and k["6102"]["nature"] == "depreciation" and k["7101"]["nature"] is None


@pytest.mark.parametrize("nama,klas,kategori,sifat", [
    ("Denda Pajak", "OTHER EXPENSE", "operating", None), ("Provisi Kredit Bank", "OTHER EXPENSE", "financing", None), ("Jasa Giro", "OTHER INCOME", "investing", None),
    ("Bunga Keterlambatan Pelanggan", "OTHER INCOME", "operating", None), ("Pendapatan Komisi - Barang Konsinyasi", "OTHER INCOME", "operating", None),
    ("Beban Piutang Tak Tertagih", "EXPENSE", "operating", None), ("Penurunan Nilai Piutang", "EXPENSE", "operating", None), ("Penurunan Nilai Goodwill", "EXPENSE", "operating", "impairment"),
    ("Pengeluaran Barang Rusak", "EXPENSE", "operating", "inventory"), ("Biaya Sewa - Tanah", "EXPENSE", "operating", None), ("THR & Bonus", "EXPENSE", "operating", "employee"),
    ("Bagian Laba Entitas Asosiasi", "OTHER INCOME", "investing", None), ("Pajak Tangguhan", "INCOME TAX", "income_tax", None), ("Kursus dan Pelatihan", "EXPENSE", "operating", None),
    # "Bunga" = kembang
    ("Biaya Bunga dan Dekorasi", "EXPENSE", "operating", None), ("Bunga Segar Kamar", "COST OF SALES", "operating", None), ("Penjualan Bunga", "REVENUE", "operating", None),
    ("Bunga Pinjaman Bank", "EXPENSE", "financing", None), ("Biaya Cek dan Giro", "EXPENSE", "operating", None),
    # pajak atas bunga, provisi yang bukan pinjaman, pembiayaan syariah
    ("Pajak Jasa Giro", "OTHER EXPENSE", "operating", None), ("PPh Final Bunga Deposito", "OTHER EXPENSE", "operating", None), ("Denda Pajak", "INCOME TAX", "operating", None),
    ("Provisi Garansi", "OTHER EXPENSE", "operating", None), ("Provisi Bonus Karyawan", "OTHER EXPENSE", "operating", "employee"), ("Biaya Kredit Macet", "OTHER EXPENSE", "operating", None),
    ("Beban Margin Murabahah", "OTHER EXPENSE", "financing", None), ("Pendapatan Bagi Hasil Bank", "OTHER INCOME", "investing", None),
    # rugi investasi ikut kategori penghasilannya; iuran asosiasi bukan entitas asosiasi
    ("Kerugian Penjualan Saham", "OTHER EXPENSE", "investing", None), ("Iuran Asosiasi PHRI", "OTHER EXPENSE", "operating", None), ("Penyusutan Properti Investasi", "EXPENSE", "investing", "depreciation"),
    ("Selisih Kurs Pinjaman Dolar", "OTHER EXPENSE", "financing", None), ("Selisih Kurs Bank", "OTHER INCOME", "investing", None), ("Manfaat Pajak Tangguhan", "OTHER INCOME", "income_tax", None),
    ("Bonus Customer", "EXPENSE", "operating", None), ("Amortisasi Sewa Dibayar Dimuka", "EXPENSE", "operating", None),
])
def test_nama_akun_indonesia(nama, klas, kategori, sifat):
    info = mapped.susun_peta_akun([coa("X", nama, klas)], {}, [])["X"]
    k = pc.klasifikasi_aturan(info, PROFIL)
    assert (k["category"], k["nature"]) == (kategori, sifat)


def test_nama_yang_bercampur_ditandai():
    for nama in ("Biaya Admin Bank dan Bunga", "Beban Bunga dan Administrasi Bank", "Pajak Bunga Bank", "Selisih Kurs"):
        assert pc.klasifikasi_aturan(mapped.susun_peta_akun([coa("X", nama, "OTHER EXPENSE")], {}, [])["X"], PROFIL)["review"], nama


def test_selisih_kurs_mengikuti_pos_yang_menimbulkannya():
    def tiga(tgl, baris, ket="x"):
        return [{"tanggal": tgl, "jurnal_id": f"{tgl}{baris}", "nomor": "K", "account_code": k, "account_name": k, "keterangan": ket, "debit": max(v, 0), "kredit": max(-v, 0)} for k, v in baris]
    lunas_pinjaman = tiga(date(2027, 7, 1), [("2101", 100), ("8104", 4), ("1101", -104)])
    lunas_usaha = tiga(date(2027, 8, 1), [("2103", 50), ("8104", 2), ("1101", -52)])
    revaluasi = tiga(date(2027, 9, 1), [("1101", -6), ("2101", -9), ("8104", 15)], "Unrealized FX loss (revaluation)")
    h = hitung(tambahan=lunas_pinjaman + lunas_usaha + revaluasi)
    assert h.nilai("8104", KINI) == {"investing": -3 - 6, "financing": -4 - 9, "operating": -2} and not h.klas["8104"]["review"]
    assert h.nilai("8104", (date(2027, 7, 1), date(2027, 7, 31))) == {"financing": -4}
    r = pc.susun_laba_rugi(h, KINI, LALU)
    assert r["summary"]["profit"]["amount"] == round(h.buku.laba(*KINI), 2)
    a, lama = pc.susun_arus_kas(h, KINI), mapped.susun_arus_kas(h.buku, *KINI)
    assert a["fx_on_cash"] == -9 and a["ending_cash"] == lama["ending_cash"] and a["matches"]
    assert next(x for x in a["financing"] if x["label"] == "Interest paid")["amount"] == -(45 + 8)           # tidak tercampur selisih kurs
    assert sum(x["amount"] for x in a["financing"]) == -(45 + 8) + 500 - 104                                  # uang yang benar-benar keluar
    # pilihan pengguna menang: tidak dibagi lagi
    assert hitung(pilihan={"8104": {"category": "operating", "source": "user"}}, tambahan=lunas_pinjaman).nilai("8104", KINI) == {"operating": -7}


def test_subtotal_dan_laba_tetap_sama():
    h = hitung()
    buku = h.buku
    r = pc.susun_laba_rugi(h, KINI, LALU)
    s = {x: v["amount"] for x, v in r["summary"].items()}
    assert s["gross_profit"] == 600 and s["operating_profit"] == 600 - 200 + 1 - 5 - 7 - 5
    assert s["profit_before_financing_tax"] == s["operating_profit"] + 30 - 3 and s["profit_before_tax"] == s["profit_before_financing_tax"] - 68
    assert s["profit"] == s["profit_before_tax"] - 70 == round(buku.laba(*KINI), 2) and s["opdai"] == s["operating_profit"] + 50
    assert r["summary"]["profit"]["compare"] == 100
    assert [x["key"] for x in r["rows"] if x["type"] == "subtotal" and x["required"]] == ["operating_profit", "profit_before_financing_tax", "profit"]
    b = pc.jembatan(h, KINI)
    assert b["old"] == 400 and b["new"] == s["operating_profit"] and {x["code"] for x in b["moved"]} == {"7102", "8102", "8105", "9102"}


def test_aktivitas_bisnis_utama_memindahkan_pos():
    p = {**PROFIL, "customer_financing": True, "financing_policy": "all", "invest_financial": True}
    h = hitung(p)
    buku, k = h.buku, h.klas
    assert k["8101"]["category"] == k["7101"]["category"] == k["7103"]["category"] == "operating" and k["8103"]["category"] == "financing"  # bunga sewa tetap pendanaan (par. 61)
    r = pc.susun_laba_rugi(h, KINI, None)
    assert "profit_before_financing_tax" not in [x["key"] for x in r["rows"] if x["type"] == "subtotal"]  # par. 73
    assert r["summary"]["profit"]["amount"] == round(buku.laba(*KINI), 2)


def test_pilihan_pengguna_menang_dan_bisa_mengosongkan_sifat():
    _, k = siapkan(pilihan={"8104": {"category": "financing", "nature": None, "source": "ai", "reason": "Loan in dollars."}, "6101": {"category": None, "nature": "none", "source": "user", "reason": None}})
    assert k["8104"]["category"] == "financing" and not k["8104"]["review"] and k["8104"]["reason"] == "Loan in dollars." and k["8104"]["rule_category"] == "operating"
    assert k["6101"]["nature"] is None and k["6101"]["category"] == "operating"


def test_arus_kas_mulai_dari_laba_operasi_dan_kas_akhirnya_sama():
    h = hitung()
    buku = h.buku
    a = pc.susun_arus_kas(h, KINI)
    lama = mapped.susun_arus_kas(buku, *KINI)
    assert a["operating_profit"] == pc.susun_laba_rugi(h, KINI, None)["summary"]["operating_profit"]["amount"]
    assert a["net_change"] == lama["net_change"] and a["ending_cash"] == lama["ending_cash"] and a["matches"] and a["reconciled"]
    bayar = next(x for x in a["financing"] if x["label"] == "Interest paid")
    assert bayar["amount"] == -(45 + 8)                       # 60 beban, 15 belum dibayar
    assert next(x for x in a["tax"])["amount"] == -30         # 70 beban, 40 belum dibayar
    assert sum(x["amount"] for x in a["investing"]) == 30 - 900      # rugi pelepasan 7 bukan uang keluar
    assert next(x for x in a["adjustments"] if x["label"].startswith("Gain or loss"))["amount"] == 7 and a["fx_on_cash"] == -3 and a["net_before_fx"] == a["net_change"] + 3
    b = pc.arus_kas_dengan_pembanding(h, KINI, LALU)
    assert b["compare"]["ending_cash"] == b["opening_cash"] == 5100 and sum(x["compare"] for x in b["financing"]) == 5000 and b["compare"]["operating_profit"] == 100


def test_akumulasi_penyusutan_yang_belum_dipetakan_bukan_arus_kas_investasi():
    aturan = [{**a, "cash_flow_category": "INVESTING"} if "accumulated" in a["standard_account_code"] else a for a in ATURAN]
    buku = mapped.Buku(BARIS, mapped.susun_peta_akun(COA, {}, aturan))
    a = pc.susun_arus_kas(pc.Hitung(buku, pc.klasifikasi(buku.peta, PROFIL, {}), PROFIL, (KINI,)), KINI)
    assert next(x["amount"] for x in a["adjustments"] if x["label"] == "Depreciation and amortisation") == 50 and a["unmapped_depreciation"] == 50 and a["matches"]


def test_beban_menurut_sifat_dan_uktm():
    h = hitung()
    n = {r["key"]: r["amount"] for r in pc.beban_menurut_sifat(h, KINI, LALU)["rows"]}
    assert n == {"depreciation": 50, "amortisation": 0, "employee": 150, "impairment": 0, "inventory": 0}
    s = pc.susun_laba_rugi(h, KINI, LALU)["summary"]
    sesuai = [{"label": "Loss on disposal", "codes": ["8105"], "tax_rate": 22}]
    op, net = pc.susun_uktm(h, [{"id": "a", "name": "Adjusted operating profit", "base": "operating_profit", "adjustments": sesuai}, {"id": "b", "name": "Adjusted profit", "base": "profit", "adjustments": sesuai}], s, KINI, LALU)
    assert op["amount"] == s["operating_profit"]["amount"] + 7 and op["adjustments"][0]["tax_effect"] == -1.54
    assert net["amount"] == round(s["profit"]["amount"] + 7 - 1.54, 2)


def test_daftar_kesiapan():
    h = hitung()
    buku, k = h.buku, h.klas
    laba = pc.susun_laba_rugi(h, KINI, LALU)
    akun = [{"code": c, "name": i["name"], "amount": pc.nilai_akun(buku, c, KINI), "compare": 0, **k[c]} for c, i in buku.akun("PL")]
    c = {x["key"]: x["status"] for x in pc.periksa(h, akun, laba, round(buku.laba(*KINI), 2), pc.susun_arus_kas(h, KINI), pc.beban_menurut_sifat(h, KINI, LALU), True, (), pr.susun_posisi(buku, KINI[1]))}
    assert c == {"profit": "ok", "position": "ok", "framework": "todo", "business": "todo", "review": "todo", "mixed": "ok", "labels": "ok", "nature": "ok", "cash": "ok", "compare": "ok"}


def test_beban_menurut_sifat_sebagai_penyajian_dan_nama_baris_sendiri():
    h = hitung(pilihan={"8102": {"report_name": "Bank charges", "source": "user"}})
    f, n = pc.susun_laba_rugi(h, KINI, LALU), pc.susun_laba_rugi(h, KINI, LALU, True)
    assert "gross_profit" not in n["summary"] and all(n["summary"][x] == f["summary"][x] for x in n["summary"])
    label = {r["label"]: r["amount"] for r in n["rows"] if r["type"] == "line"}
    assert label["Materials and goods used"] == -400 and label["Employee benefits"] == -150 and label["Depreciation"] == -50 and label["Bank charges"] == -5
    assert h.klas["8102"]["category"] == "operating" and not h.klas["8102"]["chosen"]                            # nama saja tidak mengunci kategorinya


def test_per_bulan_menjumlah_ke_kolom_periode():
    bolak = j(date(2027, 2, 1), "8102", "1101", 90) + j(date(2027, 3, 1), "1101", "8102", 95)                     # setahun habis, per bulan tidak
    h = hitung(tambahan=bolak)
    m = pr.per_bulan(h, KINI)
    assert len(m["columns"]) == 12 and m["columns"][0] == "2027-01"
    for r in m["rows"]:
        if r["type"] != "category":
            assert abs(sum(r["months"]) - r["amount"]) < 0.01
            for a in r.get("accounts", []):
                assert abs(sum(a["months"]) - a["amount"]) < 0.01
    baris = next(r for r in m["rows"] if r["type"] == "line" and any(a["code"] == "8102" for a in r["accounts"]))
    assert next(a for a in baris["accounts"] if a["code"] == "8102")["months"][1:3] == [-90, 95]
    assert pr.per_bulan(h, (T, T)) is None


def test_rekonsiliasi_dan_penghasilan_komprehensif():
    h = hitung()
    r = pr.rekonsiliasi(h, KINI)
    assert round(sum(b["amount"] for b in r), 2) == round(h.buku.laba(*KINI), 2) and all(abs(b["amount"] - sum(t["amount"] for t in b["to"])) < 0.01 for b in r)
    lain = next(b for b in r if b["section"] == "other_expense")
    assert {t["category"] for t in lain["to"]} == {"operating", "investing", "financing"}
    coa2 = COA + [coa("3301", "Surplus Revaluasi Tanah", "EQUITY", "std_equity_oci", head="EQUITY"), coa("3302", "Selisih Penjabaran", "EQUITY", "std_equity_oci", head="EQUITY")]
    aturan = ATURAN + [{"standard_account_code": "std_equity_oci", "cash_flow_category": "NON_CASH", "cash_flow_line": None, "equity_component": "oci", "note_key": None}]
    buku = mapped.Buku(BARIS + j(T, "1201", "3301", 40) + j(T, "3302", "1101", 3), mapped.susun_peta_akun(coa2, {}, aturan))
    k = pr.susun_komprehensif(buku, KINI, LALU, {"amount": 100, "compare": 5})
    assert {g["key"]: g["amount"] for g in k["groups"]} == {"not_reclassified": 40, "reclassified": -3} and k["total"] == {"amount": 137, "compare": 5}


@pytest.mark.parametrize("nama,sub,head,klas,baris", [
    ("Goodwill Akuisisi", "INTANGIBLE ASSETS", "NON-CURRENT ASSET", "ASSET", "goodwill"), ("Akumulasi Amortisasi Software", "ACCUMULATED DEPRECIATION", "NON-CURRENT ASSET", "ASSET", "intangible"),
    ("Merek Dagang", "OTHER NON-CURRENT ASSETS", "NON-CURRENT ASSET", "ASSET", "intangible"), ("Aset Hak Guna - Ruko", "PROPERTY, PLANT & EQUIPMENT", "NON-CURRENT ASSET", "ASSET", "rou"),
    ("PPh Badan Terutang", "TAX PAYABLES", "CURRENT LIABILITY", "LIABILITY", "current_tax"), ("Hutang PPh 23", "TAX PAYABLES", "CURRENT LIABILITY", "LIABILITY", "other_tax"), ("PPh 25 Dibayar Dimuka", "INCOME TAX RECEIVABLE", "CURRENT ASSET", "ASSET", "current_tax"),
])
def test_baris_posisi_keuangan(nama, sub, head, klas, baris):
    info = mapped.susun_peta_akun([coa("X", nama, klas, sub=sub, head=head)], {}, [])["X"]
    assert pr.baris_posisi(info, "non_current_assets" if head.startswith("NON") else "current_liabilities" if klas == "LIABILITY" else "current_assets") == baris


def test_akun_campuran_hanya_yang_kategorinya_berbeda():
    h = hitung()
    t = lambda kode, jenis: {"code": kode, "kind": jenis, "count": 2, "amount": -10.0, "sample": "x"}  # noqa: E731
    assert [(x["code"], x["category"]) for x in pr.akun_campuran(h, [t("8102", "interest"), t("8102", "bank_charge"), t("8101", "interest"), t("8101", "bank_charge"), t("8104", "interest")])] == [("8102", "operating"), ("8101", "financing")]


def test_jawaban_ai_yang_tidak_masuk_akal_dibuang(monkeypatch):
    daftar = [{"code": "8104", "name": "Rugi Selisih Kurs", "group": "other_expense", "line": "x", "standard": None}, {"code": "4101", "name": "Penjualan", "group": "revenue", "line": "x", "standard": None}]
    jawab = {"accounts": [{"n": 0, "category": "financing", "nature": "none", "sure": True, "reason": "Loan"}, {"n": 0, "category": "operating"}, {"n": 9, "category": "operating"}, {"n": True, "category": "operating"},
                          {"n": 1, "category": "operating", "nature": "employee", "sure": False}, {"n": 1, "category": "equity"}, "rusak"]}
    r = ai.periksa_jawaban(jawab, daftar)
    assert set(r) == {"8104", "4101"} and r["8104"]["category"] == "financing" and r["4101"]["nature"] is None and not r["4101"]["sure"]

    terkirim = []

    def palsu(sistem, isi, alat, maks):
        terkirim.append(isi)
        if alat["name"] == "business":
            return {"invest_financial": False, "invest_property": True, "customer_financing": "ya", "reason": "Rents villas."}
        if isi["accounts"][0]["name"] == "gagal":
            raise ai.AiGagal("x")
        return {"accounts": [{"n": a["n"], "category": "operating", "nature": "none", "sure": True, "reason": "r"} for a in isi["accounts"]]}
    monkeypatch.setattr(ai.data_ai, "_tanya", palsu)
    banyak = [{**daftar[1], "code": str(i), "name": "gagal" if i == 45 else "a"} for i in range(100)]
    u = ai.usulkan({"name": "PT X"}, PROFIL, banyak)
    assert len(u["accounts"]) == 55 and u["missing"] == 45 and u["profile"]["invest_property"] and not u["profile"]["customer_financing"]
    assert "amount" not in str(terkirim)  # nominal tidak pernah dikirim
