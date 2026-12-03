import React, { useState } from 'react';
import { Download, Sparkles } from 'lucide-react';
import { getJSON } from '../api/client';
import { useLoad } from '../api/money';
import { CategoryTrendChart } from '../components/Charts';
import { CategoryIcon } from '../components/CategoryIcon';
import { BarsChart, Card, CardHead, dayLabel, ErrorNote, inr, monthLabel, Note, PALETTE, rs, Select, Spinner, Stat, SubTabs } from '../components/ui';
import { formatINR } from '../utils/format';

type View = 'monthly' | 'category' | 'yearly' | 'networth' | 'story';

interface Txn {
  id: number;
  date: string;
  amount_paise: number;
  direction: string;
  raw_narration: string;
  counterparty_name: string;
  description: string;
}
interface ReportData {
  view: string;
  dataTo: string | null;
  months: string[];
  month?: string;
  incomplete?: boolean;
  rep?: {
    cur: { income: number; expenses: number; savings: number; savings_rate: number | null };
    prev: { income: number; expenses: number; savings: number; savings_rate: number | null };
    rows: { kind: string; name: string; cid: number; now: number; before: number }[];
    largest: Txn[];
  };
  cats?: { id: number; name: string; kind: string }[];
  cid?: number;
  cat?: { name: string; kind: string };
  series?: { label: string; amount: number }[];
  rows?: Txn[] | { label: string; income: number; expenses: number; savings: number; rate: number | null }[];
  fy?: number;
  fys?: number[];
  total?: { income: number; expenses: number; savings: number };
  hist?: { label: string; as_of: string; value: number; parts: Record<string, number>; complete: boolean }[];
}

interface Story {
  empty: boolean;
  rows: { label: string; income: number; spending: number; invested: number; saved: number; networth: number; partial: boolean }[];
  period: string;
  nw_now: number;
  nw_change: number;
  nw_from: string;
  inc12: number;
  sp12: number;
  inv12: number;
  saved12: number;
  rate12: number | null;
  avg_spend: number;
  where: [string, number][];
  where_total: number;
  built: [string, number][];
  built_total: number;
  highlights: [string, string, number, string][];
}

const pctChange = (now: number, before: number) => (before ? Math.round((100 * (now - before)) / Math.abs(before)) : null);
const payee = (t: Txn) => t.counterparty_name || t.description || t.raw_narration.slice(0, 40);

