import React, { useState } from 'react';
import { Download, Sparkles } from 'lucide-react';
import {
  REPORT_CATEGORY_NOV,
  REPORT_YEARLY_FY,
} from '../data/hisabhData';
import { AccountItem, TransactionItem } from '../types/finance';
import { formatINR } from '../utils/format';
import { CategoryIcon } from '../components/CategoryIcon';
import { CategoryTrendChart, MonthlyTrendChart } from '../components/Charts';

interface ReportsViewProps {
  isMobile: boolean;
  accounts: AccountItem[];
  transactions: TransactionItem[];
  peopleOwed: number;
  onInspectTransaction: (tx: TransactionItem) => void;
}

export const ReportsView: React.FC<ReportsViewProps> = ({
  isMobile,
  accounts,
  transactions,
  peopleOwed,
  onInspectTransaction,
}) => {
  const [topSection, setTopSection] = useState<'reports' | 'story'>('reports');
  const [reportTab, setReportTab] = useState<'monthly' | 'yearly' | 'category' | 'networth'>('monthly');
  const [selectedCategory, setSelectedCategory] = useState('Food & Dining');
  const [exportedMessage, setExportedMessage] = useState(false);

  const exportCsv = () => {
    const header = 'Date,Payee,Account,Category,Kind,Direction,Amount\n';
    const rows = transactions
      .map(
        (t) =>
          `"${t.date}","${t.payee.replace(/"/g, '""')}","${t.accountName}","${t.category}","${t.kind}","${t.direction}",${t.amount}`
      )
      .join('\n');
    const blob = new Blob([header + rows], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'hisabh-transactions-nov-2026.csv';
    a.click();
    URL.revokeObjectURL(url);
    setExportedMessage(true);
    setTimeout(() => setExportedMessage(false), 2500);
  };

  const assetsBank = accounts
    .filter((a) => a.type === 'bank')
    .reduce((s, a) => s + a.balance, 0);
  const assetsInv = accounts
    .filter((a) => a.type === 'investment')
    .reduce((s, a) => s + a.balance, 0);
  const liabilities = accounts
    .filter((a) => a.isLiability)
    .reduce((s, a) => s + a.balance, 0);
  const totalNetWorth = assetsBank + assetsInv + peopleOwed - liabilities;

  const largestExpenses = transactions
    .filter((t) => t.kind === 'Expense')
    .sort((a, b) => b.amount - a.amount)
    .slice(0, 8);

  const catSeries =
    selectedCategory === 'Food & Dining'
      ? [
          { label: 'Sep 26', amount: 1400 },
          { label: 'Oct 26', amount: 1400 },
          { label: 'Nov 26', amount: 1400 },
        ]
      : selectedCategory === 'Shopping'
      ? [
          { label: 'Sep 26', amount: 5098 },
          { label: 'Oct 26', amount: 14098 },
          { label: 'Nov 26', amount: 5098 },
        ]
      : [
          { label: 'Sep 26', amount: 35000 },
          { label: 'Oct 26', amount: 35000 },
          { label: 'Nov 26', amount: 35000 },
        ];

  return (
    <div className="space-y-5">
      {/* Top Switch + CSV Export */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1">
          <button
            type="button"
            onClick={() => setTopSection('reports')}
            className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors whitespace-nowrap ${
              topSection === 'reports'
                ? 'bg-slate-900 text-white'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            Reports
          </button>
          <button
            type="button"
            onClick={() => setTopSection('story')}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors whitespace-nowrap ${
              topSection === 'story'
                ? 'bg-slate-900 text-white'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Sparkles size={13} /> Money story
          </button>
        </div>

        <button
          type="button"
          onClick={exportCsv}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 whitespace-nowrap"
        >
          <Download size={14} />
          {exportedMessage ? 'Downloaded CSV!' : 'Export CSV'}
        </button>
      </div>

      {topSection === 'story' ? (
        <div className="space-y-4">
          <section className="rounded-2xl border border-slate-200 bg-white p-6">
            <div className="text-xs font-medium text-indigo-600">November 2026 recap</div>
            <h2 className="mt-1 font-display text-2xl font-semibold text-slate-900 [text-wrap:balance]">
              You kept 54% of your income ({formatINR(88601)}) while maintaining your 23-month SIP streak.
            </h2>
            <p className="mt-2 max-w-2xl text-xs leading-relaxed text-slate-600">
              Total expenses stayed disciplined at {formatINR(76722)} (₹360 lower than October), even with a {formatINR(8640)} Goa flight booking on Axis credit card.
            </p>
          </section>

          <div className={`grid gap-4 ${isMobile ? 'grid-cols-1' : 'grid-cols-1 md:grid-cols-3'}`}>
            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <div className="text-xs text-slate-500">Top merchant</div>
              <div className="mt-1 font-display text-base font-semibold text-slate-900">
                NoBroker Rent
              </div>
              <div className="mt-1 font-mono text-lg font-bold text-slate-900 tabular-nums">
                {formatINR(35000)}
              </div>
              <div className="mt-1 text-[11px] text-slate-400">45.6% of total Nov expenses</div>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <div className="text-xs text-slate-500">Biggest month-on-month drop</div>
              <div className="mt-1 font-display text-base font-semibold text-slate-900">
                Shopping
              </div>
              <div className="mt-1 font-mono text-lg font-bold text-emerald-700 tabular-nums">
                -{formatINR(9000)}
              </div>
              <div className="mt-1 text-[11px] text-slate-400">Down from ₹14,098 in October</div>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <div className="text-xs text-slate-500">Pending friend offset</div>
              <div className="mt-1 font-display text-base font-semibold text-slate-900">
                Toit Brewpub ÷ 4
              </div>
              <div className="mt-1 font-mono text-lg font-bold text-indigo-700 tabular-nums">
                {formatINR(12000)}
              </div>
              <div className="mt-1 text-[11px] text-slate-400">Match splits to reduce Miscellaneous</div>
            </div>
          </div>
        </div>
      ) : (
        <>
          {/* Report sub-tabs */}
          <div className="-mx-1 flex items-center gap-1 overflow-x-auto px-1 no-scrollbar">
            <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1">
              {(
                [
                  { id: 'monthly', label: 'Monthly' },
                  { id: 'yearly', label: 'Yearly' },
                  { id: 'category', label: 'By category' },
                  { id: 'networth', label: 'Net worth' },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setReportTab(tab.id)}
                  className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors whitespace-nowrap shrink-0 ${
                    reportTab === tab.id
                      ? 'bg-slate-900 text-white'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>

          {reportTab === 'monthly' && (
            <div className="space-y-5">
              {/* 3 KPIs */}
              <div className={`grid gap-3 ${isMobile ? 'grid-cols-1' : 'grid-cols-3'}`}>
                <div className="rounded-2xl border border-slate-200 bg-white p-4">
                  <div className="text-xs text-slate-500">Income · Nov 2026</div>
                  <div className="mt-1 font-mono text-xl font-bold text-emerald-700 tabular-nums">
                    {formatINR(165323, { decimals: 2 })}
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-400">prev ₹1,65,322</div>
                </div>
                <div className="rounded-2xl border border-slate-200 bg-white p-4">
                  <div className="text-xs text-slate-500">Expenses · Nov 2026</div>
                  <div className="mt-1 font-mono text-xl font-bold text-slate-900 tabular-nums">
                    {formatINR(76722, { decimals: 2 })}
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-400">prev ₹77,082</div>
                </div>
                <div className="rounded-2xl border border-slate-200 bg-white p-4">
                  <div className="text-xs text-slate-500">Savings</div>
                  <div className="mt-1 font-mono text-xl font-bold text-indigo-700 tabular-nums">
                    {formatINR(88601, { decimals: 2 })}
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-500">54% of income</div>
                </div>
              </div>

              <div className={`grid gap-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-1 lg:grid-cols-12'}`}>
                {/* Category comparison */}
                <section className={`rounded-2xl border border-slate-200 bg-white p-5 ${isMobile ? '' : 'lg:col-span-7'}`}>
                  <h3 className="font-display text-sm font-semibold text-slate-900">By category</h3>
                  <div className="mt-3 divide-y divide-slate-100">
                    {REPORT_CATEGORY_NOV.map((row) => {
                      const diff = row.nov - row.oct;
                      return (
                        <div
                          key={row.category}
                          className="flex items-center justify-between gap-3 py-2.5"
                        >
                          <div className="flex items-center gap-2.5 min-w-0">
                            <CategoryIcon category={row.category} size={14} />
                            <div className="min-w-0">
                              <div className="truncate text-xs font-semibold text-slate-900">
                                {row.category}
                              </div>
                              <div className="text-[11px] text-slate-400">
                                {row.kind} · prev {formatINR(row.oct)}
                              </div>
                            </div>
                          </div>
                          <div className="text-right shrink-0">
                            <div className="font-mono text-xs font-semibold text-slate-900 tabular-nums">
                              {formatINR(row.nov)}
                            </div>
                            {diff !== 0 && (
                              <div
                                className={`font-mono text-[10px] tabular-nums ${
                                  diff > 0 && row.kind === 'Expense'
                                    ? 'text-rose-600'
                                    : 'text-emerald-700'
                                }`}
                              >
                                {diff > 0 ? `+${formatINR(diff)}` : formatINR(diff)}
                              </div>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </section>

                {/* Largest expenses */}
                <section className={`rounded-2xl border border-slate-200 bg-white p-5 ${isMobile ? '' : 'lg:col-span-5'}`}>
                  <h3 className="font-display text-sm font-semibold text-slate-900">
                    Largest expenses
                  </h3>
                  <div className="mt-3 divide-y divide-slate-100">
                    {largestExpenses.map((tx) => (
                      <button
                        key={tx.id}
                        type="button"
                        onClick={() => onInspectTransaction(tx)}
                        className="flex w-full items-center justify-between gap-2 py-2.5 text-left hover:bg-slate-50 -mx-2 px-2 rounded-lg"
                      >
                        <div className="min-w-0">
                          <div className="truncate text-xs font-semibold text-slate-900">
                            {tx.payee}
                          </div>
                          <div className="text-[11px] text-slate-400">
                            {tx.dateLabel} · {tx.category}
                          </div>
                        </div>
                        <span className="font-mono text-xs font-semibold text-slate-900 tabular-nums shrink-0">
                          {formatINR(tx.amount)}
                        </span>
                      </button>
                    ))}
                  </div>
                </section>
              </div>
            </div>
          )}

          {reportTab === 'yearly' && (
            <div className="space-y-5">
              <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
                <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
                  <div>
                    <h3 className="font-display text-base font-semibold text-slate-900">
                      FY 2026–27 (Active statement months)
                    </h3>
                    <p className="text-xs text-slate-500">
                      Total recorded: Income {formatINR(495966)} · Expenses {formatINR(221886)} · Savings {formatINR(274080)}
                    </p>
                  </div>
                </div>
                <MonthlyTrendChart
                  data={[
                    { month: 'Sep 26', income: 165321, spent: 68082, invested: 15000 },
                    { month: 'Oct 26', income: 165322, spent: 77082, invested: 15000 },
                    { month: 'Nov 26', income: 165323, spent: 76722, invested: 15000 },
                  ]}
                />
              </section>

              <section className="rounded-2xl border border-slate-200 bg-white p-5">
                <h3 className="mb-3 font-display text-sm font-semibold text-slate-900">
                  Full fiscal year ledger
                </h3>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 text-slate-500">
                      <tr>
                        <th className="py-2 font-medium">Month</th>
                        <th className="py-2 text-right font-medium">Income</th>
                        <th className="py-2 text-right font-medium">Expenses</th>
                        <th className="py-2 text-right font-medium">Savings</th>
                        <th className="py-2 text-right font-medium">Rate</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {REPORT_YEARLY_FY.map((row) => (
                        <tr key={row.month} className={row.income === 0 ? 'opacity-45' : ''}>
                          <td className="py-2.5 font-medium text-slate-900">{row.month}</td>
                          <td className="py-2.5 text-right font-mono text-emerald-700 tabular-nums">
                            {formatINR(row.income)}
                          </td>
                          <td className="py-2.5 text-right font-mono text-slate-800 tabular-nums">
                            {formatINR(row.expenses)}
                          </td>
                          <td className="py-2.5 text-right font-mono font-semibold text-slate-900 tabular-nums">
                            {formatINR(row.savings)}
                          </td>
                          <td className="py-2.5 text-right font-mono text-slate-500 tabular-nums">
                            {row.rate !== null ? `${row.rate}%` : '–'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
          )}

          {reportTab === 'category' && (
            <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="font-display text-base font-semibold text-slate-900">
                    Category trend · {selectedCategory}
                  </h3>
                  <p className="text-xs text-slate-500">
                    Scaled with 22% top headroom so bar peaks remain clean and legible
                  </p>
                </div>
                <select
                  value={selectedCategory}
                  onChange={(e) => setSelectedCategory(e.target.value)}
                  className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-800"
                >
                  <option value="Food & Dining">Food &amp; Dining</option>
                  <option value="Shopping">Shopping</option>
                  <option value="Rent & Housing">Rent &amp; Housing</option>
                </select>
              </div>
              <CategoryTrendChart data={catSeries} />
            </section>
          )}

          {reportTab === 'networth' && (
            <div className="space-y-5">
              <section className="rounded-2xl border border-slate-200 bg-white p-6">
                <div className="text-xs text-slate-500">Total net worth (as of 30 Nov 2026)</div>
                <div className="mt-1 font-mono text-3xl font-bold text-slate-900 tabular-nums">
                  {formatINR(totalNetWorth)}
                </div>

                <div className={`mt-5 grid gap-4 ${isMobile ? 'grid-cols-1' : 'grid-cols-4'}`}>
                  <div className="rounded-xl border border-slate-100 bg-slate-50/70 p-3.5">
                    <div className="text-[11px] text-slate-500">Bank cash</div>
                    <div className="mt-1 font-mono text-base font-semibold text-slate-900 tabular-nums">
                      {formatINR(assetsBank)}
                    </div>
                  </div>
                  <div className="rounded-xl border border-slate-100 bg-slate-50/70 p-3.5">
                    <div className="text-[11px] text-slate-500">Investments (at cost)</div>
                    <div className="mt-1 font-mono text-base font-semibold text-emerald-700 tabular-nums">
                      {formatINR(assetsInv)}
                    </div>
                  </div>
                  <div className="rounded-xl border border-slate-100 bg-slate-50/70 p-3.5">
                    <div className="text-[11px] text-slate-500">Friends owe you</div>
                    <div className="mt-1 font-mono text-base font-semibold text-indigo-700 tabular-nums">
                      {formatINR(peopleOwed)}
                    </div>
                  </div>
                  <div className="rounded-xl border border-rose-100 bg-rose-50/50 p-3.5">
                    <div className="text-[11px] text-rose-700">Credit card dues</div>
                    <div className="mt-1 font-mono text-base font-semibold text-rose-700 tabular-nums">
                      -{formatINR(liabilities)}
                    </div>
                  </div>
                </div>
              </section>
            </div>
          )}
        </>
      )}
    </div>
  );
};
