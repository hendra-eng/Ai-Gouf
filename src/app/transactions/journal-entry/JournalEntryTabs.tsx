'use client';

import { DateRangeButton, DateScope } from '@/lib/txDateRange';
import React, { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { usePathname, useRouter } from 'next/navigation';
import Link from 'next/link';
import { BadgeCheck, CalendarClock, Layers, LayoutDashboard, Plus, ReceiptText, ScanSearch, ShieldAlert, Upload } from 'lucide-react';
import { toast } from 'sonner';
import { salesFont } from '@/app/transactions/sales/components/salesFont';
import { useLanguage } from '@/lib/language';
import { useAuth } from '@/lib/auth';
import { useActiveClient } from '@/lib/activeClient';
import { mulaiBatch, useProgresBatch } from '@/lib/uploadBatch';
import { buatHandlerJournal } from '@/lib/uploadBatchHandlers';
import { JeUploadContext } from './components/JeUploadContext';
import SheetChoiceDialog from './components/SheetChoiceDialog';
import { jeFlagReasons, mapJeDraftToUi, useJeDrafts } from '@/lib/journalEntryStore';

type TabKey = 'overview' | 'source' | 'transaction' | 'preview' | 'exceptions' | 'posted' | 'controls';

interface Tab {
  key: TabKey;
  label: string;
  href: string;
  icon: React.ElementType;
}

// Urutan, label, dan ikon tab disamakan dengan halaman Sales.
const TABS: Tab[] = [
  { key: 'overview', label: 'Overview', href: '/transactions/journal-entry', icon: LayoutDashboard },
  { key: 'source', label: 'Source Data', href: '/transactions/journal-entry/source-data', icon: Layers },
  { key: 'transaction', label: 'JE Transaction', href: '/transactions/journal-entry/transactions', icon: ReceiptText },
  { key: 'preview', label: 'Journal Preview', href: '/transactions/journal-entry/preview', icon: ScanSearch },
  { key: 'exceptions', label: 'Exceptions', href: '/transactions/journal-entry/exceptions', icon: ShieldAlert },
  { key: 'posted', label: 'Posted', href: '/transactions/journal-entry/posted', icon: BadgeCheck },
  { key: 'controls', label: 'Automation & Controls', href: '/transactions/journal-entry/controls', icon: CalendarClock },
];

const DESCRIPTIONS: Record<TabKey, string> = {
  overview: 'Ringkasan aktivitas jurnal dan metrik utama.',
  source: 'Kelola dan proses data sumber jurnal sebelum diposting.',
  transaction: 'Workspace transaksi jurnal yang detail dan terintegrasi dengan jurnal akuntansi.',
  preview: 'Tinjau journal entry sebelum diposting ke buku besar.',
  exceptions: 'Kelola dan tindak lanjuti journal entry yang memerlukan review.',
  posted: 'Daftar journal entry yang telah diposting ke dalam sistem akuntansi.',
  controls: 'Recurring journals, locked months, and who may approve.',
};

// Gaya tab -- mengikuti SalesClient.tsx (tema monokrom: garis bawah hitam, ikon garis tipis), tanpa garis abu panjang di bawah bar tab.
const tabBarCls = 'flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between';
const tabListCls = '-mb-px flex gap-1 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden';
const tabCls = (active: boolean) =>
  `group flex shrink-0 items-center gap-2 whitespace-nowrap border-b-2 px-4 py-3 text-sm tracking-tight transition-colors ${active ? 'border-neutral-900 font-semibold text-neutral-900' : 'border-transparent font-medium text-neutral-500 hover:border-neutral-300 hover:text-neutral-900'}`;
const tabBadgeCls = 'inline-flex min-w-[18px] items-center justify-center rounded-full bg-blue-600 px-1.5 py-px text-[10px] font-semibold text-white';

// Header + tab dipasang SEKALI oleh layout.tsx (JournalEntryShell), jadi tidak dibuat ulang saat pindah tab --
// perilakunya sama dengan SalesClient.tsx (tidak berkedip).
const TabActionSlot = createContext<HTMLDivElement | null>(null);

/** Dipakai tiap halaman tab: menaruh tombol aksinya di baris tab (via portal). Header-nya sendiri ada di layout. */
export default function JournalEntryTabs({ tabActions }: { activeTab: TabKey; tabActions?: React.ReactNode }) {
  const slot = useContext(TabActionSlot);
  return slot && tabActions ? createPortal(tabActions, slot) : null;
}

export function JournalEntryShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const activeTab: TabKey = TABS.find(tab => tab.href === pathname?.replace(/\/$/, ''))?.key ?? 'overview';
  const [actionSlot, setActionSlot] = useState<HTMLDivElement | null>(null);
  const { t } = useLanguage();
  const { user } = useAuth();
  const { activeClientId } = useActiveClient();
  // Upload File & Add Transaction -- tampil di header SEMUA tab Journal Entry (posisi sama dgn Sales/Purchase).
  // Upload File = langsung membuka dialog pilih file (tanpa modal), file dikirim lewat engine batch global
  // (lib/uploadBatch.ts) persis seperti Sales. Add Transaction = halaman /new dalam dashboard.
  // uploadJeSourceFile() memanggil notifyJeChanged(), jadi daftar Source Data ter-refresh otomatis.
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const userId = user?.id ?? null;

  const uploadProgres = useProgresBatch('journal', activeClientId ?? null);
  const isUploading = !!uploadProgres;

  const handleUploadClick = () => {
    if (!userId || !activeClientId) {
      toast.error('Select a company in the header before uploading a file.');
      return;
    }
    fileInputRef.current?.click();
  };

  const kirimFile = (semua: File[]) => {
    const files = semua.filter(f => /\.(xlsx|xls|csv|pdf|txt)$/i.test(f.name));
    if (semua.length > 0 && files.length === 0) toast.error('This file type cannot be read. Use Excel, CSV, PDF or TXT.');
    if (files.length === 0) return;
    if (!userId) {
      toast.error('Login session not found, please log in again.');
      return;
    }
    if (!activeClientId) {
      toast.error('Select a company in the header before uploading a file.');
      return;
    }
    // Loop upload jalan di engine global -> tetap berjalan walau pindah tab / halaman.
    mulaiBatch('journal', activeClientId, files, buatHandlerJournal(activeClientId));
    // Hasil bacaan file dan tombol membuat jurnal ada di Source Data, jadi pengguna langsung dibawa ke sana.
    if (activeTab !== 'source') router.push('/transactions/journal-entry/source-data');
  };

  const handleFilesSelected = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    e.target.value = '';
    kirimFile(files);
  };

  // Layar sempit: tab yang aktif digeser ke tempat yang terlihat.
  const navRef = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const nav = navRef.current;
    const tab = nav?.querySelector<HTMLElement>('[aria-current="page"]');
    if (nav && tab) nav.scrollLeft = tab.offsetLeft - nav.offsetLeft - (nav.clientWidth - tab.offsetWidth) / 2;
  }, [activeTab]);

  // File bisa dilepas (drop) di mana saja pada halaman Journal Entry.
  const [dragging, setDragging] = useState(false);
  const dragDepth = useRef(0);
  const adaFile = (e: React.DragEvent) => Array.from(e.dataTransfer.types).includes('Files');
  const drop = {
    onDragEnter: (e: React.DragEvent) => { if (!adaFile(e)) return; e.preventDefault(); dragDepth.current += 1; setDragging(true); },
    onDragOver: (e: React.DragEvent) => { if (adaFile(e)) e.preventDefault(); },
    onDragLeave: (e: React.DragEvent) => { if (!adaFile(e)) return; dragDepth.current = Math.max(0, dragDepth.current - 1); if (dragDepth.current === 0) setDragging(false); },
    onDrop: (e: React.DragEvent) => {
      if (!adaFile(e)) return;
      e.preventDefault(); dragDepth.current = 0; setDragging(false);
      if (isUploading) { toast.info('Wait until the current upload finishes.'); return; }
      kirimFile(Array.from(e.dataTransfer.files));
    },
  };

  // Badge di tab "Exceptions" -- jumlah JE bermasalah dari data asli (aturan sama dengan halaman
  // Exceptions: jeFlagReasons), bukan angka statis. Cache hook dibagi dengan halaman lain, jadi tidak fetch ganda.
  const { drafts } = useJeDrafts(user?.id ?? null);
  const exceptionCount = useMemo(
    () => drafts.map(mapJeDraftToUi).filter(je => jeFlagReasons(je).length > 0).length,
    [drafts],
  );

  return (
    <div {...drop} className="relative min-h-[70vh]">
      <SheetChoiceDialog clientId={activeClientId ?? null} busy={isUploading} />
      {dragging && (
        <div className="pointer-events-none absolute inset-0 z-40 flex items-start justify-center rounded-[10px] border-2 border-dashed border-[#0F7D4E] bg-white/90 pt-40">
          <p className="flex items-center gap-2 text-lg font-semibold text-neutral-900"><Upload size={20} /> Drop to upload</p>
        </div>
      )}
      {/* Header -- sama dengan halaman Sales */}
      <div data-zafeb-header="true" className={`${salesFont.className} flex items-start justify-between mb-4`}>
        <div>
          <h1 data-zafeb-type="page-title" className="text-2xl font-semibold tracking-tight text-neutral-900">{t('Journal Entry')}</h1>
          <p data-zafeb-type="page-description" className="mt-1 text-sm font-medium text-neutral-500">{t(DESCRIPTIONS[activeTab])}</p>
        </div>
        <div className="flex items-center gap-2">
          <DateRangeButton module="journal" disabled={activeTab === 'source'} />
          <input ref={fileInputRef} type="file" multiple accept=".xlsx,.xls,.xlsb,.xlsm,.xltx,.xltm,.ods,.fods,.csv,.tsv,.txt,.prn,.dat,.xml,.htm,.html,.mht,.json,.jsonl,.docx,.pdf,.zip,.gz" className="hidden" onChange={handleFilesSelected} />
          <button
            type="button"
            onClick={handleUploadClick}
            disabled={isUploading || !userId || !activeClientId}
            className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-primary bg-primary px-3 py-2 text-sm font-semibold text-white hover:bg-blue-700 shadow-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Upload size={14} /> {isUploading ? (uploadProgres ? `${t('Mengunggah')} ${uploadProgres.berhasil}/${uploadProgres.total}...` : t('Mengunggah...')) : 'Upload File'}
          </button>
          {userId && activeClientId ? (
            <Link href={`/transactions/journal-entry/new?from=${activeTab}`}
              className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg bg-[#0F7D4E] px-3 py-2 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-[#0B653E]">
              <Plus size={14} /> Add Journal Entry
            </Link>
          ) : (
            <button type="button" disabled className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg bg-[#0F7D4E] px-3 py-2 text-sm font-semibold text-white opacity-50">
              <Plus size={14} /> Add Journal Entry
            </button>
          )}
        </div>
      </div>

      {/* Tabs -- sama dengan halaman Sales */}
      <div className={tabBarCls}>
        <nav ref={navRef} className={`${salesFont.className} ${tabListCls}`}>
          {TABS.map(tab => {
            const isActive = tab.key === activeTab;
            return (
              <Link key={tab.key} href={tab.href} aria-current={isActive ? 'page' : undefined} className={tabCls(isActive)}>
                <tab.icon size={16} strokeWidth={isActive ? 2 : 1.5} /> {t(tab.label)}
                {tab.key === 'exceptions' && exceptionCount > 0 && (
                  <span className={tabBadgeCls}>{exceptionCount}</span>
                )}
              </Link>
            );
          })}
        </nav>
        <div ref={setActionSlot} className={`${salesFont.className} flex items-center justify-end`} />
      </div>

      <TabActionSlot.Provider value={actionSlot}>
        <JeUploadContext.Provider value={{ open: handleUploadClick, busy: isUploading }}>
          <DateScope module="journal"><div className="pt-5">{children}</div></DateScope>
        </JeUploadContext.Provider>
      </TabActionSlot.Provider>
    </div>
  );
}