const MoneyStory: React.FC<{ isMobile: boolean }> = ({ isMobile }) => {
  const { data: d, error } = useLoad<Story>(() => getJSON('/insights'), []);
  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;
  if (d.empty) return <Note>Import a few months of statements to see your money story.</Note>;
  return (
    <div className="space-y-6">
      <Card>
        <div className="flex items-center gap-2 text-xs font-medium text-indigo-700">
          <Sparkles size={14} /> Your money story · {d.period}
        </div>
        <h2 className="mt-2 max-w-3xl font-display text-xl font-semibold leading-snug text-slate-900 [text-wrap:balance] sm:text-2xl">
          You are worth <span className="font-mono">{inr(d.nw_now)}</span>,{' '}
          {d.nw_change >= 0 ? 'up' : 'down'} <span className={`font-mono ${d.nw_change >= 0 ? 'text-emerald-700' : 'text-rose-600'}`}>{inr(Math.abs(d.nw_change))}</span> since {d.nw_from}.
          {d.rate12 !== null && <> You kept {d.rate12}% of what came in.</>}
        </h2>
      </Card>
      <div className={`grid gap-3 ${isMobile ? 'grid-cols-2' : 'grid-cols-4'}`}>
        <Stat label="Came in" value={inr(d.inc12)} />
        <Stat label="Spent" value={inr(d.sp12)} sub={`about ${inr(d.avg_spend)} a month`} />
        <Stat label="Invested" value={inr(d.inv12)} />
        <Stat label="Kept" value={inr(d.saved12)} tone="text-emerald-700" />
      </div>
      {d.rows.length > 1 && (
        <Card>
          <CardHead title="Month by month" />
          <div className="mt-4">
            <BarsChart
              labels={d.rows.map((r) => r.label + (r.partial ? '*' : ''))}
              series={[
                { name: 'Spent', color: '#D97706', values: d.rows.map((r) => rs(r.spending)) },
                { name: 'Invested', color: '#0D9488', values: d.rows.map((r) => rs(r.invested)) },
                { name: 'Kept', color: '#94A3B8', values: d.rows.map((r) => rs(Math.max(0, r.saved))) },
              ]}
              line={{ name: 'Came in', values: d.rows.map((r) => rs(r.income)) }}
            />
          </div>
        </Card>
      )}
      <div className={`grid gap-6 ${isMobile ? 'grid-cols-1' : 'grid-cols-2'}`}>
        <Card>
          <CardHead title="Where it went" sub={`${inr(d.where_total)} in all`} />
          <div className="mt-4 space-y-3">
            {d.where.map(([n, p], i) => (
              <div key={n}>
                <div className="flex items-baseline justify-between gap-3 text-xs">
                  <span className="inline-flex min-w-0 items-center gap-2 truncate font-medium text-slate-800">
                    <CategoryIcon category={n} size={13} /> {n}
                  </span>
                  <span className="shrink-0 font-mono tabular-nums">{inr(p)}</span>
                </div>
                <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-100">
                  <div className="h-full rounded-full" style={{ width: `${(100 * p) / Math.max(1, d.where_total)}%`, background: PALETTE[i % PALETTE.length] }} />
                </div>
              </div>
            ))}
          </div>
        </Card>
        <Card>
          <CardHead title="What you built" sub={`${inr(d.built_total)} invested in all`} />
          <div className="mt-4 divide-y divide-slate-100">
            {d.built.map(([n, p]) => (
              <div key={n} className="flex items-center justify-between gap-3 py-2.5 text-xs">
                <span className="truncate font-medium text-slate-800">{n}</span>
                <span className="shrink-0 font-mono font-semibold tabular-nums">{inr(p)}</span>
              </div>
            ))}
          </div>
          {d.highlights.length > 0 && (
            <div className="mt-4 space-y-2 border-t border-slate-100 pt-4">
              {d.highlights.map(([t, what, p, sub]) => (
                <div key={t} className="flex items-baseline justify-between gap-3 text-xs">
                  <span className="min-w-0">
                    <span className="block text-[11px] text-slate-500">{t}</span>
                    <span className="block truncate font-semibold text-slate-900">{what}</span>
                  </span>
                  <span className="shrink-0 text-right">
                    <span className="block font-mono font-semibold tabular-nums">{inr(p)}</span>
                    <span className="block text-[11px] text-slate-500">{sub}</span>
                  </span>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
};

export const ReportsView: React.FC<{ isMobile: boolean }> = ({ isMobile }) => {
  const [view, setView] = useState<View>('monthly');
  const [month, setMonth] = useState('');
  const [fy, setFy] = useState('');
  const [cat, setCat] = useState('');
  const { data: d, error, loading } = useLoad<ReportData | null>(
    () => (view === 'story' ? Promise.resolve(null) : getJSON('/reports', { view, month, fy, cat })),
    [view, month, fy, cat]
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SubTabs
          id="reports-tabs"
          value={view}
          onChange={setView}
          tabs={[
            { id: 'monthly', label: 'Monthly' },
            { id: 'category', label: 'By category' },
            { id: 'yearly', label: 'Yearly' },
            { id: 'networth', label: 'Net worth' },
            { id: 'story', label: 'Money story' },
          ]}
        />
        <a
          href="/transactions/export.csv"
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          <Download size={13} /> Export all transactions (CSV)
        </a>
      </div>

      {view === 'story' && <MoneyStory isMobile={isMobile} />}
      {view !== 'story' && error && <ErrorNote text={error} />}
      {view !== 'story' && !d && loading && <Spinner />}

      {view === 'monthly' && d?.rep && (() => {
        const r = d.rep;
        const rows = r.rows.filter((x) => x.now || x.before);
        return (
          <div className="space-y-6">
            <div className="flex flex-wrap items-center gap-2">
              <Select value={d.month} onChange={(e) => setMonth(e.target.value)} className="!w-auto !py-1.5 !text-xs">
                {d.months.map((m) => (
                  <option key={m} value={m}>
                    {monthLabel(m, true)}
                  </option>
                ))}
              </Select>
              {d.incomplete && <span className="text-[11px] text-amber-700">Statements don't cover the whole month yet.</span>}
            </div>
            <div className={`grid gap-3 ${isMobile ? 'grid-cols-2' : 'grid-cols-4'}`}>
              <Stat label="Came in" value={inr(r.cur.income)} sub={`before: ${inr(r.prev.income)}`} />
              <Stat label="Spent" value={inr(r.cur.expenses)} sub={`before: ${inr(r.prev.expenses)}`} />
              <Stat label="Kept" value={inr(r.cur.savings)} tone={r.cur.savings >= 0 ? 'text-emerald-700' : 'text-rose-600'} />
              <Stat label="Kept, of what came in" value={r.cur.savings_rate !== null ? `${Math.round(r.cur.savings_rate * 100)}%` : '–'} />
            </div>
            <div className={`grid gap-6 ${isMobile ? 'grid-cols-1' : 'grid-cols-12'}`}>
              <Card className={isMobile ? '' : 'col-span-7'}>
                <CardHead title="By category" sub="This month against the month before" />
                <div className="mt-3 divide-y divide-slate-100">
                  {rows.map((x) => {
                    const ch = pctChange(x.now, x.before);
                    return (
                      <button
                        key={`${x.kind}-${x.cid}`}
                        type="button"
                        onClick={() => {
                          setCat(String(x.cid));
                          setView('category');
                        }}
                        className="-mx-2 flex w-full items-center justify-between gap-3 rounded-lg px-2 py-2.5 text-left hover:bg-slate-50"
                      >
                        <span className="inline-flex min-w-0 items-center gap-2">
                          <CategoryIcon category={x.name} size={13} />
                          <span className="truncate text-xs font-medium text-slate-800">{x.name}</span>
                          {x.kind === 'income' && <span className="shrink-0 text-[10px] text-emerald-700">in</span>}
                        </span>
                        <span className="flex shrink-0 items-baseline gap-3">
                          <span className="font-mono text-xs font-semibold tabular-nums">{inr(x.now)}</span>
                          <span
                            className={`w-12 text-right font-mono text-[11px] tabular-nums ${
                              ch === null ? 'text-slate-400' : (x.kind === 'income') === ch > 0 ? 'text-emerald-700' : 'text-rose-600'
                            }`}
                          >
                            {ch === null ? 'new' : `${ch > 0 ? '+' : ''}${ch}%`}
                          </span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              </Card>
              <Card className={isMobile ? '' : 'col-span-5'}>
                <CardHead title="Largest payments" />
                <div className="mt-3 divide-y divide-slate-100">
                  {r.largest.map((t) => (
                    <div key={t.id} className="flex items-start justify-between gap-3 py-2.5">
                      <div className="min-w-0">
                        <div className="truncate text-xs font-semibold text-slate-900">{payee(t)}</div>
                        <div className="text-[11px] text-slate-500">{dayLabel(t.date)}</div>
                      </div>
                      <span className="shrink-0 font-mono text-xs font-semibold tabular-nums">{inr(t.amount_paise)}</span>
                    </div>
                  ))}
                </div>
              </Card>
            </div>
          </div>
        );
      })()}

      {view === 'category' && d?.series && (
        <div className="space-y-6">
          <Select value={String(d.cid)} onChange={(e) => setCat(e.target.value)} className="!w-auto !py-1.5 !text-xs">
            {(['expense', 'income'] as const).map((k) => (
              <optgroup key={k} label={k === 'expense' ? 'Spending' : 'Money in'}>
                {d.cats?.filter((c) => c.kind === k).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </optgroup>
            ))}
          </Select>
          <Card>
            <CardHead
              title={d.cat?.name ?? ''}
              sub={`Last 12 months · ${formatINR(d.series.reduce((s, x) => s + rs(x.amount), 0))} in all`}
            />
            <div className="mt-4">
              <CategoryTrendChart data={d.series.map((x) => ({ label: x.label, amount: rs(x.amount) }))} />
            </div>
          </Card>
          <Card>
            <CardHead title="The payments" />
            <div className="mt-3 divide-y divide-slate-100">
              {(d.rows as Txn[]).map((t) => (
                <div key={t.id} className="flex items-start justify-between gap-3 py-2.5">
                  <div className="min-w-0">
                    <div className="truncate text-xs font-semibold text-slate-900">{payee(t)}</div>
                    <div className="truncate font-mono text-[11px] text-slate-400">{t.raw_narration}</div>
                    <div className="text-[11px] text-slate-500">{dayLabel(t.date)}</div>
                  </div>
                  <span className="shrink-0 font-mono text-xs font-semibold tabular-nums">{inr(t.amount_paise)}</span>
                </div>
              ))}
              {(d.rows as Txn[]).length === 0 && <p className="py-4 text-xs text-slate-500">No payments in this category yet.</p>}
            </div>
          </Card>
        </div>
      )}

      {view === 'yearly' && d?.total && (() => {
        const rows = d.rows as { label: string; income: number; expenses: number; savings: number; rate: number | null }[];
        return (
          <div className="space-y-6">
            <Select value={String(d.fy)} onChange={(e) => setFy(e.target.value)} className="!w-auto !py-1.5 !text-xs">
              {d.fys?.map((y) => (
                <option key={y} value={y}>
                  FY {y}-{String((y + 1) % 100).padStart(2, '0')}
                </option>
              ))}
            </Select>
            <div className={`grid gap-3 ${isMobile ? 'grid-cols-1' : 'grid-cols-3'}`}>
              <Stat label="Came in" value={inr(d.total.income)} />
              <Stat label="Spent" value={inr(d.total.expenses)} />
              <Stat label="Kept" value={inr(d.total.savings)} tone="text-emerald-700" />
            </div>
            <Card>
              <CardHead title="April to March" />
              <div className="mt-4">
                <BarsChart
                  labels={rows.map((r) => r.label)}
                  series={[
                    { name: 'Spent', color: '#D97706', values: rows.map((r) => rs(r.expenses)) },
                    { name: 'Kept', color: '#0D9488', values: rows.map((r) => rs(Math.max(0, r.savings))) },
                  ]}
                  line={{ name: 'Came in', values: rows.map((r) => rs(r.income)) }}
                />
              </div>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="text-slate-500">
                    <tr>
                      <th className="py-2 font-medium">Month</th>
                      <th className="py-2 text-right font-medium">In</th>
                      <th className="py-2 text-right font-medium">Spent</th>
                      <th className="py-2 text-right font-medium">Kept</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                    {rows.map((r) => (
                      <tr key={r.label}>
                        <td className="py-2 font-sans">{r.label}</td>
                        <td className="py-2 text-right">{inr(r.income)}</td>
                        <td className="py-2 text-right">{inr(r.expenses)}</td>
                        <td className="py-2 text-right">{inr(r.savings)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          </div>
        );
      })()}

      {view === 'networth' && d?.hist && (() => {
        const h = d.hist;
        const last = h[h.length - 1];
        const parts = ['bank', 'investment', 'crypto', 'lent_outstanding'];
        const names: Record<string, string> = { bank: 'Bank', investment: 'Investments', crypto: 'Crypto', lent_outstanding: 'Lent out' };
        return (
          <div className="space-y-6">
            <div className={`grid gap-3 ${isMobile ? 'grid-cols-2' : 'grid-cols-4'}`}>
              <Stat label="Net worth now" value={inr(last?.value ?? 0)} />
              <Stat label="12 months ago" value={inr(h[0]?.value ?? 0)} />
              <Stat
                label="Change"
                value={inr((last?.value ?? 0) - (h[0]?.value ?? 0))}
                tone={(last?.value ?? 0) >= (h[0]?.value ?? 0) ? 'text-emerald-700' : 'text-rose-600'}
              />
              <Stat label="Card bills owed" value={inr(last?.parts.credit_card_outstanding ?? 0)} tone="text-rose-600" />
            </div>
            <Card>
              <CardHead title="Net worth, month by month" sub="What you have, less card bills and money you owe." />
              <div className="mt-4">
                <BarsChart
                  labels={h.map((x) => x.label + (x.complete ? '' : '*'))}
                  series={parts.map((p, i) => ({ name: names[p], color: PALETTE[i], values: h.map((x) => rs(x.parts[p] ?? 0)) }))}
                  line={{ name: 'Net worth', values: h.map((x) => rs(x.value)) }}
                />
              </div>
            </Card>
          </div>
        );
      })()}
    </div>
  );
};
