import React, { useEffect, useState } from 'react';
import { Pencil, Plus, Repeat, Target, Trash2 } from 'lucide-react';
import { getJSON, postForm } from '../api/client';
import { useLoad } from '../api/money';
import {
  BarsChart,
  Btn,
  Card,
  CardHead,
  dayLabel,
  Empty,
  ErrorNote,
  Field,
  inr,
  Input,
  Meter,
  monthLabel,
  Note,
  rs,
  Select,
  Spinner,
  SubTabs,
} from '../components/ui';
import { formatINR } from '../utils/format';
import { FinancialPlan } from './FinancialPlan';

type Tab = 'plan' | 'budgets' | 'goals';

interface Props {
  isMobile: boolean;
  onToast: (m: string) => void;
}

const useAct = (onToast: (m: string) => void, after: () => void) => {
  const [busy, setBusy] = useState<string | null>(null);
  const act = async (key: string, action: string, fields: [string, string][]) => {
    setBusy(key);
    try {
      const m = await postForm(action, fields);
      if (m) onToast(m);
      after();
      return true;
    } catch (e) {
      onToast(String((e as Error).message));
      return false;
    } finally {
      setBusy(null);
    }
  };
  return { busy, act };
};

// ---------------------------------------------------------------- budgets + payments that repeat
interface BudgetsData {
  month: string;
  months: string[];
  progress: {
    rows: {
      budget: { id: number; category_id: number | null; amount_paise: number };
      name: string;
      spent: number;
      left: number;
      pct: number;
      level: 'ok' | 'warn' | 'over';
    }[];
    expenses: number;
    unbudgeted: [string, number][];
  };
  categories: { id: number; name: string }[];
  recur: {
    item: { id: number; name: string; amount_paise: number; direction: string };
    date: string;
    seen: unknown;
    state: string;
  }[];
  suggestions: {
    name: string;
    key: string;
    direction: string;
    account_id: number;
    account: string;
    txn_type: string;
    category_id: number | null;
    amount: number;
    frequency: string;
    day: number;
    count: number;
    last: string;
  }[];
  items: {
    id: number;
    name: string;
    amount_paise: number;
    direction: string;
    frequency: string;
    day: number;
    is_active: boolean;
    category: string;
    source: string;
  }[];
  dataTo: string | null;
}

