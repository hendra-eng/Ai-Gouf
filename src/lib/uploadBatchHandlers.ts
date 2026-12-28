// Handler upload batch untuk Sales & Purchase (dipakai mulaiBatch() di header kedua halaman dan
// oleh <UploadBatchResumer /> untuk melanjutkan batch setelah refresh). Isi per-file sama persis
// dengan loop lama di SalesClient / PurchaseTabs -- hanya dipindah keluar dari komponen supaya
// tetap jalan walau user pindah tab / halaman.

import { toast } from 'sonner';
import { uploadSalesSourceFile } from '@/lib/salesStore';
import { uploadPurchaseSourceFile } from '@/lib/purchaseStore';
import { JeChooseSheetsError, uploadJeSourceFile } from '@/lib/journalEntryStore';
import { mintaPilihSheet } from '@/lib/jeSheetChoice';
import type { BatchHandler, HasilFile, RingkasanBatch } from '@/lib/uploadBatch';

function peringatanTerputus(r: RingkasanBatch, pesan: (nama: string) => string) {
  if (r.terputus.length) toast.warning(r.terputus.map(pesan).join('\n'));
}

/** Data yang di-upload sudah ada di aplikasi: bukan kerusakan, jadi tampil sebagai catatan, bukan error. */
function tampilkanGagal(file: File, err: unknown, cadangan: string): HasilFile {
  const pesan = err instanceof Error ? err.message : cadangan;
  if (pesan.startsWith('This data is already in the app') || pesan.startsWith('Nothing was changed')) {
    toast.warning(`${file.name} was not processed`, { description: pesan, duration: 20000 });
    return { ok: false, stats: { sudahAda: 1 } };
  }
  toast.error(`${file.name}: ${pesan}`);
  return { ok: false, stats: { gagal: 1 } };
}

const infoSudahAda = (n?: number) => (n ? ` ${n.toLocaleString('id-ID')} already in the app and not processed.` : '');
/** Versi yang lebih lengkap menggantikan yang lama; yang lebih kosong tidak (backend modules/transactions/newer_version.py). */
const infoVersi = (h: { replaced?: number; kept?: number }) =>
  (h.replaced ? ` ${h.replaced.toLocaleString('id-ID')} older version${h.replaced === 1 ? '' : 's'} replaced.` : '')
  + (h.kept ? ` ${h.kept.toLocaleString('id-ID')} not replaced, the data in the app is more complete.` : '');

export function buatHandlerSales(clientId: string, t: (text: string) => string): BatchHandler {
  return {
    // Upload Sales belum tentu ditolak backend kalau dikirim 2x -> file yang terputus tidak diulang otomatis.
    ulangiYangTerputus: false,
    proses: async (file): Promise<HasilFile> => {
      try {
        const hasil = await uploadSalesSourceFile(file, clientId);
        if (hasil.template_matched) {
          toast.success(t('File berhasil diekstrak'), {
            description: `${file.name}: ${hasil.rows_extracted} ${t('baris ditemukan.')}${infoSudahAda(hasil.already_in_app)}${infoVersi(hasil)}`,
          });
          return { ok: true, stats: { berhasil: 1 } };
        }
        toast.info(t('Belum ada template yang cocok'), {
          description: `${file.name} ${t('ditandai "Butuh Review" -- perlu template baru untuk klien/format ini.')}`,
        });
        return { ok: false, stats: { butuhReview: 1 } };
      } catch (err) {
        return tampilkanGagal(file, err, t('Gagal mengunggah file'));
      }
    },
    selesai: (r) => {
      if (r.total > 1) {
        toast.message(t('Upload selesai'), {
          description: `${r.stats.berhasil ?? 0} ${t('berhasil diekstrak')}, ${r.stats.butuhReview ?? 0} ${t('butuh review')}.`,
        });
      }
      peringatanTerputus(r, (nama) => `${nama}: upload terputus karena halaman di-refresh. Cek di Source Data, upload ulang kalau belum ada.`);
    },
  };
}

