# PETA APLIKASI DASHBOARDORI (dibuat otomatis dari kode)
Dibuat: 2027-01-01T15:10:25. Jangan diedit manual; jalankan `python scripts/buat_peta_aplikasi.py`.

## Ringkasan angka (dihitung dari kode)
- Total halaman (URL): 107, terdiri dari 0 halaman yang ada di menu sidebar dan 107 halaman tambahan (form baru, pratinjau, exceptions, posted, dst.) yang dibuka dari tombol/tab di halaman lain.
- Entri menu sidebar: 0 dalam 0 grup.
- File komponen UI (.tsx): 513.
- Tag <button> di source code: 1771. Entri tombol berlabel yang tercatat per halaman: 2725 (komponen bersama seperti tabel/modal dihitung di tiap halaman yang memakainya); link antarhalaman: 409.

## Menu sidebar (urutan tampil)

## Hak akses per role (tombol bisa nonaktif/tersembunyi sesuai level)
- tahap_1 = level 1: Junior Staff
- tahap_2 = level 2: Senior Staff
- tahap_3 = level 3: Supervisor
- tahap_4 = level 4: Manager
- tahap_5 = level 5: Partner / Direktur (Akses Penuh)
- super_admin = level 999: Super Admin (di atas Tahap 5)
- Aksi level 3+ (LEVEL_INPUT): membuat/mengedit/menghapus draft dan mengirim (submit) dokumen
- Aksi level 4+ (LEVEL_POST): posting ke buku besar, membatalkan/membalik (reverse) dokumen yang sudah posted
- Aksi level 3+ (JE_LEVEL_APPROVE): approve / reject / reopen / hapus jurnal (Journal Entry)
- Aksi level 4+ (JE_LEVEL_POST): posting jurnal ke buku besar (Journal Entry)
- Aksi level 4+ (LEVEL_BALIK_JURNAL): membalik jurnal yang sudah diposting (Cash & Bank)

## Komponen global (ada di semua halaman)
Tombol/aksi global: Tutup; Riwayat pesan; Perkecil / Perbesar; Obrolan baru; Coba lagi; [label dari data: judul]; Hapus?; Tanya sesuatu; [label dari data: teks]; Tersalin / Salin; Ke pesan terbaru; Hapus gambar; Lampirkan gambar; Stop; Kirim; Close chat / Open chat; Company No clients yet; No clients yet Add your first client on the Clients page → /clients; [label dari data: badan, nama]; [label dari data: company]; [label dari data: c]; [label dari data: period]; [label dari data: p]; Ask AI; [ikon Question Mark Circle]; Transaction Center menu; Collapse submenu / Expand submenu; Collapse sidebar; Close menu; Expand sidebar; Open menu; Search pages Ctrl K; Period <period.label> ·; [label dari data: p.label]; Apply; Notifications, … need attention / Notifications; [label dari data: displayName]; Account settings → /settings; Log out

## Daftar halaman (satu per satu)