const Budgets: React.FC<Props> = ({ isMobile, onToast }) => {
  const [month, setMonth] = useState('');
  const [reload, setReload] = useState(0);
  const { data: d, error } = useLoad<BudgetsData>(() => getJSON('/budgets', { month }), [month, reload]);
  const { busy, act } = useAct(onToast, () => setReload((r) => r + 1));
  const [edit, setEdit] = useState(false);
  const [limits, setLimits] = useState<Record<string, string>>({});
  const [picks, setPicks] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (!d) return;
    const cur: Record<string, string> = {};
    for (const r of d.progress.rows)
      cur[r.budget.category_id === null ? 'all' : String(r.budget.category_id)] = String(rs(r.budget.amount_paise));
    setLimits(cur);
  }, [d]);

  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;
  const pickValue = (s: BudgetsData['suggestions'][number]) =>
    [s.key, s.direction, s.account_id, s.txn_type, s.category_id ?? '', s.amount, s.frequency, s.day, s.name].join('|');

  return (
    <div className="space-y-6">
      <Card>
        <CardHead
          title={`Budgets · ${monthLabel(d.month, true)}`}
          sub={`Spent ${inr(d.progress.expenses)} this month. Budgets apply to every month.`}
          right={
            <>
              <Select value={d.month} onChange={(e) => setMonth(e.target.value)} className="!w-auto !py-1.5 !text-xs">
                {d.months.map((m) => (
                  <option key={m} value={m}>
                    {monthLabel(m, true)}
                  </option>
                ))}
              </Select>
              <Btn onClick={() => setEdit((e) => !e)}>
                <Pencil size={13} /> {edit ? 'Close' : 'Set budgets'}
              </Btn>
            </>
          }
        />
        {d.progress.rows.length === 0 && !edit && (
          <Empty title="No budgets yet">
            Set a monthly limit for the categories you care about; each month is checked against your statements.
          </Empty>
        )}
        <div className="mt-4 space-y-4">
          {d.progress.rows.map((r) => (
            <div key={r.budget.id}>
              <div className="flex items-baseline justify-between gap-3 text-xs">
                <span className="min-w-0 truncate font-semibold text-slate-900">{r.name}</span>
                <span className="shrink-0 font-mono tabular-nums text-slate-600">
                  {inr(r.spent)} <span className="text-slate-400">of {inr(r.budget.amount_paise)}</span>
                </span>
              </div>
              <div className="mt-1.5">
                <Meter pct={r.pct} level={r.level} />
              </div>
              <div className={`mt-1 text-[12px] ${r.left < 0 ? 'text-rose-600' : 'text-slate-500'}`}>
                {r.left < 0 ? `${inr(-r.left)} over` : `${inr(r.left)} left`}
              </div>
            </div>
          ))}
        </div>
        {d.progress.unbudgeted.length > 0 && !edit && (
          <div className="mt-5 border-t border-slate-100 pt-4">
            <div className="text-[12px] font-semibold text-slate-400">Spent with no budget</div>
            <div className="mt-2 flex flex-wrap gap-2">
              {d.progress.unbudgeted.map(([n, p]) => (
                <span key={n} className="rounded-lg bg-slate-50 px-2.5 py-1 text-[12px] text-slate-600">
                  {n} <span className="font-mono">{inr(p)}</span>
                </span>
              ))}
            </div>
          </div>
        )}
        {edit && (
          <div className="mt-5 border-t border-slate-100 pt-4">
            <div className={`grid gap-3 ${isMobile ? 'grid-cols-1' : 'grid-cols-3'}`}>
              {[
                { id: 'all', name: 'Overall (all spending)' },
                ...d.categories.map((c) => ({ id: String(c.id), name: c.name })),
              ].map((c) => (
                <Field key={c.id} label={c.name}>
                  <Input
                    inputMode="numeric"
                    placeholder="no budget"
                    value={limits[c.id] ?? ''}
                    onChange={(e) => setLimits((l) => ({ ...l, [c.id]: e.target.value }))}
                  />
                </Field>
              ))}
            </div>
            <div className="mt-4 flex gap-2">
              <Btn
                primary
                busy={busy === 'budgets'}
                onClick={async () => {
                  const fields: [string, string][] = [['b_all', limits.all ?? '']];
                  for (const c of d.categories) fields.push([`b_${c.id}`, limits[String(c.id)] ?? '']);
                  if (await act('budgets', '/budgets/save', fields)) setEdit(false);
                }}
              >
                Save budgets
              </Btn>
              <Btn onClick={() => setEdit(false)}>Cancel</Btn>
            </div>
          </div>
        )}
      </Card>

      <Card>
        <CardHead
          title={
            <span className="inline-flex items-center gap-2">
              <Repeat size={15} /> Payments that repeat
            </span>
          }
          sub="Salary, rent, SIPs, EMIs: what is due, and what has not shown up."
        />
        {d.recur.length > 0 && (
          <div className="mt-4 divide-y divide-slate-100">
            {d.recur.map((r, i) => (
              <div key={i} className="flex items-center justify-between gap-3 py-2.5">
                <div className="min-w-0">
                  <div className="truncate text-xs font-semibold text-slate-900">{r.item.name}</div>
                  <div className={`text-[12px] ${r.state === 'missing' ? 'font-medium text-amber-700' : 'text-slate-500'}`}>
                    {r.state === 'seen' ? 'Seen' : r.state === 'missing' ? 'Not seen yet' : 'Expected'} · {dayLabel(r.date)}
                  </div>
                </div>
                <span
                  className={`shrink-0 font-mono text-xs font-semibold tabular-nums ${r.item.direction === 'in' ? 'text-emerald-700' : ''}`}
                >
                  {inr(r.item.amount_paise)}
                </span>
              </div>
            ))}
          </div>
        )}
        {d.items.length > 0 && (
          <div className="mt-4 border-t border-slate-100 pt-3">
            <div className="text-[12px] font-semibold text-slate-400">Saved ({d.items.length})</div>
            <div className="mt-1 divide-y divide-slate-100">
              {d.items.map((it) => (
                <div key={it.id} className="flex items-center justify-between gap-3 py-2.5">
                  <div className={`min-w-0 ${it.is_active ? '' : 'opacity-50'}`}>
                    <div className="truncate text-xs font-semibold text-slate-900">{it.name}</div>
                    <div className="truncate text-[12px] text-slate-500">
                      {it.frequency}, day {it.day} · {inr(it.amount_paise)}
                      {it.category ? ` · ${it.category}` : ''}
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <Btn small busy={busy === `t${it.id}`} onClick={() => act(`t${it.id}`, `/recurring/${it.id}/toggle`, [])}>
                      {it.is_active ? 'Pause' : 'Resume'}
                    </Btn>
                    <button
                      type="button"
                      aria-label={`Delete ${it.name}`}
                      onClick={() => act(`d${it.id}`, `/recurring/${it.id}/delete`, [])}
                      className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
        {d.suggestions.length > 0 && (
          <div className="mt-4 border-t border-slate-100 pt-3">
            <div className="text-[12px] font-semibold text-slate-400">Found in your statements</div>
            <div className="mt-1 divide-y divide-slate-100">
              {d.suggestions.map((s) => {
                const v = pickValue(s);
                return (
                  <label key={v} className="flex cursor-pointer items-center justify-between gap-3 py-2.5">
                    <span className="flex min-w-0 items-start gap-2.5">
                      <input
                        type="checkbox"
                        checked={!!picks[v]}
                        onChange={(e) => setPicks((p) => ({ ...p, [v]: e.target.checked }))}
                        className="mt-0.5 h-4 w-4 shrink-0 rounded border-slate-300 text-indigo-600"
                      />
                      <span className="min-w-0">
                        <span className="block truncate text-xs font-semibold text-slate-900">{s.name}</span>
                        <span className="block truncate text-[12px] text-slate-500">
                          {s.frequency}, around day {s.day} · {s.count} times · {s.account}
                        </span>
                      </span>
                    </span>
                    <span
                      className={`shrink-0 font-mono text-xs font-semibold tabular-nums ${s.direction === 'in' ? 'text-emerald-700' : ''}`}
                    >
                      {inr(s.amount)}
                    </span>
                  </label>
                );
              })}
            </div>
            <div className="mt-3">
              <Btn
                primary
                busy={busy === 'rec'}
                disabled={!Object.values(picks).some(Boolean)}
                onClick={() =>
                  act(
                    'rec',
                    '/recurring/add',
                    Object.entries(picks)
                      .filter(([, on]) => on)
                      .map(([v]) => ['pick', v] as [string, string]),
                  ).then(() => setPicks({}))
                }
              >
                <Plus size={13} /> Track the ticked ones
              </Btn>
            </div>
          </div>
        )}
        {!d.recur.length && !d.items.length && !d.suggestions.length && <Empty title="Nothing repeats yet" />}
      </Card>
    </div>
  );
};

// ---------------------------------------------------------------- goals
interface GoalsData {
  goals: {
    id: number;
    name: string;
    target_paise: number;
    target_date: string | null;
    manual_paise: number;
    account_ids: string;
    note: string;
    progress: { saved: number; remaining: number; pct: number; months: number | null; monthly: number | null };
  }[];
  accounts: { id: number; name: string; kind: string; balance: number }[];
}
const SAVINGS = ['bank', 'fd', 'investment', 'crypto', 'cash'];

const Goals: React.FC<Props> = ({ isMobile, onToast }) => {
  const [reload, setReload] = useState(0);
  const { data: d, error } = useLoad<GoalsData>(() => getJSON('/goals'), [reload]);
  const { busy, act } = useAct(onToast, () => setReload((r) => r + 1));
  const blank = { id: '', name: '', target: '', date: '', manual: '', note: '', accounts: [] as string[] };
  const [form, setForm] = useState<typeof blank | null>(null);

  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;
  const save = async () => {
    if (!form) return;
    const fields: [string, string][] = [
      ['id', form.id],
      ['name', form.name],
      ['target', form.target],
      ['target_date', form.date],
      ['manual', form.manual || '0'],
      ['note', form.note],
      ...form.accounts.map((a) => ['accounts', a] as [string, string]),
    ];
    if (await act('save', '/goals/save', fields)) setForm(null);
  };

  return (
    <div className="space-y-6">
      <div className="flex justify-end">
        <Btn primary onClick={() => setForm(blank)}>
          <Plus size={13} /> Add a goal
        </Btn>
      </div>
      {form && (
        <Card>
          <CardHead
            title={form.id ? 'Edit goal' : 'New goal'}
            sub="Savings toward it come from the accounts you link, plus anything saved elsewhere."
          />
          <div className={`mt-4 grid gap-3 ${isMobile ? 'grid-cols-1' : 'grid-cols-2'}`}>
            <Field label="Name">
              <Input
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="e.g. Emergency fund"
              />
            </Field>
            <Field label="Target (₹)">
              <Input inputMode="numeric" value={form.target} onChange={(e) => setForm({ ...form, target: e.target.value })} />
            </Field>
            <Field label="By (optional)">
              <Input type="date" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} />
            </Field>
            <Field label="Saved outside these accounts (₹)">
              <Input inputMode="numeric" value={form.manual} onChange={(e) => setForm({ ...form, manual: e.target.value })} />
            </Field>
            <Field label="Note" className={isMobile ? '' : 'col-span-2'}>
              <Input value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
            </Field>
          </div>
          <div className="mt-4">
            <div className="mb-1.5 text-xs font-medium text-slate-700">Count these accounts</div>
            <div className="flex flex-wrap gap-2">
              {d.accounts
                .filter((a) => SAVINGS.includes(a.kind))
                .map((a) => {
                  const on = form.accounts.includes(String(a.id));
                  return (
                    <button
                      key={a.id}
                      type="button"
                      onClick={() =>
                        setForm({
                          ...form,
                          accounts: on ? form.accounts.filter((x) => x !== String(a.id)) : [...form.accounts, String(a.id)],
                        })
                      }
                      className={`rounded-lg px-3 py-1.5 text-xs font-medium ${on ? 'bg-indigo-600 text-white' : 'border border-slate-200 text-slate-600 hover:bg-slate-50'}`}
                    >
                      {a.name} <span className="font-mono opacity-80">{inr(a.balance)}</span>
                    </button>
                  );
                })}
            </div>
          </div>
          <div className="mt-4 flex gap-2">
            <Btn primary busy={busy === 'save'} onClick={save} disabled={!form.name.trim() || !form.target}>
              Save goal
            </Btn>
            <Btn onClick={() => setForm(null)}>Cancel</Btn>
          </div>
        </Card>
      )}
      {d.goals.length === 0 && !form && (
        <Card>
          <Empty title="No goals yet">
            A goal has a target and, if you like, a date; it shows how much to put away each month.
          </Empty>
        </Card>
      )}
      <div className={`grid gap-4 ${isMobile ? 'grid-cols-1' : 'grid-cols-2'}`}>
        {d.goals.map((g) => (
          <Card key={g.id}>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                  <Target size={15} className="shrink-0 text-indigo-600" /> <span className="truncate">{g.name}</span>
                </div>
                <div className="mt-0.5 text-[12px] text-slate-500">
                  {g.target_date ? `By ${dayLabel(g.target_date)}` : 'No date'}
                  {g.note ? ` · ${g.note}` : ''}
                </div>
              </div>
              <div className="flex shrink-0 gap-1">
                <button
                  type="button"
                  aria-label="Edit"
                  onClick={() =>
                    setForm({
                      id: String(g.id),
                      name: g.name,
                      target: String(rs(g.target_paise)),
                      date: g.target_date ?? '',
                      manual: g.manual_paise ? String(rs(g.manual_paise)) : '',
                      note: g.note ?? '',
                      accounts: (g.account_ids || '').split(',').filter(Boolean),
                    })
                  }
                  className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                >
                  <Pencil size={14} />
                </button>
                <button
                  type="button"
                  aria-label="Delete"
                  onClick={() => act(`del${g.id}`, `/goals/${g.id}/delete`, [])}
                  className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                >
                  <Trash2 size={14} />
                </button>
              </div>
            </div>
            <div className="mt-3 flex items-baseline justify-between text-xs">
              <span className="font-mono font-semibold tabular-nums">{inr(g.progress.saved)}</span>
              <span className="text-slate-500">
                of {inr(g.target_paise)} · {Math.round(g.progress.pct * 100)}%
              </span>
            </div>
            <div className="mt-1.5">
              <Meter pct={g.progress.pct} level={g.progress.pct >= 1 ? 'ok' : 'ok'} />
            </div>
            {g.progress.monthly !== null && g.progress.remaining > 0 && (
              <p className="mt-2 text-[12px] text-slate-500">
                Put away about <strong className="font-mono text-slate-800">{inr(g.progress.monthly)}</strong> a month to get
                there.
              </p>
            )}
          </Card>
        ))}
      </div>
    </div>
  );
};

// ---------------------------------------------------------------- my plan (a plan file the owner keeps)
interface PlanData {
  empty: boolean;
  nw?: number;
  plan_now?: number | null;
  age_now?: number | null;
  retire_age?: number;
  years_left?: number;
  plan_inv?: number;
  inv_tot?: number[];
  labels?: string[];
  budgets?: {
    name: string;
    monthly: number | null;
    yearly: number | null;
    actual: number[];
    year: number;
    note: string;
    cats: string[];
  }[];
  invest?: { name: string; monthly: number; actual: number[]; note: string }[];
  goals?: [GoalsData['goals'][number], GoalsData['goals'][number]['progress']][];
  future?: { name: string; year: number; amount: number }[];
  path?: [number, number][];
  p?: { retire_corpus?: number; source?: string };
}

const MyPlan: React.FC<Props & { onGo: (t: Tab) => void; compact?: boolean }> = ({ isMobile, onToast, onGo, compact }) => {
  const [reload, setReload] = useState(0);
  const { data: d, error } = useLoad<PlanData>(() => getJSON('/plan'), [reload]);
  const { busy, act } = useAct(onToast, () => setReload((r) => r + 1));
  const [edit, setEdit] = useState<Record<string, string> | null>(null);

  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;
  if (d.empty && compact) return null; // the financial plan above has its own start
  if (d.empty) {
    return (
      <Card>
        <CardHead
          title="Start your plan"
          sub="Set a monthly budget for the categories you care about, and add a goal with a target and a date. Each month is then checked against your real statements."
        />
        <div className="mt-4 flex flex-wrap gap-2">
          <Btn primary onClick={() => onGo('budgets')}>
            Set monthly budgets
          </Btn>
          <Btn onClick={() => onGo('goals')}>Add a goal</Btn>
        </div>
      </Card>
    );
  }
  const labels = d.labels ?? [];
  const last = labels.length - 1;
  return (
    <div className="space-y-6">
      {!compact && (
        <div className={`grid gap-3 ${isMobile ? 'grid-cols-2' : 'grid-cols-4'}`}>
          <Card className="col-span-2 sm:col-span-1">
            <div className="text-[12px] text-slate-500">Net worth today</div>
            <div className="mt-1 font-mono text-xl font-bold tabular-nums">{inr(d.nw ?? 0)}</div>
            {d.plan_now ? (
              <div className={`mt-1 text-[12px] ${(d.nw ?? 0) >= d.plan_now ? 'text-emerald-700' : 'text-rose-600'}`}>
                {(d.nw ?? 0) >= d.plan_now ? 'Ahead of plan by ' : 'Behind plan by '}
                {inr(Math.abs((d.nw ?? 0) - d.plan_now))}
              </div>
            ) : null}
          </Card>
          <Card>
            <div className="text-[12px] text-slate-500">Retire at</div>
            <div className="mt-1 font-mono text-xl font-bold">{d.retire_age}</div>
            <div className="text-[12px] text-slate-500">{d.years_left} years to go</div>
          </Card>
          <Card>
            <div className="text-[12px] text-slate-500">Target corpus</div>
            <div className="mt-1 font-mono text-xl font-bold">{formatINR(d.p?.retire_corpus ?? 0)}</div>
          </Card>
          <Card>
            <div className="text-[12px] text-slate-500">Invest a month</div>
            <div className="mt-1 font-mono text-xl font-bold">{inr(d.plan_inv ?? 0)}</div>
            <div className="text-[12px] text-slate-500">last month {inr(d.inv_tot?.[last - 1] ?? 0)}</div>
          </Card>
        </div>
      )}

      <Card>
        <CardHead
          title={`This month · ${labels[last] ?? ''}`}
          sub={d.p?.source}
          right={<Btn onClick={() => setEdit(edit ? null : {})}>{edit ? 'Close' : 'Edit budgets'}</Btn>}
        />
        <div className={`mt-4 grid gap-4 ${isMobile ? 'grid-cols-1' : 'grid-cols-2 lg:grid-cols-3'}`}>
          {(d.budgets ?? []).map((b, i) => {
            const yearly = b.yearly !== null && b.yearly !== undefined;
            const now = yearly ? b.year : (b.actual[last] ?? 0);
            const lim = yearly ? b.yearly : b.monthly;
            return (
              <div key={b.name} className="rounded-xl border border-slate-200 p-3.5">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="truncate text-xs font-semibold text-slate-900">{b.name}</span>
                  {lim === null || lim === undefined ? <span className="text-[12px] text-slate-400">tracking</span> : null}
                </div>
                <div className="mt-1 font-mono text-sm font-bold tabular-nums">
                  {inr(now)}{' '}
                  {lim !== null && lim !== undefined && (
                    <span className="font-sans text-[12px] font-normal text-slate-500">
                      of {inr(lim)}
                      {yearly ? ' · 12 months' : ''}
                    </span>
                  )}
                </div>
                {lim !== null && lim !== undefined && lim > 0 && (
                  <div className="mt-1.5">
                    <Meter pct={now / lim} />
                  </div>
                )}
                <div className="mt-1.5 truncate text-[11px] text-slate-400">{b.cats.join(' · ')}</div>
                {edit && (
                  <div className="mt-2">
                    <Input
                      inputMode="numeric"
                      placeholder="not set"
                      defaultValue={lim !== null && lim !== undefined ? String(rs(lim)) : ''}
                      onChange={(e) => setEdit((x) => ({ ...(x ?? {}), [`b_${i}`]: e.target.value }))}
                    />
                  </div>
                )}
              </div>
            );
          })}
        </div>
        {edit && (
          <div className="mt-4 border-t border-slate-100 pt-4">
            <div className={`grid gap-3 ${isMobile ? 'grid-cols-1' : 'grid-cols-3'}`}>
              {(d.invest ?? [])
                .filter((g) => g.name !== 'Other')
                .map((g, i) => (
                  <Field key={g.name} label={`Invest: ${g.name} (₹ a month)`}>
                    <Input
                      inputMode="numeric"
                      defaultValue={String(rs(g.monthly))}
                      onChange={(e) => setEdit((x) => ({ ...(x ?? {}), [`i_${i}`]: e.target.value }))}
                    />
                  </Field>
                ))}
            </div>
            <div className="mt-3">
              <Btn
                primary
                busy={busy === 'plan'}
                onClick={async () => {
                  const fields: [string, string][] = [];
                  (d.budgets ?? []).forEach((b, i) => {
                    const lim = b.yearly ?? b.monthly;
                    fields.push([`b_${i}`, edit[`b_${i}`] ?? (lim !== null && lim !== undefined ? String(rs(lim)) : '')]);
                  });
                  (d.invest ?? [])
                    .filter((g) => g.name !== 'Other')
                    .forEach((g, i) => fields.push([`i_${i}`, edit[`i_${i}`] ?? String(rs(g.monthly))]));
                  if (await act('plan', '/plan/edit', fields)) setEdit(null);
                }}
              >
                Save plan
              </Btn>
            </div>
          </div>
        )}
      </Card>

      {(d.invest ?? []).length > 0 && (
        <Card>
          <CardHead title="Investing per platform" sub="Money from your banks to each platform, against your plan" />
          <div className="mt-4">
            <BarsChart
              labels={labels}
              series={(d.invest ?? [])
                .filter((g) => g.actual.some(Boolean))
                .map((g, i) => ({
                  name: g.name,
                  color: ['#4F46E5', '#D97706', '#DB2777', '#0284C7', '#0D9488'][i % 5],
                  values: g.actual.map((v) => rs(Math.max(0, v))),
                }))}
              line={{ name: 'Plan', values: labels.map(() => rs(d.plan_inv ?? 0)) }}
            />
          </div>
        </Card>
      )}
      {d.future && d.future.length > 0 && (
        <Note tone="indigo">Later: {d.future.map((f) => `${f.name} (${f.year}, ${formatINR(f.amount)})`).join(' · ')}</Note>
      )}
    </div>
  );
};

export const PlanView: React.FC<Props> = (props) => {
  const [tab, setTab] = useState<Tab>('plan');
  return (
    <div className="space-y-5">
      <SubTabs
        id="plan-tabs"
        value={tab}
        onChange={setTab}
        tabs={[
          { id: 'plan', label: 'My plan' },
          { id: 'budgets', label: 'Budgets' },
          { id: 'goals', label: 'Goals' },
        ]}
      />
      {tab === 'plan' && <FinancialPlan {...props} below={<MyPlan {...props} onGo={setTab} compact />} />}
      {tab === 'budgets' && <Budgets {...props} />}
      {tab === 'goals' && <Goals {...props} />}
    </div>
  );
};
