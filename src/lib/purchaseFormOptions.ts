// Normalize the API boundary only. Never infer/take a different account.
import type { BillFormOptions } from './purchaseStore';

type Row = Record<string, unknown>;
const object = (v: unknown): Row => v && typeof v === 'object' && !Array.isArray(v) ? v as Row : {};
const str = (v: unknown): string => typeof v === 'string' ? v.trim() : '';
const strings = (v: unknown) => Array.isArray(v) ? v.map(str).filter(Boolean) : [];

export function normalizeBillFormOptions(payload: unknown): BillFormOptions {
  const data = object(payload);
  if (!Array.isArray(data.accounts) || !Array.isArray(data.vendors) || !str(data.next_number)) {
    throw new Error('Invalid bill options response. Retry or contact support.');
  }
  const accounts = data.accounts.map(object).filter(a => a.is_active !== false).map(a => ({
    code: str(a.code) || str(a.acc_no),
    name: str(a.name) || str(a.account_name),
    classification: str(a.classification) || str(a.account_classification) || null,
  })).filter(a => a.code && a.name);
  if (data.accounts.length && !accounts.length) throw new Error('Invalid chart of accounts response.');
  const defaults = object(data.defaults);
  const accountCodes = new Set(accounts.map(a => a.code));
  const code = (v: unknown) => {
    const k = str(v) || str(object(v).account_code);
    return accountCodes.has(k) ? k : null;
  };
  return {
    next_number: str(data.next_number),
    accounts,
    vendors: data.vendors.map(object).map(v => ({
      name: str(v.name), code: str(v.code) || null, payment_terms: str(v.payment_terms) || null,
      bills: typeof v.bills === 'number' && Number.isFinite(v.bills) ? v.bills : 0,
      last_date: str(v.last_date) || null,
    })).filter(v => v.name),
    defaults: { ap: code(defaults.ap), tax: code(defaults.tax), line: code(defaults.line), biaya: code(defaults.biaya) },
    payment_terms: strings(data.payment_terms),
    categories: strings(data.categories).length ? strings(data.categories) : ['Other'],
    source_types: strings(data.source_types).length ? strings(data.source_types) : ['Manual', 'Purchase Order'],
    tax_types: [],
  };
}