### `/` — Financial Overview
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Financial Overview; Aktual vs Anggaran / Pendapatan: Tahun Ini vs Tahun Lalu / Revenue vs Expenses vs Net Profit
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Area; Line; Column; Candle; OHLC Bar; Auto; 6M · 6 Months; YTD · Year to Date; 12M · 12 Months; 3Y · 3 Years
Komponen (18): OverviewContent, ZafebSelect, AppIcon, ExportMenu, SimpleKpiCard, KPIBentoGrid, OverviewCharts, arapSalesUi, MetricCard, LoadingSkeleton, InteractiveDonutChart, salesStyleKit, SalesCandleLayer, JournalDocDrawer, SalesChartCrosshair, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (26):
- Muat ulang data dashboard (bisa nonaktif sesuai kondisi)
- Preparing… / Export (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Reset
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down]
- [label dari data: o.label]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Import → /transactions/import-center; AI Financial Analyst Profit, costs, cash, and debts Open the analysis → /ai-financial-analyst; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: select; input:Search...; date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; input:Cari...; input; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/accounts-payable` — Email Statement
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Email Statement; Edit … / Record …
Tab di halaman (termasuk tab di panel detail): Overview; Aging; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Total Receivables; Collected This Month; Promise to Pay; High Priority Accounts; Difference; All open; Overdue; Partially paid; Not yet due; Last 6 months; Last 12 months; All statuses; All; Paid; IDR - Indonesian Rupiah; All deliveries; All priorities; Unassigned; Avg. Days to Collect; Estimated realized FX gain / (loss); Total Allocated; Unapplied Amount
Komponen (26): ArApWorkspace, OpeningListUpload, arapSalesUi, PageHeading, LedgerCheckBar, OverviewTab, InvoicesTab, AgingTab, SettlementsTab, StatementsTab, CollectionsTab, SimpleKpiCard, ZafebSelect, ListUploadParts, LedgerCompareView, JournalItemDialogs, DataToCheckDialog, JournalDocDrawer, ControlCard, RegisterCheckCard, FilterSelect, InteractiveDonutChart, SettlementForm, arapUi, CurrencyRateFields, DimensionFields
Pembatasan hak akses di halaman ini: level 3+ (LEVEL_INPUT): membuat/mengedit/menghapus draft dan mengirim (submit) dokumen; level 4+ (LEVEL_POST): posting ke buku besar, membatalkan/membalik (reverse) dokumen yang sudah posted
Tombol/aksi (87):
- Today
- Refresh
- Export (bisa nonaktif sesuai kondisi)
- More actions (bisa nonaktif sesuai kondisi)
- Retry
- [label dari data: t.label]
- Check line
- Back (bisa nonaktif sesuai kondisi)
- balance / Nothing to save (bisa nonaktif sesuai kondisi)
- Let AI find the columns (bisa nonaktif sesuai kondisi)
- Fill in per … / Fill in from the journals (bisa nonaktif sesuai kondisi)
- Check them (bisa nonaktif sesuai kondisi)
- Hide the … / Show the …
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- View
- Reset
- See all
- [label dari data: t.party]
- Hide / Show
- Filter
- Reset Filter (bisa nonaktif sesuai kondisi)
- Export Excel
- Export CSV
- Clear
- [label dari data: d.no]
- all / Filter
- [label dari data: labelEmber[b]]
- Toggle details
- Statement
- Post / Submit (bisa nonaktif sesuai kondisi)
- [label dari data: s.tx_number]
- [label dari data: l]
- Statement Generated / Generate Statement (bisa nonaktif sesuai kondisi)
- Email (bisa nonaktif sesuai kondisi)
- PDF (bisa nonaktif sesuai kondisi)
- Excel (bisa nonaktif sesuai kondisi)
- Print (bisa nonaktif sesuai kondisi)
- Email Statement (bisa nonaktif sesuai kondisi)
- Download PDF (bisa nonaktif sesuai kondisi)
- Preview
- Download the PDF and open my email app instead
- Send Email (bisa nonaktif sesuai kondisi)
- Assign collector
- Set status
- Set priority
- [label dari data: a.party]
- Log Follow-up
- Save Follow-up (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Reading …… / Choose the Excel file, or drop it here <hint> (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Hide them / Show them
- Hide the lines / Show the lines
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- <b.number> open No description (bisa nonaktif sesuai kondisi)
- Use all <jumlahSaran> suggestions (bisa nonaktif sesuai kondisi)
- ai / Reading the lines… / Ask AI again / Ask AI for suggestions (bisa nonaktif sesuai kondisi)
- Use this (bisa nonaktif sesuai kondisi)
- Ignore (bisa nonaktif sesuai kondisi)
- Match with <b.number> , same amount , dated later (…) (bisa nonaktif sesuai kondisi)
- Choose <se> <satu> (bisa nonaktif sesuai kondisi)
- This is correct (bisa nonaktif sesuai kondisi)
- Show more
- Hide / See what causes it
- [label dari data: n.action.label]
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- Use the next automatic number (bisa nonaktif sesuai kondisi)
- Overdue only / All open
- Save Draft (bisa nonaktif sesuai kondisi)
- Print <cfg.settle> (bisa nonaktif sesuai kondisi)
- Submit <cfg.settle> (bisa nonaktif sesuai kondisi)
Link ke halaman lain: ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted; View Aging Report → …/export?as_of=…; Edit → …/invoices/new?id=…; Journal Preview → /transactions/sales?tab=journal-preview; Edit → …?id=…; Record Receipt → …/receipts/new?party=…
Isian/filter: date; label:As of; radio:sama-…; checkbox; label:Sheet; label:⟨l⟩; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; input:Search …, … number...; input; checkbox:Select page; checkbox:Select …; label:Include zero balance; input:Search number, …, …...; date:Period start; date:Period end; input:Search …, period...; input:finance@customer.co.id; input:Separate multiple addresses with commas; textarea; label:⟨cfg.party⟩ *; label:Statement Period *; label:Currency; label:To *; label:Save as this customer&apos;s email; label:Cc; label:Subject

### `/accounts-payable/export` — Export PDF / Print Preview
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Export PDF / Print Preview; Export Settings; Email Statement
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): A4 (210 x 297 mm); Letter (216 x 279 mm); Legal (216 x 356 mm); IDR - Indonesian Rupiah; All deliveries
Komponen (10): ExportPreview, arapUi, StatementsTab, FilterSelect, ZafebSelect, arapSalesUi, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (38):
- Export PDF (bisa nonaktif sesuai kondisi)
- Download Excel (bisa nonaktif sesuai kondisi)
- Email (bisa nonaktif sesuai kondisi)
- Print (bisa nonaktif sesuai kondisi)
- [label dari data: o]
- Apply & Refresh Preview (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: l]
- Statement Generated / Generate Statement (bisa nonaktif sesuai kondisi)
- PDF (bisa nonaktif sesuai kondisi)
- Excel (bisa nonaktif sesuai kondisi)
- Email Statement (bisa nonaktif sesuai kondisi)
- Download PDF (bisa nonaktif sesuai kondisi)
- Preview
- More actions
- Download the PDF and open my email app instead
- Send Email (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: date:From; date:To; date; label:Report Type; label:Client / Company; label:Period; label:⟨cfg.party⟩ Group; label:Paper Size; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; date:Period start; date:Period end; input:Search …, period...; input:finance@customer.co.id; checkbox; input:Separate multiple addresses with commas; input; textarea; label:⟨cfg.party⟩ *; label:Statement Period *; label:Currency; label:To *; label:Save as this customer&apos;s email; label:Cc; label:Subject; label:Message; select; input:Search...

### `/accounts-payable/payments/new` — Edit … / Record …
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Edit … / Record …; Email Statement
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Estimated realized FX gain / (loss); Total Allocated; Unapplied Amount; IDR - Indonesian Rupiah; All deliveries
Komponen (12): SettlementForm, arapUi, StatementsTab, CurrencyRateFields, FilterSelect, DimensionFields, ZafebSelect, arapSalesUi, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Pembatasan hak akses di halaman ini: level 3+ (LEVEL_INPUT): membuat/mengedit/menghapus draft dan mengirim (submit) dokumen; level 4+ (LEVEL_POST): posting ke buku besar, membatalkan/membalik (reverse) dokumen yang sudah posted
Tombol/aksi (39):
- Use the next automatic number (bisa nonaktif sesuai kondisi)
- Overdue only / All open
- Save Draft (bisa nonaktif sesuai kondisi)
- Print <cfg.settle> (bisa nonaktif sesuai kondisi)
- Submit <cfg.settle> (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: l]
- Statement Generated / Generate Statement (bisa nonaktif sesuai kondisi)
- Email (bisa nonaktif sesuai kondisi)
- PDF (bisa nonaktif sesuai kondisi)
- Excel (bisa nonaktif sesuai kondisi)
- Print (bisa nonaktif sesuai kondisi)
- Email Statement (bisa nonaktif sesuai kondisi)
- Download PDF (bisa nonaktif sesuai kondisi)
- Preview
- More actions
- Download the PDF and open my email app instead
- Send Email (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: input:0; date; input; input:Transfer / cheque number; textarea:ar / e.g. Partial settlement of invoices / e.g. Payment for J; input:Search … number...; checkbox:Select all; checkbox:Select …; checkbox; label:⟨children⟩; label:Record an unapplied amount ⟨cfg.unappliedHint⟩; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; date:Period start; date:Period end; input:Search …, period...; input:finance@customer.co.id; input:Separate multiple addresses with commas; textarea; label:⟨cfg.party⟩ *; label:Statement Period *; label:Currency; label:To *; label:Save as this customer&apos;s email; label:Cc; label:Subject; label:Message; label:⟨DIMENSION_LABEL[k]⟩

### `/accounts-receivable` — Email Statement
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Email Statement; Edit … / Record …
Tab di halaman (termasuk tab di panel detail): Overview; Aging; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Total Receivables; Collected This Month; Promise to Pay; High Priority Accounts; Difference; All open; Overdue; Partially paid; Not yet due; Last 6 months; Last 12 months; All statuses; All; Paid; IDR - Indonesian Rupiah; All deliveries; All priorities; Unassigned; Avg. Days to Collect; Estimated realized FX gain / (loss); Total Allocated; Unapplied Amount
Komponen (26): ArApWorkspace, OpeningListUpload, arapSalesUi, PageHeading, LedgerCheckBar, OverviewTab, InvoicesTab, AgingTab, SettlementsTab, StatementsTab, CollectionsTab, SimpleKpiCard, ZafebSelect, ListUploadParts, LedgerCompareView, JournalItemDialogs, DataToCheckDialog, JournalDocDrawer, ControlCard, RegisterCheckCard, FilterSelect, InteractiveDonutChart, SettlementForm, arapUi, CurrencyRateFields, DimensionFields
Pembatasan hak akses di halaman ini: level 3+ (LEVEL_INPUT): membuat/mengedit/menghapus draft dan mengirim (submit) dokumen; level 4+ (LEVEL_POST): posting ke buku besar, membatalkan/membalik (reverse) dokumen yang sudah posted
Tombol/aksi (87):
- Today
- Refresh
- Export (bisa nonaktif sesuai kondisi)
- More actions (bisa nonaktif sesuai kondisi)
- Retry
- [label dari data: t.label]
- Check line
- Back (bisa nonaktif sesuai kondisi)
- balance / Nothing to save (bisa nonaktif sesuai kondisi)
- Let AI find the columns (bisa nonaktif sesuai kondisi)
- Fill in per … / Fill in from the journals (bisa nonaktif sesuai kondisi)
- Check them (bisa nonaktif sesuai kondisi)
- Hide the … / Show the …
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- View
- Reset
- See all
- [label dari data: t.party]
- Hide / Show
- Filter
- Reset Filter (bisa nonaktif sesuai kondisi)
- Export Excel
- Export CSV
- Clear
- [label dari data: d.no]
- all / Filter
- [label dari data: labelEmber[b]]
- Toggle details
- Statement
- Post / Submit (bisa nonaktif sesuai kondisi)
- [label dari data: s.tx_number]
- [label dari data: l]
- Statement Generated / Generate Statement (bisa nonaktif sesuai kondisi)
- Email (bisa nonaktif sesuai kondisi)
- PDF (bisa nonaktif sesuai kondisi)
- Excel (bisa nonaktif sesuai kondisi)
- Print (bisa nonaktif sesuai kondisi)
- Email Statement (bisa nonaktif sesuai kondisi)
- Download PDF (bisa nonaktif sesuai kondisi)
- Preview
- Download the PDF and open my email app instead
- Send Email (bisa nonaktif sesuai kondisi)
- Assign collector
- Set status
- Set priority
- [label dari data: a.party]
- Log Follow-up
- Save Follow-up (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Reading …… / Choose the Excel file, or drop it here <hint> (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Hide them / Show them
- Hide the lines / Show the lines
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- <b.number> open No description (bisa nonaktif sesuai kondisi)
- Use all <jumlahSaran> suggestions (bisa nonaktif sesuai kondisi)
- ai / Reading the lines… / Ask AI again / Ask AI for suggestions (bisa nonaktif sesuai kondisi)
- Use this (bisa nonaktif sesuai kondisi)
- Ignore (bisa nonaktif sesuai kondisi)
- Match with <b.number> , same amount , dated later (…) (bisa nonaktif sesuai kondisi)
- Choose <se> <satu> (bisa nonaktif sesuai kondisi)
- This is correct (bisa nonaktif sesuai kondisi)
- Show more
- Hide / See what causes it
- [label dari data: n.action.label]
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- Use the next automatic number (bisa nonaktif sesuai kondisi)
- Overdue only / All open
- Save Draft (bisa nonaktif sesuai kondisi)
- Print <cfg.settle> (bisa nonaktif sesuai kondisi)
- Submit <cfg.settle> (bisa nonaktif sesuai kondisi)
Link ke halaman lain: ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted; View Aging Report → …/export?as_of=…; Edit → …/invoices/new?id=…; Journal Preview → /transactions/sales?tab=journal-preview; Edit → …?id=…; Record Receipt → …/receipts/new?party=…
Isian/filter: date; label:As of; radio:sama-…; checkbox; label:Sheet; label:⟨l⟩; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; input:Search …, … number...; input; checkbox:Select page; checkbox:Select …; label:Include zero balance; input:Search number, …, …...; date:Period start; date:Period end; input:Search …, period...; input:finance@customer.co.id; input:Separate multiple addresses with commas; textarea; label:⟨cfg.party⟩ *; label:Statement Period *; label:Currency; label:To *; label:Save as this customer&apos;s email; label:Cc; label:Subject

### `/accounts-receivable/export` — Export PDF / Print Preview
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Export PDF / Print Preview; Export Settings; Email Statement
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): A4 (210 x 297 mm); Letter (216 x 279 mm); Legal (216 x 356 mm); IDR - Indonesian Rupiah; All deliveries
Komponen (10): ExportPreview, arapUi, StatementsTab, FilterSelect, ZafebSelect, arapSalesUi, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (38):
- Export PDF (bisa nonaktif sesuai kondisi)
- Download Excel (bisa nonaktif sesuai kondisi)
- Email (bisa nonaktif sesuai kondisi)
- Print (bisa nonaktif sesuai kondisi)
- [label dari data: o]
- Apply & Refresh Preview (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: l]
- Statement Generated / Generate Statement (bisa nonaktif sesuai kondisi)
- PDF (bisa nonaktif sesuai kondisi)
- Excel (bisa nonaktif sesuai kondisi)
- Email Statement (bisa nonaktif sesuai kondisi)
- Download PDF (bisa nonaktif sesuai kondisi)
- Preview
- More actions
- Download the PDF and open my email app instead
- Send Email (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: date:From; date:To; date; label:Report Type; label:Client / Company; label:Period; label:⟨cfg.party⟩ Group; label:Paper Size; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; date:Period start; date:Period end; input:Search …, period...; input:finance@customer.co.id; checkbox; input:Separate multiple addresses with commas; input; textarea; label:⟨cfg.party⟩ *; label:Statement Period *; label:Currency; label:To *; label:Save as this customer&apos;s email; label:Cc; label:Subject; label:Message; select; input:Search...

### `/accounts-receivable/invoices/new` — Import from Product
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Import from Product; Invoice Preview; INVOICE; Edit … / Record …; Customer Details / New Customer; Email Statement
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Estimated realized FX gain / (loss); Total Allocated; Unapplied Amount; IDR - Indonesian Rupiah; All deliveries
Komponen (16): CreateInvoiceForm, JournalVoucherField, TransactionFormLayout, arapUi, SettlementForm, CustomerModal, CurrencyRateFields, FilterSelect, ZafebSelect, StatementsTab, DimensionFields, arapSalesUi, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Pembatasan hak akses di halaman ini: level 3+ (LEVEL_INPUT): membuat/mengedit/menghapus draft dan mengirim (submit) dokumen; level 4+ (LEVEL_POST): posting ke buku besar, membatalkan/membalik (reverse) dokumen yang sudah posted
Tombol/aksi (54):
- Select or type a customer... (bisa nonaktif sesuai kondisi)
- <c.name> Not in customer master yet
- New customer &quot; &quot;
- Close
- Cancel
- Add Item (bisa nonaktif sesuai kondisi)
- Print
- View Details / Add Details (bisa nonaktif sesuai kondisi)
- Numbering (bisa nonaktif sesuai kondisi)
- Follow payment terms
- Clear project
- Import from Product (bisa nonaktif sesuai kondisi)
- Remove item (bisa nonaktif sesuai kondisi)
- Invoice Preview
- Delete (bisa nonaktif sesuai kondisi)
- Save Draft (bisa nonaktif sesuai kondisi)
- Submit for Review (bisa nonaktif sesuai kondisi)
- [label dari data: back]
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
- Use the next automatic number (bisa nonaktif sesuai kondisi)
- Overdue only / All open
- Print <cfg.settle> (bisa nonaktif sesuai kondisi)
- Submit <cfg.settle> (bisa nonaktif sesuai kondisi)
- Save Customer (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- [label dari data: l]
- Statement Generated / Generate Statement (bisa nonaktif sesuai kondisi)
- Email (bisa nonaktif sesuai kondisi)
- PDF (bisa nonaktif sesuai kondisi)
- Excel (bisa nonaktif sesuai kondisi)
- Email Statement (bisa nonaktif sesuai kondisi)
- Download PDF (bisa nonaktif sesuai kondisi)
- Preview
- More actions
- Download the PDF and open my email app instead
- Send Email (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Open Journal Preview → /transactions/sales?tab=journal-preview; Open Evidence & Audit (new tab) → /transactions/evidence; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: input:Search name or customer ID...; input:Search product or service...; checkbox; input:INV/YYYY/####; date; input:Head Office; input:e.g. PRJ-001 - ERP Implementation; textarea:Street, district, city, postal code, country; input:Select product/service...; input; number; input:unit; number:0; textarea:e.g. Payment by bank transfer to ...; text:AUTO; label:Journal No.; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; input:0; input:Transfer / cheque number; textarea:ar / e.g. Partial settlement of invoices / e.g. Payment for J; input:Search … number...; checkbox:Select all; checkbox:Select …; label:⟨children⟩; label:Record an unapplied amount ⟨cfg.unappliedHint⟩; input:Auto (CUST-###); input:01.234.567.8-901.000

### `/accounts-receivable/receipts/new` — Edit … / Record …
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Edit … / Record …; Email Statement
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Estimated realized FX gain / (loss); Total Allocated; Unapplied Amount; IDR - Indonesian Rupiah; All deliveries
Komponen (12): SettlementForm, arapUi, StatementsTab, CurrencyRateFields, FilterSelect, DimensionFields, ZafebSelect, arapSalesUi, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Pembatasan hak akses di halaman ini: level 3+ (LEVEL_INPUT): membuat/mengedit/menghapus draft dan mengirim (submit) dokumen; level 4+ (LEVEL_POST): posting ke buku besar, membatalkan/membalik (reverse) dokumen yang sudah posted
Tombol/aksi (39):
- Use the next automatic number (bisa nonaktif sesuai kondisi)
- Overdue only / All open
- Save Draft (bisa nonaktif sesuai kondisi)
- Print <cfg.settle> (bisa nonaktif sesuai kondisi)
- Submit <cfg.settle> (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: l]
- Statement Generated / Generate Statement (bisa nonaktif sesuai kondisi)
- Email (bisa nonaktif sesuai kondisi)
- PDF (bisa nonaktif sesuai kondisi)
- Excel (bisa nonaktif sesuai kondisi)
- Print (bisa nonaktif sesuai kondisi)
- Email Statement (bisa nonaktif sesuai kondisi)
- Download PDF (bisa nonaktif sesuai kondisi)
- Preview
- More actions
- Download the PDF and open my email app instead
- Send Email (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: input:0; date; input; input:Transfer / cheque number; textarea:ar / e.g. Partial settlement of invoices / e.g. Payment for J; input:Search … number...; checkbox:Select all; checkbox:Select …; checkbox; label:⟨children⟩; label:Record an unapplied amount ⟨cfg.unappliedHint⟩; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; date:Period start; date:Period end; input:Search …, period...; input:finance@customer.co.id; input:Separate multiple addresses with commas; textarea; label:⟨cfg.party⟩ *; label:Statement Period *; label:Currency; label:To *; label:Save as this customer&apos;s email; label:Cc; label:Subject; label:Message; label:⟨DIMENSION_LABEL[k]⟩

### `/agentic-ai` — /agentic-ai
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Komponen (3): AgenticAIView, OfficeScene, AiFace
Tombol/aksi (1):
- Tutup

### `/ai-financial-analyst` — AI Financial Analyst
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: AI Financial Analyst; Nothing to analyze yet; Summary; By days overdue; Largest; What to do next
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Why did profit change?; Where does the money go?; How healthy is our cash?; How does this quarter compare?; Which customers are a risk?; Who do we owe the most?; Overdue; Over 90 days late; Due within 7 days; No due date; Not due yet; Largest three
Komponen (15): AIAnalystLayout, ExportMenu, PageHeading, APRiskAnalysis, ARRiskAnalysis, FigureAnalyses, arapSalesUi, ArApRiskAnalysis, SimpleKpiCard, ZafebSelect, JournalDocDrawer, InteractiveDonutChart, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (25):
- [label dari data: p.label, p.hint] (→ ${path}?analysis=${p.id})
- Try again
- Preparing… / Export (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: d.name]
- [label dari data: isi]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Open Journal Entry → /transactions/journal-entry; Choose the cash accounts → /financial-statements/mapping; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted; All ⟨banyak⟩ → …?tab=invoices
Isian/filter: date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; select; input:Search...; input; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/assets` — Fixed Assets
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Fixed Assets; Asset Register; Draft Assets
Tab di halaman (termasuk tab di panel detail): Overview; Asset Register; Draft; Depreciation; Disposal; Reports; Posted; Journal; Top assets; Categories
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Total Fixed Assets; Accumulated Depreciation; Net Book Value; Additions This Year; Total Assets; Active Assets; Under Construction; Assets Near End of Useful Life; Current Month Depreciation; YTD Depreciation; Pending Depreciation Batches; Posted Depreciation Entries; Pending Disposals; Disposed This Year; Disposal Proceeds; Gain / Loss on Disposal; PDF; Excel; CSV; Assets by Category; Monthly Depreciation; Disposals in Period; This Month; This Quarter; This Year; Reversed; Posted Entries; Posted This Month; Total Posted Depreciation; Total Posted Disposals; Column & Line; Line
Komponen (41): FixedAssetsWorkspace, arapUi, moduleUi, PageHeading, RegisterCheckCard, OverviewTab, RegisterTab, DepreciationTab, DisposalTab, ReportsTab, PostedTab, DraftTab, AssetFormDrawer, CategoriesDrawer, AssetDetailDrawer, RunDepreciationModal, DisposalFormDrawer, AssetListUpload, ZafebSelect, SimpleKpiCard, ControlCard, FaKpi, FaTable, FaTrendChart, FaCategoryInsights, FaDonut, FilterSelect, DepreciationReviewPanel, NextRunPreview, FaReportArt, ListUploadParts, JournalItemDialogs, arapSalesUi, BsMono, InteractiveDonutChart, salesStyleKit, JournalDocDrawer, DownloadMenu, kit, BsToolbar, TbLink
Tombol/aksi (90):
- Run Depreciation (bisa nonaktif sesuai kondisi)
- New Disposal (bisa nonaktif sesuai kondisi)
- Export PDF (bisa nonaktif sesuai kondisi)
- Add Asset (bisa nonaktif sesuai kondisi)
- Today
- Refresh
- [label dari data: t.label]
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- Set up categories
- Review
- Categories
- View All ›
- Open asset
- Export
- Actions
- Open Batch for
- Run Depreciation for (bisa nonaktif sesuai kondisi)
- Reverse Batch
- Edit
- Reject
- Apply Filters
- [label dari data: FORMAT_LABEL[format]] (bisa nonaktif sesuai kondisi)
- View Report
- [label dari data: FORMAT_LABEL[f]] (bisa nonaktif sesuai kondisi)
- Open Journal
- Asset
- Reset
- Registering... / Register All (bisa nonaktif sesuai kondisi)
- Save Draft / Save Asset (bisa nonaktif sesuai kondisi)
- Manage categories
- Accounts Category defaults: / /
- Save Category (bisa nonaktif sesuai kondisi)
- Create from COA (bisa nonaktif sesuai kondisi)
- New Category
- Category is used by assets / Delete (bisa nonaktif sesuai kondisi)
- Post Acquisition Journal
- Adjustment
- Dispose
- Show less / Show all … months
- Post (bisa nonaktif sesuai kondisi)
- Post Adjustment (bisa nonaktif sesuai kondisi)
- Create Draft Batch (bisa nonaktif sesuai kondisi)
- Create & Post (bisa nonaktif sesuai kondisi)
- Save Draft (bisa nonaktif sesuai kondisi)
- Submit for Approval (bisa nonaktif sesuai kondisi)
- Open Asset Register
- Choose another file (bisa nonaktif sesuai kondisi)
- Save … / Nothing to save (bisa nonaktif sesuai kondisi)
- Hide the assets / Show the assets
- Hide the accounts / Check the accounts
- [label dari data: isi]
- Hide / See what causes it
- [label dari data: n.action.label]
- Halaman sebelumnya (bisa nonaktif sesuai kondisi)
- Halaman berikutnya (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- Run now
- [label dari data: body]
- All issues · <review.length>
- [label dari data: issue, n]
- <r.asset_code> · <r.name> <r.issues.length> issue · Book value
- Show less / Show all … assets
- <l.asset_code> · <l.name> Uncategorized · <METHOD_LABEL[l.method]>
- Reading …… / Choose the Excel file, or drop it here <hint> (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Hide them / Show them
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- [label dari data: current?.label]
- Print
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: it.label]
- [label dari data: r.label] (bisa nonaktif sesuai kondisi)
- Show in the statement
Link ke halaman lain: View Journal → /reports/general-ledger; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted; Open Ledger Check → /financial-statements/ledger
Isian/filter: date; label:As of; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; textarea; label:⟨label⟩ ⟨children⟩; input:Search assets by code, name, or keyword...; label:Filters All Draft Pending Approved Rejected Posted Reversed; text:Search journal no., asset code, asset name, reference...; input:Search drafts by code, name, category...; checkbox; input:Auto; input:e.g. Toyota Innova B 1234 CD; number; number:0; input:e.g. Jakarta HQ; input; label:Draft; input:e.g. Vehicles; label:Depreciable (untick for land or construction in progress); input:ADJ-0001; month; label:Sheet; label:Depreciation recorded up to; label:Asset account; label:Accumulated depreciation; label:Depreciation expense; select

### `/audit` — Risk Matrix
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Risk Matrix; Audit Progress; Audit Findings; Audit Activity Timeline; Audit Trail; New Audit Finding; Audit Center
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Audit Completion; Open Findings; High Risk; Pending Evidence; Adjustments; Findings Reviewed
Komponen (9): ZafebSelect, PageHeading, arapSalesUi, ExportMenu, SimpleKpiCard, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (28):
- Done
- AUD-
- New Finding
- [label dari data: stage.label, stage.date]
- Clear filter (bisa nonaktif sesuai kondisi)
- Cancel
- Saving... / Create Finding (submit form; bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Reverse (bisa nonaktif sesuai kondisi)
- Preparing… / Export (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: file; text:Search findings...; text:Filter by user, module, or action...; textarea; input; number; date; label:Description *; label:Area; label:Account; label:Financial Impact; label:Risk; label:Assigned To; label:Due Date; label:Likelihood (1-5); label:Impact (1-5); label:Root Cause; label:Recommendation; select; input:Search...; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; input:… name for …; label:⟨n⟩

### `/budget-forecast` — Budget & Forecast
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Budget & Forecast
Komponen (11): BudgetForecastPage, BudgetWorkspace, ExportMenu, PageHeading, SimpleKpiCard, arapSalesUi, ZafebSelect, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Pembatasan hak akses di halaman ini: level 3+ (LEVEL_INPUT): membuat/mengedit/menghapus draft dan mengirim (submit) dokumen
Tombol/aksi (27):
- Undo changes
- Saving… / Save budget (bisa nonaktif sesuai kondisi)
- New scenario
- Save scenario (submit form; bisa nonaktif sesuai kondisi)
- Cancel
- Delete … (bisa nonaktif sesuai kondisi)
- Preparing… / Export (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Reverse (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Set the budget → #budget-form; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: select:Line to show; input; input:Slow season; number; label:⟨c.label⟩ ⟨c.hint⟩; label:Name; label:⟨l⟩; date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; select; input:Search...; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/clients` — Edit Client / Add New Client
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Edit Client / Add New Client; Clients; Portfolio Health Distribution
Tab di halaman (termasuk tab di panel detail): Overview; Financial; Health Score; Activity; AI Insights
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Revenue; Net Profit; Cash; Accounts Receivable; Accounts Payable; Gross Margin
Komponen (4): ClientsPageClient, ZafebSelect, TabNav, SimpleKpiCard
Tombol/aksi (22):
- [ikon X]
- Full AI Analysis
- Generate Report
- View Full Profile
- Reports
- Tax
- Client menu
- Edit
- Delete
- Change logo / Upload logo (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Cancel (bisa nonaktif sesuai kondisi)
- Menyimpan... / Save Changes / Add Client (submit form; bisa nonaktif sesuai kondisi)
- Import
- Export
- Add Client
- Portfolio view
- Table view
- [ikon Chevron Right]
- [label dari data: p]
- [label dari data: inner]
- [label dari data: isi]
Isian/filter: file; input:PT Contoh Sejahtera; input; input:+62 21 5555 0000; email:contact@company.co.id; input:00.000.000.0-000.000; text:Search clients…; label:Client Code; label:Company Name *; label:Industry *; label:Status; label:Contact Name; label:Contact Phone; label:Contact Email; label:NPWP; label:Address; select; input:Search...

### `/coa` — Chart of Accounts
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Chart of Accounts
Komponen (9): CoaPageClient, PageHeading, arapSalesUi, SimpleKpiCard, ZafebSelect, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (33):
- [label dari data: label, n]
- Refresh (bisa nonaktif sesuai kondisi)
- Export (bisa nonaktif sesuai kondisi)
- Clear search
- [label dari data: s]
- All <accounts.length>
- [label dari data: counts[c]]
- Add to … / Select a client first (bisa nonaktif sesuai kondisi)
- Delete
- Clear filters
- Clear
- Adding… / Add to … (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Opening Balances → /coa/opening-balances; New Account → /coa/new…; [ikon Pencil] → /coa/…/edit…; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: input:Search ACC No or account name…; checkbox:Select all; checkbox:Select …; date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; select; input:Search...; input; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/coa/:id/edit` — Account not found
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Account not found
Komponen (1): CoaFormPage
Tombol/aksi (4):
- DEBIT / Debit / Credit
- [label dari data: title, hint] (bisa nonaktif sesuai kondisi)
- Save changes / Create account (submit form; bisa nonaktif sesuai kondisi)
- Save & add another (bisa nonaktif sesuai kondisi)
Isian/filter: input:Legacy code; input:11100001; input:KAS KASIR; input:CURRENT ASSET; input:CASH & CASH EQUIVALENTS; input:std_asset_current_cash_bank; input:Cash and cash equivalents; input:Assets > Current assets > Cash and cash equivalents; textarea:What is this account used for?; label:Account code; label:ZAFEB code *; label:Account name *; label:Classification *; label:Normal balance; label:Account head; label:Account sub; label:Standard account code; label:IFRS taxonomy reference; label:International standard group (IFRS-aligned); label:Active Inactive accounts are hidden from pickers.

### `/coa/new` — Account not found
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Account not found
Komponen (1): CoaFormPage
Tombol/aksi (4):
- DEBIT / Debit / Credit
- [label dari data: title, hint] (bisa nonaktif sesuai kondisi)
- Save changes / Create account (submit form; bisa nonaktif sesuai kondisi)
- Save & add another (bisa nonaktif sesuai kondisi)
Isian/filter: input:Legacy code; input:11100001; input:KAS KASIR; input:CURRENT ASSET; input:CASH & CASH EQUIVALENTS; input:std_asset_current_cash_bank; input:Cash and cash equivalents; input:Assets > Current assets > Cash and cash equivalents; textarea:What is this account used for?; label:Account code; label:ZAFEB code *; label:Account name *; label:Classification *; label:Normal balance; label:Account head; label:Account sub; label:Standard account code; label:IFRS taxonomy reference; label:International standard group (IFRS-aligned); label:Active Inactive accounts are hidden from pickers.

### `/coa/opening-balances` — Opening Balances
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Opening Balances
Komponen (9): OpeningBalanceListClient, ZafebSelect, PageHeading, arapSalesUi, obUi, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (25):
- Refresh (bisa nonaktif sesuai kondisi)
- all / All years / FY …
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- — Choose a suspense account — (bisa nonaktif sesuai kondisi)
- Clear selection
- [label dari data: a.account_name]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Chart of Accounts → /coa; New opening balance → /coa/opening-balances/new; As of · Start of year / Mid-year cut-off Debit Credit ⟨s.line_count⟩ account → /coa/opening-balances/…; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: label:Select client; select; input:Search...; date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; input:Search account code or name...; input; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/coa/opening-balances/:id` — Opening balance not found
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Opening balance not found; Opening Balance / Opening Balance FY …; Opening Balance; Setup required
Komponen (12): OpeningBalanceEditorClient, ObClientSwitcher, OpeningBalanceImportTab, importUi, obUi, arapSalesUi, SimpleKpiCard, ZafebSelect, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (36):
- Delete (bisa nonaktif sesuai kondisi)
- Revise (bisa nonaktif sesuai kondisi)
- Lock (bisa nonaktif sesuai kondisi)
- Unlock (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Clear search
- Export (bisa nonaktif sesuai kondisi)
- Clear filters
- Save draft (bisa nonaktif sesuai kondisi)
- Approve (bisa nonaktif sesuai kondisi)
- Select client (bisa nonaktif sesuai kondisi)
- Import (bisa nonaktif sesuai kondisi)
- Template (bisa nonaktif sesuai kondisi)
- Close
- — Choose a suspense account — (bisa nonaktif sesuai kondisi)
- Clear selection
- [label dari data: a.account_name]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Back to opening balances → /coa/opening-balances; Chart of Accounts → /coa; Opening balances → /coa/opening-balances; [ikon ArrowLeft] → /coa/opening-balances; Create opening balance → /coa/opening-balances/new; ⟨latest.file_name⟩ · ⟨latest.total_rows⟩ row · … error… → /coa/opening-balances/…/imports/…/…; Monitor → /coa/opening-balances/…/imports/…; ⟨s.module_label⟩ → /coa/opening-balances/…/imports/…; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: date; input:Audited balance sheet; input:Optional; input:Search ACC No, account name, head, or sub…; input:0; label:Cut-off date; label:Suspense account; label:Reference; label:Notes; file; input:Search account code or name...; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; select; input:Search...; input; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/coa/opening-balances/:id/imports/:module` — Import module not found
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Import module not found
Komponen (10): ImportMonitorClient, importUi, obUi, arapSalesUi, SimpleKpiCard, ZafebSelect, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (26):
- Refresh (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Clear filter
- — Choose a suspense account — (bisa nonaktif sesuai kondisi)
- Clear selection
- [label dari data: a.account_name]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Back to opening balance → /coa/opening-balances/…; Chart of Accounts → /coa; Opening balances → /coa/opening-balances; FY … · … → /coa/opening-balances/…; [ikon ArrowLeft] → /coa/opening-balances/…; ⟨s.module_label⟩ → /coa/opening-balances/…/imports/…; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: input:Search account code or name...; date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; select; input:Search...; input; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/coa/opening-balances/:id/imports/:module/:batchId` — Import batch not found
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Import batch not found; Reject import batch
Komponen (4): ImportBatchReviewClient, importUi, obUi, SimpleKpiCard
Tombol/aksi (12):
- Cancel batch (bisa nonaktif sesuai kondisi)
- Submit for approval (bisa nonaktif sesuai kondisi)
- Reject (bisa nonaktif sesuai kondisi)
- Approve all / Approve selected (…) (bisa nonaktif sesuai kondisi)
- Clear search
- [label dari data: label]
- Select all data (bisa nonaktif sesuai kondisi)
- Clear selection (bisa nonaktif sesuai kondisi)
- Close (bisa nonaktif sesuai kondisi)
- — Choose a suspense account — (bisa nonaktif sesuai kondisi)
- [label dari data: a.account_name]
- [label dari data: isi]
Link ke halaman lain: Back to opening balance → /coa/opening-balances/…; Opening balances → /coa/opening-balances; FY … · … / Opening balance → /coa/opening-balances/…; ⟨s.module_label⟩ → /coa/opening-balances/…/imports/…
Isian/filter: input:Search rows or messages…; textarea:Reason for rejection; checkbox:Select all rows; checkbox:Select row …; input:Search account code or name...

### `/coa/opening-balances/new` — Period
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Period; Branch; Suspense & reference; New Opening Balance
Komponen (3): OpeningBalanceNewClient, obUi, PageHeading
Tombol/aksi (9):
- [ikon Minus]
- [ikon Plus]
- [label dari data: judul, hint]
- [label dari data: label]
- [label dari data: b]
- Continue to balances (submit form; bisa nonaktif sesuai kondisi)
- — Choose a suspense account — (bisa nonaktif sesuai kondisi)
- Clear selection
- [label dari data: a.account_name]
Link ke halaman lain: Chart of Accounts → /coa; Opening balances → /coa/opening-balances; [ikon ArrowLeft] → /coa/opening-balances; Cancel → /coa/opening-balances
Isian/filter: date; input:e.g. OL; input:Audited balance sheet 2024; input:Optional; label:Fiscal year; label:Cut-off; label:Cut-off date; label:Branch name; label:Suspense account (optional now); label:Reference; label:Notes; input:Search account code or name...

### `/documents` — Documents
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Documents
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Type; Company; Related Record; Uploaded By; Date; File Size; Total Documents; Processed; Pending Review; Needs Attention
Komponen (9): DocumentsPageClient, ZafebSelect, PageHeading, arapSalesUi, SimpleKpiCard, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (33):
- Close
- Open Document
- review / Reviewing… / Review
- Investigate
- <item.icon> Done ✓
- Preview
- Download
- Delete
- Upload Document
- Upload
- Menyimpan… / Browse Files (bisa nonaktif sesuai kondisi)
- Cancel (bisa nonaktif sesuai kondisi)
- [label dari data: folder.name, folder.count]
- … view
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: file; text:Search documents…; select; input:Search...; date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; input; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/equity` — Equity
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Equity
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): TOTAL EQUITY; PAID-IN CAPITAL; RETAINED EARNINGS; CURRENT YEAR PROFIT; OTHER EQUITY; EQUITY GROWTH
Komponen (22): EquityContent, PageHeader, BalanceValidationCard, AppIcon, ExportMenu, EquityKPIGrid, EquityMovementChart, EquityTrendChart, EquityClassification, EquityTransactions, RetainedEarningsAnalysis, EquityAllInsights, arapSalesUi, SimpleKpiCard, FinancialKPICard, ZafebSelect, EmptyState, FinancialInsightCard, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (30):
- Refresh
- [label dari data: selectedPeriod]
- [label dari data: p]
- [label dari data: filterValues[f.key]]
- [label dari data: opt]
- [label dari data: v]
- Preparing… / Export (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- [label dari data: action.label]
- Analyze
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: [ikon ArrowTopRightOnSquareIcon] → /transactions/journal-entry/posted?search=…; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: input:Search transactions...; date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; select; input:Search...; input; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/exchange-rates` — Rate history
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Rate history; Exchange Rates
Komponen (11): ExchangeRatesClient, ZafebSelect, arapSalesUi, moduleUi, PageHeading, SimpleKpiCard, JournalDocDrawer, arapUi, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (33):
- Refresh
- Fetch rates
- Paste import
- Add rate
- Clear
- Edit
- Delete
- Prev (bisa nonaktif sesuai kondisi)
- Next (bisa nonaktif sesuai kondisi)
- Cancel
- Save (bisa nonaktif sesuai kondisi)
- Close
- Import rate (bisa nonaktif sesuai kondisi)
- Fetch (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: date:From date; date:To date; input; date; number; input:e.g. BI JISDOR, KMK 123/2026; textarea; textarea:USD\t2026-11-12\t16000\nSGD\t2026-11-12\t11750.5\nUSD\t2026-1; checkbox; label:⟨c.code⟩; select; input:Search...; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/financial-analytics` — Financial Analytics
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Financial Analytics; Profitability Analysis; Liquidity Analysis; solvency / Solvency Analysis / Operational Efficiency; Growth Analysis; Revenue Drivers; Expense Drivers; Financial Performance Matrix; Financial Trend Explorer; Financial Anomalies; AI Financial Insights
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Revenue Growth; Gross Margin; EBITDA Margin; Net Margin; Current Ratio; Quick Ratio; Debt-to-Equity; Return on Equity; Gross Profit Growth; EBITDA Growth; Net Profit Growth; Asset Growth; Equity Growth
Komponen (31): FinancialAnalyticsPage, AnalyticsHeader, FinancialHealthHero, AnalyticsKPICards, ProfitabilityAnalytics, LiquidityAnalytics, SolvencyEfficiencyAnalytics, GrowthAnalytics, RevenueDrivers, ExpenseDrivers, CustomerAnalytics, PerformanceMatrix, TrendExplorer, AnomalyDetection, FinancialAIInsights, ExportMenu, PageHeading, AppIcon, HealthRadarInner, SimpleKpiCard, ProfitabilityChartInner, LiquidityChartInner, SolvencyChartInner, GrowthChartInner, arapSalesUi, TrendExplorerChartInner, ZafebSelect, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (33):
- Drill Down
- [label dari data: m]
- solvency / Solvency / Efficiency
- Open ledger
- [label dari data: p]
- [label dari data: h]
- Analyze
- View Transactions
- View Journal Entries
- Open AI Analyst
- Open in P&L
- Preparing… / Export (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Open Accounts Receivable → /accounts-receivable; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; select; input:Search...; input; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/financial-statements/balance-sheet` — /financial-statements/balance-sheet
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Tab di halaman (termasuk tab di panel detail): Trial Balance; Profit & Loss; Balance Sheet; Cash Flow; Changes in Equity; Notes (CALK); PSAK 118; Mapping; Branch Tagging; Closed Years; Ledger Check
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Total assets; Total liabilities; Total equity; Working capital; Assets; Liabilities & Equity; Liabilities; Equity; Lenders and suppliers; Owners; Total Assets; Total Liabilities; Total Equity; vs Previous Quarter; vs Same Quarter Last Year; vs Previous Year End; Same date last year; Previous year end; Previous month end; Year to Date; This Month; Last Month; This Quarter; Last Quarter; This Year; Last Year; Custom
Komponen (17): BalanceSheetClient, FsShell, BsDefaultView, BsTrendView, BsComparisonView, BsAssetsLiabView, BsMono, kit, CheckBanner, BsPeriodFilter, BalanceColumns, PeriodFilter, TbLink, charts, DownloadMenu, SimpleKpiCard, BsToolbar
Tombol/aksi (16):
- Pause / Play 12 months
- Collapse accounts / Expand accounts
- [label dari data: current?.label]
- [label dari data: o.label]
- [label dari data: label]
- Print
- [label dari data: r.label] (bisa nonaktif sesuai kondisi)
- Show in the statement
- <journals.length> unbalanced journal
- <warnings.length> account mapping warning Some figures may sit on the wrong line until thi
- Apply (submit form; bisa nonaktif sesuai kondisi)
- Reset to year to date
- [label dari data: p.label]
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: it.label]
- [label dari data: isi]
Link ke halaman lain: FY ⟨last.fiscal_year⟩ closed · locked through → /year-end-closing; See closed years → /financial-statements/closed-years; Open Mapping → /financial-statements/mapping; Open Ledger Check → /financial-statements/ledger
Isian/filter: range:Month shown in the balance below; checkbox; label:Show both comparisons; label:Year; label:Show amount in millions; label:Fiscal Year; label:Comparison Basis; date; label:As of; label:Compare with; label:Start date; label:End date

### `/financial-statements/cash-flow` — /financial-statements/cash-flow
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Tab di halaman (termasuk tab di panel detail): Trial Balance; Profit & Loss; Balance Sheet; Cash Flow; Changes in Equity; Notes (CALK); PSAK 118; Mapping; Branch Tagging; Closed Years; Ledger Check
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Monthly; Quarterly; Annual; Operating activities; Investing activities; Financing activities; Net change in cash; At the start; At the end; Year to Date; This Month; Last Month; This Quarter; Last Quarter; This Year; Last Year; Custom
Komponen (14): CashFlowClient, BsMono, FsShell, CashFlowView, DownloadMenu, kit, SimpleKpiCard, BsToolbar, CheckBanner, BsPeriodFilter, PeriodFilter, TbLink, charts, InteractiveDonutChart
Tombol/aksi (15):
- [label dari data: current?.label]
- [label dari data: o.label]
- [label dari data: label]
- Print
- Collapse accounts / Expand accounts
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: it.label]
- [label dari data: r.label] (bisa nonaktif sesuai kondisi)
- Show in the statement
- [label dari data: isi]
- <journals.length> unbalanced journal
- <warnings.length> account mapping warning Some figures may sit on the wrong line until thi
- Apply (submit form; bisa nonaktif sesuai kondisi)
- Reset to year to date
- [label dari data: p.label]
Link ke halaman lain: FY ⟨last.fiscal_year⟩ closed · locked through → /year-end-closing; Statement Mapping → /financial-statements/mapping; Map them → /financial-statements/mapping; [ikon ExternalLink] → /financial-statements/profit-loss; See closed years → /financial-statements/closed-years; Open Mapping → /financial-statements/mapping; Open Ledger Check → /financial-statements/ledger
Isian/filter: checkbox; label:Show comparison; date; label:Start date; label:End date

### `/financial-statements/changes-in-equity` — /financial-statements/changes-in-equity
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Tab di halaman (termasuk tab di panel detail): Trial Balance; Profit & Loss; Balance Sheet; Cash Flow; Changes in Equity; Notes (CALK); PSAK 118; Mapping; Branch Tagging; Closed Years; Ledger Check
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Opening equity; Added; Taken out; Closing equity; At the start; At the end; Opening; Closing; Year to Date; This Month; Last Month; This Quarter; Last Quarter; This Year; Last Year; Custom
Komponen (13): EquityClient, FsShell, DownloadMenu, CheckBanner, BsMono, BsPeriodFilter, PlUi, PeriodFilter, TbLink, kit, charts, SimpleKpiCard, BsToolbar
Tombol/aksi (16):
- Print
- [label dari data: x.label]
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: it.label]
- <journals.length> unbalanced journal
- <warnings.length> account mapping warning Some figures may sit on the wrong line until thi
- [label dari data: current?.label]
- [label dari data: o.label]
- [label dari data: label]
- Collapse accounts / Expand accounts
- Apply (submit form; bisa nonaktif sesuai kondisi)
- Reset to year to date
- [label dari data: r.label] (bisa nonaktif sesuai kondisi)
- Show in the statement
- [label dari data: p.label]
- [label dari data: isi]
Link ke halaman lain: FY ⟨last.fiscal_year⟩ closed · locked through → /year-end-closing; See closed years → /financial-statements/closed-years; Open Mapping → /financial-statements/mapping; Open Ledger Check → /financial-statements/ledger
Isian/filter: label:Segment All segments; label:Value Choose…; date; label:Start date; label:End date

### `/financial-statements/closed-years` — /financial-statements/closed-years
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Tab di halaman (termasuk tab di panel detail): Trial Balance; Profit & Loss; Balance Sheet; Cash Flow; Changes in Equity; Notes (CALK); PSAK 118; Mapping; Branch Tagging; Closed Years; Ledger Check
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Net profit; Revenue; Total assets; Total liabilities; Total equity; Cash at year end
Komponen (8): ClosedYearsClient, FsShell, BsMono, kit, DownloadMenu, SimpleKpiCard, BsToolbar, TbLink
Tombol/aksi (10):
- FY <y.fiscal_year> , version … backfill / Saved …, after it was already closed Net profit
- [label dari data: current?.label]
- [label dari data: o.label]
- [label dari data: label]
- Print
- [label dari data: r.label] (bisa nonaktif sesuai kondisi)
- Show in the statement
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: it.label]
- [label dari data: isi]
Link ke halaman lain: Open Year-End Closing → /year-end-closing; Open ⟨l⟩ → /financial-statements/…; FY ⟨last.fiscal_year⟩ closed · locked through → /year-end-closing; Open Ledger Check → /financial-statements/ledger

### `/financial-statements/ledger` — /financial-statements/ledger
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Tab di halaman (termasuk tab di panel detail): Trial Balance; Profit & Loss; Balance Sheet; Cash Flow; Changes in Equity; Notes (CALK); PSAK 118; Mapping; Branch Tagging; Closed Years; Ledger Check
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Modules; Ledger
Komponen (8): LedgerClient, FsShell, BsMono, kit, DownloadMenu, SimpleKpiCard, BsToolbar, TbLink
Tombol/aksi (16):
- Check now (bisa nonaktif sesuai kondisi)
- Sync ledger with modules (bisa nonaktif sesuai kondisi)
- Use the ledger for reports (bisa nonaktif sesuai kondisi)
- Go back to the modules (bisa nonaktif sesuai kondisi)
- Go back (bisa nonaktif sesuai kondisi)
- Cancel
- [label dari data: x.document_no, MODULE[x.source_kind]]
- [label dari data: current?.label]
- [label dari data: o.label]
- [label dari data: label]
- Print
- [label dari data: r.label] (bisa nonaktif sesuai kondisi)
- Show in the statement
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: it.label]
- [label dari data: isi]
Link ke halaman lain: FY ⟨last.fiscal_year⟩ closed · locked through → /year-end-closing; Open Ledger Check → /financial-statements/ledger

### `/financial-statements/mapping` — /financial-statements/mapping
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Tab di halaman (termasuk tab di panel detail): Trial Balance; Profit & Loss; Balance Sheet; Cash Flow; Changes in Equity; Notes (CALK); PSAK 118; Mapping; Branch Tagging; Closed Years; Ledger Check
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All accounts; Saved for this client; With warnings; No cash flow mapping; No equity component; Ready; Needs attention
Komponen (9): MappingClient, FsShell, PeriodPicker, BsMono, kit, SimpleKpiCard, DownloadMenu, BsToolbar, TbLink
Tombol/aksi (16):
- Reset to default (bisa nonaktif sesuai kondisi)
- Cancel
- Re-apply & overwrite (bisa nonaktif sesuai kondisi)
- Apply defaults (bisa nonaktif sesuai kondisi)
- Clear filters
- Edit
- [label dari data: x.label, x.n]
- [label dari data: current?.label]
- [label dari data: o.label]
- [label dari data: label]
- Print
- [label dari data: r.label] (bisa nonaktif sesuai kondisi)
- Show in the statement
- [label dari data: isi]
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: it.label]
Link ke halaman lain: FY ⟨last.fiscal_year⟩ closed · locked through → /year-end-closing; Open Ledger Check → /financial-statements/ledger
Isian/filter: input:Default: …; input:Default: … / e.g. (Increase)/decrease in trade receivables; input:Search code, name or line; label:⟨label⟩ ⟨children⟩

### `/financial-statements/notes` — /financial-statements/notes
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Tab di halaman (termasuk tab di panel detail): Trial Balance; Profit & Loss; Balance Sheet; Cash Flow; Changes in Equity; Notes (CALK); PSAK 118; Mapping; Branch Tagging; Closed Years; Ledger Check
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Last year; Previous period; Custom dates; No comparison; Final; Draft; Year to Date; This Month; Last Month; This Quarter; Last Quarter; This Year; Last Year; Custom
Komponen (12): NotesClient, CheckBanner, FsShell, PeriodPicker, BsMono, BsPeriodFilter, PeriodFilter, kit, DownloadMenu, SimpleKpiCard, BsToolbar, TbLink
Tombol/aksi (31):
- Cancel
- Save (bisa nonaktif sesuai kondisi)
- [ikon X]
- final / Reopen draft / Mark final (bisa nonaktif sesuai kondisi)
- Rename
- Delete / Hide (bisa nonaktif sesuai kondisi)
- Audit trail
- Edit narrative
- Use standard text (bisa nonaktif sesuai kondisi)
- Reset to template (bisa nonaktif sesuai kondisi)
- Remove override (bisa nonaktif sesuai kondisi)
- Override
- [label dari data: n.title]
- Add note (bisa nonaktif sesuai kondisi)
- PDF
- Continue with <next.title>
- [label dari data: n.no, n.title]
- Show all notes
- <journals.length> unbalanced journal
- <warnings.length> account mapping warning Some figures may sit on the wrong line until thi
- [label dari data: current?.label]
- [label dari data: o.label]
- [label dari data: label]
- Print
- Apply (submit form; bisa nonaktif sesuai kondisi)
- Reset to year to date
- [label dari data: r.label] (bisa nonaktif sesuai kondisi)
- Show in the statement
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: it.label]
- [label dari data: isi]
Link ke halaman lain: Mapping tab → /financial-statements/mapping; Open Mapping → /financial-statements/mapping; See closed years → /financial-statements/closed-years; FY ⟨last.fiscal_year⟩ closed · locked through → /year-end-closing; Open Ledger Check → /financial-statements/ledger
Isian/filter: input; input:e.g. Audit adjustment not yet journaled; textarea; input:e.g. Commitments and Contingencies; input:e.g. commitments; date; input:Search notes and accounts; label:Compare start; label:Compare end; label:⟨label⟩ ⟨children⟩; label:Start date; label:End date

### `/financial-statements/profit-loss` — Full statement
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Full statement
Tab di halaman (termasuk tab di panel detail): Trial Balance; Profit & Loss; Balance Sheet; Cash Flow; Changes in Equity; Notes (CALK); PSAK 118; Mapping; Branch Tagging; Closed Years; Ledger Check
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Revenue; Gross profit; Operating profit; Net profit; Cost of sales; Operating expenses; Other, net; Income tax; Tax & other; This period; vs Previous Quarter; vs Same Quarter Last Year; Year to Date; This Month; Last Month; This Quarter; Last Quarter; This Year; Last Year; Custom; Other income, net
Komponen (18): ProfitLossClient, FsShell, PlDefaultView, PlTrendView, PlComparisonView, PlGrossNetView, PlUi, BsMono, kit, CheckBanner, BsPeriodFilter, PeriodFilter, TbLink, charts, ProfitFlow, DownloadMenu, SimpleKpiCard, BsToolbar
Tombol/aksi (16):
- View only
- Collapse accounts / Expand accounts
- [label dari data: current?.label]
- [label dari data: o.label]
- [label dari data: label]
- Print
- [label dari data: r.label] (bisa nonaktif sesuai kondisi)
- Show in the statement
- <journals.length> unbalanced journal
- <warnings.length> account mapping warning Some figures may sit on the wrong line until thi
- Apply (submit form; bisa nonaktif sesuai kondisi)
- Reset to year to date
- [label dari data: p.label]
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: it.label]
- [label dari data: isi]
Link ke halaman lain: FY ⟨last.fiscal_year⟩ closed · locked through → /year-end-closing; See closed years → /financial-statements/closed-years; Open Mapping → /financial-statements/mapping; Open Ledger Check → /financial-statements/ledger
Isian/filter: checkbox; label:Show both comparisons; label:Year; label:Show amount in millions; label:Fiscal Year; label:Comparison Basis; label:Period Full year Year to date; label:Segment All segments; label:Value Choose…; date; label:Start date; label:End date

### `/financial-statements/psak-118` — /financial-statements/psak-118
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Tab di halaman (termasuk tab di panel detail): Trial Balance; Profit & Loss; Balance Sheet; Cash Flow; Changes in Equity; Notes (CALK); PSAK 118; Mapping; Branch Tagging; Closed Years; Ledger Check
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Year to Date; This Month; Last Month; This Quarter; Last Quarter; This Year; Last Year; Custom
Komponen (19): Psak118Client, SimpleKpiCard, DownloadMenu, FsShell, BsMono, BsPeriodFilter, PeriodFilter, kit, StatementView, PositionView, CashView, NotesView, RulesView, BsToolbar, TbLink, psakUi, moduleUi, ZafebSelect, arapUi
Tombol/aksi (39):
- Print
- [label dari data: c.title]
- [label dari data: isi]
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: it.label]
- [label dari data: current?.label]
- [label dari data: o.label]
- [label dari data: label]
- Apply (submit form; bisa nonaktif sesuai kondisi)
- Reset to year to date
- [label dari data: r.label] (bisa nonaktif sesuai kondisi)
- Show in the statement
- Hide accounts / Show accounts
- Change the rules
- Add measure
- Only what changed / Show every line
- Edit …
- Remove …
- Cancel
- Save measure (bisa nonaktif sesuai kondisi)
- Remove
- Another item
- Copy
- Add to Notes (CALK) (bisa nonaktif sesuai kondisi)
- Saved / Save answers (bisa nonaktif sesuai kondisi)
- Reading the accounts… / Set the rules with AI (bisa nonaktif sesuai kondisi)
- Accept <count> (bisa nonaktif sesuai kondisi)
- This is right
- Undo
- Use the built-in rule (bisa nonaktif sesuai kondisi)
- Discard (bisa nonaktif sesuai kondisi)
- Save changes (bisa nonaktif sesuai kondisi)
- Hide / Show
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Reverse (bisa nonaktif sesuai kondisi)
Link ke halaman lain: FY ⟨last.fiscal_year⟩ closed · locked through → /year-end-closing; Open Mapping → /financial-statements/mapping; Open Ledger Check → /financial-statements/ledger; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: date; label:Start date; label:End date; input:Adjusted operating profit; select; input:Shows the result without costs that will not happen again; input:Restructuring costs; number; input:Find an account; checkbox; label:Name; label:Start from; label:Why management uses it; label:What it is; label:Tax rate %; label:⟨a.name⟩; select:Category of …; select:Expense type of …; input:Built-in name; label:Main business: ⟨r.profile.reason⟩; label:⟨s.name⟩; label:Find an account; textarea; label:⟨label⟩ ⟨children⟩; input:Search...; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason

