import React, { useState } from 'react';
import { motion } from 'motion/react';
import { ArrowRight, CheckCircle2, ChevronRight, ShieldCheck } from 'lucide-react';
import { PrimaryNav } from '../types/finance';
import { formatINR } from '../utils/format';
import { AllocationSlice, CashflowBreakdownBar, MonthlyTrendChart } from '../components/Charts';
import { AnimatedINR } from '../components/AnimatedNumber';
import { getJSON } from '../api/client';
import { useLoad } from '../api/money';
import { Btn, Card, dayLabel, ErrorNote, monthLabel, PALETTE, rs, Select, Spinner } from '../components/ui';

interface TodayData {
  empty: boolean;
  owner: string;
  months: string[];
  month: string;
  monthLabel: string;
  income: number;
  spend: [string, number][];
  spent: number;
  invested: number;
  repaid: number;
  kept: number;
  trend: { label: string; short: string; income: number; spent: number; invested: number; repaid: number }[];
  accounts: { name: string; group: string; balance: number; is_liability: boolean; as_of: string | null; href: string }[];
  total: number;
  owed: number;
  owe: number;
  people: { name: string; key: string; owes_me: boolean; amount: number }[];
  questions: number;
  needs: { kind: string; label: string; count: number }[];
  dataTo: string | null;
}

interface TodayViewProps {
  isMobile: boolean;
  onNavigate: (nav: PrimaryNav) => void;
  onOpenInboxKind: (kind: string) => void;
  onSelectAccount: (code: string) => void;
  onInspectCategory: (category: string) => void;
}

const codeOf = (href: string) => new URLSearchParams(href.split('?')[1] ?? '').get('acct') ?? '';

