'use client';

import ZafebSelect from '@/components/shared/ZafebSelect';
import { useTabSuara } from '@/lib/tabSuara';
import React, { useState, useMemo, useRef, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { toast } from 'sonner';
import { Users, Plus, Upload, Download, Search, LayoutGrid, List, ChevronRight, TrendingUp, TrendingDown, AlertTriangle, CheckCircle, X, Building2, ArrowUpRight, ArrowDownRight, Activity, FileText, Receipt, Star, AlertCircle, Eye, ChevronDown, MoreVertical, Pencil, Trash2, LayoutDashboard, Wallet, HeartPulse, Sparkles } from 'lucide-react';
import TabNav from '@/components/ui/TabNav';
import {
  type Client,
  type ClientStatus,
} from '@/lib/clientsMockData';
import { useClientActivity } from '@/app/clients/lib/clientActivityBridge';
import { useClientsList, addClient as addClientToStore, addImportedClients, updateClient as updateClientInStore, deleteClient as deleteClientFromStore, useCoaIndustries } from '@/lib/clientsStore';
import {
  RadialBarChart, RadialBar, ResponsiveContainer,
  LineChart, Line, Tooltip,
} from 'recharts';
import { useCurrency } from '@/lib/currency';
import { fileToLogoDataUrl } from '@/lib/imageUtils';
import { salesFont } from '@/app/transactions/sales/components/salesFont';

const PAGE_SIZE = 8;

// ─── CSV helpers ─────────────────────────────────────────────────────────────

function downloadCsv(rows: Record<string, string | number>[], filename: string) {
  if (rows.length === 0) return;
  const header = Object.keys(rows[0]);
  const csvRows = rows.map((r) => header.map((h) => `"${String(r[h] ?? '').replace(/"/g, '""')}"`).join(','));
  const csv = [header.join(','), ...csvRows].join('\n');
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function clientToRow(c: Client) {
  return {
    'Company Name': c.companyName,
    Industry: c.industry,
    Status: c.status,
    'Tax Status': c.taxStatus,
    'Accounting Status': c.accountingStatus,
    Accountant: c.assignedAccountant,
    Revenue: c.financials.revenue,
    'Net Profit': c.financials.netProfit,
    Cash: c.financials.cash,
    AR: c.financials.ar,
    AP: c.financials.ap,
    'Health Score': c.healthScore.overall,
    'Join Date': c.joinDate,
  };
}

function parseClientsCsv(text: string): Client[] {
  const lines = text.split(/\r?\n/).filter((l) => l.trim().length > 0);
  if (lines.length < 2) return [];
  const header = lines[0].split(',').map((h) => h.trim().replace(/^"|"$/g, '').toLowerCase());
  const idx = (name: string) => header.findIndex((h) => h.includes(name));
  const nameIdx = idx('company');
  const industryIdx = idx('industry');
  const accountantIdx = idx('accountant');
  const revenueIdx = idx('revenue');

  return lines.slice(1).map((line, i) => {
    const cols = line.split(',').map((c) => c.trim().replace(/^"|"$/g, ''));
    const companyName = (nameIdx >= 0 && cols[nameIdx]) || `Imported Client ${i + 1}`;
    const revenue = revenueIdx >= 0 ? Number(cols[revenueIdx]) || 0 : 0;
    const now = new Date();
    const joinDate = now.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
    return {
      id: `client-imported-${Date.now()}-${i}`,
      clientCode: '',
      companyName,
      industry: (industryIdx >= 0 && cols[industryIdx]) || 'General',
      status: 'Stable',
      taxStatus: 'Pending',
      accountingStatus: 'Pending Review',
      assignedAccountant: (accountantIdx >= 0 && cols[accountantIdx]) || 'Unassigned',
      financials: {
        revenue,
        netProfit: 0,
        cash: 0,
        ar: 0,
        ap: 0,
        grossMargin: 0,
        revenueGrowth: 0,
        trendData: [0, 0, 0, 0, 0, 0, 0, 0],
      },
      healthScore: { overall: 50, liquidity: 50, profitability: 50, cashFlow: 50, solvency: 50, compliance: 50 },
      joinDate,
      lastActivity: joinDate,
      contactName: '',
      contactEmail: '',
      contactPhone: '',
      npwp: '',
      address: '',
      aiInsight: 'New client imported — insufficient data for AI assessment yet.',
    } as Client;
  });
}

// ─── Helpers ────────────────────────────────────────────────────────────────

// Canonical IDR structure: T (Triliun) > M (Milyar) > Jt (Juta) > Rb (Ribu).
function formatIDR(n: number, compact = true): string {
  if (compact) {
    const abs = Math.abs(n);
    if (abs >= 1_000_000_000_000) return `Rp ${(n / 1_000_000_000_000).toFixed(2).replace('.', ',')}T`;
    if (abs >= 1_000_000_000) return `Rp ${(n / 1_000_000_000).toFixed(2).replace('.', ',')}M`;
    if (abs >= 1_000_000) return `Rp ${(n / 1_000_000).toFixed(0)}Jt`;
    if (abs >= 1_000) return `Rp ${(n / 1_000).toFixed(0)}Rb`;
  }
  return `Rp ${n.toLocaleString('id-ID')}`;
}

function StatusBadge({ status }: { status: ClientStatus }) {
  const dot: Record<ClientStatus, string> = {
    Healthy: 'bg-emerald-500',
    Stable: 'bg-neutral-700',
    'Attention Required': 'bg-amber-500',
    Critical: 'bg-red-500',
  };
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-neutral-300 bg-neutral-50 px-2.5 py-0.5 text-[11px] font-semibold text-neutral-700">
      <span className={`h-1.5 w-1.5 rounded-full ${dot[status]}`} />
      {status}
    </span>
  );
}

function TaxBadge({ status }: { status: string }) {
  const map: Record<string, string> = {
    Compliant: 'bg-neutral-100 text-neutral-700 ring-neutral-200',
    Pending: 'bg-neutral-100 text-neutral-700 ring-neutral-200',
    Overdue: 'bg-red-50 text-red-700 ring-red-200',
    'Under Review': 'bg-neutral-100 text-neutral-700 ring-neutral-200',
  };
  return (
    <span className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ${map[status] ?? 'bg-neutral-100 text-neutral-600 ring-neutral-200'}`}>
      {status}
    </span>
  );
}

function AccountingBadge({ status }: { status: string }) {
  const map: Record<string, string> = {
    'Up to Date': 'text-neutral-800',
    'Pending Review': 'text-neutral-500',
    'Needs Attention': 'text-amber-700',
    Behind: 'text-red-600',
  };
  return <span className={`text-xs font-semibold ${map[status] ?? 'text-neutral-500'}`}>{status}</span>;
}

function HealthScoreRing({ score }: { score: number }) {
  const color = score >= 80 ? '#047857' : score >= 60 ? '#262626' : score >= 40 ? '#B45309' : '#B91C1C';
  const data = [{ value: score, fill: color }, { value: 100 - score, fill: '#E5E5E5' }];
  return (
    <div className="relative w-16 h-16">
      <ResponsiveContainer width="100%" height="100%">
        <RadialBarChart innerRadius="60%" outerRadius="90%" data={data} startAngle={90} endAngle={-270} barSize={6}>
          <RadialBar dataKey="value" cornerRadius={3} background={false} />
        </RadialBarChart>
      </ResponsiveContainer>
      <div className="absolute inset-0 flex items-center justify-center">
        <span className="text-sm font-semibold tabular-nums" style={{ color }}>{score}</span>
      </div>
    </div>
  );
}

function MiniSparkline({ data, positive }: { data: number[]; positive: boolean }) {
  const chartData = data.map((v, i) => ({ i, v }));
  return (
    <ResponsiveContainer width={60} height={28}>
      <LineChart data={chartData}>
        <Line
          type="monotone"
          dataKey="v"
          stroke={positive ? '#404040' : '#B91C1C'}
          strokeWidth={1.5}
          dot={false}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}

// ─── Client Detail Drawer ────────────────────────────────────────────────────

function ClientDetailDrawer({ client, onClose }: { client: Client; onClose: () => void }) {
  const { fx } = useCurrency();
  const router = useRouter();
  const [activeTab, setActiveTab] = useState('overview');
  useTabSuara(['overview', 'financial', 'health', 'activity', 'ai'], setActiveTab); // perintah suara Neo (tab klien yang sedang dibuka)

  function handleFullAIAnalysis() {
    toast.info('Membuka analisis AI lengkap', { description: `Menganalisis data keuangan ${client.companyName}…` });
    router.push(`/ai-financial-analyst?client=${client.id}`);
  }

  function handleGenerateReport() {
    downloadCsv([clientToRow(client)], `client-report-${client.id}.csv`);
    toast.success('Laporan dibuat', { description: `Ringkasan keuangan ${client.companyName} berhasil diunduh.` });
  }

  function handleViewFullProfile() {
    setActiveTab('overview');
    toast.info('Menampilkan profil lengkap', { description: client.companyName });
  }

  function handleGoToReports() {
    router.push(`/reports?client=${client.id}`);
  }

  function handleGoToTax() {
    router.push(`/tax-compliance?client=${client.id}`);
  }

  const tabs = [
    { id: 'overview', label: 'Overview', icon: LayoutDashboard },
    { id: 'financial', label: 'Financial', icon: Wallet },
    { id: 'health', label: 'Health Score', icon: HeartPulse },
    { id: 'activity', label: 'Activity', icon: Activity },
    { id: 'ai', label: 'AI Insights', icon: Sparkles },
  ];

  const healthItems = [
    { label: 'Liquidity', score: client.healthScore.liquidity },
    { label: 'Profitability', score: client.healthScore.profitability },
    { label: 'Cash Flow', score: client.healthScore.cashFlow },
    { label: 'Solvency', score: client.healthScore.solvency },
    { label: 'Compliance', score: client.healthScore.compliance },
  ];

  const { activity, loading: activityLoading } = useClientActivity(client.id);

  function scoreColor(s: number) {
    if (s >= 80) return 'bg-emerald-500';
    if (s >= 60) return 'bg-neutral-700';
    if (s >= 40) return 'bg-amber-500';
    return 'bg-red-500';
  }

  return (
    <div className="fixed inset-0 z-50 bg-neutral-900/30 backdrop-blur-sm flex items-start justify-end">
      <div className="h-full w-full max-w-2xl bg-white shadow-2xl flex flex-col overflow-hidden">
        {/* Header */}
        <div className="px-6 py-5 border-b border-neutral-200 bg-neutral-50">
          <div className="flex items-start justify-between">
            <div className="flex items-center gap-3">
              <div className="w-12 h-12 rounded-lg bg-white ring-1 ring-neutral-200 shadow-sm flex items-center justify-center">
                <Building2 size={22} className="text-neutral-700" />
              </div>
              <div>
                <h2 data-zafeb-type="card-title" className="text-base font-bold text-neutral-900">{client.companyName}</h2>
                <div className="flex items-center gap-2 mt-0.5">
                  <span className="text-xs text-neutral-500">{client.industry}</span>
                  <span className="text-neutral-500">·</span>
                  <StatusBadge status={client.status} />
                </div>
              </div>
            </div>
            <button onClick={onClose} className="p-1.5 rounded-lg hover:bg-neutral-100 transition-colors">
              <X size={16} className="text-neutral-500" />
            </button>
          </div>

          <div className="flex items-center gap-4 mt-4">
            <HealthScoreRing score={client.healthScore.overall} />
            <div className="grid grid-cols-3 gap-4 flex-1">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500 mb-0.5">Revenue</p>
                <p className="text-sm font-semibold tabular-nums tracking-tight text-neutral-900">{fx(formatIDR(client.financials.revenue))}</p>
              </div>
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500 mb-0.5">Net Profit</p>
                <p className={`text-sm font-semibold tabular-nums tracking-tight ${client.financials.netProfit < 0 ? 'text-red-600' : 'text-neutral-900'}`}>
                  {fx(formatIDR(client.financials.netProfit))}
                </p>
              </div>
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500 mb-0.5">Cash</p>
                <p className="text-sm font-semibold tabular-nums tracking-tight text-neutral-900">{fx(formatIDR(client.financials.cash))}</p>
              </div>
            </div>
          </div>
        </div>

        {/* Tabs */}
        <TabNav
          className="!px-6 !mx-0"
          activeKey={activeTab}
          onSelect={(key) => setActiveTab(key)}
          items={tabs.map(t => ({ key: t.id, label: t.label, icon: t.icon }))}
        />

        {/* Tab Content */}
        <div className="flex-1 overflow-y-auto p-6">
          {activeTab === 'overview' && (
            <div className="space-y-6">
              <div className="grid grid-cols-2 gap-4">
                <div className="bg-neutral-50 border border-neutral-200 rounded-[10px] p-4">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500 mb-2">Contact</p>
                  <p className="text-sm font-semibold text-neutral-900">{client.contactName}</p>
                  <p className="text-xs text-neutral-500 mt-0.5">{client.contactEmail}</p>
                  <p className="text-xs text-neutral-500">{client.contactPhone}</p>
                </div>
                <div className="bg-neutral-50 border border-neutral-200 rounded-[10px] p-4">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500 mb-2">Assigned Accountant</p>
                  <div className="flex items-center gap-2">
                    <div className="w-7 h-7 rounded-full bg-neutral-100 flex items-center justify-center text-neutral-700 text-xs font-semibold">
                      {client.assignedAccountant.split(' ').map(n => n[0]).join('')}
                    </div>
                    <span className="text-sm font-medium text-neutral-900">{client.assignedAccountant}</span>
                  </div>
                  <p className="text-xs text-neutral-500 mt-2">Last activity: {client.lastActivity}</p>
                </div>
              </div>
              <div className="bg-neutral-50 border border-neutral-200 rounded-[10px] p-4 space-y-2">
                <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500 mb-2">Company Details</p>
                <div className="grid grid-cols-2 gap-3 text-sm">
                  <div><span className="text-neutral-500">NPWP:</span> <span className="font-mono text-neutral-900 ml-1">{client.npwp}</span></div>
                  <div><span className="text-neutral-500">Client Since:</span> <span className="text-neutral-900 ml-1">{client.joinDate}</span></div>
                  <div className="col-span-2"><span className="text-neutral-500">Address:</span> <span className="text-neutral-900 ml-1">{client.address}</span></div>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="bg-neutral-50 border border-neutral-200 rounded-[10px] p-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500 mb-1">Tax Status</p>
                  <TaxBadge status={client.taxStatus} />
                </div>
                <div className="bg-neutral-50 border border-neutral-200 rounded-[10px] p-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500 mb-1">Accounting Status</p>
                  <AccountingBadge status={client.accountingStatus} />
                </div>
              </div>
            </div>
          )}

          {activeTab === 'financial' && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3">
                {[
                  { label: 'Revenue', value: client.financials.revenue, color: 'text-neutral-900' },
                  { label: 'Net Profit', value: client.financials.netProfit, color: client.financials.netProfit < 0 ? 'text-red-600' : 'text-neutral-900' },
                  { label: 'Cash', value: client.financials.cash, color: 'text-neutral-900' },
                  { label: 'Accounts Receivable', value: client.financials.ar, color: 'text-neutral-900' },
                  { label: 'Accounts Payable', value: client.financials.ap, color: 'text-neutral-900' },
                  { label: 'Gross Margin', value: null, display: `${client.financials.grossMargin.toFixed(1)}%`, color: 'text-neutral-900' },
                ].map(item => (
                  <div key={`fin-${item.label}`} className="bg-neutral-50 border border-neutral-200 rounded-[10px] p-3">
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500 mb-1">{item.label}</p>
                    <p className={`text-base font-semibold tabular-nums tracking-tight ${item.color}`}>
                      {item.display ?? fx(formatIDR(item.value!))}
                    </p>
                  </div>
                ))}
              </div>
              <div className="bg-neutral-50 border border-neutral-200 rounded-[10px] p-4">
                <div className="flex items-center justify-between mb-2">
                  <p className="text-xs font-semibold text-neutral-900">Revenue Trend</p>
                  <div className={`flex items-center gap-1 text-xs font-medium ${client.financials.revenueGrowth >= 0 ? 'text-emerald-700' : 'text-red-600'}`}>
                    {client.financials.revenueGrowth >= 0 ? <TrendingUp size={12} /> : <TrendingDown size={12} />}
                    {client.financials.revenueGrowth >= 0 ? '+' : ''}{client.financials.revenueGrowth.toFixed(1)}% YoY
                  </div>
                </div>
                <div className="h-20">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={client.financials.trendData.map((v, i) => ({ i, v }))}>
                      <Line
                        type="monotone"
                        dataKey="v"
                        stroke={client.financials.revenueGrowth >= 0 ? '#2563EB' : '#B91C1C'}
                        strokeWidth={2}
                        dot={false}
                      />
                      <Tooltip
                        formatter={(v: number) => [fx(`Rp ${v.toFixed(2).replace('.', ',')}M`), 'Revenue']}
                        contentStyle={{ fontSize: 11, border: '1px solid #d4d4d4', borderRadius: 8 }}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          )}

          {activeTab === 'health' && (
            <div className="space-y-6">
              <div className="flex items-center gap-4 bg-neutral-50 border border-neutral-200 rounded-[10px] p-4">
                <HealthScoreRing score={client.healthScore.overall} />
                <div>
                  <p className="text-lg font-bold text-neutral-900">
                    {client.healthScore.overall} / 100
                  </p>
                  <p className="text-sm text-neutral-500">Overall Health Score</p>
                  <StatusBadge status={client.status} />
                </div>
              </div>
              <div className="space-y-3">
                {healthItems.map(item => (
                  <div key={`hi-${item.label}`}>
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-xs font-medium text-neutral-900">{item.label}</span>
                      <span className="text-xs font-semibold tabular-nums tracking-tight text-neutral-900">{item.score}</span>
                    </div>
                    <div className="h-2 bg-neutral-100 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full transition-all ${scoreColor(item.score)}`}
                        style={{ width: `${item.score}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {activeTab === 'activity' && (
            <div className="space-y-3">
              {activityLoading ? (
                <div className="text-center py-10">
                  <p className="text-sm text-neutral-500">Memuat aktivitas…</p>
                </div>
              ) : activity.length === 0 ? (
                <div className="text-center py-10">
                  <Activity size={24} className="text-neutral-500 mx-auto mb-2" />
                  <p className="text-sm text-neutral-500">No recent activity for this client.</p>
                </div>
              ) : (
                activity.map(item => (
                  <div key={item.id} className="flex items-start gap-3 p-3 rounded-lg bg-neutral-50 hover:bg-neutral-100 transition-colors">
                    <div className="w-7 h-7 rounded-full bg-neutral-100 flex items-center justify-center flex-shrink-0">
                      <Activity size={12} className="text-neutral-700" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-xs font-medium text-neutral-900">{item.action}</p>
                      <p className="text-[11px] text-neutral-500 mt-0.5">{item.user} · {item.date} {item.time}</p>
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {activeTab === 'ai' && (
            <div className="space-y-4">
              <div className="bg-neutral-50 border border-neutral-300 border-l-[3px] border-l-neutral-800 rounded-[10px] p-4">
                <div className="flex items-center gap-2 mb-3">
                  <div className="w-6 h-6 rounded-md bg-neutral-800 flex items-center justify-center">
                    <Star size={12} className="text-white" />
                  </div>
                  <p className="text-sm font-semibold text-neutral-900">AI Financial Assessment</p>
                </div>
                <p className="text-sm text-neutral-700 leading-relaxed">{client.aiInsight}</p>
              </div>
              <div className="space-y-2">
                <p className="text-xs font-semibold text-neutral-900 uppercase tracking-wider">Recommended Actions</p>
                {client.status === 'Critical' && (
                  <div className="flex items-start gap-2 p-3 bg-red-50 border border-red-200 rounded-lg">
                    <AlertCircle size={14} className="text-red-600 flex-shrink-0 mt-0.5" />
                    <div>
                      <p className="text-xs font-semibold text-red-700">Immediate intervention required</p>
                      <p className="text-xs text-red-600 mt-0.5">Schedule urgent financial review meeting with client.</p>
                    </div>
                  </div>
                )}
                {client.status === 'Attention Required' && (
                  <div className="flex items-start gap-2 p-3 bg-amber-50 border border-amber-200 rounded-lg">
                    <AlertTriangle size={14} className="text-amber-600 flex-shrink-0 mt-0.5" />
                    <div>
                      <p className="text-xs font-semibold text-amber-700">Review recommended within 7 days</p>
                      <p className="text-xs text-amber-600 mt-0.5">Address outstanding compliance and cash flow issues.</p>
                    </div>
                  </div>
                )}
                {(client.status === 'Healthy' || client.status === 'Stable') && (
                  <div className="flex items-start gap-2 p-3 bg-emerald-50 border border-emerald-200 rounded-lg">
                    <CheckCircle size={14} className="text-emerald-700 flex-shrink-0 mt-0.5" />
                    <div>
                      <p className="text-xs font-semibold text-emerald-700">Client in good standing</p>
                      <p className="text-xs text-emerald-700 mt-0.5">Continue regular monthly review cycle.</p>
                    </div>
                  </div>
                )}
              </div>
              <div className="flex gap-2">
                <button
                  onClick={handleFullAIAnalysis}
                  className="flex-1 flex items-center justify-center gap-1.5 py-2 rounded-lg bg-neutral-800 text-white text-xs font-semibold hover:bg-neutral-700 transition-colors"
                >
                  <Star size={12} />
                  Full AI Analysis
                </button>
                <button
                  onClick={handleGenerateReport}
                  className="flex-1 flex items-center justify-center gap-1.5 py-2 rounded-lg border border-neutral-300 text-xs font-medium text-neutral-500 hover:bg-neutral-50 transition-colors"
                >
                  <FileText size={12} />
                  Generate Report
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Footer Actions */}
        <div className="px-6 py-4 border-t border-neutral-200 flex items-center gap-2">
          <button
            onClick={handleViewFullProfile}
            className="flex-1 flex items-center justify-center gap-1.5 py-2 rounded-lg bg-neutral-800 text-white text-xs font-semibold hover:bg-neutral-700 transition-colors"
          >
            <Eye size={12} />
            View Full Profile
          </button>
          <button
            onClick={handleGoToReports}
            className="flex items-center gap-1.5 px-3 py-2 rounded-lg border border-neutral-300 text-xs font-medium text-neutral-500 hover:bg-neutral-50 transition-colors"
          >
            <FileText size={12} />
            Reports
          </button>
          <button
            onClick={handleGoToTax}
            className="flex items-center gap-1.5 px-3 py-2 rounded-lg border border-neutral-300 text-xs font-medium text-neutral-500 hover:bg-neutral-50 transition-colors"
          >
            <Receipt size={12} />
            Tax
          </button>
        </div>
      </div>
    </div>
  );
}

// ─── Portfolio Card ──────────────────────────────────────────────────────────

function ClientPortfolioCard({
  client,
  onClick,
  onEdit,
  onDelete,
}: {
  client: Client;
  onClick: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const { fx } = useCurrency();
  const isPositive = client.financials.revenueGrowth >= 0;
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    function handleClickOutside(e: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [menuOpen]);

  return (
    <div
      onClick={onClick}
      className="relative overflow-hidden rounded-[10px] border border-neutral-300 bg-white p-5 pt-6 shadow-sm transition-[border-color,box-shadow] duration-200 hover:border-neutral-700 hover:ring-1 hover:ring-neutral-700 cursor-pointer group"
    >
      <span className="absolute inset-x-0 top-0 h-0.5 bg-neutral-800" />
      <div className="flex items-start justify-between mb-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-neutral-100 ring-1 ring-neutral-200 flex items-center justify-center">
            <Building2 size={18} className="text-neutral-700" />
          </div>
          <div className="min-w-0">
            <h3 data-zafeb-type="card-title" className="text-sm font-semibold text-neutral-900 leading-tight truncate max-w-[160px]">{client.companyName}</h3>
            <p className="text-xs text-neutral-500">{client.industry}</p>
          </div>
        </div>
        <div className="flex items-center gap-1">
          <HealthScoreRing score={client.healthScore.overall} />
          <div className="relative" ref={menuRef}>
            <button
              onClick={e => { e.stopPropagation(); setMenuOpen(o => !o); }}
              className="p-1 rounded-lg text-neutral-500 hover:bg-neutral-100 hover:text-neutral-900 transition-colors"
              aria-label="Menu client"
            >
              <MoreVertical size={16} />
            </button>
            {menuOpen && (
              <div
                onClick={e => e.stopPropagation()}
                className="absolute right-0 top-full mt-1 w-36 bg-white border border-neutral-300 rounded-lg shadow-lg py-1 z-10"
              >
                <button
                  onClick={() => { setMenuOpen(false); onEdit(); }}
                  className="w-full flex items-center gap-2 px-3 py-2 text-xs text-neutral-900 hover:bg-neutral-50 transition-colors"
                >
                  <Pencil size={13} />
                  Edit
                </button>
                <button
                  onClick={() => { setMenuOpen(false); onDelete(); }}
                  className="w-full flex items-center gap-2 px-3 py-2 text-xs text-red-600 hover:bg-red-50 transition-colors"
                >
                  <Trash2 size={13} />
                  Delete
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 mb-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500 mb-0.5">Revenue</p>
          <p className="text-sm font-semibold tabular-nums tracking-tight text-neutral-900">{fx(formatIDR(client.financials.revenue))}</p>
        </div>
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500 mb-0.5">Net Profit</p>
          <p className={`text-sm font-semibold tabular-nums tracking-tight ${client.financials.netProfit < 0 ? 'text-red-600' : 'text-neutral-900'}`}>
            {fx(formatIDR(client.financials.netProfit))}
          </p>
        </div>
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500 mb-0.5">AR</p>
          <p className="text-sm font-medium tabular-nums text-neutral-900">{fx(formatIDR(client.financials.ar))}</p>
        </div>
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500 mb-0.5">AP</p>
          <p className="text-sm font-medium tabular-nums text-neutral-900">{fx(formatIDR(client.financials.ap))}</p>
        </div>
      </div>

      <div className="flex items-center justify-between border-t border-neutral-200 pt-3">
        <StatusBadge status={client.status} />
        <div className="flex items-center gap-2">
          <MiniSparkline data={client.financials.trendData} positive={isPositive} />
          <div className={`flex items-center gap-0.5 text-xs font-medium ${isPositive ? 'text-emerald-700' : 'text-red-600'}`}>
            {isPositive ? <ArrowUpRight size={12} /> : <ArrowDownRight size={12} />}
            {Math.abs(client.financials.revenueGrowth).toFixed(1)}%
          </div>
        </div>
      </div>

      <div className="flex items-center justify-between mt-3">
        <TaxBadge status={client.taxStatus} />
        <div className="flex items-center gap-1.5">
          <div className="w-5 h-5 rounded-full bg-neutral-100 flex items-center justify-center text-[10px] font-semibold text-neutral-500">
            {client.assignedAccountant.split(' ').map(n => n[0]).join('')}
          </div>
          <span className="text-xs text-neutral-500">{client.assignedAccountant.split(' ')[0]}</span>
        </div>
      </div>
    </div>
  );
}

// ─── Add Client Modal ────────────────────────────────────────────────────────

function AddClientModal({
  onClose,
  onSubmit,
  initialClient,
}: {
  onClose: () => void;
  onSubmit: (c: Omit<Client, 'id' | 'financials' | 'healthScore' | 'joinDate' | 'lastActivity' | 'aiInsight'>) => Promise<void> | void;
  /** Kalau diisi, modal jadi mode Edit (prefill + judul/tombol berubah,
   *  companyName dikunci karena backend tidak expose endpoint ganti nama). */
  initialClient?: Client;
}) {
  const isEditMode = !!initialClient;
  // Client code dibuat otomatis oleh backend (singkatan nama, dibuat unik) -- di form hanya ditampilkan.
  const clientCode = initialClient?.clientCode ?? '';
  const [companyName, setCompanyName] = useState(initialClient?.companyName ?? '');
  const [industry, setIndustry] = useState(initialClient?.industry && initialClient.industry !== '-' ? initialClient.industry : '');
  // Pilihan industri = INDUSTRY (ENGLISH) dari COA_Industry.xlsx; client baru
  // otomatis dapat COA default dari template industri yang dipilih.
  const { industries, loading: industriesLoading } = useCoaIndustries();
  const industriTerpilih = industries.find(i => i.name === industry);
  const [contactName, setContactName] = useState(initialClient?.contactName ?? '');
  const [contactEmail, setContactEmail] = useState(initialClient?.contactEmail ?? '');
  const [contactPhone, setContactPhone] = useState(initialClient?.contactPhone ?? '');
  const [npwp, setNpwp] = useState(initialClient?.npwp ?? '');
  const [address, setAddress] = useState(initialClient?.address ?? '');
  const [status, setStatus] = useState<ClientStatus>(initialClient?.status ?? 'Stable');
  // Logo perusahaan: string = data URL gambar, null = tidak ada/dihapus.
  const [logo, setLogo] = useState<string | null>(initialClient?.logo ?? null);
  const logoInputRef = useRef<HTMLInputElement | null>(null);

  async function handleLogoSelected(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      setLogo(await fileToLogoDataUrl(file));
    } catch (err) {
      toast.error('Logo upload failed', { description: err instanceof Error ? err.message : 'The image could not be processed.' });
    }
  }
  // [FIX] Sebelumnya tombol submit tidak pernah di-nonaktifkan selama
  // request ke backend masih berjalan -- klik ganda (double-click) yang
  // cepat akan memicu handleSubmit 2x sebelum request pertama selesai,
  // hasilnya client (atau perubahan) tersimpan dobel. isSubmitting
  // mengunci form begitu submit pertama mulai.
  const [isSubmitting, setIsSubmitting] = useState(false);

  const isValid = companyName.trim() && industry.trim();

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (isSubmitting) return; // [FIX] cegah submit ganda
    if (!isValid) {
      toast.error('Lengkapi data wajib', { description: 'Nama perusahaan dan industri wajib diisi.' });
      return;
    }
    setIsSubmitting(true);
    try {
      await onSubmit({
        clientCode: clientCode.trim(),
        companyName: companyName.trim(),
        industry: industry.trim(),
        status,
        taxStatus: 'Pending',
        accountingStatus: 'Pending Review',
        assignedAccountant: initialClient?.assignedAccountant ?? '',
        contactName: contactName.trim(),
        contactEmail: contactEmail.trim(),
        contactPhone: contactPhone.trim(),
        npwp: npwp.trim(),
        address: address.trim(),
        // Mode edit: kirim logo hanya kalau berubah (payload logo cukup besar,
        // dan undefined = "jangan diubah" di backend).
        logo: isEditMode && logo === (initialClient?.logo ?? null) ? undefined : logo,
      });
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 bg-neutral-900/30 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-lg bg-white rounded-xl shadow-2xl overflow-hidden">
        <div className="flex items-center justify-between px-6 py-4 border-b border-neutral-200">
          <h2 data-zafeb-type="card-title" className="text-sm font-semibold text-neutral-900">{isEditMode ? 'Edit Client' : 'Add New Client'}</h2>
          <button onClick={onClose} className="p-1.5 rounded-lg hover:bg-neutral-100 transition-colors">
            <X size={16} className="text-neutral-500" />
          </button>
        </div>
        <form onSubmit={handleSubmit} className="p-6 space-y-4 max-h-[70vh] overflow-y-auto">
          <div className="flex items-center gap-4">
            <div className="w-16 h-16 rounded-lg border border-neutral-300 bg-neutral-50 flex items-center justify-center overflow-hidden flex-shrink-0">
              {logo ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={logo} alt="Company logo" className="max-w-full max-h-full object-contain" />
              ) : (
                <Building2 size={22} className="text-neutral-500" />
              )}
            </div>
            <div className="min-w-0">
              <p className="text-xs font-medium text-neutral-900">Company Logo</p>
              <p className="text-[11px] text-neutral-500 mb-1.5">PNG, JPEG, or WebP · max 2 MB. Used on printed documents (e.g. Journal Entry PDF).</p>
              <input ref={logoInputRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={handleLogoSelected} />
              <div className="flex items-center gap-2">
                <button type="button" onClick={() => logoInputRef.current?.click()} disabled={isSubmitting} className="text-xs px-2.5 py-1 rounded-md border border-neutral-300 hover:bg-neutral-50 transition-colors disabled:opacity-50">
                  {logo ? 'Change logo' : 'Upload logo'}
                </button>
                {logo && (
                  <button type="button" onClick={() => setLogo(null)} disabled={isSubmitting} className="text-xs px-2.5 py-1 rounded-md text-red-600 hover:bg-red-50 transition-colors disabled:opacity-50">
                    Remove
                  </button>
                )}
              </div>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-neutral-900 mb-1">Client Code</label>
              <div className="w-full text-sm font-mono border border-neutral-300 rounded-lg px-3 py-2 bg-slate-50 text-slate-600 truncate">
                {isEditMode ? (clientCode && clientCode !== '-' ? clientCode : '—') : (singkatanNama(companyName) || 'Auto')}
              </div>
              <p className="mt-1 text-[11px] text-neutral-500">
                {isEditMode ? 'Generated automatically; cannot be changed.' : 'Generated from the company name (made unique on save).'}
              </p>
            </div>
            <div>
              <label className="block text-xs font-medium text-neutral-900 mb-1">Company Name *</label>
              <input
                value={companyName}
                onChange={e => setCompanyName(e.target.value)}
                placeholder="PT Contoh Sejahtera"
                className="w-full text-sm border border-neutral-300 rounded-lg px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-neutral-300"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-neutral-900 mb-1">Industry *</label>
              <ZafebSelect
                value={industry}
                onChange={e => setIndustry(e.target.value)}
                className="w-full text-sm border border-neutral-300 rounded-lg px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-neutral-300 text-neutral-900"
              >
                <option value="" disabled>{industriesLoading ? 'Loading industries…' : 'Select industry'}</option>
                {industries.map(opt => (
                  <option key={opt.id} value={opt.name}>{opt.kbli_category} · {opt.name}</option>
                ))}
                {industry && !industriesLoading && !industriTerpilih && <option value={industry}>{industry}</option>}
              </ZafebSelect>
              {industriTerpilih && !isEditMode && (
                <p className="mt-1 text-[11px] text-neutral-500">
                  {industriTerpilih.account_count} default COA accounts will be created ({industriTerpilih.template_sheet}).
                </p>
              )}
              {isEditMode && (
                <p className="mt-1 text-[11px] text-neutral-500">Changing the industry does not change the existing chart of accounts.</p>
              )}
            </div>
            <div>
              <label className="block text-xs font-medium text-neutral-900 mb-1">Status</label>
              <ZafebSelect
                value={status}
                onChange={e => setStatus(e.target.value as ClientStatus)}
                className="w-full text-sm border border-neutral-300 rounded-lg px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-neutral-300"
              >
                {(['Healthy', 'Stable', 'Attention Required', 'Critical'] as ClientStatus[]).map(s => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </ZafebSelect>
            </div>
            <div>
              <label className="block text-xs font-medium text-neutral-900 mb-1">Contact Name</label>
              <input
                value={contactName}
                onChange={e => setContactName(e.target.value)}
                className="w-full text-sm border border-neutral-300 rounded-lg px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-neutral-300"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-neutral-900 mb-1">Contact Phone</label>
              <input
                value={contactPhone}
                onChange={e => setContactPhone(e.target.value)}
                placeholder="+62 21 5555 0000"
                className="w-full text-sm border border-neutral-300 rounded-lg px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-neutral-300"
              />
            </div>
            <div className="col-span-2">
              <label className="block text-xs font-medium text-neutral-900 mb-1">Contact Email</label>
              <input
                type="email"
                value={contactEmail}
                onChange={e => setContactEmail(e.target.value)}
                placeholder="contact@company.co.id"
                className="w-full text-sm border border-neutral-300 rounded-lg px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-neutral-300"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-neutral-900 mb-1">NPWP</label>
              <input
                value={npwp}
                onChange={e => setNpwp(e.target.value)}
                placeholder="00.000.000.0-000.000"
                className="w-full text-sm border border-neutral-300 rounded-lg px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-neutral-300"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-neutral-900 mb-1">Address</label>
              <input
                value={address}
                onChange={e => setAddress(e.target.value)}
                className="w-full text-sm border border-neutral-300 rounded-lg px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-neutral-300"
              />
            </div>
          </div>
          <div className="flex items-center gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              className="flex-1 py-2 rounded-lg border border-neutral-300 text-xs font-medium text-neutral-500 hover:bg-neutral-50 transition-colors disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="flex-1 py-2 rounded-lg bg-neutral-800 text-white text-xs font-semibold hover:bg-neutral-700 transition-colors disabled:opacity-60"
            >
              {isSubmitting ? 'Menyimpan...' : (isEditMode ? 'Save Changes' : 'Add Client')}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ─── Main Page ───────────────────────────────────────────────────────────────


// Pratinjau client code = cermin db_client.singkatan_nama_klien (backend yang menentukan
// kode final & menambah angka kalau sudah dipakai, mis. SAU2).
const KATA_BADAN_USAHA = new Set(['PT', 'CV', 'TBK', 'UD', 'PD', 'FA', 'FIRMA', 'PERSERO', 'PERUM', 'KOPERASI', 'KOP', 'YAYASAN',
  'LTD', 'LIMITED', 'INC', 'CORP', 'CO', 'LLC', 'PTE']);

function singkatanNama(nama: string): string {
  const kata = nama.toUpperCase().split(/[^A-Z0-9]+/).filter(Boolean);
  if (!kata.length) return '';
  const inti = kata.filter(k => !KATA_BADAN_USAHA.has(k));
  const pakai = inti.length ? inti : kata;
  if (pakai.length === 1) return pakai[0].slice(0, 3);
  return pakai.map(k => (/^\d+$/.test(k) ? k : k[0])).join('').slice(0, 20);
}

export default function ClientsPageClient() {
  const { fx } = useCurrency();
  // Single shared source of truth: built-in mock clients + anything the user
  // has added, kept in sync with the header "Switch Company" dropdown.
  const { clients: clientList, loading: clientsLoading, error: clientsError } = useClientsList();
  const [viewMode, setViewMode] = useState<'table' | 'portfolio'>('portfolio');
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [selectedClient, setSelectedClient] = useState<Client | null>(null);
  const [sortCol, setSortCol] = useState<string>('revenue');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [page, setPage] = useState(1);
  const [showAddModal, setShowAddModal] = useState(false);
  const [editingClient, setEditingClient] = useState<Client | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const filtered = useMemo(() => {
    let list = clientList;
    if (statusFilter !== 'all') list = list.filter(c => c.status === statusFilter);
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      list = list.filter(c =>
        c.companyName.toLowerCase().includes(q) ||
        c.industry.toLowerCase().includes(q) ||
        c.assignedAccountant.toLowerCase().includes(q)
      );
    }
    list = [...list].sort((a, b) => {
      let va: number | string = 0;
      let vb: number | string = 0;
      if (sortCol === 'revenue') { va = a.financials.revenue; vb = b.financials.revenue; }
      else if (sortCol === 'profit') { va = a.financials.netProfit; vb = b.financials.netProfit; }
      else if (sortCol === 'health') { va = a.healthScore.overall; vb = b.healthScore.overall; }
      else if (sortCol === 'name') { va = a.companyName; vb = b.companyName; }
      if (typeof va === 'string') return sortDir === 'asc' ? va.localeCompare(vb as string) : (vb as string).localeCompare(va);
      return sortDir === 'asc' ? (va as number) - (vb as number) : (vb as number) - (va as number);
    });
    return list;
  }, [clientList, searchQuery, statusFilter, sortCol, sortDir]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const paginated = useMemo(
    () => filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE),
    [filtered, page]
  );

  React.useEffect(() => {
    setPage(1);
  }, [searchQuery, statusFilter, sortCol, sortDir]);

  const portfolioSummary = useMemo(() => ({
    total: clientList.length,
    healthy: clientList.filter(c => c.status === 'Healthy').length,
    stable: clientList.filter(c => c.status === 'Stable').length,
    attention: clientList.filter(c => c.status === 'Attention Required').length,
    critical: clientList.filter(c => c.status === 'Critical').length,
    totalRevenue: clientList.reduce((s, c) => s + c.financials.revenue, 0),
    avgHealth: clientList.length ? Math.round(clientList.reduce((s, c) => s + c.healthScore.overall, 0) / clientList.length) : 0,
  }), [clientList]);

  function toggleSort(col: string) {
    if (sortCol === col) setSortDir(d => d === 'asc' ? 'desc' : 'asc');
    else { setSortCol(col); setSortDir('desc'); }
  }

  function handleExport() {
    downloadCsv(filtered.map(clientToRow), `clients-export-${Date.now()}.csv`);
    toast.success('Export berhasil', { description: `${filtered.length} klien diunduh sebagai CSV.` });
  }

  function handleImportClick() {
    fileInputRef.current?.click();
  }

  function handleImportFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const imported = parseClientsCsv(String(reader.result));
        if (imported.length === 0) {
          toast.error('Import gagal', { description: 'File CSV tidak berisi data klien yang valid.' });
          return;
        }
        addImportedClients(imported)
          .then(() => {
            toast.success('Import berhasil', { description: `${imported.length} klien ditambahkan dari CSV.` });
          })
          .catch((err) => {
            toast.error('Import gagal', { description: err instanceof Error ? err.message : 'Terjadi kesalahan.' });
          });
      } catch {
        toast.error('Import gagal', { description: 'Format file tidak dapat dibaca.' });
      }
    };
    reader.readAsText(file);
    e.target.value = '';
  }

  async function handleAddClient(newClient: Omit<Client, 'id' | 'financials' | 'healthScore' | 'joinDate' | 'lastActivity' | 'aiInsight'>) {
    try {
      const client = await addClientToStore(newClient);
      setShowAddModal(false);
      const coa = client.coaTemplate?.created
        ? ` ${client.coaTemplate.created} akun COA dibuat otomatis dari template ${client.coaTemplate.template}.`
        : '';
      toast.success('Klien ditambahkan', { description: `${client.companyName} berhasil ditambahkan ke portfolio.${coa}` });
    } catch (err) {
      toast.error('Gagal menambah klien', { description: err instanceof Error ? err.message : 'Terjadi kesalahan.' });
    }
  }

  async function handleUpdateClient(updates: Omit<Client, 'id' | 'financials' | 'healthScore' | 'joinDate' | 'lastActivity' | 'aiInsight'>) {
    if (!editingClient) return;
    try {
      await updateClientInStore(editingClient.id, updates);
      setEditingClient(null);
      toast.success('Klien diperbarui', { description: `${updates.companyName} berhasil diperbarui.` });
    } catch (err) {
      toast.error('Gagal memperbarui klien', { description: err instanceof Error ? err.message : 'Terjadi kesalahan.' });
    }
  }

  async function handleDeleteClient(client: Client) {
    const konfirmasi = window.confirm(`Hapus client "${client.companyName}"? Tindakan ini tidak bisa dibatalkan.`);
    if (!konfirmasi) return;
    try {
      await deleteClientFromStore(client.id);
      if (selectedClient?.id === client.id) setSelectedClient(null);
      toast.success('Klien dihapus', { description: `${client.companyName} berhasil dihapus dari portfolio.` });
    } catch (err) {
      toast.error('Gagal menghapus klien', { description: err instanceof Error ? err.message : 'Terjadi kesalahan.' });
    }
  }

  const statusOptions = ['all', 'Healthy', 'Stable', 'Attention Required', 'Critical'];

  return (
    <div className={`${salesFont.className} min-h-screen bg-background px-6 py-5 lg:px-8 xl:px-10 max-w-screen-2xl mx-auto`}>
      {/* Page Header */}
      <div className="mb-4">
        <div>
          <div data-zafeb-header="true" className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
            <div>
              <div className="flex items-center gap-2 mb-1">
                <Users size={20} className="text-neutral-800" />
                <h1 data-zafeb-type="page-title" className="text-2xl font-semibold tracking-tight text-neutral-900">Clients</h1>
              </div>
              <p data-zafeb-type="page-description" className="text-sm font-medium text-neutral-500 mt-1">Monitor client financial health, accounting status, and service activity.</p>
            </div>
            <div className="flex items-center gap-2">
              <input
                ref={fileInputRef}
                type="file"
                accept=".csv"
                className="hidden"
                onChange={handleImportFile}
              />
              <button
                onClick={handleImportClick}
                className="flex items-center gap-1.5 px-3 py-2 rounded-lg border border-neutral-300 bg-white text-sm font-medium text-neutral-700 shadow-sm hover:border-neutral-700 hover:bg-neutral-50 transition-colors"
              >
                <Upload size={14} />
                Import
              </button>
              <button
                onClick={handleExport}
                className="flex items-center gap-1.5 px-3 py-2 rounded-lg border border-neutral-300 bg-white text-sm font-medium text-neutral-700 shadow-sm hover:border-neutral-700 hover:bg-neutral-50 transition-colors"
              >
                <Download size={14} />
                Export
              </button>
              <button
                onClick={() => setShowAddModal(true)}
                className="flex items-center gap-1.5 px-3 py-2 rounded-lg border border-neutral-800 bg-neutral-800 text-sm font-semibold text-white shadow-sm hover:bg-neutral-700 transition-colors"
              >
                <Plus size={14} />
                Add Client
              </button>
            </div>
          </div>
        </div>
      </div>

      <div className="pt-5 space-y-6">
        {clientsLoading && (
          <div className="text-xs text-neutral-500 px-1">Memuat data klien...</div>
        )}
        {clientsError && (
          <div className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
            Gagal memuat data klien dari server: {clientsError}
          </div>
        )}
        {/* Portfolio Summary */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4">
          {[
            { label: 'Total Clients', value: portfolioSummary.total, color: 'text-neutral-900', bg: 'bg-white' },
            { label: 'Healthy', value: portfolioSummary.healthy, color: 'text-emerald-700', bg: 'bg-emerald-50' },
            { label: 'Stable', value: portfolioSummary.stable, color: 'text-neutral-900', bg: 'bg-blue-50' },
            { label: 'Needs Attention', value: portfolioSummary.attention, color: 'text-amber-600', bg: 'bg-amber-50' },
            { label: 'Critical', value: portfolioSummary.critical, color: 'text-red-600', bg: 'bg-red-50' },
            { label: 'Avg Health Score', value: portfolioSummary.avgHealth, color: 'text-violet-600', bg: 'bg-violet-50' },
          ].map(item => (
            <div key={`ps-${item.label}`} className="relative overflow-hidden rounded-[10px] border border-neutral-300 bg-white p-4 pt-5 shadow-sm transition-[border-color,box-shadow] duration-200 hover:border-neutral-700 hover:ring-1 hover:ring-neutral-700">
              <span className="absolute inset-x-0 top-0 h-0.5 bg-neutral-800" />
              <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-neutral-600">{item.label}</p>
              <p className="text-2xl font-semibold tabular-nums tracking-tight text-neutral-900">{item.value}</p>
            </div>
          ))}
        </div>

        {/* Health Distribution Visual */}
        <div className="card-elevated-md rounded-xl p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 data-zafeb-type="card-title" className="text-sm font-semibold text-neutral-900">Portfolio Health Distribution</h2>
            <p className="text-xs font-medium text-neutral-500">{clientList.length} clients · {fx(formatIDR(portfolioSummary.totalRevenue))} total revenue</p>
          </div>
          <div className="flex items-center gap-2 h-8">
            {[
              { status: 'Healthy', count: portfolioSummary.healthy, color: 'bg-emerald-500' },
              { status: 'Stable', count: portfolioSummary.stable, color: 'bg-neutral-700' },
              { status: 'Attention Required', count: portfolioSummary.attention, color: 'bg-amber-500' },
              { status: 'Critical', count: portfolioSummary.critical, color: 'bg-red-500' },
            ].map(item => (
              <div
                key={`dist-${item.status}`}
                onClick={() => setStatusFilter(item.status)}
                className={`${item.color} h-full rounded-lg flex items-center justify-center transition-all hover:opacity-90 cursor-pointer`}
                style={{ width: `${(item.count / clientList.length) * 100}%` }}
                title={`${item.status}: ${item.count} — click to filter`}
              >
                <span className="text-white text-xs font-semibold">{item.count}</span>
              </div>
            ))}
          </div>
          <div className="flex items-center gap-4 mt-3 flex-wrap">
            {[
              { label: 'Healthy', color: 'bg-emerald-500' },
              { label: 'Stable', color: 'bg-neutral-700' },
              { label: 'Attention Required', color: 'bg-amber-500' },
              { label: 'Critical', color: 'bg-red-500' },
            ].map(item => (
              <div key={`legend-${item.label}`} className="flex items-center gap-1.5">
                <div className={`w-2 h-2 rounded-full ${item.color}`} />
                <span className="text-xs text-neutral-500">{item.label}</span>
              </div>
            ))}
          </div>
        </div>

        {/* Toolbar */}
        <div className="flex flex-col sm:flex-row items-start sm:items-center gap-3">
          <div className="relative flex-1 max-w-xs">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
            <input
              type="text"
              placeholder="Search clients…"
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-3 py-2 text-sm shadow-sm border border-neutral-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-neutral-300 focus:border-neutral-700"
            />
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <ZafebSelect
              value={statusFilter}
              onChange={e => setStatusFilter(e.target.value)}
              className="text-sm border border-neutral-300 rounded-lg px-3 py-2 bg-white text-neutral-900 shadow-sm focus:outline-none focus:ring-2 focus:ring-neutral-300"
            >
              {statusOptions.map(s => (
                <option key={`sf-${s}`} value={s}>{s === 'all' ? 'All Statuses' : s}</option>
              ))}
            </ZafebSelect>

            <div className="flex items-center gap-1 bg-neutral-100 ring-1 ring-neutral-200 rounded-lg p-1">
              <button
                onClick={() => setViewMode('portfolio')}
                className={`p-1.5 rounded-md transition-colors ${viewMode === 'portfolio' ? 'bg-white shadow-sm text-neutral-900' : 'text-neutral-500 hover:text-neutral-900'}`}
                title="Portfolio view"
              >
                <LayoutGrid size={15} />
              </button>
              <button
                onClick={() => setViewMode('table')}
                className={`p-1.5 rounded-md transition-colors ${viewMode === 'table' ? 'bg-white shadow-sm text-neutral-900' : 'text-neutral-500 hover:text-neutral-900'}`}
                title="Table view"
              >
                <List size={15} />
              </button>
            </div>

            <span className="text-xs font-medium text-neutral-500">{filtered.length} clients</span>
          </div>
        </div>

        {/* Portfolio View */}
        {viewMode === 'portfolio' && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-4 gap-4">
            {filtered.map(client => (
              <ClientPortfolioCard
                key={client.id}
                client={client}
                onClick={() => setSelectedClient(client)}
                onEdit={() => setEditingClient(client)}
                onDelete={() => handleDeleteClient(client)}
              />
            ))}
            {filtered.length === 0 && (
              <div className="col-span-full flex flex-col items-center justify-center py-20 text-center">
                <div className="w-12 h-12 rounded-xl bg-neutral-100 flex items-center justify-center mb-3">
                  <Users size={24} className="text-neutral-500" />
                </div>
                <p className="text-sm font-medium text-neutral-900 mb-1">No clients found</p>
                <p className="text-xs text-neutral-500">Try adjusting your search or filter.</p>
              </div>
            )}
          </div>
        )}

        {/* Table View */}
        {viewMode === 'table' && (
          <div className="card-elevated-md rounded-xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="border-b border-neutral-300 bg-neutral-50">
                    {[
                      { label: 'Company', col: 'name' },
                      { label: 'Industry', col: null },
                      { label: 'Status', col: null },
                      { label: 'Revenue', col: 'revenue' },
                      { label: 'Net Profit', col: 'profit' },
                      { label: 'Cash', col: null },
                      { label: 'AR', col: null },
                      { label: 'AP', col: null },
                      { label: 'Tax Status', col: null },
                      { label: 'Health', col: 'health' },
                      { label: 'Accountant', col: null },
                      { label: '', col: null },
                    ].map((h, i) => (
                      <th
                        key={`th-${i}`}
                        onClick={() => h.col && toggleSort(h.col)}
                        className={`px-4 py-3 text-left text-[11px] font-semibold uppercase tracking-wide text-neutral-600 whitespace-nowrap ${h.col ? 'cursor-pointer hover:text-neutral-900' : ''}`}
                      >
                        <div className="flex items-center gap-1">
                          {h.label}
                          {h.col && sortCol === h.col && (
                            <ChevronDown size={11} className={`transition-transform ${sortDir === 'asc' ? 'rotate-180' : ''}`} />
                          )}
                        </div>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-200">
                  {paginated.map(client => (
                    <tr
                      key={client.id}
                      className="hover:bg-neutral-50 transition-colors group cursor-pointer"
                      onClick={() => setSelectedClient(client)}
                    >
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <div className="w-7 h-7 rounded-lg bg-neutral-100 ring-1 ring-neutral-200 flex items-center justify-center flex-shrink-0">
                            <Building2 size={13} className="text-neutral-700" />
                          </div>
                          <span className="text-sm font-medium text-neutral-900 whitespace-nowrap max-w-[160px] truncate">
                            {client.companyName}
                          </span>
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <span className="text-sm text-neutral-500 whitespace-nowrap">{client.industry}</span>
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={client.status} />
                      </td>
                      <td className="px-4 py-3">
                        <span className="text-sm tabular-nums font-medium text-neutral-900 whitespace-nowrap">
                          {fx(formatIDR(client.financials.revenue))}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <span className={`text-sm tabular-nums font-medium whitespace-nowrap ${client.financials.netProfit < 0 ? 'text-red-600' : 'text-neutral-900'}`}>
                          {fx(formatIDR(client.financials.netProfit))}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <span className="text-sm tabular-nums text-neutral-900 whitespace-nowrap">
                          {fx(formatIDR(client.financials.cash))}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <span className="text-sm tabular-nums text-neutral-900 whitespace-nowrap">
                          {fx(formatIDR(client.financials.ar))}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <span className="text-sm tabular-nums text-neutral-900 whitespace-nowrap">
                          {fx(formatIDR(client.financials.ap))}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <TaxBadge status={client.taxStatus} />
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <div className="w-12 h-2 bg-neutral-100 rounded-full overflow-hidden">
                            <div
                              className={`h-full rounded-full ${
                                client.healthScore.overall >= 80 ? 'bg-emerald-500' :
                                client.healthScore.overall >= 60 ? 'bg-neutral-700' :
                                client.healthScore.overall >= 40 ? 'bg-amber-500' : 'bg-red-500'
                              }`}
                              style={{ width: `${client.healthScore.overall}%` }}
                            />
                          </div>
                          <span className="text-sm tabular-nums font-semibold text-neutral-900">
                            {client.healthScore.overall}
                          </span>
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-1.5">
                          <div className="w-5 h-5 rounded-full bg-neutral-100 flex items-center justify-center text-[10px] font-semibold text-neutral-500">
                            {client.assignedAccountant.split(' ').map(n => n[0]).join('')}
                          </div>
                          <span className="text-xs text-neutral-500 whitespace-nowrap">
                            {client.assignedAccountant.split(' ')[0]}
                          </span>
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <button
                          onClick={e => { e.stopPropagation(); setSelectedClient(client); }}
                          className="opacity-0 group-hover:opacity-100 p-1.5 rounded-lg hover:bg-neutral-100 text-neutral-500 hover:text-neutral-900 transition-all"
                        >
                          <ChevronRight size={14} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="px-5 py-3 border-t border-neutral-200 bg-neutral-50 flex items-center justify-between">
              <p className="text-xs text-neutral-500">
                Showing {filtered.length === 0 ? 0 : (page - 1) * PAGE_SIZE + 1}–{Math.min(page * PAGE_SIZE, filtered.length)} of {filtered.length} clients
              </p>
              <div className="flex items-center gap-1">
                <button
                  onClick={() => setPage(p => Math.max(1, p - 1))}
                  disabled={page === 1}
                  className="w-7 h-7 rounded-md text-xs font-medium transition-colors text-neutral-500 hover:bg-neutral-100 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  ‹
                </button>
                {Array.from({ length: totalPages }, (_, i) => i + 1).map(p => (
                  <button
                    key={`page-${p}`}
                    onClick={() => setPage(p)}
                    className={`w-7 h-7 rounded-md text-xs font-medium transition-colors ${p === page ? 'bg-neutral-800 text-white' : 'text-neutral-500 hover:bg-neutral-100'}`}
                  >
                    {p}
                  </button>
                ))}
                <button
                  onClick={() => setPage(p => Math.min(totalPages, p + 1))}
                  disabled={page === totalPages}
                  className="w-7 h-7 rounded-md text-xs font-medium transition-colors text-neutral-500 hover:bg-neutral-100 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  ›
                </button>
              </div>
            </div>
          </div>
        )}
      </div>

      {selectedClient && (
        <ClientDetailDrawer client={selectedClient} onClose={() => setSelectedClient(null)} />
      )}

      {showAddModal && (
        <AddClientModal onClose={() => setShowAddModal(false)} onSubmit={handleAddClient} />
      )}

      {editingClient && (
        <AddClientModal
          initialClient={editingClient}
          onClose={() => setEditingClient(null)}
          onSubmit={handleUpdateClient}
        />
      )}
    </div>
  );
}