### `/financial-statements/tagging` — /financial-statements/tagging
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Tab di halaman (termasuk tab di panel detail): Trial Balance; Profit & Loss; Balance Sheet; Cash Flow; Changes in Equity; Notes (CALK); PSAK 118; Mapping; Branch Tagging; Closed Years; Ledger Check
Komponen (10): TaggingClient, DimensionFields, FsShell, PeriodPicker, BsMono, kit, DownloadMenu, SimpleKpiCard, BsToolbar, TbLink
Tombol/aksi (19):
- Clear filters
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- Select all
- Assign <label> (bisa nonaktif sesuai kondisi)
- Remove <label> (bisa nonaktif sesuai kondisi)
- Clear selection
- Add (submit form; bisa nonaktif sesuai kondisi)
- Show lines
- Hide / Offer again
- [label dari data: current?.label]
- [label dari data: o.label]
- [label dari data: label]
- Print
- [label dari data: r.label] (bisa nonaktif sesuai kondisi)
- Show in the statement
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: it.label]
- [label dari data: isi]
Link ke halaman lain: FY ⟨last.fiscal_year⟩ closed · locked through → /year-end-closing; Open Ledger Check → /financial-statements/ledger
Isian/filter: date; input:Number, party, description; checkbox:Select every line on this page; checkbox:Select … …; input:Kept in the history; input:New …; label:⟨DIMENSION_LABEL[f.dimension]⟩; label:Reason (optional); input; label:⟨DIMENSION_LABEL[k]⟩; label:⟨label⟩ ⟨children⟩

### `/financial-statements/trial-balance` — Check before using the statements
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Check before using the statements; summary / Accounts / monthly / Accounts by month / Balances before and after adjustments
Tab di halaman (termasuk tab di panel detail): Trial Balance; Profit & Loss; Balance Sheet; Cash Flow; Changes in Equity; Notes (CALK); PSAK 118; Mapping; Branch Tagging; Closed Years; Ledger Check
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): With a balance; With transactions; All accounts; Posted only; Include not posted; Year to Date; This Month; Last Month; This Quarter; Last Quarter; This Year; Last Year; Custom
Komponen (10): TrialBalanceClient, SimpleKpiCard, FsShell, DownloadMenu, BsMono, BsPeriodFilter, PeriodFilter, kit, TbLink, BsToolbar
Tombol/aksi (14):
- monthly (bisa nonaktif sesuai kondisi)
- Expand all / Collapse all
- Clear search
- [label dari data: label]
- [label dari data: isi]
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: it.label]
- [label dari data: current?.label]
- [label dari data: o.label]
- Print
- Apply (submit form; bisa nonaktif sesuai kondisi)
- Reset to year to date
- [label dari data: r.label] (bisa nonaktif sesuai kondisi)
- Show in the statement
Link ke halaman lain: ⟨g.statement⟩ ⟨g.line⟩ → Balance Sheet; See the journals → /reports/adjustment…; create a journal → /transactions/journal-entry; FY ⟨last.fiscal_year⟩ closed · locked through → /year-end-closing; Open Ledger Check → /financial-statements/ledger
Isian/filter: input:Find an account; label:Find an account; date; label:Start date; label:End date

### `/fx-revaluation` — Open foreign-currency items
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Open foreign-currency items; Journal to post; Revaluation history; FX Revaluation
Komponen (9): FxRevaluationClient, arapSalesUi, PageHeading, SimpleKpiCard, ZafebSelect, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Pembatasan hak akses di halaman ini: level 4+ (LEVEL_POST): posting ke buku besar, membatalkan/membalik (reverse) dokumen yang sudah posted
Tombol/aksi (25):
- Preview (bisa nonaktif sesuai kondisi)
- Retry (bisa nonaktif sesuai kondisi)
- Post revaluation (bisa nonaktif sesuai kondisi)
- Refresh
- Cancel
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: date; input; input:e.g. November closing; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; select; input:Search...; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/fx-transfers` — Cash and bank accounts
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Cash and bank accounts; Transactions without a foreign amount; New currency transfer; Transfer history; FX Transfers
Komponen (8): FxTransfersClient, ZafebSelect, arapSalesUi, PageHeading, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Pembatasan hak akses di halaman ini: level 4+ (LEVEL_POST): posting ke buku besar, membatalkan/membalik (reverse) dokumen yang sudah posted
Tombol/aksi (26):
- Refresh accounts
- Retry
- Edit / Set as foreign
- Remove
- Save (bisa nonaktif sesuai kondisi)
- Cancel
- Preview (bisa nonaktif sesuai kondisi)
- Post transfer (bisa nonaktif sesuai kondisi)
- Refresh
- Reverse
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: date; input; input:0.00; input:master rate; select; input:Search...; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/inventory` — Inventory
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Inventory
Tab di halaman (termasuk tab di panel detail): Overview; Item List; Stock Movement; Adjustments; Transfer; Reports
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Total Items; Total Stock Value; Low Stock Items; Out of Stock; Difference; Column & Line; Line; Last update; 1 month; 3 months; This year
Komponen (42): InventoryWorkspace, arapUi, invUi, moduleUi, PageHeading, RegisterCheckCard, OverviewTab, ItemListTab, MovementTab, DocumentsTab, ReportsTab, ItemFormDrawer, ItemDetailDrawer, SetupDrawer, DocumentFormDrawer, DocumentDrawer, StockListUpload, InventoryAccounts, ZafebSelect, FilterSelect, SimpleKpiCard, ControlCard, FaTrendChart, FaDonut, InvKpi, InvCategoryInsights, InvTopTreemap, InvTable, DimensionFields, ListUploadParts, JournalItemDialogs, arapSalesUi, LedgerCompareView, BsMono, InteractiveDonutChart, salesStyleKit, FaTable, JournalDocDrawer, DownloadMenu, kit, BsToolbar, TbLink
Tombol/aksi (88):
- Warehouses & Categories (bisa nonaktif sesuai kondisi)
- Create transfer / Transfer / Adjustment (bisa nonaktif sesuai kondisi)
- Record Stock (bisa nonaktif sesuai kondisi)
- New Document (bisa nonaktif sesuai kondisi)
- [label dari data: t.label]
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: label, text]
- Reset
- Apply
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- Open setup
- Categories
- Import
- Export
- Add Item
- View
- Edit
- More
- Download Template
- Import Items (bisa nonaktif sesuai kondisi)
- Choose a file
- [label dari data: l]
- Open document
- [label dari data: r.label]
- Generate (bisa nonaktif sesuai kondisi)
- Export PDF (bisa nonaktif sesuai kondisi)
- Export Excel (bisa nonaktif sesuai kondisi)
- Save Item (bisa nonaktif sesuai kondisi)
- Manage categories
- Goods Receipt
- Goods Issue
- Adjust
- Save Warehouse (bisa nonaktif sesuai kondisi)
- New Warehouse
- Save Category (bisa nonaktif sesuai kondisi)
- Create from COA (bisa nonaktif sesuai kondisi)
- New Category
- [ikon Pencil]
- [ikon Trash2] (bisa nonaktif sesuai kondisi)
- Save Draft (bisa nonaktif sesuai kondisi)
- Save & Post (bisa nonaktif sesuai kondisi)
- Create one first.
- Counted quantity (stock count)
- Quantity change (+/−)
- Add Line
- Remove line
- Delete (bisa nonaktif sesuai kondisi)
- Post (bisa nonaktif sesuai kondisi)
- Void
- Hide / different line
- Open Item List
- Choose another file (bisa nonaktif sesuai kondisi)
- Save … / Nothing to save (bisa nonaktif sesuai kondisi)
- Let AI find the columns (bisa nonaktif sesuai kondisi)
- Hide the items / Show the items
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- [label dari data: isi]
- Hide / See what causes it
- [label dari data: n.action.label]
- [label dari data: p.label]
- Reading …… / Choose the Excel file, or drop it here <hint> (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Hide them / Show them
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide the lines / Show the lines
- [label dari data: current?.label]
- Print
- Halaman sebelumnya (bisa nonaktif sesuai kondisi)
- Halaman berikutnya (bisa nonaktif sesuai kondisi)
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: it.label]
- Show in the statement
Link ke halaman lain: ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted; Open Ledger Check → /financial-statements/ledger
Isian/filter: date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; text; label:From; label:Date / To; textarea; label:⟨label⟩ ⟨children⟩; file; checkbox; label:Update items whose code already exists; input:Auto; input; number; input:e.g. Main Warehouse; input:e.g. Raw Materials; label:Active; input:PO / SO / delivery note no.; radio:tidak-ada; label:Sheet; label:Warehouse; label:Stock on; label:⟨l⟩; select; input:Search...; label:Chart Type; label:⟨DIMENSION_LABEL[k]⟩; radio

