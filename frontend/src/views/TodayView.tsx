import React, { useState } from 'react';
import { motion } from 'motion/react';
import { ArrowRight, CheckCircle2, ChevronRight, ShieldCheck } from 'lucide-react';
import { AccountItem, InboxBucketId, InboxQuestionItem, PersonItem, PrimaryNav } from '../types/finance';
import { formatINR } from '../utils/format';
import { AllocationSlice, CashflowBreakdownBar, MonthlyTrendChart } from '../components/Charts';
import { AnimatedINR } from '../components/AnimatedNumber';

interface TodayViewProps {
  isMobile: boolean;
  accounts: AccountItem[];
  inboxItems: InboxQuestionItem[];
  unresolvedTotalCount: number;
  people: PersonItem[];
  onNavigate: (nav: PrimaryNav) => void;
  onOpenInboxBucket: (bucket: InboxBucketId) => void;
  onSelectAccount: (accountId: string) => void;
  onInspectCategory: (category: string) => void;
}

const MONTH_DATA: Record<
  string,
  {
    label: string;
    income: number;
    spent: number;
    invested: number;
    kept: number;
    slices: AllocationSlice[];
  }
> = {
  nov: {
    label: 'November 2026',
    income: 165323,
    spent: 76722,
    invested: 15000,
    kept: 73601,
    slices: [
      { id: 'rent', label: 'Rent & Housing', amount: 35000, color: '#4F46E5', percent: 21 },
      { id: 'misc', label: 'Miscellaneous', amount: 16000, color: '#D97706', percent: 10 },
      { id: 'travel', label: 'Travel', amount: 8640, color: '#DB2777', percent: 5 },
      { id: 'shop', label: 'Shopping', amount: 5098, color: '#0284C7', percent: 3 },
      { id: 'trans', label: 'Transport', amount: 3640, color: '#EA580C', percent: 2 },
      { id: 'other', label: 'Everything else', amount: 8344, color: '#64748B', percent: 5 },
      { id: 'inv', label: 'Investment', amount: 15000, color: '#0D9488', percent: 9 },
      { id: 'kept', label: 'Kept', amount: 73601, color: '#CBD5E1', percent: 45 },
    ],
  },
  oct: {
    label: 'October 2026',
    income: 165322,
    spent: 77082,
    invested: 15000,
    kept: 73240,
    slices: [
      { id: 'rent', label: 'Rent & Housing', amount: 35000, color: '#4F46E5', percent: 21 },
      { id: 'misc', label: 'Miscellaneous', amount: 16000, color: '#D97706', percent: 10 },
      { id: 'shop', label: 'Shopping', amount: 14098, color: '#0284C7', percent: 9 },
      { id: 'trans', label: 'Transport', amount: 3640, color: '#EA580C', percent: 2 },
      { id: 'other', label: 'Everything else', amount: 8344, color: '#64748B', percent: 5 },
      { id: 'inv', label: 'Investment', amount: 15000, color: '#0D9488', percent: 9 },
      { id: 'kept', label: 'Kept', amount: 73240, color: '#CBD5E1', percent: 44 },
    ],
  },
  sep: {
    label: 'September 2026',
    income: 165321,
    spent: 68082,
    invested: 15000,
    kept: 82239,
    slices: [
      { id: 'rent', label: 'Rent & Housing', amount: 35000, color: '#4F46E5', percent: 21 },
      { id: 'misc', label: 'Miscellaneous', amount: 16000, color: '#D97706', percent: 10 },
      { id: 'shop', label: 'Shopping', amount: 5098, color: '#0284C7', percent: 3 },
      { id: 'trans', label: 'Transport', amount: 3640, color: '#EA580C', percent: 2 },
      { id: 'other', label: 'Everything else', amount: 8344, color: '#64748B', percent: 5 },
      { id: 'inv', label: 'Investment', amount: 15000, color: '#0D9488', percent: 9 },
      { id: 'kept', label: 'Kept', amount: 82239, color: '#CBD5E1', percent: 50 },
    ],
  },
};