export const TodayView: React.FC<TodayViewProps> = ({
  isMobile,
  onNavigate,
  onOpenInboxKind,
  onSelectAccount,
  onInspectCategory,
}) => {
  const [month, setMonth] = useState('');
  const { data: d, error, loading } = useLoad<TodayData>(() => getJSON('/today', { month }), [month]);

  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;
  if (d.empty) {
    return (
      <Card>
        <h1 className="font-display text-xl font-semibold text-slate-900">Hello{d.owner ? `, ${d.owner}` : ''}</h1>
        <p className="mt-2 text-sm text-slate-600">
          Nothing here yet. Import your bank and card statements to see where your money goes.
        </p>
        <div className="mt-4">
          <Btn primary onClick={() => onNavigate('import')}>
            Import statements
          </Btn>
        </div>
      </Card>
    );
  }

  const income = rs(d.income);
  const spent = rs(d.spent);
  const invested = rs(d.invested);
  const repaid = rs(d.repaid);
  const kept = rs(d.kept);
  const pct = (v: number) => (income > 0 ? Math.round((100 * v) / income) : 0);
  const slices: AllocationSlice[] = [
    ...d.spend.map(([label, p], i) => ({
      id: label,
      label,
      amount: rs(p),
      color: label === 'Everything else' ? '#64748B' : PALETTE[i % PALETTE.length],
      percent: pct(rs(p)),
    })),
    ...(invested > 0 ? [{ id: 'inv', label: 'Invested', amount: invested, color: '#0D9488', percent: pct(invested) }] : []),
    ...(repaid > 0 ? [{ id: 'loan', label: 'Loans repaid', amount: repaid, color: '#7C3AED', percent: pct(repaid) }] : []),
    ...(kept > 0 ? [{ id: 'kept', label: 'Kept', amount: kept, color: '#CBD5E1', percent: pct(kept) }] : []),
  ];
  const topPerson = d.people.find((p) => p.owes_me);
  const recent = d.months.slice(0, 3).reverse();

  return (
    <div className="space-y-6">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-2 text-xs text-slate-500">
            {d.owner && <span className="truncate font-medium text-slate-700">Hello, {d.owner}</span>}
            <span aria-hidden="true">·</span>
            <span className="inline-flex shrink-0 items-center gap-1 text-emerald-700">
              <ShieldCheck size={13} /> On this device only
            </span>
          </div>
          <div className="flex items-center gap-2">
            <div className="inline-flex items-center rounded-lg border border-slate-200 bg-slate-50 p-0.5">
              {recent.map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setMonth(m)}
                  className={`relative whitespace-nowrap rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                    d.month === m ? 'text-slate-900' : 'text-slate-500 hover:text-slate-900'
                  }`}
                >
                  {d.month === m && (
                    <motion.span
                      layoutId="today-month-pill"
                      transition={{ type: 'spring', stiffness: 450, damping: 35 }}
                      className="absolute inset-0 rounded-md bg-white shadow-xs"
                    />
                  )}
                  <span className="relative z-10">{monthLabel(m)}</span>
                </button>
              ))}
            </div>
            {d.months.length > 3 && (
              <Select
                aria-label="Another month"
                value={recent.includes(d.month) ? '' : d.month}
                onChange={(e) => e.target.value && setMonth(e.target.value)}
                className="!w-auto !py-1 !text-xs"
              >
                <option value="">Earlier…</option>
                {d.months.slice(3).map((m) => (
                  <option key={m} value={m}>
                    {monthLabel(m, true)}
                  </option>
                ))}
              </Select>
            )}
          </div>
        </div>

        <h1 className="mt-3 max-w-3xl font-display text-2xl font-semibold tracking-tight text-slate-900 [text-wrap:balance] sm:text-[28px] sm:leading-[1.25]">
          You have <AnimatedINR value={rs(d.total)} className="font-mono" /> across {d.accounts.length} accounts.{' '}
          {topPerson && (
            <>
              {topPerson.name} owes you <AnimatedINR value={rs(topPerson.amount)} className="font-mono text-emerald-700" />,{' '}
            </>
          )}
          {d.questions > 0 ? (
            <>
              and <span className="text-indigo-600">{d.questions} questions</span> are waiting.
            </>
          ) : (
            <>and nothing is waiting for you.</>
          )}
        </h1>

        <div className="mt-5 flex flex-wrap items-center gap-3">
          {d.questions > 0 && (
            <motion.button
              type="button"
              whileTap={{ scale: 0.97 }}
              onClick={() => onNavigate('inbox')}
              className="inline-flex items-center gap-2 whitespace-nowrap rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-slate-800"
            >
              Answer {d.questions} questions <ArrowRight size={14} />
            </motion.button>
          )}
          {d.dataTo && (
            <span className="inline-flex items-center gap-1.5 text-xs text-slate-500">
              <CheckCircle2 size={14} className="shrink-0 text-emerald-600" />
              Statements complete up to {dayLabel(d.dataTo)} for every account
            </span>
          )}
        </div>
      </Card>

      <div className={`grid gap-6 ${isMobile ? 'grid-cols-1' : 'grid-cols-12'}`}>
        <div className={`min-w-0 space-y-6 ${isMobile ? '' : 'col-span-8'}`}>
          <Card>
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div className="min-w-0">
                <h2 className="font-display text-base font-semibold text-slate-900">
                  {income > 0 ? (
                    <>
                      Where {d.monthLabel.split(' ')[0]}&apos;s <span className="font-mono tabular-nums">{formatINR(income)}</span> went
                    </>
                  ) : (
                    d.monthLabel
                  )}
                </h2>
                {income > 0 && (
                  <p className="mt-0.5 text-xs text-slate-500">
                    Spent {formatINR(spent)} ({pct(spent)}%) · Invested {formatINR(invested)} ({pct(invested)}%) · Kept{' '}
                    <span className={`font-medium ${kept >= 0 ? 'text-emerald-700' : 'text-rose-600'}`}>
                      {formatINR(kept)} ({pct(kept)}%)
                    </span>
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => onNavigate('reports')}
                className="whitespace-nowrap text-xs font-medium text-indigo-600 hover:text-indigo-700"
              >
                Full report
              </button>
            </div>
            <div className="mt-5">
              {income > 0 ? (
                <CashflowBreakdownBar
                  income={income}
                  slices={slices}
                  isMobile={isMobile}
                  onSelectCategory={(cat) => {
                    if (!['Kept', 'Everything else', 'Invested', 'Loans repaid'].includes(cat)) onInspectCategory(cat);
                  }}
                />
              ) : (
                <p className="text-xs text-slate-500">Nothing came in this month yet.</p>
              )}
            </div>
          </Card>

          {d.trend.length > 1 && (
            <Card>
              <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
                <div>
                  <h2 className="font-display text-base font-semibold text-slate-900">Month by month</h2>
                  <p className="mt-0.5 text-xs text-slate-500">Is this month normal?</p>
                </div>
              </div>
              <MonthlyTrendChart
                data={d.trend.map((t) => ({
                  month: t.short,
                  income: rs(t.income),
                  spent: rs(t.spent),
                  invested: rs(t.invested),
                }))}
              />
            </Card>
          )}
        </div>

        <div className={`min-w-0 space-y-6 ${isMobile ? '' : 'col-span-4'}`}>
          <Card>
            <div className="flex items-center justify-between">
              <h2 className="font-display text-sm font-semibold text-slate-900">Needs your answer</h2>
              <button
                type="button"
                onClick={() => onNavigate('inbox')}
                className="whitespace-nowrap text-xs font-medium text-indigo-600 hover:text-indigo-700"
              >
                Open Inbox
              </button>
            </div>
            <div className="mt-3 divide-y divide-slate-100">
              {d.needs.length === 0 && <p className="py-3 text-xs text-slate-500">All answered.</p>}
              {d.needs.map((n) => (
                <button
                  key={n.kind}
                  type="button"
                  onClick={() => onOpenInboxKind(n.kind)}
                  className="-mx-2 flex w-full items-center justify-between gap-3 rounded-lg px-2 py-3 text-left transition-colors hover:bg-slate-50/80"
                >
                  <span className="text-xs font-medium text-slate-700">{n.label}</span>
                  <span className="inline-flex shrink-0 items-center gap-1.5 font-mono text-xs font-semibold text-amber-700 tabular-nums">
                    {n.count}
                    <ChevronRight size={14} className="text-slate-400" />
                  </span>
                </button>
              ))}
            </div>
          </Card>

          {d.people.length > 0 && (
            <Card>
              <div className="flex items-center justify-between">
                <h2 className="font-display text-sm font-semibold text-slate-900">Who owes what</h2>
                <button
                  type="button"
                  onClick={() => onNavigate('people')}
                  className="whitespace-nowrap text-xs font-medium text-indigo-600 hover:text-indigo-700"
                >
                  Open People
                </button>
              </div>
              <div className="mt-3 divide-y divide-slate-100">
                {d.people.map((p) => (
                  <button
                    key={p.key}
                    type="button"
                    onClick={() => onNavigate('people')}
                    className="-mx-2 flex w-full items-center justify-between gap-3 rounded-lg px-2 py-2.5 text-left hover:bg-slate-50/80"
                  >
                    <div className="min-w-0">
                      <div className="truncate text-xs font-semibold text-slate-900">{p.name}</div>
                      <div className="text-[12px] text-slate-500">{p.owes_me ? 'owes you' : 'you owe'}</div>
                    </div>
                    <span
                      className={`shrink-0 font-mono text-xs font-semibold tabular-nums ${p.owes_me ? 'text-emerald-700' : 'text-slate-700'}`}
                    >
                      {formatINR(rs(p.amount))}
                    </span>
                  </button>
                ))}
              </div>
            </Card>
          )}

          <Card>
            <div className="flex items-center justify-between">
              <h2 className="font-display text-sm font-semibold text-slate-900">Accounts</h2>
              <button
                type="button"
                onClick={() => onNavigate('money')}
                className="whitespace-nowrap text-xs font-medium text-indigo-600 hover:text-indigo-700"
              >
                Open Money
              </button>
            </div>
            <div className="mt-3 divide-y divide-slate-100">
              {d.accounts.map((a) => (
                <button
                  key={a.href}
                  type="button"
                  onClick={() => onSelectAccount(codeOf(a.href))}
                  className="-mx-2 flex w-full items-center justify-between gap-2 rounded-lg px-2 py-2.5 text-left hover:bg-slate-50/80"
                >
                  <div className="min-w-0">
                    <div className="truncate text-xs font-medium text-slate-900">{a.name}</div>
                    <div className="truncate text-[12px] text-slate-400">
                      {a.group}
                      {a.as_of ? ` · till ${dayLabel(a.as_of)}` : ''}
                    </div>
                  </div>
                  <div
                    className={`shrink-0 font-mono text-xs font-semibold tabular-nums ${
                      a.is_liability && a.balance > 0 ? 'text-rose-600' : 'text-slate-900'
                    }`}
                  >
                    {formatINR(rs(a.balance))}
                    {a.is_liability && a.balance > 0 && <span className="ml-1 font-sans text-[11px] font-medium">due</span>}
                  </div>
                </button>
              ))}
            </div>
          </Card>
        </div>
      </div>
      {loading && <div className="sr-only">Loading</div>}
    </div>
  );
};