### `/liabilities` — Liabilities
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Liabilities; Liability Composition
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): TOTAL LIABILITIES; CURRENT LIABILITIES; NON-CURRENT LIABILITIES; ACCOUNTS PAYABLE; TAX PAYABLE; SHORT-TERM DEBT; LONG-TERM DEBT; TOTAL DEBT; Total Debt; Short-Term Debt; Long-Term Debt; Debt-to-Equity; Interest Coverage; Interest Expense
Komponen (23): LiabilitiesContent, PageHeader, BalanceValidationCard, AppIcon, ExportMenu, LiabilitiesKPIGrid, LiabilitiesChartsSection, DebtAnalysisSection, LiabilityDueSchedule, LiabilityTransactions, LiabilitiesAllInsights, arapSalesUi, SimpleKpiCard, FinancialKPICard, InteractiveDonutChart, FinancialStatusBadge, EmptyState, FinancialInsightCard, ZafebSelect, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (33):
- Refresh
- [label dari data: selectedPeriod]
- [label dari data: p]
- [label dari data: filterValues[f.key]]
- [label dari data: opt]
- [label dari data: v]
- Preparing… / Export (bisa nonaktif sesuai kondisi)
- [label dari data: s]
- [ikon Chevron Left] (bisa nonaktif sesuai kondisi)
- [ikon Chevron Right] (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- [label dari data: action.label]
- Analyze
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: [ikon ArrowTopRightOnSquareIcon] → /accounts-payable?tab=invoices; [ikon ArrowTopRightOnSquareIcon] → /transactions/journal-entry/posted?search=…; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: input:Search obligations...; input:Search transactions...; date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; select; input:Search...; input; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/login` — Accounting that keeps your books clear and current.
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Accounting that keeps your books clear and current.; Welcome back
Komponen (4): LoginForm, AppLogo, AppIcon, AppImage
Tombol/aksi (1):
- Hide password / Show password
Isian/filter: input:Enter your username; text / password:Enter your password; label:Username; label:Password

### `/payroll` — Payroll
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Payroll
Tab di halaman (termasuk tab di panel detail): Overview; Employees; Payroll Run; Tax & BPJS; Settings; PPh Pasal 21; BPJS; Rekap Tahunan (1721-A1)
Komponen (23): PayrollContent, TabNav, PayrollOverview, EmployeesTab, PayrollRunTab, TaxBpjsTab, PayrollSettingsTab, KpiCard, EmptyState, payrollUi, PayrollCharts, ZafebSelect, StatusBadge, PayrollJournalAction, SimpleKpiCard, AppIcon, NewJournalEntryModal, JournalVoucherField, DimensionFields, TransactionFormLayout, arapUi, AccountNameAutocomplete, JeAmountInput
Tombol/aksi (49):
- Coba lagi
- [label dari data: inner]
- Muat data contoh
- [label dari data: a.text]
- Tambah Karyawan
- Edit
- Hapus
- Batal
- Menyimpan… / Simpan (bisa nonaktif sesuai kondisi)
- Payroll Run Baru
- Tarik ulang master
- Setujui Payroll
- Kembalikan ke Draft
- Tandai Sudah Dibayar
- Batalkan Pembayaran
- Rekap CSV
- File Transfer Bank
- Sembunyikan / Lihat Jurnal
- Cetak slip gaji
- Memproses… / Ya, Kembalikan (bisa nonaktif sesuai kondisi)
- Buat Payroll
- [label dari data: x.label]
- Buka Gembok / Kunci Pengaturan
- Kembalikan default
- Simpan Pengaturan
- [label dari data: action.label]
- Close
- Buat Draft Jurnal (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Continue it
- Discard
- Paste from Excel
- Hide / Show branch and project
- Add these rows (bisa nonaktif sesuai kondisi)
- Remove line … (bisa nonaktif sesuai kondisi)
- Save layout
- Share with company
- Remove favorite / Add favorite (bisa nonaktif sesuai kondisi)
- Fill it in
- Cancel
- Generating… / Print PDF (bisa nonaktif sesuai kondisi)
- Save and add another (bisa nonaktif sesuai kondisi)
- Saving… / Save Changes / Save Draft (bisa nonaktif sesuai kondisi)
- [label dari data: back]
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Buka di Journal Entry → /transactions/journal-entry/posted / /transactions/journal-entry/preview; Open Evidence & Audit (new tab) → /transactions/evidence; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: input:Cari nama / NIP...; input; date; checkbox; label:⟨label⟩; textarea:Contoh: salah input nominal bonus Hendra; month; label:Alasan (wajib, minimal 5 karakter); label:Periode (bulan); label:Tanggal pembayaran; number; label:Tarif +20% untuk karyawan tanpa NPWP; label:⟨label⟩ ⟨children⟩; select; input:Search...; input:What is this journal for?; input:Example: INV-2026-1847; number:0; textarea:Rows copied from Excel; input:ar / Customer name / Vendor name; input:Description, line …; input:Template name; input:AUTO; textarea; label:Date; label:Description; label:Reference (optional); label:Template (optional); label:Category; label:Amount

### `/reports` — Reports
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Reports; General Ledger
Tab di halaman (termasuk tab di panel detail): Business Overview; Sales; Purchases; Inventory; Fixed Assets; Banking; Tax; Production
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): This Month; Last Month; This Quarter; Last Quarter; This Year; Last Year; Custom; Accounts with transactions; Accounts with balance or transactions; All accounts; Selected accounts
Komponen (11): ReportsCatalog, arapSalesUi, PageHeading, GeneralLedgerClient, ZafebSelect, JournalDocDrawer, PurchaseKpiTile, RegisterCheckCard, JournalItemDialogs, SimpleKpiCard, ControlCard
Tombol/aksi (35):
- Remove … from favorites / Add … to favorites
- [label dari data: tab.label]
- AI filling … / …… / Preparing… / Financial Statement (bisa nonaktif sesuai kondisi)
- Export Catalog
- My Favorites ( <favorites.length> )
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down]
- [label dari data: o.label]
- [label dari data: a.account_name]
- Clear
- <account.account_name> … transaction… / No transactions ytd / YTD since … / Monthly balanc (bisa nonaktif sesuai kondisi)
- Download (bisa nonaktif sesuai kondisi)
- Reset
- Apply Filter (submit form; bisa nonaktif sesuai kondisi)
- Collapse all / Expand all (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- [label dari data: isi]
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted; Reports → /reports
Isian/filter: date; label:Company; label:Period; label:Start Date; label:End Date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; input:Search code or name; input:Find account; label:Include Account; select; input:Search...; input; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date

### `/reports/adjustment` — Adjustment
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Adjustment
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All journals (incl. not yet posted); Posted only
Komponen (4): AdjustmentClient, ZafebSelect, PurchaseKpiTile, SimpleKpiCard
Tombol/aksi (5):
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Reset
- Apply Filter (submit form; bisa nonaktif sesuai kondisi)
- [label dari data: isi]
Link ke halaman lain: Reports → /reports; Open Journal Entry → /transactions/journal-entry
Isian/filter: input:Find account or journal; label:Year; label:Until; label:Journal Status; select; input:Search...

### `/reports/general-ledger` — General Ledger
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: General Ledger
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): This Month; Last Month; This Quarter; Last Quarter; This Year; Last Year; Custom; Accounts with transactions; Accounts with balance or transactions; All accounts; Selected accounts
Komponen (4): GeneralLedgerClient, ZafebSelect, PurchaseKpiTile, SimpleKpiCard
Tombol/aksi (11):
- [ikon Chevron Down]
- [label dari data: o.label]
- [label dari data: a.account_name]
- Clear
- <account.account_name> … transaction… / No transactions ytd / YTD since … / Monthly balanc (bisa nonaktif sesuai kondisi)
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Reset
- Apply Filter (submit form; bisa nonaktif sesuai kondisi)
- Collapse all / Expand all (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
Link ke halaman lain: Reports → /reports
Isian/filter: input:Search code or name; date; input:Find account; label:Period; label:Start Date; label:End Date; label:Include Account; select; input:Search...

### `/reports/journal-report` — Journal Report
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Journal Report; General Ledger
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All sources; This Month; Last Month; This Quarter; Last Quarter; This Year; Last Year; Custom; Accounts with transactions; Accounts with balance or transactions; All accounts; Selected accounts
Komponen (5): JournalReportClient, PurchaseKpiTile, GeneralLedgerClient, SimpleKpiCard, ZafebSelect
Tombol/aksi (12):
- Ref: <j.source> <j.description>
- Download (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Reset
- Apply Filter (submit form; bisa nonaktif sesuai kondisi)
- Collapse all / Expand all (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down]
- [label dari data: o.label]
- [label dari data: a.account_name]
- Clear
- <account.account_name> … transaction… / No transactions ytd / YTD since … / Monthly balanc (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
Link ke halaman lain: Reports → /reports
Isian/filter: date; input:Find journal no., description, account; label:Period; label:Start Date; label:End Date; input:Search code or name; input:Find account; label:Include Account; select; input:Search...

### `/reports/trial-balance` — /reports/trial-balance
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).

### `/settings` — /settings
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).

### `/settings/account-mapping` — Account mapping
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Account mapping
Komponen (1): AccountMappingSettings
Tombol/aksi (8):
- Lock all mapped (bisa nonaktif sesuai kondisi)
- Unlock all (bisa nonaktif sesuai kondisi)
- <g.label> <isi> / <g.items.length> mapped
- Unlock / Lock (bisa nonaktif sesuai kondisi)
- Reset (bisa nonaktif sesuai kondisi)
- Save changes (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.account_name, o.account_classification] (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Chart of Accounts → /coa
Isian/filter: input:Search account no. or name…; label:⟨it.label⟩

### `/settings/company` — /settings/company
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Company name; Client code; Legal entity type; Industry; Business classification (KLU); NPWP; Deed / NIB number; VAT status; PIC name; PIC position; Email; Office phone; Mobile / WhatsApp; Street address; City; Province; Postal code; Fiscal year starts; Default currency; Financial health; Responsible accountant; Engagement start
Komponen (3): CompanySettings, JournalApprovalSetting, ZafebSelect
Tombol/aksi (6):
- Change logo
- Remove logo
- Edit company
- Cancel (bisa nonaktif sesuai kondisi)
- Save changes (bisa nonaktif sesuai kondisi)
- [label dari data: l]
Isian/filter: file; textarea; date; email / text; label:⟨fld.label⟩; checkbox; select; input:Search...

### `/settings/control-accounts` — Control accounts
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Control accounts
Komponen (2): ControlAccountsSettings, ZafebSelect
Pembatasan hak akses di halaman ini: level 4+ (LEVEL_POST): posting ke buku besar, membatalkan/membalik (reverse) dokumen yang sudah posted
Tombol/aksi (2):
- Save / Confirm and save (bisa nonaktif sesuai kondisi)
- Remove … (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Chart of Accounts → /coa
Isian/filter: select; input:Search...

### `/settings/product` — Goods & Services
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Goods & Services; Basic setting; Subfeature settings
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Stock info on sales & purchases; Product variant
Komponen (1): ProductSettings
Tombol/aksi (9):
- Clear search
- Add
- Edit
- Delete
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- Close
- Cancel (bisa nonaktif sesuai kondisi)
- Save (submit form; bisa nonaktif sesuai kondisi)
Isian/filter: input:Search ……; input; number; checkbox; label:⟨column⟩ *; label:Amount; label:⟨f.label⟩ ⟨f.hint⟩

### `/settings/purchase` — /settings/purchase
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Activate supplier in Purchase Request; Shipping; Discount; Discount per lines; Deposit
Komponen (2): PurchaseSettings, ZafebSelect
Tombol/aksi (2):
- Reset (bisa nonaktif sesuai kondisi)
- Save changes (bisa nonaktif sesuai kondisi)
Isian/filter: checkbox; textarea:e.g. Please deliver to our main warehouse during working hour; label:Preferred purchase term; label:⟨f.label⟩ ⟨f.hint⟩; select; input:Search...

### `/settings/users` — /settings/users
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Komponen (3): UserManagement, ZafebSelect, SimpleKpiCard
Tombol/aksi (5):
- [label dari data: l]
- Clear search
- Refresh (bisa nonaktif sesuai kondisi)
- Clear filters
- [label dari data: isi]
Isian/filter: input:Search name or username…; select; input:Search...

### `/tax-compliance` — Tax Compliance
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Tax Compliance; Report Preview
Tab di halaman (termasuk tab di panel detail): Overview; Tax Ledger; PPh; VAT; Payments; Reconciliation; Exceptions; Reports
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Total Tax Base (DPP); Total PPh Payable; VAT Output; VAT Input; Tax Paid; Unpaid Tax; Unreported Returns; Total Tax Records; Total DPP (Tax Base); Total Tax Amount; Unreported Tax; Total DPP; Paid This Period; Unpaid; Reported; Needs Review; Output VAT; Input VAT; Net VAT Position; e-Faktur Matched; Unmatched VAT; Draft Returns; Total Tax Due; Total Paid; Overdue Tax; Upcoming Due; Payment Success Rate; Unallocated Payments; Reconciled Amount; Unreconciled Amount; Matched Tax Items; Difference Count; Last Reconciliation Date; Total Exceptions; High Risk; Medium Risk; Overdue Review; Resolved This Month; Estimated Exposure
Komponen (16): TaxWorkspace, arapUi, moduleUi, PageHeading, OverviewTab, LedgerTab, PphTab, VatTab, PaymentsTab, ReconciliationTab, ExceptionsTab, ReportsTab, TaxSettingsDrawer, ZafebSelect, SimpleKpiCard, taxUi
Tombol/aksi (35):
- Tax Accounts (bisa nonaktif sesuai kondisi)
- Sync Transactions (bisa nonaktif sesuai kondisi)
- [label dari data: t.label]
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- View Details →
- View All →
- [label dari data: e.reason]
- Add Adjustment
- Export
- Record Tax Payment
- Actions
- Pay
- Update
- Save Payment (bisa nonaktif sesuai kondisi)
- Create Cash & Bank payment
- Record only
- Save (bisa nonaktif sesuai kondisi)
- Run Reconciliation (bisa nonaktif sesuai kondisi)
- Review
- Reset
- Add Exception
- Generate Report (bisa nonaktif sesuai kondisi)
- [label dari data: r.title, r.description]
- Export PDF (bisa nonaktif sesuai kondisi)
- Export Excel (bisa nonaktif sesuai kondisi)
- Preview <meta.title> (bisa nonaktif sesuai kondisi)
- Save & Sync (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
Link ke halaman lain: Transaction tax review → /transactions/tax-tracking?month=; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted; Cash & Bank → /transactions/bank-cash/posted; Create JE → /transactions/journal-entry
Isian/filter: month; label:Period –; date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; textarea; label:⟨label⟩ ⟨children⟩; input:Search vendor or customer...; input:Search by document number, party, or tax code...; label:Tax Type All Tax Types; label:Payment Status All Statuses; label:Reporting Status All Statuses; label:Vendor / Customer; input:Search vendor, employee, or counterparty...; label:PPh Type All PPh Types; label:Vendor / Employee / Counterparty; label:Status All Status; label:VAT Type All VAT Types VAT Output VAT Input; label:e-Faktur Status All Statuses Matched Unmatched; label:Filing Status All Statuses; number; input; input:e.g. Salary Tax; checkbox; label:Tax Type All Types; label:Payment Status All Status Paid Pending Overdue Cancelled; label:Bank Account All Banks; label:Amendment (pembetulan)

### `/transactions` — Transaction Center
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Transaction Center
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Awaiting review; Ready to post; Needs attention; Posted / paid; Sales; Purchase; Cash & Bank; Journal Entry; Other
Komponen (2): TransactionNavigation, SimpleKpiCard
Tombol/aksi (2):
- Refresh summary
- [label dari data: isi]
Link ke halaman lain: Open the closing checks → /transactions/intelligence; Manage period lock → /transactions/journal-entry/controls
Isian/filter: month:Reporting month

### `/transactions/action-center` — Daily Action Center
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Daily Action Center; tasks / Team work / documents / Document controls / Bank feed
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Exceptions & unknown status; Aged / undated documents; Awaiting review; Ready for posting; Missing supporting evidence; Evidence awaiting review; Unmatched bank feed; Matched without posted target; Low-confidence bank rows; My active tasks; Overdue tasks; Due today; Unassigned tasks; Blocked tasks; Tasks ready for review
Komponen (2): ZafebSelect, OperationsUI
Tombol/aksi (12):
- Refresh queues (bisa nonaktif sesuai kondisi)
- Apply filters (submit form; bisa nonaktif sesuai kondisi)
- Save personal view (submit form; bisa nonaktif sesuai kondisi)
- [label dari data: v.name] (bisa nonaktif sesuai kondisi)
- <d.label> <d.basis> id-ID (bisa nonaktif sesuai kondisi)
- Export filtered CSV (bisa nonaktif sesuai kondisi)
- Apply queue filters (submit form; bisa nonaktif sesuai kondisi)
- Select available on this page (bisa nonaktif sesuai kondisi)
- Clear selection (bisa nonaktif sesuai kondisi)
- Create <chosen.length> task(s) (submit form; bisa nonaktif sesuai kondisi)
- Previous (bisa nonaktif sesuai kondisi)
- Next (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Analytics → /transactions/analytics; Task Hub → /transactions/tasks; Open task → /transactions/tasks?task=; Active follow-up → /transactions/tasks?task=; Reconcile → /transactions/bank-cash/reconciliation; Source → /transactions/workbench?; Evidence → /transactions/evidence?; Task → /transactions/tasks? / &kind=
Isian/filter: date; input:Name this filter…; input; checkbox; checkbox:Select; textarea:Describe what the assigned PIC should review or resolve.; label:Without active suggested follow-up; select; input:Search...; label:⟨label⟩ ⟨children⟩

### `/transactions/analytics` — Transaction Analytics
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Transaction Analytics; Document volume & activity; Current lifecycle by module; Module performance; Posted document values; Backlog aging; Evidence coverage; Bank feed · company-wide; Task workload; Connected workflow registers; Month-end monitoring · company-wide; Transaction and work drilldown
Komponen (3): ZafebSelect, OperationsUI, SimpleKpiCard
Tombol/aksi (20):
- Refresh data (bisa nonaktif sesuai kondisi)
- Export management pack (bisa nonaktif sesuai kondisi)
- Apply filters (submit form; bisa nonaktif sesuai kondisi)
- Month to date
- Previous month
- Last 90 days
- [label dari data: t.name]
- [label dari data: x.total]
- [label dari data: x.ages[a]]
- [label dari data: x[k]]
- Apply drill filters (submit form)
- Export filtered CSV (bisa nonaktif sesuai kondisi)
- Compare selected companies ( <companies.length> ) (bisa nonaktif sesuai kondisi)
- Switch company
- Capture management observation (submit form; bisa nonaktif sesuai kondisi)
- Compare
- XLSX (bisa nonaktif sesuai kondisi)
- Previous (bisa nonaktif sesuai kondisi)
- Next (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
Link ke halaman lain: Daily Action Center → /transactions/action-center; Financial Analytics → /financial-analytics; Evidence Center → /transactions/evidence?month=; Reconcile → /transactions/bank-cash/reconciliation; Task Hub → /transactions/tasks; Closing → /transactions/intelligence?month=; Tax → /transactions/tax-tracking?month=; Open task → /transactions/tasks?task=; Source → /transactions/workbench?; Evidence → /transactions/evidence?; Task → /transactions/tasks? / &kind=
Isian/filter: date; input; checkbox; textarea; label:⟨c.name⟩; select; input:Search...; label:⟨label⟩ ⟨children⟩

### `/transactions/bank-cash` — /transactions/bank-cash
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).

### `/transactions/bank-cash/cash-payment` — Vendor Bills (from Purchase)
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Vendor Bills (from Purchase); Cash & Bank; Select target account
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Cash & Bank Transaction; Payables; Receivables; Reconciliation; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All statuses; Unpaid; Partially Paid; Overdue; On Hold; Paid; Auto; Area; Line; Column; Candle; OHLC Bar; 1,234,567.89; 1.234.567,89; Day / Month; Month / Day; Money in; Money out
Komponen (15): ZafebSelect, CashBankTabs, RekonInfoCells, CashReceiptTrendChart, salesStyleKit, useStatementUpload, StatusBadge, SalesChartCrosshair, SalesCandleLayer, InteractiveDonutChart, SimpleKpiCard, StatementReviewModal, BankFeedContext, ConfidenceBadge, sourceUi
Tombol/aksi (21):
- Retry
- Reset (bisa nonaktif sesuai kondisi)
- Export CSV (bisa nonaktif sesuai kondisi)
- Record Payment (→ /transactions/bank-cash/new?)
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Reading... / Upload File (bisa nonaktif sesuai kondisi)
- Add Cash/Bank Transaction (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down]
- [label dari data: o.label]
- Skip / Cancel
- Upload (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Cancel (bisa nonaktif sesuai kondisi)
- import / Importing… (bisa nonaktif sesuai kondisi)
- reread / Re-reading… / Re-read with these settings (bisa nonaktif sesuai kondisi)
- all / All lines / Not verified (…)
- Select... (bisa nonaktif sesuai kondisi)
- [label dari data: heading]
- Close (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Add Cash/Bank Transaction → /transactions/bank-cash/new?from=…
Isian/filter: input:Search purchase no., invoice, vendor...; label:Rows per page 10 25 50; select; input:Search...; input:Cari...; file; checkbox; label:⟨labelSimpan⟩; label:Rows per page

### `/transactions/bank-cash/cash-receipt` — Customer Invoices (from Sales)
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Customer Invoices (from Sales); Cash & Bank; Select target account
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Cash & Bank Transaction; Payables; Receivables; Reconciliation; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All statuses; Unpaid; Partially Paid; Paid; Overdue; Auto; Area; Line; Column; Candle; OHLC Bar; 1,234,567.89; 1.234.567,89; Day / Month; Month / Day; Money in; Money out
Komponen (15): ZafebSelect, CashBankTabs, RekonInfoCells, CashReceiptTrendChart, salesStyleKit, useStatementUpload, StatusBadge, SalesChartCrosshair, SalesCandleLayer, InteractiveDonutChart, SimpleKpiCard, StatementReviewModal, BankFeedContext, ConfidenceBadge, sourceUi
Tombol/aksi (21):
- Retry
- Reset (bisa nonaktif sesuai kondisi)
- Export CSV (bisa nonaktif sesuai kondisi)
- Record Receipt (→ /transactions/bank-cash/new?)
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Reading... / Upload File (bisa nonaktif sesuai kondisi)
- Add Cash/Bank Transaction (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down]
- [label dari data: o.label]
- Skip / Cancel
- Upload (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Cancel (bisa nonaktif sesuai kondisi)
- import / Importing… (bisa nonaktif sesuai kondisi)
- reread / Re-reading… / Re-read with these settings (bisa nonaktif sesuai kondisi)
- all / All lines / Not verified (…)
- Select... (bisa nonaktif sesuai kondisi)
- [label dari data: heading]
- Close (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Add Cash/Bank Transaction → /transactions/bank-cash/new?from=…
Isian/filter: input:Search invoice no., customer, description...; label:Rows per page 10 25 50; select; input:Search...; input:Cari...; file; checkbox; label:⟨labelSimpan⟩; label:Rows per page

### `/transactions/bank-cash/exceptions` — Cash & Bank
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Cash & Bank; Exception List; Detail Exception; Select target account
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Cash & Bank Transaction; Payables; Receivables; Reconciliation; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All Severity; High; Medium; Low; All Exception Types; All Sources; Classification; All Counterparties; All Assigned; Unassigned; Assigned to Me; 1,234,567.89; 1.234.567,89; Day / Month; Month / Day; Money in; Money out
Komponen (10): CashBankTabs, CashBankExceptions, useStatementUpload, ZafebSelect, FilterSelect, sourceUi, StatementReviewModal, BankFeedContext, SimpleKpiCard, ConfidenceBadge
Tombol/aksi (30):
- Reading... / Upload File (bisa nonaktif sesuai kondisi)
- Add Cash/Bank Transaction (bisa nonaktif sesuai kondisi)
- Retry
- Reset
- All dates
- Apply
- View Detail
- Edit
- Mark Resolved (bisa nonaktif sesuai kondisi)
- [ikon X]
- Cancel
- Saving... / Save (bisa nonaktif sesuai kondisi)
- Source Data / AI Suggestion / History
- View Original File ↗
- Accept Suggestion
- Resolve
- Skip / Cancel
- Upload (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- Select... (bisa nonaktif sesuai kondisi)
- [label dari data: heading]
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Close (bisa nonaktif sesuai kondisi)
- import / Importing… (bisa nonaktif sesuai kondisi)
- reread / Re-reading… / Re-read with these settings (bisa nonaktif sesuai kondisi)
- all / All lines / Not verified (…)
- [label dari data: isi]
Link ke halaman lain: Add Cash/Bank Transaction → /transactions/bank-cash/new?from=…
Isian/filter: date; text:Search ID, counterparty, or issue...; checkbox; input; label:From; label:To; label:Exception Type; label:Assign to me; label:Status; file; select; input:Search...; label:Rows per page; label:⟨labelSimpan⟩

### `/transactions/bank-cash/journal-preview` — Cash & Bank
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Cash & Bank; Journal Preview · Draft; Select target account
Tab di halaman (termasuk tab di panel detail): All; Overview; Source Data; Cash & Bank Transaction; Payables; Receivables; Reconciliation; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Date; Cash / bank account; Party; Category; Reference; Description; Source Data line; Created by; Approved by; 1,234,567.89; 1.234.567,89; Day / Month; Month / Day; Money in; Money out
Komponen (16): CashBankJournalPreview, SimpleKpiCard, SalesLoading, PreviewLayout, CashBankTabs, CashBankTransactionModal, sourceUi, useStatementUpload, JournalVoucherField, ZafebSelect, DimensionFields, TransactionFormLayout, arapUi, StatementReviewModal, BankFeedContext, ConfidenceBadge
Pembatasan hak akses di halaman ini: level 4+ (LEVEL_POST): posting ke buku besar, membatalkan/membalik (reverse) dokumen yang sudah posted
Tombol/aksi (41):
- approve / Approving... / Approve filtered ( <bisaDiapprove.length> ) (bisa nonaktif sesuai kondisi)
- post / Posting... / Post filtered ( <bisaDipost.length> ) (bisa nonaktif sesuai kondisi)
- Clear search and filters / show queue
- [label dari data: tab.label, tab.count]
- Approve <pilihanDraft.length> (bisa nonaktif sesuai kondisi)
- Post <pilihanApproved.length> (bisa nonaktif sesuai kondisi)
- Clear selection
- Edit (bisa nonaktif sesuai kondisi)
- Return to Draft (bisa nonaktif sesuai kondisi)
- Delete (bisa nonaktif sesuai kondisi)
- Approve (bisa nonaktif sesuai kondisi)
- Post to Ledger (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- [label dari data: header]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- Reading... / Upload File (bisa nonaktif sesuai kondisi)
- Add Cash/Bank Transaction (bisa nonaktif sesuai kondisi)
- receipt / Cash Receipt (money in) / Cash Payment (money out) (bisa nonaktif sesuai kondisi)
- Delete line
- Add invoice
- Add account (e.g. bank charges)
- Cancel (bisa nonaktif sesuai kondisi)
- Validating… / Journal Preview (bisa nonaktif sesuai kondisi)
- Saving… / Save changes / Save Draft (bisa nonaktif sesuai kondisi)
- Close preview
- Back to form
- Select... (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- [label dari data: heading]
- [label dari data: p]
- Close (bisa nonaktif sesuai kondisi)
- Skip / Cancel
- Upload (bisa nonaktif sesuai kondisi)
- [label dari data: back]
- [label dari data: label]
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
- import / Importing… (bisa nonaktif sesuai kondisi)
- reread / Re-reading… / Re-read with these settings (bisa nonaktif sesuai kondisi)
- all / All lines / Not verified (…)
Link ke halaman lain: Add Cash/Bank Transaction → /transactions/bank-cash/new?from=…; Open Evidence & Audit (new tab) → /transactions/evidence; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: text:Search no., party, or invoice...; checkbox:Select …; date; input:Select or type…; input:Taken from the invoice if left empty; input; input:Search account (no. or name)…; text:e.g. 10.000.000; input:Line description (optional); label:Date; label:Cash / bank account; label:Category; label:Party (customer / vendor / other); label:Reference (voucher / slip no.); label:Description; input:Search...; label:Rows per page; file; text:AUTO; label:Journal No.; select; label:⟨DIMENSION_LABEL[k]⟩; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; checkbox; label:⟨labelSimpan⟩

### `/transactions/bank-cash/new` — Journal Preview · Draft
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Journal Preview · Draft
Komponen (7): TransactionFormLayout, CashBankTransactionModal, JournalVoucherField, ZafebSelect, DimensionFields, arapUi, PreviewLayout
Tombol/aksi (17):
- [label dari data: back]
- receipt / Cash Receipt (money in) / Cash Payment (money out) (bisa nonaktif sesuai kondisi)
- Delete line
- Add invoice
- Add account (e.g. bank charges)
- Cancel (bisa nonaktif sesuai kondisi)
- Validating… / Journal Preview (bisa nonaktif sesuai kondisi)
- Saving… / Save changes / Save Draft (bisa nonaktif sesuai kondisi)
- Close preview
- Back to form
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: header]
Link ke halaman lain: Open Evidence & Audit (new tab) → /transactions/evidence; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: date; input:Select or type…; input:Taken from the invoice if left empty; input; input:Search account (no. or name)…; text:e.g. 10.000.000; input:Line description (optional); label:Date; label:Cash / bank account; label:Category; label:Party (customer / vendor / other); label:Reference (voucher / slip no.); label:Description; text:AUTO; label:Journal No.; select; input:Search...; label:⟨DIMENSION_LABEL[k]⟩; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason

### `/transactions/bank-cash/overview` — Pipeline
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Pipeline; Monthly Cash Flow; Balance per Account; Cash & Bank; Select target account
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Cash & Bank Transaction; Payables; Receivables; Reconciliation; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): 1,234,567.89; 1.234.567,89; Day / Month; Month / Day; Money in; Money out
Komponen (8): ZafebSelect, CashBankTabs, SimpleKpiCard, useStatementUpload, StatementReviewModal, BankFeedContext, ConfidenceBadge, sourceUi
Tombol/aksi (17):
- Retry
- Reading... / Upload File (bisa nonaktif sesuai kondisi)
- Add Cash/Bank Transaction (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Skip / Cancel
- Upload (bisa nonaktif sesuai kondisi)
- Cancel (bisa nonaktif sesuai kondisi)
- import / Importing… (bisa nonaktif sesuai kondisi)
- reread / Re-reading… / Re-read with these settings (bisa nonaktif sesuai kondisi)
- all / All lines / Not verified (…)
- Select... (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- [label dari data: heading]
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Close (bisa nonaktif sesuai kondisi)
Link ke halaman lain: ⟨unmatched⟩ Source Data lines are unmatched — click to open Reconciliation. → /transactions/bank-cash/reconciliation; Add Cash/Bank Transaction → /transactions/bank-cash/new?from=…
Isian/filter: select; input:Search...; file; checkbox; label:⟨labelSimpan⟩; label:Rows per page

### `/transactions/bank-cash/posted` — Cash & Bank
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Cash & Bank; Select target account
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Cash & Bank Transaction; Payables; Receivables; Reconciliation; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All Directions; All Periods; All Accounts; Type; Invoice Type; Counter Account; Source; Bank Line Description; Bank Line Ref; 1,234,567.89; 1.234.567,89; Day / Month; Month / Day; Money in; Money out
Komponen (8): CashBankTabs, sourceUi, useStatementUpload, SimpleKpiCard, ZafebSelect, StatementReviewModal, BankFeedContext, ConfidenceBadge
Pembatasan hak akses di halaman ini: level 4+ (LEVEL_BALIK_JURNAL): membalik jurnal yang sudah diposting (Cash & Bank)
Tombol/aksi (22):
- Retry
- Reset
- Export CSV (bisa nonaktif sesuai kondisi)
- Close / Detail
- Reverse Journal
- Cancel (bisa nonaktif sesuai kondisi)
- Reversing... / Reverse Journal (bisa nonaktif sesuai kondisi)
- Reading... / Upload File (bisa nonaktif sesuai kondisi)
- Add Cash/Bank Transaction (bisa nonaktif sesuai kondisi)
- Select... (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- [label dari data: heading]
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Close (bisa nonaktif sesuai kondisi)
- Skip / Cancel
- Upload (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- import / Importing… (bisa nonaktif sesuai kondisi)
- reread / Re-reading… / Re-read with these settings (bisa nonaktif sesuai kondisi)
- all / All lines / Not verified (…)
Link ke halaman lain: Add Cash/Bank Transaction → /transactions/bank-cash/new?from=…
Isian/filter: checkbox; text:Search journal no., counterparty, invoice, or account...; textarea:E.g. matched to the wrong invoice, should be another one; date; label:Show reversed ( ⟨jumlahDibalik⟩ ); label:Reversal reason *; label:Reversal journal date; input:Search...; label:Rows per page; file; select; label:⟨labelSimpan⟩

### `/transactions/bank-cash/reconciliation` — Reconciled History
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Reconciled History; Cash & Bank; Select target account
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Cash & Bank Transaction; Payables; Receivables; Reconciliation; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Debit; Credit; Any keyword is enough; All keywords must appear; 1,234,567.89; 1.234.567,89; Day / Month; Month / Day; Money in; Money out
Komponen (14): ZafebSelect, CashBankTabs, NonInvoiceForm, BookMatchPanel, AutoRulesPanel, sourceUi, salesStyleKit, BankFeedContext, SimpleKpiCard, useStatementUpload, DimensionFields, InteractiveDonutChart, StatementReviewModal, ConfidenceBadge
Tombol/aksi (50):
- Collapse / Expand
- Edit settings
- Cancel (bisa nonaktif sesuai kondisi)
- Saving… / Save (bisa nonaktif sesuai kondisi)
- Retry
- unreconciled / Unreconciled (…) / Reconciled (…)
- Applying… / Apply adjustments (…) (bisa nonaktif sesuai kondisi)
- Matching… / Auto-match (bisa nonaktif sesuai kondisi)
- Ignoring… / Ignore selected (…) (bisa nonaktif sesuai kondisi)
- Rule from first selected (bisa nonaktif sesuai kondisi)
- Clear
- Match (bisa nonaktif sesuai kondisi)
- Pair (bisa nonaktif sesuai kondisi)
- Transfer (bisa nonaktif sesuai kondisi)
- Match + adjustment (bisa nonaktif sesuai kondisi)
- Rule (bisa nonaktif sesuai kondisi)
- Ignore (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Export CSV (bisa nonaktif sesuai kondisi)
- Already posted — reverse the transaction from the Posted tab / Remove match (bisa nonaktif sesuai kondisi)
- Reading... / Upload File (bisa nonaktif sesuai kondisi)
- Add Cash/Bank Transaction (bisa nonaktif sesuai kondisi)
- Close
- Delete line
- Add line (e.g. tax)
- Saving… / Create DRAFT journal (bisa nonaktif sesuai kondisi)
- Match an existing transaction loading… / … with the same amount · … open
- Reconcile (bisa nonaktif sesuai kondisi)
- Rule from selected line / New rule
- Hide / Manage
- <saran.length> suggested rule found from lines you recorded by hand — review
- Edit first
- Create rule
- Disable / Enable
- Edit rule
- Delete rule
- Saving… / Save rule (bisa nonaktif sesuai kondisi)
- Select... (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- [label dari data: heading]
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down]
- [label dari data: isi]
- Skip / Cancel
- Upload (bisa nonaktif sesuai kondisi)
- import / Importing… (bisa nonaktif sesuai kondisi)
- reread / Re-reading… / Re-read with these settings (bisa nonaktif sesuai kondisi)
- all / All lines / Not verified (…)
Link ke halaman lain: Settings › Account Mapping → /settings/account-mapping; Add Cash/Bank Transaction → /transactions/bank-cash/new?from=…
Isian/filter: checkbox; input; input:Search description, amount or date…; checkbox:Select line; input:Search invoice no., party, date or amount…; input:Search date, description, invoice, journal or amount…; label:Enable adjustments; label:Limit per match (Rp); label:⟨x.label⟩ ⟨x.kosong⟩; label:Bank account; label:… selected / Select all… (…); label:Settle differences up to with an adjustment; label:Category Auto (bank fee / rounding); label:Show paid invoices; select; input:Search...; input:Search account (no. or name)…; number; input:Search number, party, description, amount…; input:invoice / PT Sinar Jaya payments / transfer / BCA → BRI 642303 /; input:transfer / bri 642303; pemindahbukuan / biaya adm; adm fee; input:invoice / sinar jaya / transfer / e.g. bca; input:TRX-; INV/2026; input:reversal; koreksi; input:2.500; 6.500; input:account / Only used if no exact amounts / No limit; input:No minimum; input:Applies to exact amounts; input:e.g. 5.000 — closed by adjustment; label:⟨judul⟩ ⟨petunjuk⟩

### `/transactions/bank-cash/source-data` — Cash & Bank
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Cash & Bank; Select target account
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Cash & Bank Transaction; Payables; Receivables; Reconciliation; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All accounts; 1,234,567.89; 1.234.567,89; Day / Month; Month / Day; Money in; Money out
Komponen (11): BankMappings, CashBankTabs, ConfidenceBadge, ExtractionTemplates, ReviewLineModal, sourceUi, BankFeedContext, useStatementUpload, SimpleKpiCard, ZafebSelect, StatementReviewModal
Tombol/aksi (35):
- Delete file (posted records are kept)
- Review this line (needed before auto-match) / Correct this line (bisa nonaktif sesuai kondisi)
- Ignore (not a transaction to be recorded) (bisa nonaktif sesuai kondisi)
- Restore to Unmatched (bisa nonaktif sesuai kondisi)
- Delete line (bisa nonaktif sesuai kondisi)
- Retry
- all / All / review / Needs review (…)
- Reset
- Export CSV (bisa nonaktif sesuai kondisi)
- Clear (bisa nonaktif sesuai kondisi)
- Ignoring… / Ignore selected (…) (bisa nonaktif sesuai kondisi)
- Cancel (bisa nonaktif sesuai kondisi)
- Saving... / Save (bisa nonaktif sesuai kondisi)
- Add
- Collapse / Expand
- Edit (bisa nonaktif sesuai kondisi)
- Delete mapping (bisa nonaktif sesuai kondisi)
- Reading... / Upload File (bisa nonaktif sesuai kondisi)
- Add Cash/Bank Transaction (bisa nonaktif sesuai kondisi)
- Rename (bisa nonaktif sesuai kondisi)
- Delete template (bisa nonaktif sesuai kondisi)
- Saving… / Save & mark reviewed (bisa nonaktif sesuai kondisi)
- Select... (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- [label dari data: heading]
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Close (bisa nonaktif sesuai kondisi)
- Skip / Cancel
- Upload (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- import / Importing… (bisa nonaktif sesuai kondisi)
- reread / Re-reading… / Re-read with these settings (bisa nonaktif sesuai kondisi)
- all / All lines / Not verified (…)
Link ke halaman lain: Open Workbench → /transactions/workbench; ⟨m.transaction.tx_number⟩ → /transactions/bank-cash/journal-preview; Add Cash/Bank Transaction → /transactions/bank-cash/new?from=…
Isian/filter: input:Search description…; date:From date; date:To date; checkbox:Select all unmatched lines on this page; checkbox:Select line …; input:e.g. BCA, Mandiri, Kas Kasir; input:Printed on the statement; input:e.g. LAPORAN KAS KASIR; input; checkbox; label:Bank / source name; label:Target account (COA); label:Account number; label:Title keyword; label:Extraction template (optional); label:Notes; label:Active; date; textarea; label:Date; label:Balance after (optional); label:Description; label:Money in; label:Money out; input:Search...; label:Rows per page; file; select; label:⟨labelSimpan⟩

### `/transactions/bank-cash/transactions` — Cash & Bank Transaction List
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Cash & Bank Transaction List; Cash & Bank; Journal Preview · Draft; Select target account
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Cash & Bank Transaction; Payables; Receivables; Reconciliation; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): 1,234,567.89; 1.234.567,89; Day / Month; Month / Day; Money in; Money out
Komponen (15): JournalVoucherValue, ZafebSelect, PreviewLayout, CashBankTabs, CashBankTransactionModal, SimpleKpiCard, useStatementUpload, JournalVoucherField, DimensionFields, TransactionFormLayout, arapUi, StatementReviewModal, BankFeedContext, ConfidenceBadge, sourceUi
Tombol/aksi (38):
- Refresh
- Export CSV (bisa nonaktif sesuai kondisi)
- Reset
- Date
- [label dari data: t.tx_number]
- View
- Edit
- Previous (bisa nonaktif sesuai kondisi)
- Next (bisa nonaktif sesuai kondisi)
- Close
- [label dari data: header]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- Reading... / Upload File (bisa nonaktif sesuai kondisi)
- Add Cash/Bank Transaction (bisa nonaktif sesuai kondisi)
- receipt / Cash Receipt (money in) / Cash Payment (money out) (bisa nonaktif sesuai kondisi)
- Delete line
- Add invoice
- Add account (e.g. bank charges)
- Cancel (bisa nonaktif sesuai kondisi)
- Validating… / Journal Preview (bisa nonaktif sesuai kondisi)
- Saving… / Save changes / Save Draft (bisa nonaktif sesuai kondisi)
- Close preview
- Back to form
- [label dari data: isi]
- Skip / Cancel
- Upload (bisa nonaktif sesuai kondisi)
- [label dari data: back]
- [label dari data: label]
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
- import / Importing… (bisa nonaktif sesuai kondisi)
- reread / Re-reading… / Re-read with these settings (bisa nonaktif sesuai kondisi)
- all / All lines / Not verified (…)
- Select... (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- [label dari data: heading]
- [label dari data: p]
Link ke halaman lain: Review → /transactions/bank-cash/journal-preview?tx=; Add Cash/Bank Transaction → /transactions/bank-cash/new?from=…; Open Evidence & Audit (new tab) → /transactions/evidence; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: input:Search no., party, invoice or reference; label:Rows per page; select; input:Search...; date; input:Select or type…; input:Taken from the invoice if left empty; input; input:Search account (no. or name)…; text:e.g. 10.000.000; input:Line description (optional); label:Date; label:Cash / bank account; label:Category; label:Party (customer / vendor / other); label:Reference (voucher / slip no.); label:Description; file; text:AUTO; label:Journal No.; label:⟨DIMENSION_LABEL[k]⟩; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; checkbox; label:⟨labelSimpan⟩

### `/transactions/evidence` — Evidence & Audit Center
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Evidence & Audit Center; Required evidence by module; Archived evidence with unavailable source; Transaction evidence dossier; Register supporting evidence; Registered documents
Komponen (2): ZafebSelect, SimpleKpiCard
Tombol/aksi (23):
- Refresh (bisa nonaktif sesuai kondisi)
- [label dari data: v] (bisa nonaktif sesuai kondisi)
- Apply filters (bisa nonaktif sesuai kondisi)
- CSV (bisa nonaktif sesuai kondisi)
- pending files
- ready for my independent review
- [label dari data: r.number] (bisa nonaktif sesuai kondisi)
- Open (bisa nonaktif sesuai kondisi)
- [ikon Chevron Left] (bisa nonaktif sesuai kondisi)
- [ikon Chevron Right] (bisa nonaktif sesuai kondisi)
- [label dari data: modules[m]] (bisa nonaktif sesuai kondisi)
- Save policy (bisa nonaktif sesuai kondisi)
- Show policy history (latest 100) (bisa nonaktif sesuai kondisi)
- View archive (bisa nonaktif sesuai kondisi)
- Close evidence dossier (bisa nonaktif sesuai kondisi)
- Audit ZIP (bisa nonaktif sesuai kondisi)
- Register file (bisa nonaktif sesuai kondisi)
- Capture copy (bisa nonaktif sesuai kondisi)
- [label dari data: n.filename] (bisa nonaktif sesuai kondisi)
- Download (bisa nonaktif sesuai kondisi)
- Confirm <review.action> (bisa nonaktif sesuai kondisi)
- Cancel (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
Link ke halaman lain: Workbench → /transactions/workbench; Assign evidence follow-up → /transactions/tasks? / evidence; Open batch and original file → /transactions/import-center?batch=
Isian/filter: date; input:Number, party or reference; checkbox; input:Reason for changing coverage policy; input:Invoice no., contract, calculation reference; file; textarea:Reason / reference to supporting evidence; label:From; label:To; label:Include undated; label:⟨categories[c]⟩; label:Category; label:Evidence description; label:New category (returns to pending review); select; input:Search...

### `/transactions/import-center` — Import Center
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Import Center; Files the app can read
Tab di halaman (termasuk tab di panel detail): New Import; Import History
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All Pages; All Statuses
Komponen (14): JeTablePagination, moduleUi, importUi, UploadStep, CheckStep, ZafebSelect, arapUi, SimpleKpiCard, FilterSelect, arapSalesUi, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Tombol/aksi (51):
- Refresh
- [label dari data: h.filename] (bisa nonaktif sesuai kondisi)
- staged / Continue / Open (bisa nonaktif sesuai kondisi)
- Excel Template (bisa nonaktif sesuai kondisi)
- Upload File (bisa nonaktif sesuai kondisi)
- [label dari data: t.label]
- Close message
- Check Again (bisa nonaktif sesuai kondisi)
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Cancel
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- Choose file (bisa nonaktif sesuai kondisi)
- Columns / Preview (bisa nonaktif sesuai kondisi)
- Hide unused columns / Add another column (…)
- Choose another file (bisa nonaktif sesuai kondisi)
- Hide matches / Review matches
- Check again (bisa nonaktif sesuai kondisi)
- Show
- Show fewer / Show all … problems
- Show all / Show documents
- Rows and sheets that were skipped
- Reset (bisa nonaktif sesuai kondisi)
- Show it / them
- No number
- Close (bisa nonaktif sesuai kondisi)
- Cancel import (bisa nonaktif sesuai kondisi)
- Create … / Create drafts (bisa nonaktif sesuai kondisi)
- Back (bisa nonaktif sesuai kondisi)
- Show them first (bisa nonaktif sesuai kondisi)
- Keep it (bisa nonaktif sesuai kondisi)
- [label dari data: children]
- [label dari data: label]
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Assign Review → bank-feed / review; Chart of Accounts → /coa; bank-feed / Open Source Data / Open draft → bank-feed; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: file:Financial file; label:Rows per page; date; textarea; label:⟨label⟩ ⟨children⟩; text; date / text:Type the value; date:From date; date:To date; checkbox; label:Not in this file Same value for every row; checkbox:Include all listed documents; checkbox:Include …; input:For example: wrong month; label:Reason; select; input:Search...; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; input; label:⟨cfg.party⟩ name Save; label:Due date Save; radio; file; input:… name for …; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date

### `/transactions/integrity` — Accounting integrity
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Accounting integrity; Posted activity by source · IDR; Findings; Request a credit note, debit note or return; Correction register; CSV preflight
Komponen (2): ZafebSelect, SimpleKpiCard
Tombol/aksi (9):
- [label dari data: l]
- Checking… / Run posted-ledger check (bisa nonaktif sesuai kondisi)
- Find source (bisa nonaktif sesuai kondisi)
- Submit correction request (bisa nonaktif sesuai kondisi)
- Refresh
- Confirm (bisa nonaktif sesuai kondisi)
- Cancel
- Template
- [label dari data: isi]
Link ke halaman lain: General Ledger → /reports/general-ledger; Trial Balance → /financial-statements/trial-balance; Open Workbench → /transactions/workbench; Open settlements → /transactions/settlement
Isian/filter: month; input:Search posted document; date:Correction date; number:Proposed IDR amount; textarea:Reason, source evidence and tax treatment to review; textarea:Review note; input:Actual correction document / journal reference; file; checkbox; label:Through month (year-to-date); label:Choose CSV; label:Show issues only; select; input:Search...

### `/transactions/intelligence` — Smart Review & Closing
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Smart Review & Closing; Prioritized exceptions; Review action; Bank statement closing vs GL; Official ledger activity — reporting month through cutoff; Manual closing checklist; Preserve closing evidence; Saved snapshots; Append-only human review history
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Exception queue; Reconciliation; Closing pack; Review history
Komponen (2): ZafebSelect, SimpleKpiCard
Tombol/aksi (17):
- Run live scan (bisa nonaktif sesuai kondisi)
- Dismiss
- Return to live scan
- [label dari data: t.label]
- [label dari data: f.severity, f.title, f.detail]
- Previous (bisa nonaktif sesuai kondisi)
- Next (bisa nonaktif sesuai kondisi)
- Close
- Save review decision (bisa nonaktif sesuai kondisi)
- View decision history
- Update check
- Save check (bisa nonaktif sesuai kondisi)
- Cancel
- Save evidence snapshot (bisa nonaktif sesuai kondisi)
- View saved evidence (bisa nonaktif sesuai kondisi)
- All findings
- [label dari data: isi]
Link ke halaman lain: [ikon ArrowRight] → /transactions/workbench?; Task follow-up → /transactions/tasks? / review; Smart review → /transactions/smart-automation?; Open bank reconciliation → /transactions/bank-cash/reconciliation; Open settlement reconciliation → /transactions/settlement; Open settlement → /transactions/settlement; Open corrections → /transactions/integrity; Excel closing pack → &format=xlsx; Open Settlement → /transactions/settlement; Open Bank Reconciliation → /transactions/bank-cash/reconciliation; Open Integrity checks → /transactions/integrity; Management analytics → /transactions/analytics?month=; Tax period review → /transactions/tax-tracking?month=; Intercompany reconciliation → /transactions/intercompany?month=; Review supporting evidence → /transactions/evidence?month=; Assign transaction follow-up → /transactions/tasks?month=; Manage actual period lock → /transactions/journal-entry/controls; CSV → +path(; Excel → +path( / +s.id+
Isian/filter: month:Reporting month; input:Rule, reference, party; textarea:Evidence checked, reason or next action; checkbox; textarea:Reference / workpaper / review note; textarea:Reviewer note / closing workpaper reference; label:Severity; label:Review state; label:Source module All sources; label:Search; label:Mark reviewed; select; input:Search...

### `/transactions/intercompany` — Intercompany Reconciliation
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Intercompany Reconciliation; Suggested reciprocal pairs; Reconciliation register; Review history
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Net movement difference
Komponen (3): ZafebSelect, OperationsUI, SimpleKpiCard
Tombol/aksi (12):
- Compare posted movements (submit form; bisa nonaktif sesuai kondisi)
- Export movements CSV (bisa nonaktif sesuai kondisi)
- Review pair (bisa nonaktif sesuai kondisi)
- Propose for independent review (submit form; bisa nonaktif sesuai kondisi)
- Cancel selection
- Open review
- Confirm independent reconciliation (bisa nonaktif sesuai kondisi)
- Reject proposal (bisa nonaktif sesuai kondisi)
- Cancel pair / release reservation (bisa nonaktif sesuai kondisi)
- Previous (bisa nonaktif sesuai kondisi)
- Next (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
Link ke halaman lain: Open Task Hub → /transactions/tasks; Source → /transactions/workbench?; Evidence → /transactions/evidence?; Task → /transactions/tasks? / &kind=
Isian/filter: number; date; checkbox; textarea; label:Show unreserved account movements only; select; input:Search...; label:⟨label⟩ ⟨children⟩

### `/transactions/journal-entry` — Journal Entry
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Journal Entry; Recent Activity; Journal Entry Volume; Finished with notes / Please check these first
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; JE Transaction; Journal Preview; Exceptions; Posted; Automation & Controls
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All Activities; Auto; Area; Line; Column; Candle; OHLC Bar; All Entries
Komponen (20): JournalEntryTabs, JournalEntryOverview, JeUploadContext, SheetChoiceDialog, ZafebSelect, InteractiveDonutChart, SalesLoading, SimpleKpiCard, JeProgress, JeNotice, JeTrendCard, jeOverviewUi, JournalItemDialogs, arapSalesUi, JeBulkDialog, SalesChartCrosshair, SalesCandleLayer, JournalDocDrawer, RegisterCheckCard, ControlCard
Tombol/aksi (37):
- Mengunggah / Mengunggah... (bisa nonaktif sesuai kondisi)
- Add Journal Entry (bisa nonaktif sesuai kondisi)
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Uploading… / Choose file (bisa nonaktif sesuai kondisi)
- Read sheet / sheets (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Create journals (bisa nonaktif sesuai kondisi)
- Uploading… / Upload a file (bisa nonaktif sesuai kondisi)
- Approve
- Post to ledger
- Retry
- Reset
- [ikon Chevron Down]
- [label dari data: o.label]
- Close
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- [label dari data: label]
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- Stop here
- Post anyway
- post / Post / Approve and post / Approve (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Add Journal Entry → /transactions/journal-entry/new?from=…; View All Exceptions → → /transactions/journal-entry/exceptions; Enter one manually → /transactions/journal-entry/new; Create journals → …/source-data; ⟨isi⟩ → …/transactions?status=…; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted; Settings, Company → /settings/company
Isian/filter: file; input:Search JE number, description, user...; label:Rows per page 10 25 50; checkbox; label:⟨s.sheet⟩ id-ID rows, debit , credit; select; input:Search...; radio; input:… name for …; input; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date; date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩; label:Month All months ( ); label:⟨cfg.party⟩ name Save; label:Due date Save

### `/transactions/journal-entry/controls` — Journal automation & controls
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Journal automation & controls; Monthly period lock; Recurring journal; Automation schedule; Control history; Required journal evidence; Approval & pre-post review
Komponen (2): ZafebSelect, JournalApprovalSetting
Tombol/aksi (7):
- Refresh (bisa nonaktif sesuai kondisi)
- Lock month (bisa nonaktif sesuai kondisi)
- Reopen month (bisa nonaktif sesuai kondisi)
- Create monthly schedule (bisa nonaktif sesuai kondisi)
- Pause / Resume (bisa nonaktif sesuai kondisi)
- Require evidence (bisa nonaktif sesuai kondisi)
- Disable rule (bisa nonaktif sesuai kondisi)
Isian/filter: month; input:e.g. VAT return filed; input:JE number or description; input:Monthly rent; date; label:Month; label:Reason; label:Reference journal Choose a posted journal; label:Schedule name; label:First occurrence; label:End date (inclusive); select; input:Search...; checkbox

### `/transactions/journal-entry/exceptions` — Check before posting
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Check before posting; Exception List; Journal Entry
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; JE Transaction; Journal Preview; Exceptions; Posted; Automation & Controls
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All (Exception Type); Marked as Exception; Rejected; Imbalanced; All (Source Type); All Types; Regular; Adjustment
Komponen (26): JournalVoucherValue, ZafebSelect, JeRiskReview, JeFixActions, JeDetailPanel, JournalEntryTabs, JeNotice, JeAdjBadge, SalesLoading, SimpleKpiCard, NewJournalEntryModal, JeEvidence, JeLinesTable, JeUploadContext, SheetChoiceDialog, JournalVoucherField, DimensionFields, TransactionFormLayout, arapUi, AccountNameAutocomplete, JeAmountInput, JournalItemDialogs, arapSalesUi, JournalDocDrawer, RegisterCheckCard, ControlCard
Pembatasan hak akses di halaman ini: level 3+ (JE_LEVEL_APPROVE): approve / reject / reopen / hapus jurnal (Journal Entry)
Tombol/aksi (58):
- [label dari data: current?.label]
- [label dari data: o.label]
- Checking… / Check now (bisa nonaktif sesuai kondisi)
- [label dari data: r.je_number]
- Reset
- Actions
- View & Fix
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Checking… / Run check (bisa nonaktif sesuai kondisi)
- Edit
- Reopen
- Reject
- Previous journal (bisa nonaktif sesuai kondisi)
- Next journal (bisa nonaktif sesuai kondisi)
- Close
- Try again
- Mengunggah / Mengunggah... (bisa nonaktif sesuai kondisi)
- Add Journal Entry (bisa nonaktif sesuai kondisi)
- Retry
- Saving… / Mark as Adjusting Entry / Remove Adjusting Mark (bisa nonaktif sesuai kondisi)
- Creating… / Create Reversal (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Continue it
- Discard
- Paste from Excel
- Hide / Show branch and project
- Add these rows (bisa nonaktif sesuai kondisi)
- Remove line … (bisa nonaktif sesuai kondisi)
- Save layout
- Share with company
- Remove favorite / Add favorite (bisa nonaktif sesuai kondisi)
- Fill it in
- Cancel
- Generating… / Print PDF (bisa nonaktif sesuai kondisi)
- Save and add another (bisa nonaktif sesuai kondisi)
- Saving… / Save Changes / Save Draft (bisa nonaktif sesuai kondisi)
- Uploading… / Attach file (bisa nonaktif sesuai kondisi)
- Uploading… / Choose file (bisa nonaktif sesuai kondisi)
- Read sheet / sheets (bisa nonaktif sesuai kondisi)
- [label dari data: back]
- [label dari data: label]
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Remove (bisa nonaktif sesuai kondisi)
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Add Journal Entry → /transactions/journal-entry/new?from=…; Enter one manually → /transactions/journal-entry/new; Open Evidence & Audit (new tab) → /transactions/evidence; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: text:Search JE number or description...; label:Rows per page 10 25 50; select; input:Search...; file; date; label:Adjustment category — No category —; label:Reversal date; input:What is this journal for?; input:Example: INV-2026-1847; checkbox; number:0; textarea:Rows copied from Excel; input:ar / Customer name / Vendor name; input:Description, line …; input:Template name; input:AUTO; input; textarea; label:Date; label:Description; label:Reference (optional); label:Template (optional); label:Category; label:Amount; label:JE Number; label:Period; label:Source Type; label:Notes; label:Let me continue this unsaved journal on another device

### `/transactions/journal-entry/new` — /transactions/journal-entry/new
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Komponen (8): TransactionFormLayout, NewJournalEntryModal, JournalVoucherField, ZafebSelect, DimensionFields, arapUi, AccountNameAutocomplete, JeAmountInput
Tombol/aksi (21):
- [label dari data: back]
- Continue it
- Discard
- Paste from Excel
- Hide / Show branch and project
- Add these rows (bisa nonaktif sesuai kondisi)
- Remove line … (bisa nonaktif sesuai kondisi)
- Save layout
- Share with company
- Remove favorite / Add favorite (bisa nonaktif sesuai kondisi)
- Fill it in
- Cancel
- Generating… / Print PDF (bisa nonaktif sesuai kondisi)
- Save and add another (bisa nonaktif sesuai kondisi)
- Saving… / Save Changes / Save Draft (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Reverse (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Open Evidence & Audit (new tab) → /transactions/evidence; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: date; input:What is this journal for?; input:Example: INV-2026-1847; checkbox; number:0; textarea:Rows copied from Excel; input:ar / Customer name / Vendor name; input:Description, line …; input:Template name; input:AUTO; input; textarea; label:Date; label:Description; label:Reference (optional); label:Template (optional); label:Category; label:Amount; label:JE Number; label:Period; label:Source Type; label:Notes; label:Let me continue this unsaved journal on another device; text:AUTO; label:Journal No.; select; input:Search...; label:⟨DIMENSION_LABEL[k]⟩; textarea:e.g. Recorded against the wrong customer; label:Rows per page:

### `/transactions/journal-entry/posted` — Posted Journal Entries
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Posted Journal Entries; Journal Entry
Tab di halaman (termasuk tab di panel detail): Posting Date; Journal No.; JE Number; Description; Source; Amount; Approved By; Overview; Source Data; JE Transaction; Journal Preview; Exceptions; Posted; Automation & Controls
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All Months; All Sources; All Types; Regular; Adjustment
Komponen (16): ZafebSelect, JeDetailPanel, JournalEntryTabs, JePostedKpiTile, JeAdjBadge, JePostedPanel, JeEvidence, JeLinesTable, JeUploadContext, SheetChoiceDialog, SimpleKpiCard, JournalItemDialogs, arapSalesUi, JournalDocDrawer, RegisterCheckCard, ControlCard
Pembatasan hak akses di halaman ini: level 3+ (JE_LEVEL_APPROVE): approve / reject / reopen / hapus jurnal (Journal Entry)
Tombol/aksi (48):
- [label dari data: current?.label]
- [label dari data: o.label]
- Export Excel
- Print List
- Export Selected ( <selectedRows.size> )
- Retry
- Reset
- [label dari data: col.label]
- View
- [ikon More Horizontal]
- View Detail
- Copy JE Number
- Download PDF
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Print (bisa nonaktif sesuai kondisi)
- Copy number
- Show Less / View All
- Previous journal (bisa nonaktif sesuai kondisi)
- Next journal (bisa nonaktif sesuai kondisi)
- Close
- Try again
- Mengunggah / Mengunggah... (bisa nonaktif sesuai kondisi)
- Add Journal Entry (bisa nonaktif sesuai kondisi)
- Saving… / Mark as Adjusting Entry / Remove Adjusting Mark (bisa nonaktif sesuai kondisi)
- Creating… / Create Reversal (bisa nonaktif sesuai kondisi)
- Uploading… / Attach file (bisa nonaktif sesuai kondisi)
- Uploading… / Choose file (bisa nonaktif sesuai kondisi)
- Read sheet / sheets (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- [label dari data: label]
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Add Journal Entry → /transactions/journal-entry/new?from=…; Enter one manually → /transactions/journal-entry/new; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: input:Search…; text:Search JE number, description, or source…; checkbox; label:Rows per page 5 10 25 50; select; input:Search...; file; date; label:Adjustment category — No category —; label:Reversal date; label:⟨s.sheet⟩ id-ID rows, debit , credit; radio; input:… name for …; input; label:⟨n⟩; label:Change this name Choose a name; label:to Choose a name; label:⟨cfg.party⟩ All without a due date; label:Days after the journal date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reason; label:⟨label⟩ ⟨children⟩; label:⟨cfg.party⟩ name Save; label:Due date Save

### `/transactions/journal-entry/preview` — Journal Entry
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Journal Entry; Finished with notes / Please check these first
Tab di halaman (termasuk tab di panel detail): All; Draft; Pending; Approved; Rejected; Exception; Overview; Source Data; JE Transaction; Journal Preview; Exceptions; Posted; Automation & Controls
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Source; Reference; Type; Created by; Approved by; Period; All Types; Regular; Adjustment
Komponen (26): JeEvidence, JeRiskReview, JeFixActions, JeProgress, JeUploadContext, JournalEntryTabs, PreviewLayout, JePagination, SalesLoading, JeNotice, JeAdjBadge, NewJournalEntryModal, JeBulkDialog, SheetChoiceDialog, ZafebSelect, JournalVoucherField, DimensionFields, TransactionFormLayout, arapUi, AccountNameAutocomplete, JeAmountInput, JournalItemDialogs, arapSalesUi, JournalDocDrawer, RegisterCheckCard, ControlCard
Pembatasan hak akses di halaman ini: level 3+ (JE_LEVEL_APPROVE): approve / reject / reopen / hapus jurnal (Journal Entry)
Tombol/aksi (65):
- Show all
- id-ID
- Adjusting <stats.adjusting>
- JE <e.jeNumber> <e.description>
- Previous journal (bisa nonaktif sesuai kondisi)
- Next journal (bisa nonaktif sesuai kondisi)
- Delete (bisa nonaktif sesuai kondisi)
- approve / Approving… / Approve (bisa nonaktif sesuai kondisi)
- post / Posting… / Post to ledger (bisa nonaktif sesuai kondisi)
- Uploading… / Attach file (bisa nonaktif sesuai kondisi)
- Checking… / Run check (bisa nonaktif sesuai kondisi)
- Edit
- Reopen
- Reject
- Create journals (bisa nonaktif sesuai kondisi)
- Uploading… / Upload a file (bisa nonaktif sesuai kondisi)
- Approve
- Post to ledger
- [label dari data: isi]
- Uploading… / Choose file (bisa nonaktif sesuai kondisi)
- Mengunggah / Mengunggah... (bisa nonaktif sesuai kondisi)
- Add Journal Entry (bisa nonaktif sesuai kondisi)
- [label dari data: header]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Retry
- Saving… / Mark as Adjusting Entry / Remove Adjusting Mark (bisa nonaktif sesuai kondisi)
- Creating… / Create Reversal (bisa nonaktif sesuai kondisi)
- Continue it
- Discard
- Paste from Excel
- Hide / Show branch and project
- Add these rows (bisa nonaktif sesuai kondisi)
- Remove line … (bisa nonaktif sesuai kondisi)
- Save layout
- Share with company
- Remove favorite / Add favorite (bisa nonaktif sesuai kondisi)
- Fill it in
- Cancel
- Generating… / Print PDF (bisa nonaktif sesuai kondisi)
- Save and add another (bisa nonaktif sesuai kondisi)
- Saving… / Save Changes / Save Draft (bisa nonaktif sesuai kondisi)
- Close (bisa nonaktif sesuai kondisi)
- Stop here
- Post anyway
- post / Post / Approve and post / Approve (bisa nonaktif sesuai kondisi)
- Read sheet / sheets (bisa nonaktif sesuai kondisi)
- [label dari data: back]
- [label dari data: label]
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Remove (bisa nonaktif sesuai kondisi)
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Create journals → …/source-data; ⟨isi⟩ → …/transactions?status=…; Enter one manually → /transactions/journal-entry/new; Add Journal Entry → /transactions/journal-entry/new?from=…; Settings, Company → /settings/company; Open Evidence & Audit (new tab) → /transactions/evidence; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: text:Search number or description; file; date; label:Adjustment category — No category —; label:Reversal date; input:What is this journal for?; input:Example: INV-2026-1847; checkbox; number:0; textarea:Rows copied from Excel; input:ar / Customer name / Vendor name; input:Description, line …; input:Template name; input:AUTO; input; textarea; label:Date; label:Description; label:Reference (optional); label:Template (optional); label:Category; label:Amount; label:JE Number; label:Period; label:Source Type; label:Notes; label:Let me continue this unsaved journal on another device; select; label:Month All months ( ); label:⟨s.sheet⟩ id-ID rows, debit , credit

### `/transactions/journal-entry/source-data` — Journal Source File List
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Journal Source File List; Journal Entry; Match Accounts to Chart of Accounts; Compare the two versions; Match Journal Lines to Fixed Assets; Import Journal; Mapping Rules; Checked against this file; Finished with notes / Please check these first
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; JE Transaction; Journal Preview; Exceptions; Posted; Automation & Controls
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Total JE Detected; Valid JE; Invalid JE
Komponen (25): ZafebSelect, JournalEntryTabs, NewJournalEntryModal, CoaMatchModal, VersionDecisionModal, AssetMatchModal, ImportJournalModal, MappingRulesModal, WorkbookCheckPanel, JeProgress, JeUploadContext, JeNotice, SheetChoiceDialog, JournalVoucherField, DimensionFields, TransactionFormLayout, arapUi, AccountNameAutocomplete, JeAmountInput, arapSalesUi, JeBulkDialog, JournalItemDialogs, JournalDocDrawer, RegisterCheckCard, ControlCard
Tombol/aksi (95):
- Excel Template
- Mapping Rules
- Export List
- Actions (bisa nonaktif sesuai kondisi)
- Delete file
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- id-ID / Processing... / Create Journal (bisa nonaktif sesuai kondisi)
- Match Accounts
- Review account mappings
- Review asset matching
- Match Assets
- Show all / Show them
- Create all (bisa nonaktif sesuai kondisi)
- Leave out all (bisa nonaktif sesuai kondisi)
- Put all back (bisa nonaktif sesuai kondisi)
- Put back / Leave out (bisa nonaktif sesuai kondisi)
- Put back (bisa nonaktif sesuai kondisi)
- Compare and decide (bisa nonaktif sesuai kondisi)
- Create it (bisa nonaktif sesuai kondisi)
- Fix in form (bisa nonaktif sesuai kondisi)
- Leave out (bisa nonaktif sesuai kondisi)
- [ikon Chevron Left] (bisa nonaktif sesuai kondisi)
- [ikon Chevron Right] (bisa nonaktif sesuai kondisi)
- Mengunggah / Mengunggah... (bisa nonaktif sesuai kondisi)
- Add Journal Entry (bisa nonaktif sesuai kondisi)
- Continue it
- Discard
- Paste from Excel
- Hide / Show branch and project
- Add these rows (bisa nonaktif sesuai kondisi)
- Remove line … (bisa nonaktif sesuai kondisi)
- Save layout
- Share with company
- Remove favorite / Add favorite (bisa nonaktif sesuai kondisi)
- Fill it in
- Cancel
- Generating… / Print PDF (bisa nonaktif sesuai kondisi)
- Save and add another (bisa nonaktif sesuai kondisi)
- Saving… / Save Changes / Save Draft (bisa nonaktif sesuai kondisi)
- Close
- Reset (bisa nonaktif sesuai kondisi)
- Re-check (bisa nonaktif sesuai kondisi)
- Applying… (bisa nonaktif sesuai kondisi)
- Add <u.code> to the Chart of Accounts (bisa nonaktif sesuai kondisi)
- Adding… / Add account (bisa nonaktif sesuai kondisi)
- Record both (bisa nonaktif sesuai kondisi)
- Use the version in this file (bisa nonaktif sesuai kondisi)
- Keep the one in the app (bisa nonaktif sesuai kondisi)
- Use suggestions for blanks
- Create draft assets for blank acquisitions
- Mark blanks as not a fixed asset
- Undo (bisa nonaktif sesuai kondisi)
- Saving… (bisa nonaktif sesuai kondisi)
- Download template CSV
- Back
- Importing… / Import … Journal Entries (bisa nonaktif sesuai kondisi)
- Match accounts
- Done
- Hide
- Try again
- cocok Match account (bisa nonaktif sesuai kondisi)
- akun Add account (bisa nonaktif sesuai kondisi)
- jenis Use the types in the file (bisa nonaktif sesuai kondisi)
- awal Post opening balance (bisa nonaktif sesuai kondisi)
- Show journal
- Create journals (bisa nonaktif sesuai kondisi)
- Uploading… / Upload a file (bisa nonaktif sesuai kondisi)
- Approve
- Post to ledger
- [label dari data: isi]
- Uploading… / Choose file (bisa nonaktif sesuai kondisi)
- Retry
- Read sheet / sheets (bisa nonaktif sesuai kondisi)
- [label dari data: back]
- [label dari data: label]
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
- Stop here
- Post anyway
- post / Post / Approve and post / Approve (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Remove (bisa nonaktif sesuai kondisi)
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Add Journal Entry → /transactions/journal-entry/new?from=…; Open COA → /coa; Open Fixed Assets → /assets; Opening Balances → /coa/opening-balances; Create journals → …/source-data; ⟨isi⟩ → …/transactions?status=…; Enter one manually → /transactions/journal-entry/new; Open Evidence & Audit (new tab) → /transactions/evidence; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted; Settings, Company → /settings/company
Isian/filter: label:Rows per page 10 25 50; select; input:Search...; file; date; input:What is this journal for?; input:Example: INV-2026-1847; checkbox; number:0; textarea:Rows copied from Excel; input:ar / Customer name / Vendor name; input:Description, line …; input:Template name; input:AUTO; input; textarea; label:Date; label:Description; label:Reference (optional); label:Template (optional); label:Category; label:Amount; label:JE Number; label:Period; label:Source Type; label:Notes; label:Let me continue this unsaved journal on another device; label:Account name; label:Classification; label:Same report group as Choose an account

### `/transactions/journal-entry/transactions` — Journal Entry Transactions
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Journal Entry Transactions; Finished with notes / Please check these first; Journal Entry
Tab di halaman (termasuk tab di panel detail): Date; JE Number; Description; Source; Amount; Status; Overview; Source Data; JE Transaction; Journal Preview; Exceptions; Posted; Automation & Controls
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All Status; To approve; All Sources; All Months; All Types; Regular; Adjustment
Komponen (28): JournalVoucherValue, JeDetailPanel, JeProgress, JeBulkDialog, JeNotice, JeUploadContext, JeFixActions, JournalEntryTabs, JeFilterSelect, JeTablePagination, JeAdjBadge, NewJournalEntryModal, PrintMenu, JeEvidence, JeLinesTable, SheetChoiceDialog, ZafebSelect, JournalVoucherField, DimensionFields, TransactionFormLayout, arapUi, AccountNameAutocomplete, JeAmountInput, JournalItemDialogs, arapSalesUi, JournalDocDrawer, RegisterCheckCard, ControlCard
Pembatasan hak akses di halaman ini: level 3+ (JE_LEVEL_APPROVE): approve / reject / reopen / hapus jurnal (Journal Entry)
Tombol/aksi (74):
- Reset
- Select all id-ID journal entries (bisa nonaktif sesuai kondisi)
- Clear (bisa nonaktif sesuai kondisi)
- approve / Approving… (bisa nonaktif sesuai kondisi)
- post / Posting… / Post selected (…) (bisa nonaktif sesuai kondisi)
- Reject (…) (bisa nonaktif sesuai kondisi)
- bulk-delete / Deleting… / Delete (…) (bisa nonaktif sesuai kondisi)
- [label dari data: col.label]
- Approve (bisa nonaktif sesuai kondisi)
- Post (bisa nonaktif sesuai kondisi)
- Actions
- View
- Edit
- Copy as new
- Reopen
- Reject
- Delete
- Previous journal (bisa nonaktif sesuai kondisi)
- Next journal (bisa nonaktif sesuai kondisi)
- Close
- Try again
- Create journals (bisa nonaktif sesuai kondisi)
- Uploading… / Upload a file (bisa nonaktif sesuai kondisi)
- Post to ledger
- [label dari data: isi]
- Stop here
- Post anyway
- Cancel
- post / Post / Approve and post / Approve (bisa nonaktif sesuai kondisi)
- Retry
- Uploading… / Choose file (bisa nonaktif sesuai kondisi)
- Mengunggah / Mengunggah... (bisa nonaktif sesuai kondisi)
- Add Journal Entry (bisa nonaktif sesuai kondisi)
- [label dari data: current?.label]
- [label dari data: o.label]
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Saving… / Mark as Adjusting Entry / Remove Adjusting Mark (bisa nonaktif sesuai kondisi)
- Creating… / Create Reversal (bisa nonaktif sesuai kondisi)
- Continue it
- Discard
- Paste from Excel
- Hide / Show branch and project
- Add these rows (bisa nonaktif sesuai kondisi)
- Remove line … (bisa nonaktif sesuai kondisi)
- Save layout
- Share with company
- Remove favorite / Add favorite (bisa nonaktif sesuai kondisi)
- Fill it in
- Generating… / Print PDF (bisa nonaktif sesuai kondisi)
- Save and add another (bisa nonaktif sesuai kondisi)
- Saving… / Save Changes / Save Draft (bisa nonaktif sesuai kondisi)
- Preparing… (bisa nonaktif sesuai kondisi)
- [label dari data: o.icon, o.label, o.hint]
- Uploading… / Attach file (bisa nonaktif sesuai kondisi)
- Read sheet / sheets (bisa nonaktif sesuai kondisi)
- [label dari data: back]
- [label dari data: label]
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Remove (bisa nonaktif sesuai kondisi)
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Create journals → …/source-data; ⟨isi⟩ → …/transactions?status=…; Settings, Company → /settings/company; Enter one manually → /transactions/journal-entry/new; Add Journal Entry → /transactions/journal-entry/new?from=…; Open Evidence & Audit (new tab) → /transactions/evidence; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: text:Search JE number, description, or source…; checkbox:Select all on page; checkbox:Select …; select; checkbox; label:Month All months ( ); file; input:Search…; label:Rows per page; date; label:Adjustment category — No category —; label:Reversal date; input:What is this journal for?; input:Example: INV-2026-1847; number:0; textarea:Rows copied from Excel; input:ar / Customer name / Vendor name; input:Description, line …; input:Template name; input:AUTO; input; textarea; label:Date; label:Description; label:Reference (optional); label:Template (optional); label:Category; label:Amount; label:JE Number; label:Period

### `/transactions/other` — Other Transactions
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Other Transactions; Quick Create by Transaction Type
Tab di halaman (termasuk tab di panel detail): Overview; Categories; Other Transaction; Review Queue; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Deposit Type; Interest Rate (per year); Loan Term (Months); Effective Date; From Entity; To Entity; Settlement Type; Tax Treatment; Reimbursement Category; Event Category; Approval Owner
Komponen (8): OtherWorkspace, ZafebSelect, arapUi, moduleUi, otherUi, TemplatesModal, OtherImportModal, SimpleKpiCard
Tombol/aksi (33):
- Upload File (bisa nonaktif sesuai kondisi)
- Add Other Transaction (bisa nonaktif sesuai kondisi)
- [label dari data: t.label]
- Export (bisa nonaktif sesuai kondisi)
- Templates (bisa nonaktif sesuai kondisi)
- [label dari data: t.journal_no]
- [ikon Eye]
- [label dari data: aktif?.label]
- [label dari data: o.label]
- View all templates
- Open templates
- Show all / View transactions
- Reject (bisa nonaktif sesuai kondisi)
- Approve (bisa nonaktif sesuai kondisi)
- Post to GL (bisa nonaktif sesuai kondisi)
- Cancel
- [label dari data: t.journal_no, t.subtype_label]
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- Delete (bisa nonaktif sesuai kondisi)
- Save Template (bisa nonaktif sesuai kondisi)
- [ikon Plus] (bisa nonaktif sesuai kondisi)
- <t.name> <t.code> · <t.usage> used
- Delete Template (bisa nonaktif sesuai kondisi)
- Import <valid.length> row(s) (bisa nonaktif sesuai kondisi)
- Choose File
- Download Template
- [label dari data: isi]
Link ke halaman lain: View all → /transactions/other?tab=posted; [ikon ChevronRight] → /transactions/other?tab=categories; [ikon ChevronRight] → /transactions/other?tab=review; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: checkbox; textarea:Reason; select; input:Search...; date; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; textarea; label:⟨label⟩ ⟨children⟩; input; label:⟨l⟩ ⟨h⟩; label:Active; file

### `/transactions/other/create` — /transactions/other/create
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Deposit Type; Interest Rate (per year); Loan Term (Months); Effective Date; From Entity; To Entity; Settlement Type; Tax Treatment; Reimbursement Category; Event Category; Approval Owner
Komponen (8): OtherTransactionForm, JournalVoucherField, ZafebSelect, TransactionFormLayout, arapUi, moduleUi, otherUi, SimpleKpiCard
Tombol/aksi (18):
- [ikon Trash2]
- [ikon X]
- use master rate
- Save Draft (bisa nonaktif sesuai kondisi)
- Submit for Review / Submit (bisa nonaktif sesuai kondisi)
- post / Posting… / Post to GL (bisa nonaktif sesuai kondisi)
- [label dari data: back]
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- Delete (bisa nonaktif sesuai kondisi)
- Reject
- [label dari data: isi]
Link ke halaman lain: Cancel → /transactions/other; Open Evidence & Audit (new tab) → /transactions/evidence; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: input:0; input; date; number; file; textarea; textarea:Add additional notes (optional)...; checkbox; text:AUTO; label:Journal No.; select; input:Search...; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; label:⟨label⟩ ⟨children⟩

### `/transactions/other/exceptions` — /transactions/other/exceptions
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).

### `/transactions/other/legacy-overview` — /transactions/other/legacy-overview
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Catatan: halaman lama (legacy) untuk Other Transaction

### `/transactions/other/posted` — /transactions/other/posted
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).

### `/transactions/other/preview` — /transactions/other/preview
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).

### `/transactions/other/source-data` — /transactions/other/source-data
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).

### `/transactions/other/transaction` — /transactions/other/transaction
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).

### `/transactions/purchase` — Purchase
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Purchase; Purchase Volume Trend
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Purchase Transaction; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Auto; Area; Line; Column; Candle; OHLC Bar
Komponen (13): PurchaseTabs, PurchaseKpiTile, PurchaseBreakdownCards, PurchaseVendorActivityCards, PurchaseExceptionSummary, PurchaseOverviewCharts, moduleUi, SimpleKpiCard, ZafebSelect, InteractiveDonutChart, SalesChartCrosshair, SalesCandleLayer, arapUi
Tombol/aksi (13):
- Uploading …/…... / Uploading... / Upload File (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down]
- [label dari data: o.label]
- Reset
- Cancel
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Reverse (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Add Purchase Bill → /transactions/purchase/bill/new; View all exceptions → /transactions/purchase/exceptions; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: file; input:Cari...; date; textarea; label:⟨label⟩ ⟨children⟩; select; input:Search...; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason

### `/transactions/purchase/bill/new` — Bill Preview
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Bill Preview; VENDOR BILL; Edit … / Record …; Email Statement
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Vendor selected; Vendor invoice number filled; PO number filled for Purchase Order source; Every item has description, qty and unit price; Every item has a GL account; Accounts Payable account chosen; Input VAT account chosen (tax is charged); Due date is not before invoice date; Tax is charged on at least one item (Tax Mismatch); Estimated realized FX gain / (loss); Total Allocated; Unapplied Amount; IDR - Indonesian Rupiah; All deliveries
Komponen (15): CreateBillForm, DimensionFields, JournalVoucherField, ZafebSelect, TransactionFormLayout, arapUi, SettlementForm, CurrencyRateFields, StatementsTab, FilterSelect, arapSalesUi, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Pembatasan hak akses di halaman ini: level 3+ (LEVEL_INPUT): membuat/mengedit/menghapus draft dan mengirim (submit) dokumen; level 4+ (LEVEL_POST): posting ke buku besar, membatalkan/membalik (reverse) dokumen yang sudah posted
Tombol/aksi (50):
- Select or type a vendor... (bisa nonaktif sesuai kondisi)
- <v.name> No vendor code · <v.bills> bill
- New vendor &quot; &quot;
- Print
- Close
- Retry
- Use automatic number
- Follow payment terms
- Add Item (bisa nonaktif sesuai kondisi)
- Remove item (bisa nonaktif sesuai kondisi)
- Bill Preview
- Save Draft (bisa nonaktif sesuai kondisi)
- Submit for Review (bisa nonaktif sesuai kondisi)
- [label dari data: back]
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Cancel
- Reverse (bisa nonaktif sesuai kondisi)
- Use the next automatic number (bisa nonaktif sesuai kondisi)
- Overdue only / All open
- Print <cfg.settle> (bisa nonaktif sesuai kondisi)
- Submit <cfg.settle> (bisa nonaktif sesuai kondisi)
- [label dari data: l]
- Statement Generated / Generate Statement (bisa nonaktif sesuai kondisi)
- Email (bisa nonaktif sesuai kondisi)
- PDF (bisa nonaktif sesuai kondisi)
- Excel (bisa nonaktif sesuai kondisi)
- Email Statement (bisa nonaktif sesuai kondisi)
- Download PDF (bisa nonaktif sesuai kondisi)
- Preview
- More actions
- Download the PDF and open my email app instead
- Send Email (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Open Journal Preview → /transactions/purchase/preview; Open Evidence & Audit (new tab) → /transactions/evidence; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: input:Search vendor name or code...; input:Optional; input; input:Invoice number from vendor; input:e.g. PO-2026-0042; date; input:e.g. GR-2026-0105; input:Short summary of what was purchased; input:Code; input:Item or service description; number; input:unit; number:0; textarea:e.g. Pay by bank transfer before the due date; label:⟨DIMENSION_LABEL[k]⟩; text:AUTO; label:Journal No.; select; input:Search...; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; input:0; input:Transfer / cheque number; textarea:ar / e.g. Partial settlement of invoices / e.g. Payment for J; input:Search … number...; checkbox:Select all; checkbox:Select …; checkbox

### `/transactions/purchase/exceptions` — Purchase Exception List
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Purchase Exception List; Exception Detail; Purchase
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Purchase Transaction; Journal Preview; Exceptions; Posted
Komponen (6): ZafebSelect, PurchaseTabs, FilterSelect, SimpleKpiCard, moduleUi, arapUi
Tombol/aksi (17):
- Reset
- Actions
- View detail
- [label dari data: a.label]
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Close
- Uploading …/…... / Uploading... / Upload File (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- [label dari data: isi]
- Cancel
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Add Purchase Bill → /transactions/purchase/bill/new; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: text:Search by purchase ID, vendor, invoice number, exception type...; label:Rows per page 10 25 50; select; input:Search...; file; input; date; textarea; label:⟨label⟩ ⟨children⟩; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason

### `/transactions/purchase/posted` — Posted Purchase List
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Posted Purchase List; Purchase
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Purchase Transaction; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All Payment
Komponen (6): ZafebSelect, PurchaseTabs, FilterSelect, SimpleKpiCard, moduleUi, arapUi
Tombol/aksi (21):
- Export (bisa nonaktif sesuai kondisi)
- Export Selected ( <selectedRows.size> )
- Reset
- View
- [ikon More Horizontal]
- View Detail
- Copy Purchase ID
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- [ikon X]
- Uploading …/…... / Uploading... / Upload File (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- [label dari data: isi]
- Cancel
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Reverse (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Add Purchase Bill → /transactions/purchase/bill/new; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: text:Search by purchase ID, vendor, invoice number, PO number...; checkbox; label:Rows per page 5 10 25 50; select; input:Search...; file; input; date; textarea; label:⟨label⟩ ⟨children⟩; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason

### `/transactions/purchase/preview` — Purchase
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Purchase
Tab di halaman (termasuk tab di panel detail): All; Pending; Approved; Posted; Other; Overview; Source Data; Purchase Transaction; Journal Preview; Exceptions
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Invoice Number; PO Number; Purchase ID; Source; Invoice Date; Total Payable; Vendor Name; Vendor ID; Category; Period; Due Date; Payment Terms; Currency; Prepared by; Approved by; Posted by; Subtotal; Discount; Input VAT; Input VAT Account; Accounts Payable Account; Accounts Payable
Komponen (7): PurchaseTabs, SalesLoading, PreviewLayout, SimpleKpiCard, moduleUi, ZafebSelect, arapUi
Tombol/aksi (20):
- approve / Approving... / Approve filtered ( <bisaDiapprove.length> ) (bisa nonaktif sesuai kondisi)
- post / Posting... / Post filtered ( <bisaDipost.length> ) (bisa nonaktif sesuai kondisi)
- Clear search and filters
- [label dari data: tab.label, tab.count]
- PUR <t.purchaseId> <t.vendor>
- Reject (bisa nonaktif sesuai kondisi)
- Return for Correction (bisa nonaktif sesuai kondisi)
- approve / Approving… / Approve (bisa nonaktif sesuai kondisi)
- post / Posting… / Post to GL (bisa nonaktif sesuai kondisi)
- Uploading …/…... / Uploading... / Upload File (bisa nonaktif sesuai kondisi)
- [label dari data: header]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
- Cancel
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Close
- Reverse (bisa nonaktif sesuai kondisi)
Link ke halaman lain: View Exception → /transactions/purchase/exceptions; Add Purchase Bill → /transactions/purchase/bill/new; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: text:Search purchase ID, vendor, or invoice...; file; date; textarea; label:⟨label⟩ ⟨children⟩; select; input:Search...; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason

### `/transactions/purchase/source-data` — Purchase Source File List
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Purchase Source File List; Purchase; Mapping Rules
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Purchase Transaction; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Total Rows Detected; Valid Rows; Invalid Rows
Komponen (7): ZafebSelect, RenumberedRows, PurchaseTabs, MappingRulesModal, SimpleKpiCard, moduleUi, arapUi
Tombol/aksi (19):
- Template Excel
- Export (bisa nonaktif sesuai kondisi)
- Mapping Rules
- Actions (bisa nonaktif sesuai kondisi)
- Delete file
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Processing... / Create Transaction (…) (bisa nonaktif sesuai kondisi)
- Processing …/… / Create All Transactions (bisa nonaktif sesuai kondisi)
- Create it too (bisa nonaktif sesuai kondisi)
- Uploading …/…... / Uploading... / Upload File (bisa nonaktif sesuai kondisi)
- Close
- [label dari data: isi]
- Cancel
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Add Purchase Bill → /transactions/purchase/bill/new; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: label:Rows per page 10 25 50; select; input:Search...; file; date; textarea; label:⟨label⟩ ⟨children⟩; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason

### `/transactions/purchase/transaction` — Purchase Transaction List
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Purchase Transaction List; Purchase
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Purchase Transaction; Journal Preview; Exceptions; Posted
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): All Status; All Payment; Total; Pending Review; Approved; Total Amount; Invoice Number; PO Number; Invoice Date; Due Date; Payment Terms; Period; Created By; Approved By; Subtotal; Discount; Tax (Input VAT); Total Payable
Komponen (7): ZafebSelect, PurchaseTabs, FilterSelect, PrintMenu, SimpleKpiCard, moduleUi, arapUi
Tombol/aksi (29):
- Reset
- Date Period All
- Clear
- Apply
- Clear selection
- approve / Approving… / Approve (…) (bisa nonaktif sesuai kondisi)
- post / Posting… / Post (…) (bisa nonaktif sesuai kondisi)
- delete / Deleting… / Delete (…) (bisa nonaktif sesuai kondisi)
- Actions
- View detail
- Approve
- Return to Draft
- Post
- Delete
- Previous page (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Next page (bisa nonaktif sesuai kondisi)
- Close
- Uploading …/…... / Uploading... / Upload File (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- Preparing… (bisa nonaktif sesuai kondisi)
- [label dari data: o.icon, o.label, o.hint]
- [label dari data: isi]
- Cancel
- [label dari data: confirmLabel] (bisa nonaktif sesuai kondisi)
- [label dari data: label]
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Edit → /transactions/purchase/bill/new?id=…; Add Purchase Bill → /transactions/purchase/bill/new; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: date; text:Search by purchase ID, vendor, invoice number, PO number...; checkbox:Select all … filtered transactions; checkbox; label:From; label:To; label:Rows per page 10 25 50; select; input:Search...; file; input; textarea; label:⟨label⟩ ⟨children⟩; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason

### `/transactions/sales` — Sales
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Sales; Sales Trend; Daftar Invoice Penjualan; Daftar File Sumber Penjualan; Mapping Rules; Daftar Transaksi Penjualan; Daftar Exception; Detail Exception; Daftar Transaksi Penjualan (Posted)
Tab di halaman (termasuk tab di panel detail): Overview; Source Data; Sales Transaction; Journal Preview; Exceptions; Posted; Semua; Diproses; Siap Posting; Diposting
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Auto; Area; Line; Column; All Branches; Tanggal Transaksi; No. Invoice; Nama Customer; DPP (Sebelum Pajak); PPN (11%); Total Nilai; Total Baris Terdeteksi; Baris Valid; Baris Tidak Valid; Semua Customer; Semua Status (Pajak); Semua Status (Posting); Semua Project; Detail; Pembayaran; Jurnal; Riwayat; Akun Piutang Usaha; Akun Pendapatan; Akun PPN Keluaran; Akun PPh (Jika ada); Semua (Severity); High; Medium; Low; Semua (Exception Type); Semua (Assigned To); Belum Ditugaskan; Ditugaskan ke Saya; Semua Pelanggan; Status Pembayaran; Paid; Partial; Unpaid; Status Jurnal
Komponen (16): SalesClient, SalesOverview, SalesSourceData, SalesTransaction, SalesJournalPreview, SalesExceptions, SalesPosted, ZafebSelect, InteractiveDonutChart, SalesChartCrosshair, SalesLoading, SalesCandleLayer, SimpleKpiCard, RenumberedRows, PrintMenu, PreviewLayout
Tombol/aksi (68):
- Mengunggah / Mengunggah... / Upload File (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down]
- [label dari data: o.label]
- By Branch / By Type
- Reset
- Halaman sebelumnya (bisa nonaktif sesuai kondisi)
- [label dari data: p]
- Halaman berikutnya (bisa nonaktif sesuai kondisi)
- Template Excel
- Export
- Mapping Rules
- Coba lagi
- Aksi (bisa nonaktif sesuai kondisi)
- Hapus file
- Memproses... / Buat Invoice (bisa nonaktif sesuai kondisi)
- Memproses / Buat Semua Invoice (bisa nonaktif sesuai kondisi)
- [ikon Chevron Left] (bisa nonaktif sesuai kondisi)
- [ikon Chevron Right] (bisa nonaktif sesuai kondisi)
- [ikon X]
- Batal
- Menyimpan... / Simpan Mapping (bisa nonaktif sesuai kondisi)
- [label dari data: current?.label]
- [ikon Settings]
- Periode Tanggal Semua
- Terapkan
- Clear selection (bisa nonaktif sesuai kondisi)
- Posting... / Post selected (…) (bisa nonaktif sesuai kondisi)
- [ikon More Horizontal]
- Lihat
- Edit
- Submit for Review
- Approve
- Return to Draft
- Post
- Hapus
- Menyimpan... / Simpan (bisa nonaktif sesuai kondisi)
- Menyetujui... / Approve filtered ( <bisaDiapprove.length> ) (bisa nonaktif sesuai kondisi)
- Memposting... / Post filtered ( <bisaDipost.length> ) (bisa nonaktif sesuai kondisi)
- Clear search and filters
- [label dari data: tab.count]
- INV <inv.invoice_no> <inv.customer_name>
- Lihat Dokumen
- Edit Mapping (bisa nonaktif sesuai kondisi)
- Post Journal (bisa nonaktif sesuai kondisi)
- Tutup
- Lihat Detail
- Tandai Resolved
- Source Data / AI Suggestion / History
- Lihat File Asli ↗
- Accept Suggestion
- Resolve
- Cetak Daftar
- Export Terpilih ( <selectedRows.size> )
- Periode Posting Semua
- Salin No. Jurnal
- Lihat di General Ledger
- Download Bukti
- Salin Jurnal
- General Ledger
- Cetak
- Sembunyikan / Lihat Semua
- [label dari data: isi]
- Create it too (bisa nonaktif sesuai kondisi)
- Preparing… (bisa nonaktif sesuai kondisi)
- [label dari data: o.icon, o.label, o.hint]
- [label dari data: header]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Add Sales Invoice → /transactions/sales/invoice/new
Isian/filter: file; input:Cari...; input:Cari Invoice, deskripsi, customer, no. jurnal...; label:Baris per halaman 10 25 50; select; checkbox; date; text:Search Invoice...; input; number:Invoice yang sudah diposting tidak bisa diubah nilainya.; label:Dari; label:Sampai; label:Customer; label:Cabang; label:Deskripsi; label:DPP; label:Project; text:Cari nomor invoice atau pelanggan...; text:Cari ID, nama pelanggan, atau masalah...; label:Exception Type; label:Tugaskan ke saya; label:Status; text:Cari invoice, pelanggan, atau no jurnal...; label:Baris per halaman 5 10 25 50; input:Search...

### `/transactions/sales/invoice/new` — Import from Product
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Import from Product; Invoice Preview; INVOICE; Edit … / Record …; Customer Details / New Customer; Email Statement
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Estimated realized FX gain / (loss); Total Allocated; Unapplied Amount; IDR - Indonesian Rupiah; All deliveries
Komponen (16): CreateInvoiceForm, JournalVoucherField, TransactionFormLayout, arapUi, SettlementForm, CustomerModal, CurrencyRateFields, FilterSelect, ZafebSelect, StatementsTab, DimensionFields, arapSalesUi, JournalDocDrawer, RegisterCheckCard, JournalItemDialogs, ControlCard
Pembatasan hak akses di halaman ini: level 3+ (LEVEL_INPUT): membuat/mengedit/menghapus draft dan mengirim (submit) dokumen; level 4+ (LEVEL_POST): posting ke buku besar, membatalkan/membalik (reverse) dokumen yang sudah posted
Tombol/aksi (54):
- Select or type a customer... (bisa nonaktif sesuai kondisi)
- <c.name> Not in customer master yet
- New customer &quot; &quot;
- Close
- Cancel
- Add Item (bisa nonaktif sesuai kondisi)
- Print
- View Details / Add Details (bisa nonaktif sesuai kondisi)
- Numbering (bisa nonaktif sesuai kondisi)
- Follow payment terms
- Clear project
- Import from Product (bisa nonaktif sesuai kondisi)
- Remove item (bisa nonaktif sesuai kondisi)
- Invoice Preview
- Delete (bisa nonaktif sesuai kondisi)
- Save Draft (bisa nonaktif sesuai kondisi)
- Submit for Review (bisa nonaktif sesuai kondisi)
- [label dari data: back]
- [label dari data: label]
- Previous page (bisa nonaktif sesuai kondisi)
- Next page (bisa nonaktif sesuai kondisi)
- [label dari data: children] (bisa nonaktif sesuai kondisi)
- Reverse (bisa nonaktif sesuai kondisi)
- Use the next automatic number (bisa nonaktif sesuai kondisi)
- Overdue only / All open
- Print <cfg.settle> (bisa nonaktif sesuai kondisi)
- Submit <cfg.settle> (bisa nonaktif sesuai kondisi)
- Save Customer (bisa nonaktif sesuai kondisi)
- [ikon Chevron Down] (bisa nonaktif sesuai kondisi)
- [label dari data: o.label]
- [label dari data: l]
- Statement Generated / Generate Statement (bisa nonaktif sesuai kondisi)
- Email (bisa nonaktif sesuai kondisi)
- PDF (bisa nonaktif sesuai kondisi)
- Excel (bisa nonaktif sesuai kondisi)
- Email Statement (bisa nonaktif sesuai kondisi)
- Download PDF (bisa nonaktif sesuai kondisi)
- Preview
- More actions
- Download the PDF and open my email app instead
- Send Email (bisa nonaktif sesuai kondisi)
- Save (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Combine (bisa nonaktif sesuai kondisi)
- Not the same (bisa nonaktif sesuai kondisi)
- Separate (bisa nonaktif sesuai kondisi)
- file / Reading the file… / Read names from the original file (bisa nonaktif sesuai kondisi)
- Choose the file myself (bisa nonaktif sesuai kondisi)
- Set for (bisa nonaktif sesuai kondisi)
- Match (bisa nonaktif sesuai kondisi)
- Automatic (bisa nonaktif sesuai kondisi)
- Check for a different spelling
- Hide / See what causes it
- [label dari data: n.action.label]
Link ke halaman lain: Open Journal Preview → /transactions/sales?tab=journal-preview; Open Evidence & Audit (new tab) → /transactions/evidence; ⟨cfg.party⟩ Statement → …?tab=statements&party=…; Record ⟨cfg.settle⟩ → …?party=…&invoice=…; Open in Cash & Bank → /transactions/bank-cash/posted
Isian/filter: input:Search name or customer ID...; input:Search product or service...; checkbox; input:INV/YYYY/####; date; input:Head Office; input:e.g. PRJ-001 - ERP Implementation; textarea:Street, district, city, postal code, country; input:Select product/service...; input; number; input:unit; number:0; textarea:e.g. Payment by bank transfer to ...; text:AUTO; label:Journal No.; textarea:e.g. Recorded against the wrong customer; label:Rows per page:; label:Reversal date; label:Reason; input:0; input:Transfer / cheque number; textarea:ar / e.g. Partial settlement of invoices / e.g. Payment for J; input:Search … number...; checkbox:Select all; checkbox:Select …; label:⟨children⟩; label:Record an unapplied amount ⟨cfg.unappliedHint⟩; input:Auto (CUST-###); input:01.234.567.8-901.000

### `/transactions/settlement` — Advanced settlements
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Advanced settlements; Create settlement draft; Settlement register; Available funding; Document timeline; AR/AP vs official general ledger
Komponen (2): ZafebSelect, SimpleKpiCard
Tombol/aksi (11):
- Refresh
- [label dari data: l]
- Dismiss
- Search
- Working… / Save draft for review (submit form; bisa nonaktif sesuai kondisi)
- Confirm <action.kind> (bisa nonaktif sesuai kondisi)
- Cancel
- Load advance balances
- Open history (bisa nonaktif sesuai kondisi)
- Run check (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
Link ke halaman lain: Correction requests → /transactions/integrity; Evidence: ⟨e.evidence_name⟩ → +api( / +e.id+
Isian/filter: input:Find invoice or counterparty; checkbox; date; number; textarea; file; textarea:Independent review / reversal reason; input:Search document; label:Module Sales / AR Purchase / AP; label:Operation; label:Link approved request (optional) Direct draft; label:Source invoice / bill Select document; label:Destination invoice Select destination; label:Posted funding line Select funding; label:Write-off expense account Select account; label:Actual refund bank account Select bank; label:Financial-only; no physical inventory return.; label:Accounting date; label:Amount (IDR); label:Reason; label:Supporting evidence (required before posting, 5 MB); label:Attach / replace evidence; select; input:Search...

### `/transactions/smart-automation` — Smart Transaction Automation
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Smart Transaction Automation; Transaction source; Recommendation review; Invoice candidates; Posted journal / Other bank candidates; Record account feedback; Reuse posted journal as draft seed; Advisory account rules
Komponen (2): ZafebSelect, OperationsUI
Tombol/aksi (15):
- Suggestions
- Company rules
- Refresh (bisa nonaktif sesuai kondisi)
- Search transactions (submit form)
- Analyze
- Select
- Record feedback (submit form; bisa nonaktif sesuai kondisi)
- Convert to advisory rule
- Preview journal (bisa nonaktif sesuai kondisi)
- Confirm & export CSV (bisa nonaktif sesuai kondisi)
- Send to Import Center (bisa nonaktif sesuai kondisi)
- Save advisory rule (submit form; bisa nonaktif sesuai kondisi)
- Disable (bisa nonaktif sesuai kondisi)
- Previous (bisa nonaktif sesuai kondisi)
- Next (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Import Center → /transactions/import-center; Open native bank reconciliation → /transactions/bank-cash/reconciliation?mutation=; Open exact cross-module link → /transactions/workbench?module=bank-feed&id=; Review staged batch / Open import → /transactions/import-center?batch= / /transactions/import-center; Source → /transactions/workbench?; Evidence → /transactions/evidence?; Task → /transactions/tasks? / &kind=
Isian/filter: input:Number, party or description; date; textarea; input; select; input:Search...; label:⟨label⟩ ⟨children⟩

### `/transactions/tasks` — Transaction Task & Review Hub
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Transaction Task & Review Hub; Team workload; Work queue; Create transaction follow-up; Selected sources · /; Task dossier; Checklist; Work timeline
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Active work; Overdue; Awaiting review; Completed
Komponen (2): ZafebSelect, SimpleKpiCard
Tombol/aksi (29):
- Refresh (bisa nonaktif sesuai kondisi)
- Work queue (bisa nonaktif sesuai kondisi)
- Create tasks (bisa nonaktif sesuai kondisi)
- My work (bisa nonaktif sesuai kondisi)
- Team queue (bisa nonaktif sesuai kondisi)
- Unassigned (bisa nonaktif sesuai kondisi)
- Review inbox (bisa nonaktif sesuai kondisi)
- Unassigned <w.active> active · <w.ready_for_review> review <w.overdue> overdue
- Apply filters (bisa nonaktif sesuai kondisi)
- Export queue (bisa nonaktif sesuai kondisi)
- [label dari data: t.title] (bisa nonaktif sesuai kondisi)
- Open (bisa nonaktif sesuai kondisi)
- [ikon Chevron Left] (bisa nonaktif sesuai kondisi)
- [ikon Chevron Right] (bisa nonaktif sesuai kondisi)
- Search other transactions (bisa nonaktif sesuai kondisi)
- [label dari data: kinds[k]] (bisa nonaktif sesuai kondisi)
- <kinds[t.kind]> · · Unassigned (bisa nonaktif sesuai kondisi)
- Search (bisa nonaktif sesuai kondisi)
- Select available on page (up to 30) (bisa nonaktif sesuai kondisi)
- Clear selection (bisa nonaktif sesuai kondisi)
- Remove (bisa nonaktif sesuai kondisi)
- Create task(s) (bisa nonaktif sesuai kondisi)
- [label dari data: t.source_number] (bisa nonaktif sesuai kondisi)
- Close task (bisa nonaktif sesuai kondisi)
- Work history JSON (bisa nonaktif sesuai kondisi)
- [label dari data: actionNames[a]] (bisa nonaktif sesuai kondisi)
- Confirm action (bisa nonaktif sesuai kondisi)
- Cancel (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
Link ke halaman lain: Workbench → /transactions/workbench; Open original receipt → /transactions/import-center?batch=; Original batch → /transactions/import-center?batch=
Isian/filter: input:Task, reference, assignee; date; input:Search transactions; checkbox; checkbox:Select; input:Default: work type and source number; textarea:Describe the issue, required action or source evidence to che; input; textarea; textarea:Work note, result or reason (required); label:Work status Active work All statuses; label:Due date; label:Module All modules; label:Type All task types; label:Priority All priorities; label:Assignee Any assignee; label:Search; label:From; label:To; label:Native status; label:Number / reference / party; label:Without active task of this type; label:Task title (optional); label:Priority; label:Assignee; label:Work instructions; label:New assignee Unassigned; label:Task title; label:Description; label:⟨c.label⟩

### `/transactions/tax-tracking` — Unified Tax Tracking
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Unified Tax Tracking; Recorded values by tax type · IDR; Period review checkpoint
Komponen (2): OperationsUI, SimpleKpiCard
Tombol/aksi (6):
- Refresh (bisa nonaktif sesuai kondisi)
- Export full section CSV (bisa nonaktif sesuai kondisi)
- Record review checkpoint (submit form; bisa nonaktif sesuai kondisi)
- Previous (bisa nonaktif sesuai kondisi)
- Next (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
Link ke halaman lain: Tax Compliance → /tax-compliance; Native Tax Compliance → /tax-compliance?from= / &to=; Source → /transactions/workbench?; Evidence → /transactions/evidence?; Task → /transactions/tasks? / &kind=
Isian/filter: month:Tax month; input:Reference, tax type, party…; checkbox; textarea; label:Flagged / open only; label:⟨label⟩ ⟨children⟩

### `/transactions/workbench` — Transaction Workbench
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Transaction Workbench; Transaction detail; Supporting evidence; Import provenance; Effective open-item balance; Duplicate / recurring invoice; Recorded relationships; Exact bank-link candidates; Potential duplicates / references; Audit timeline; Recurring invoice schedules; Vendor payment proposal
Label lain yang tampil (kolom tabel, opsi filter, kartu KPI; BUKAN tab): Sales; Purchase; Cash & Bank; Journal Entry; Other
Komponen (2): ZafebSelect, TransactionNavigation
Tombol/aksi (23):
- Refresh
- [label dari data: label]
- Search
- Reset
- Save view (bisa nonaktif sesuai kondisi)
- Export page (bisa nonaktif sesuai kondisi)
- Detail
- [ikon Chevron Left] (bisa nonaktif sesuai kondisi)
- [ikon Chevron Right] (bisa nonaktif sesuai kondisi)
- Close detail
- Duplicate (bisa nonaktif sesuai kondisi)
- Create monthly schedule (bisa nonaktif sesuai kondisi)
- Show vendor account history (bisa nonaktif sesuai kondisi)
- <r.number> · Journal: … · <r.kind> · <r.status> · IDR
- [label dari data: l.target.number, l.kind]
- Release link (bisa nonaktif sesuai kondisi)
- Reconcile (bisa nonaktif sesuai kondisi)
- [label dari data: r.number, LABELS[r.module]]
- Link reference (bisa nonaktif sesuai kondisi)
- History
- Pause / Resume (bisa nonaktif sesuai kondisi)
- Load proposal (bisa nonaktif sesuai kondisi)
- Export selected proposal (bisa nonaktif sesuai kondisi)
Link ke halaman lain: Smart suggestions → /transactions/smart-automation?; Tax period review → /transactions/tax-tracking?; Open evidence dossier → /transactions/evidence?; Open / create work task → /transactions/tasks? / review; Open original batch and source file → /transactions/import-center?batch=; View settlement history → /transactions/settlement; Journal recurring and reversal schedules → /transactions/journal-entry/controls; Open Cash Payment → /transactions/bank-cash/cash-payment; Open live transaction readiness → /transactions; Manage period lock → /transactions/journal-entry/controls; Unified Excel / CSV Import Center → /transactions/import-center; Open import workspace → sales / /transactions/sales?tab=source-data / other / /transactions/other / /source-data
Isian/filter: input:Number, reference, party, description; date:From; date:To; input:View name; checkbox; date; input:Monthly schedule name; month; label:⟨l⟩; label:Start; label:End; select; input:Search...

### `/year-end-closing` — Year-End Closing
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Judul/seksi di halaman: Year-End Closing; Fiscal years; Closed year details; Closing Snapshot; Closing Journal; Audit Trail; What closing changes elsewhere
Komponen (3): YearEndClosingClient, ZafebSelect, SimpleKpiCard
Tombol/aksi (17):
- Refresh (bisa nonaktif sesuai kondisi)
- Prev (bisa nonaktif sesuai kondisi)
- Next (bisa nonaktif sesuai kondisi)
- Filter
- Close FY <y.fiscal_year>
- View
- Checklist
- [ikon More Horizontal]
- Close FY <y.fiscal_year> again
- Re-open FY <y.fiscal_year>
- [ikon X] (bisa nonaktif sesuai kondisi)
- Closing journal preview <p.journal_preview.je_number>
- view / Close / Cancel (bisa nonaktif sesuai kondisi)
- Run Closing (bisa nonaktif sesuai kondisi)
- Cancel (bisa nonaktif sesuai kondisi)
- Re-open (bisa nonaktif sesuai kondisi)
- [label dari data: isi]
Link ke halaman lain: Financial Statements → /financial-statements/balance-sheet; Open Statement Mapping → → /financial-statements/mapping; Review transactions → → /transactions/journal-entry
Isian/filter: input:Search company or year…; radio; checkbox; textarea:Notes (optional); textarea:mis. Penyesuaian audit untuk beban akrual; label:all / All statuses; label:Active client only; label:Retained earnings account; label:Reason (required); select; input:Search...

### `/zafeb-ai` — /zafeb-ai
Tidak ada di sidebar (dibuka lewat tombol/link dari halaman lain).
Catatan: halaman lama; fungsinya sudah digantikan bubble chat Zake di pojok kanan bawah