export const TodayView: React.FC<TodayViewProps> = ({
  isMobile,
  accounts,
  inboxItems,
  unresolvedTotalCount,
  people,
  onNavigate,
  onOpenInboxBucket,
  onSelectAccount,
  onInspectCategory,
}) => {
  const [selectedMonth, setSelectedMonth] = useState<'nov' | 'oct' | 'sep'>('nov');
  const current = MONTH_DATA[selectedMonth];

  const netAcrossAccounts = accounts.reduce(
    (sum, acc) => sum + (acc.isLiability ? -acc.balance : acc.balance),
    0
  );

  const sunita = people.find((p) => p.id === 'sunita');
  const whereCount = inboxItems.filter((i) => i.bucket === 'where').length;
  const payeeItemsLeft = Math.max(0, unresolvedTotalCount - whereCount - inboxItems.filter((i) => i.bucket === 'repeat').length - inboxItems.filter((i) => i.bucket === 'friends').length);
  const repeatCount = inboxItems.filter((i) => i.bucket === 'repeat').length;
  const friendsCount = inboxItems.filter((i) => i.bucket === 'friends').length;

  const keptPct = Math.round((current.kept / current.income) * 100);
  const invPct = Math.round((current.invested / current.income) * 100);
  const spentPct = Math.round((current.spent / current.income) * 100);

  return (
    <div className="space-y-6">
      {/* Editorial Hero Summary */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <span className="font-medium text-slate-700">Hello, Riya Kapoor</span>
            <span aria-hidden="true">·</span>
            <span className="inline-flex items-center gap-1 text-emerald-700">
              <ShieldCheck size={13} /> Local SQLite vault
            </span>
          </div>

          <div className="inline-flex items-center rounded-lg border border-slate-200 bg-slate-50 p-0.5">
            {(
              [
                { id: 'sep', label: 'Sep 26' },
                { id: 'oct', label: 'Oct 26' },
                { id: 'nov', label: 'Nov 26' },
              ] as const
            ).map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => setSelectedMonth(m.id)}
                className={`relative rounded-md px-2.5 py-1 text-xs font-medium transition-colors whitespace-nowrap ${
                  selectedMonth === m.id
                    ? 'text-slate-900'
                    : 'text-slate-500 hover:text-slate-900'
                }`}
              >
                {selectedMonth === m.id && (
                  <motion.span
                    layoutId="today-month-pill"
                    transition={{ type: 'spring', stiffness: 450, damping: 35 }}
                    className="absolute inset-0 rounded-md bg-white shadow-xs"
                  />
                )}
                <span className="relative z-10">{m.label}</span>
              </button>
            ))}
          </div>
        </div>

        <h1 className="mt-3 max-w-3xl font-display text-2xl font-semibold tracking-tight text-slate-900 sm:text-[28px] sm:leading-[1.25] [text-wrap:balance]">
          You have{' '}
          <AnimatedINR value={netAcrossAccounts} className="font-mono" /> across{' '}
          {accounts.length} accounts.{' '}
          {sunita && sunita.balance > 0 && (
            <>
              {sunita.name} owes you{' '}
              <AnimatedINR value={sunita.balance} className="font-mono text-emerald-700" />
              ,{' '}
            </>
          )}
          and{' '}
          <span className="text-indigo-600">{unresolvedTotalCount} questions</span>{' '}
          are waiting.
        </h1>

        <div className="mt-5 flex flex-wrap items-center gap-3">
          <motion.button
            type="button"
            whileTap={{ scale: 0.98 }}
            onClick={() => onNavigate('inbox')}
            className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-slate-800 whitespace-nowrap"
          >
            Answer {unresolvedTotalCount} questions
            <ArrowRight size={14} />
          </motion.button>
          <span className="inline-flex items-center gap-1.5 text-xs text-slate-500">
            <CheckCircle2 size={14} className="text-emerald-600 shrink-0" />
            Statements complete up to 30 Nov 2026 across accounts
          </span>
        </div>
      </section>

      {/* Main Responsive Grid */}
      <div className={`grid gap-6 ${isMobile ? 'grid-cols-1' : 'grid-cols-1 lg:grid-cols-12'}`}>
        {/* Primary Visual Column */}
        <div className={`space-y-6 ${isMobile ? '' : 'lg:col-span-8'}`}>
          {/* Cashflow Breakdown Card */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <h2 className="font-display text-base font-semibold text-slate-900">
                  Where {current.label.split(' ')[0]}&apos;s{' '}
                  <span className="font-mono tabular-nums">{formatINR(current.income)}</span> went
                </h2>
                <p className="mt-0.5 text-xs text-slate-500">
                  Spent {formatINR(current.spent)} ({spentPct}%) · Invested{' '}
                  {formatINR(current.invested)} ({invPct}%) · Kept{' '}
                  <span className="font-medium text-emerald-700">
                    {formatINR(current.kept)} ({keptPct}%)
                  </span>
                </p>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('reports')}
                className="text-xs font-medium text-indigo-600 hover:text-indigo-700 whitespace-nowrap"
              >
                Full report
              </button>
            </div>

            <div className="mt-5">
              <CashflowBreakdownBar
                income={current.income}
                slices={current.slices}
                isMobile={isMobile}
                onSelectCategory={(cat) => {
                  if (cat !== 'Kept' && cat !== 'Everything else') {
                    onInspectCategory(cat);
                  }
                }}
              />
            </div>
          </section>

          {/* Trend Comparison Card */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
            <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <h2 className="font-display text-base font-semibold text-slate-900">
                  Monthly flow (Sep – Nov 2026)
                </h2>
                <p className="mt-0.5 text-xs text-slate-500">
                  Months with imported statements · earlier months have no bank statements yet
                </p>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('import')}
                className="text-xs font-medium text-slate-500 hover:text-slate-900 whitespace-nowrap"
              >
                Add earlier months
              </button>
            </div>

            <MonthlyTrendChart
              data={[
                { month: 'Sep 26', income: 165321, spent: 68082, invested: 15000 },
                { month: 'Oct 26', income: 165322, spent: 77082, invested: 15000 },
                { month: 'Nov 26', income: 165323, spent: 76722, invested: 15000 },
              ]}
            />
          </section>
        </div>

        {/* Right Utility Rail */}
        <div className={`space-y-6 ${isMobile ? '' : 'lg:col-span-4'}`}>
          {/* Needs Your Answer */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5">
            <div className="flex items-center justify-between">
              <h2 className="font-display text-sm font-semibold text-slate-900">
                Needs your answer
              </h2>
              <button
                type="button"
                onClick={() => onNavigate('inbox')}
                className="text-xs font-medium text-indigo-600 hover:text-indigo-700 whitespace-nowrap"
              >
                Open Inbox
              </button>
            </div>

            <div className="mt-3 divide-y divide-slate-100">
              {[
                { id: 'where' as InboxBucketId, label: 'Where money went or came from', count: whereCount },
                { id: 'payees' as InboxBucketId, label: 'Payees to put in a category', count: payeeItemsLeft },
                { id: 'repeat' as InboxBucketId, label: 'Payments that repeat', count: repeatCount },
                { id: 'friends' as InboxBucketId, label: 'Money from friends', count: friendsCount },
              ].map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onOpenInboxBucket(item.id)}
                  className="flex w-full items-center justify-between gap-3 py-3 text-left transition-colors hover:bg-slate-50/80 -mx-2 px-2 rounded-lg"
                >
                  <span className="text-xs font-medium text-slate-700">{item.label}</span>
                  <span className="inline-flex items-center gap-1.5 font-mono text-xs font-semibold text-amber-700 tabular-nums shrink-0">
                    {item.count}
                    <ChevronRight size={14} className="text-slate-400" />
                  </span>
                </button>
              ))}
            </div>
          </section>

          {/* Who Owes What */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5">
            <div className="flex items-center justify-between">
              <h2 className="font-display text-sm font-semibold text-slate-900">Who owes what</h2>
              <button
                type="button"
                onClick={() => onNavigate('people')}
                className="text-xs font-medium text-indigo-600 hover:text-indigo-700 whitespace-nowrap"
              >
                Open People
              </button>
            </div>
            <div className="mt-3 divide-y divide-slate-100">
              {people
                .filter((p) => p.balance !== 0)
                .map((person) => (
                  <button
                    key={person.id}
                    type="button"
                    onClick={() => onNavigate('people')}
                    className="flex w-full items-center justify-between py-2.5 text-left hover:bg-slate-50/80 -mx-2 px-2 rounded-lg"
                  >
                    <div>
                      <div className="text-xs font-semibold text-slate-900">{person.name}</div>
                      <div className="text-[11px] text-slate-500">{person.statusText}</div>
                    </div>
                    <span
                      className={`font-mono text-xs font-semibold tabular-nums ${
                        person.balance > 0 ? 'text-emerald-700' : 'text-slate-700'
                      }`}
                    >
                      {formatINR(Math.abs(person.balance))}
                    </span>
                  </button>
                ))}
            </div>
          </section>

          {/* Accounts Snapshot */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5">
            <div className="flex items-center justify-between">
              <h2 className="font-display text-sm font-semibold text-slate-900">Accounts</h2>
              <button
                type="button"
                onClick={() => onNavigate('money')}
                className="text-xs font-medium text-indigo-600 hover:text-indigo-700 whitespace-nowrap"
              >
                Open Money
              </button>
            </div>

            <div className="mt-3 divide-y divide-slate-100">
              {accounts.slice(0, 6).map((acc) => (
                <button
                  key={acc.id}
                  type="button"
                  onClick={() => onSelectAccount(acc.id)}
                  className="flex w-full items-center justify-between gap-2 py-2.5 text-left hover:bg-slate-50/80 -mx-2 px-2 rounded-lg"
                >
                  <div className="min-w-0">
                    <div className="truncate text-xs font-medium text-slate-900">{acc.name}</div>
                    <div className="truncate text-[11px] text-slate-400">{acc.subtitle}</div>
                  </div>
                  <div className="text-right shrink-0">
                    <div
                      className={`font-mono text-xs font-semibold tabular-nums ${
                        acc.isLiability ? 'text-rose-600' : 'text-slate-900'
                      }`}
                    >
                      {formatINR(acc.balance)}
                      {acc.isLiability && (
                        <span className="ml-1 font-sans text-[10px] font-medium">due</span>
                      )}
                    </div>
                  </div>
                </button>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
};