export function buatHandlerJournal(clientId: string, sheets?: string[]): BatchHandler {
  return {
    // Sama seperti Sales: kirim ulang bisa menghasilkan file dobel di Source Data -> yang terputus tidak diulang otomatis.
    ulangiYangTerputus: false,
    proses: async (file): Promise<HasilFile> => {
      try {
        const hasil = await uploadJeSourceFile(file, clientId, sheets);
        // Template cocok tapi ekstraksi gagal (mis. nama file memuat bulan yang tidak ada di isi file) -> backend
        // menyimpan file sbg 'Failed' + note; jangan tampil sebagai sukses.
        if (hasil.template_matched && hasil.groups_detected === 0 && hasil.note) {
          toast.error(`${file.name}: ${hasil.note}`);
          return { ok: false, stats: { gagal: 1 } };
        }
        if (hasil.template_matched) {
          const dilewati = hasil.skipped_by_period ?? 0;
          const sudahAda = hasil.already_uploaded ?? 0;
          const perluCek = (hasil.rows_invalid ?? 0) > 0 ? ` ${hasil.rows_invalid} need review.` : '';
          const infoPeriode = dilewati > 0 ? ` ${dilewati} entries outside ${hasil.file_name_period ?? 'the file-name period'} were skipped.` : '';
          if ((hasil.month_blank_count ?? 0) > 0) {
            toast.warning(`${hasil.month_blank_count} journals have no month in the file`, { description: 'They are not created until you decide. Click Show them in File Preview.', duration: 20000 });
          }
          toast.success('File extracted', {
            description: `${file.name}: ${hasil.groups_detected} journal entries detected and added to Source Data.${perluCek}${infoSudahAda(sudahAda)}${infoVersi(hasil)}${infoPeriode}`,
          });
          return { ok: true, stats: { berhasil: 1, totalDetected: hasil.groups_detected } };
        }
        toast.info('No journal template matches', {
          description: `${file.name}: marked "Needs Review" in Source Data -- this file format has not been set up for the active company yet.`,
        });
        return { ok: false, stats: { butuhReview: 1 } };
      } catch (err) {
        if (err instanceof JeChooseSheetsError) {   // dialognya ada di halaman Journal Entry
          mintaPilihSheet({ file, clientId, sheets: err.sheets });
          return { ok: false, stats: { butuhReview: 1 } };
        }
        return tampilkanGagal(file, err, 'Failed to upload file');
      }
    },
    selesai: (r) => {
      if (r.total > 1) {
        toast.message('Upload finished', {
          description: `${r.stats.berhasil ?? 0} extracted (${r.stats.totalDetected ?? 0} journal entries), ${r.stats.butuhReview ?? 0} need review.`,
        });
      }
      peringatanTerputus(r, (nama) => `${nama}: upload was interrupted by a page refresh. Check Source Data and upload it again if it is missing.`);
    },
  };
}

export function buatHandlerPurchase(clientId: string): BatchHandler {
  return {
    ulangiYangTerputus: false,
    proses: async (file): Promise<HasilFile> => {
      try {
        const hasil = await uploadPurchaseSourceFile(file, clientId);
        if (!hasil.template_matched) {
          toast.info('No purchase template matches', {
            description: `${file.name}: this file format has not been set up for the active company yet.`,
          });
          return { ok: false, stats: { tidakCocok: 1 } };
        }
        const tersimpan = hasil.staged ?? hasil.created;
        const dilewati = hasil.transactions.filter((r) => !r.ok).length;
        toast.success('File imported', {
          description: `${file.name}: ${tersimpan} of ${hasil.transactions_detected} purchase transactions saved to Source Data${dilewati ? ` (${dilewati} skipped)` : ''}.${infoSudahAda(hasil.already_in_app)}${infoVersi(hasil)}`,
        });
        return { ok: true, stats: { berhasil: 1, totalCreated: tersimpan, totalDetected: hasil.transactions_detected } };
      } catch (err) {
        return tampilkanGagal(file, err, 'Failed to upload file');
      }
    },
    selesai: (r) => {
      if (r.total > 1) {
        toast.message('Upload finished', {
          description: `${r.stats.berhasil ?? 0} imported (${r.stats.totalCreated ?? 0} of ${r.stats.totalDetected ?? 0} transactions), ${r.stats.tidakCocok ?? 0} not recognized.`,
        });
      }
      peringatanTerputus(r, (nama) => `${nama}: upload was interrupted by a page refresh. Check Source Data and upload it again if it is missing.`);
    },
  };
}
