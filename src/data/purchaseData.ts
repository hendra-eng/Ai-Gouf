// Purchase Module Data — Backend integration point: replace with API calls to your ERP/AP backend

export type PurchaseStatus = 'draft' | 'pending_review' | 'approved' | 'pending_posting' | 'posted' | 'rejected' | 'exception' | 'cancelled';
// non_cash = jurnal penyesuaian tanpa kas keluar (penyusutan, dsb) -- tidak pernah dibayar lewat Cash & Bank.
export type PaymentStatus = 'unpaid' | 'partially_paid' | 'paid' | 'overdue' | 'on_hold' | 'non_cash';
export type PurchaseCategory = 'Inventory' | 'Office Supplies' | 'IT Equipment' | 'Professional Services' | 'Utilities' | 'Maintenance' | 'Marketing' | 'Travel' | 'Fixed Assets' | 'Raw Materials' | 'Logistics' | 'Other';
export type SourceDocType = 'Purchase Order' | 'Vendor Invoice' | 'Goods Receipt' | 'Service Receipt' | 'Supplier Bill' | 'Expense Claim' | 'Recurring Purchase' | 'Manual';
export type ExceptionType = 'Missing Invoice Number' | 'Duplicate Invoice' | 'Invalid Vendor' | 'Purchase Order Mismatch' | 'Price Mismatch' | 'Tax Mismatch' | 'Missing Approval' | 'Closed Accounting Period' | 'Missing Purchase Order' | 'Posting Failure' | 'Quantity Mismatch' | 'Missing Documentation';
export type ExceptionSeverity = 'Critical' | 'High' | 'Medium' | 'Low';
export type ExceptionStatus = 'Open' | 'Under Review' | 'Requires Correction' | 'Resolved' | 'Ignored';

export interface PurchaseLine {
  id: string;
  itemCode?: string;
  description: string;
  quantity: number;
  unit: string;
  unitPrice: number;
  discount: number;
  taxRate: number;
  taxAmount: number;
  subtotal: number;
  total: number;
  accountCode: string;
  accountName: string;
}

export interface PurchaseTransaction {
  journalVoucherNo?: string | null;
  id: string;
  purchaseId: string;
  purchaseDate: string;
  invoiceDate: string;
  invoiceNumber: string;
  poNumber: string;
  vendor: string;
  vendorId: string;
  sourceDocType: SourceDocType;
  sourceRef: string;
  description: string;
  category: PurchaseCategory;
  subtotal: number;
  discount: number;
  taxAmount: number;
  total: number;
  accountsPayable: number;
  currency: string;
  paymentStatus: PaymentStatus;
  paymentTerms: string;
  dueDate: string;
  status: PurchaseStatus;
  period: string;
  createdBy: string;
  approvedBy?: string;
  createdDate: string;
  updatedDate: string;
  lines: PurchaseLine[];
  notes?: string;
  postingDate?: string;
  postedBy?: string;
  postedTimestamp?: string;
  /** Akun jurnal per transaksi (Cr Hutang Usaha / Dr PPN Masukan); kosong = akun default. */
  apAccountCode?: string;
  apAccountName?: string;
  taxAccountCode?: string;
  taxAccountName?: string;
}

export interface PurchaseSourceRecord {
  id: string;
  sourceId: string;
  sourceType: SourceDocType;
  vendor: string;
  vendorId: string;
  sourceDate: string;
  invoiceNumber: string;
  poNumber: string;
  description: string;
  amount: number;
  taxAmount: number;
  totalAmount: number;
  currency: string;
  status: 'Mapped' | 'Pending Mapping' | 'Validation Error' | 'Imported';
  relatedPurchaseId: string | null;
  period: string;
  createdBy: string;
  createdDate: string;
  validationStatus: 'Valid' | 'Pending Validation' | 'Invalid';
}

export interface PurchaseException {
  id: string;
  purchaseId: string;
  exceptionType: ExceptionType;
  severity: ExceptionSeverity;
  vendor: string;
  invoiceNumber: string;
  purchaseDate: string;
  amount: number;
  currency: string;
  description: string;
  detectedDate: string;
  assignedTo: string;
  status: ExceptionStatus;
  resolution?: string;
  resolutionDate?: string;
  period: string;
}

// Semua data contoh (vendor, transaksi, source record, exception, KPI) sudah dihapus.
// File ini sekarang HANYA berisi tipe. Data Purchase datang dari backend
// (lib/purchaseStore.tsx / purchasebridge.ts), yang diisi lewat upload di tab Source Data.