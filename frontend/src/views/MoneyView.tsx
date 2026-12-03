import React, { useEffect, useMemo, useState } from 'react';
import { motion } from 'motion/react';
import {
  ArrowLeft,
  ArrowLeftRight,
  Banknote,
  ChevronRight,
  CreditCard,
  Landmark,
  Loader2,
  Plus,
  Search,
  TrendingUp,
} from 'lucide-react';
import { AccountItem, TransactionItem } from '../types/finance';
import { formatINR } from '../utils/format';
import { AccountLedgerChart } from '../components/Charts';
import { CategoryIcon } from '../components/CategoryIcon';
import {
  fetchCategories,
  fetchLines,
  fetchMoney,
  fetchTransactions,
  AccountLines,
  MoneySummary,
  TransactionsPage,
  useLoad,
} from '../api/money';

export type MoneyTab = 'overview' | 'transactions' | 'accounts' | 'transfers';

interface MoneyViewProps {
  isMobile: boolean;
  activeTab: MoneyTab;
  selectedAccountId: string;
  initialSearch?: string;
  initialCategoryFilter?: string;
  onChangeTab: (tab: MoneyTab) => void;
  onSelectAccount: (id: string) => void;
  onEditTransaction: (tx: TransactionItem) => void;
  onOpenAddCash: () => void;
  onOpenAddAccount: (mode: 'account' | 'loan') => void;
  onGoImport: () => void;
  onAccountsLoaded?: (accounts: AccountItem[]) => void;
}

type LedgerFilter = 'all' | 'in' | 'out' | 'transfers' | 'ask';
const LEDGER_F: Record<LedgerFilter, string> = { all: '', in: 'in', out: 'out', transfers: 'move', ask: 'ask' };

const GROUP_ICON: Record<string, { icon: React.ComponentType<{ size?: number; className?: string }>; tone: string }> = {
  'Bank accounts': { icon: Landmark, tone: 'text-indigo-600' },
  Cash: { icon: Banknote, tone: 'text-indigo-600' },
  'Fixed deposits': { icon: Landmark, tone: 'text-indigo-600' },
  Cards: { icon: CreditCard, tone: 'text-rose-500' },
  Investments: { icon: TrendingUp, tone: 'text-emerald-600' },
  Loans: { icon: CreditCard, tone: 'text-rose-500' },
};

function shortDate(iso: string): string {
  const d = new Date(iso + 'T00:00:00');
  return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
}

/** At most `keep` points for the chart, always ending on the latest balance. */
function thin<T>(pts: T[], keep = 36): T[] {
  if (pts.length <= keep) return pts;
  const step = pts.length / keep;
  const out = Array.from({ length: keep }, (_, i) => pts[Math.floor(i * step)]);
  out[out.length - 1] = pts[pts.length - 1];
  return out;
}

function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

const Spinner = () => (
  <div className="flex items-center justify-center py-10 text-slate-400">
    <Loader2 size={18} className="animate-spin" />
  </div>
);

const ErrorNote: React.FC<{ text: string }> = ({ text }) => (
  <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
    Could not load this: {text}
  </div>
);

const TxRow: React.FC<{ tx: TransactionItem; showAccount?: boolean; onOpen: () => void }> = ({
  tx,
  showAccount,
  onOpen,
}) => (
  <button
    type="button"
    onClick={onOpen}
    className="-mx-2 flex w-full items-center justify-between gap-3 rounded-xl px-2 py-3 text-left transition-colors hover:bg-slate-50/90"
  >
    <div className="flex min-w-0 items-start gap-3">
      <CategoryIcon category={tx.needsAnswer ? 'Needs your answer' : tx.category} size={15} className="mt-0.5" />
      <div className="min-w-0">
        <div className="truncate text-xs font-semibold text-slate-900">{tx.payee}</div>
        <div className="mt-0.5 truncate font-mono text-[11px] text-slate-400">{tx.rawNarration}</div>
        <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
          <span>{tx.dateLabel}</span>
          {showAccount && (
            <>
              <span>·</span>
              <span>{tx.accountName}</span>
            </>
          )}
          <span>·</span>
          {tx.needsAnswer ? (
            <span className="rounded-md bg-amber-50 px-1.5 font-medium text-amber-700">Needs your answer</span>
          ) : (
            <span>
              {tx.category}
              {tx.subcategory ? ` › ${tx.subcategory}` : ''}
            </span>
          )}
        </div>
      </div>
    </div>
    <div className="shrink-0 text-right">
      <div
        className={`font-mono text-xs font-semibold tabular-nums ${
          tx.direction === 'in' ? 'text-emerald-700' : 'text-slate-900'
        }`}
      >
        {tx.direction === 'in' ? '+' : '-'}
        {formatINR(tx.amount, { decimals: 2 })}
      </div>
      {tx.balanceAfter !== undefined && (
        <div className="font-mono text-[10px] text-slate-400 tabular-nums">{formatINR(tx.balanceAfter)}</div>
      )}
    </div>
  </button>
);

export const MoneyView: React.FC<MoneyViewProps> = ({
  isMobile,
  activeTab,
  selectedAccountId,
  initialSearch = '',
  initialCategoryFilter = 'All',
  onChangeTab,
  onSelectAccount,
  onEditTransaction,
  onOpenAddCash,
  onOpenAddAccount,
  onAccountsLoaded,
}) => {
  const [mobileAccountOpen, setMobileAccountOpen] = useState(false);
  const [ledgerFilter, setLedgerFilter] = useState<LedgerFilter>('all');
  const [ledgerPage, setLedgerPage] = useState(1);
  const [searchQuery, setSearchQuery] = useState(initialSearch);
  const [categoryFilter, setCategoryFilter] = useState(initialCategoryFilter);
  const [accountFilter, setAccountFilter] = useState('All');
  const [txPage, setTxPage] = useState(1);
  const [txRows, setTxRows] = useState<TransactionItem[]>([]);
  const [lineRows, setLineRows] = useState<TransactionItem[]>([]);

  const money = useLoad<MoneySummary>(fetchMoney, []);
  const accounts = money.data?.accounts ?? [];
  useEffect(() => {
    if (money.data) onAccountsLoaded?.(money.data.accounts);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [money.data]);

  const activeAccount = accounts.find((a) => a.id === selectedAccountId) ?? accounts[0];

  // The selected account's lines, a page at a time ("Show more" adds the next page)
  useEffect(() => {
    setLedgerPage(1);
  }, [activeAccount?.id, ledgerFilter]);
  const lines = useLoad<AccountLines | null>(
    () => (activeAccount ? fetchLines(activeAccount.id, LEDGER_F[ledgerFilter], ledgerPage) : Promise.resolve(null)),
    [activeAccount?.id, ledgerFilter, ledgerPage]
  );
  useEffect(() => {
    if (!lines.data) return;
    setLineRows((prev) => (lines.data!.page === 1 ? lines.data!.lines : [...prev, ...lines.data!.lines]));
  }, [lines.data]);

  // All transactions: search on the laptop's data, newest first
  const q = useDebounced(searchQuery);
  useEffect(() => {
    setTxPage(1);
  }, [q, categoryFilter, accountFilter]);
  const tx = useLoad<TransactionsPage | null>(
    () =>
      activeTab === 'transactions'
        ? fetchTransactions({
            q,
            account: accountFilter === 'All' ? '' : accountFilter,
            category: categoryFilter === 'All' ? '' : categoryFilter,
            page: txPage,
          })
        : Promise.resolve(null),
    [activeTab, q, categoryFilter, accountFilter, txPage]
  );
  useEffect(() => {
    if (!tx.data) return;
    setTxRows((prev) => (tx.data!.page === 1 ? tx.data!.transactions : [...prev, ...tx.data!.transactions]));
  }, [tx.data]);

  const cats = useLoad(() => (activeTab === 'transactions' ? fetchCategories() : Promise.resolve(null)), [
    activeTab === 'transactions',
  ]);
  const categories = useMemo(() => ['All', ...(cats.data?.categories.map((c) => c.name) ?? [])], [cats.data]);

  const transfers = useLoad<TransactionsPage | null>(
    () => (activeTab === 'transfers' ? fetchTransactions({ kind: 'transfer' }) : Promise.resolve(null)),
    [activeTab]
  );

  const groups = useMemo(() => {
    const out: { name: string; items: AccountItem[] }[] = [];
    for (const a of accounts) {
      const g = a.group ?? a.institution;
      if (!out.length || out[out.length - 1].name !== g) out.push({ name: g, items: [] });
      out[out.length - 1].items.push(a);
    }
    return out;
  }, [accounts]);

  const chartPoints = useMemo(
    () => thin(lines.data?.points ?? []).map((p) => ({ label: shortDate(p.date), balance: p.balance })),
    [lines.data?.points]
  );

  const openAccount = (id: string) => {
    onSelectAccount(id);
    setLedgerFilter('all');
    if (isMobile) setMobileAccountOpen(true);
  };

  return (
    <div className="space-y-5">
      {/* Sub-nav + actions */}
      <div className={`flex gap-3 ${isMobile ? 'flex-col' : 'flex-row items-center justify-between'}`}>
        <div className={`flex items-center overflow-x-auto no-scrollbar ${isMobile ? 'w-full' : 'w-auto'}`}>
          <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1">
            {(
              [
                { id: 'overview', label: 'Overview' },
                { id: 'transactions', label: 'All transactions' },
                { id: 'accounts', label: 'Accounts' },
                { id: 'transfers', label: 'Transfers' },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => {
                  onChangeTab(tab.id);
                  setMobileAccountOpen(false);
                }}
                className={`relative shrink-0 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                  activeTab === tab.id ? 'text-white' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {activeTab === tab.id && (
                  <motion.span
                    layoutId="money-subtab-pill"
                    transition={{ type: 'spring', stiffness: 450, damping: 34 }}
                    className="absolute inset-0 rounded-lg bg-slate-900"
                  />
                )}
                <span className="relative z-10">{tab.label}</span>
              </button>
            ))}
          </div>
        </div>

        <div className={`flex items-center gap-2 ${isMobile ? 'overflow-x-auto no-scrollbar' : 'shrink-0'}`}>
          <button
            type="button"
            onClick={() => onOpenAddAccount('loan')}
            className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <Plus size={13} /> Add loan
          </button>
          <button
            type="button"
            onClick={onOpenAddCash}
            className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <Banknote size={13} /> Cash payment
          </button>
        </div>
      </div>

      {money.error && <ErrorNote text={money.error} />}
      {money.loading && !money.data && <Spinner />}

      {/* TAB 1: OVERVIEW */}
      {activeTab === 'overview' && money.data && (
        <div className={`grid gap-6 ${isMobile ? 'grid-cols-1' : 'grid-cols-12'}`}>
          {(!isMobile || !mobileAccountOpen) && (
            <div className={isMobile ? '' : 'col-span-4'}>
              <div className="rounded-2xl border border-slate-200 bg-white p-4">
                {groups.map((g, gi) => {
                  const look = GROUP_ICON[g.name] ?? GROUP_ICON['Bank accounts'];
                  const Icon = look.icon;
                  return (
                    <div key={g.name} className={gi ? 'mt-4 border-t border-slate-100 pt-3' : ''}>
                      <div className="text-[11px] font-semibold text-slate-400">{g.name}</div>
                      <div className="mt-2 space-y-1">
                        {g.items.map((acc) => {
                          const active = activeAccount?.id === acc.id && !isMobile;
                          return (
                            <button
                              key={acc.id}
                              type="button"
                              onClick={() => openAccount(acc.id)}
                              className={`flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2.5 text-left transition-colors ${
                                active ? 'bg-indigo-50 text-indigo-950' : 'hover:bg-slate-50'
                              }`}
                            >
                              <div className="flex min-w-0 items-center gap-2.5">
                                <Icon size={15} className={`shrink-0 ${look.tone}`} />
                                <span className="truncate text-xs font-semibold text-slate-900">{acc.name}</span>
                              </div>
                              <div className="flex shrink-0 items-center gap-1.5">
                                <span
                                  className={`font-mono text-xs font-semibold tabular-nums ${
                                    acc.isLiability && acc.balance > 0 ? 'text-rose-600' : 'text-slate-900'
                                  }`}
                                >
                                  {formatINR(acc.balance)}
                                  {acc.isLiability && acc.balance > 0 ? ' due' : ''}
                                </span>
                                {isMobile && <ChevronRight size={14} className="text-slate-400" />}
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}

                <div className="mt-4 flex items-baseline justify-between gap-3 border-t border-slate-200 pt-4">
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-slate-900">Net worth</div>
                    <div className="text-[11px] text-slate-400">
                      Accounts
                      {money.data.friendsOwe > 0 && <> + {formatINR(money.data.friendsOwe)} friends owe you</>}
                      {money.data.youOwe > 0 && <> − {formatINR(money.data.youOwe)} you owe</>}
                    </div>
                  </div>
                  <div className="shrink-0 font-mono text-base font-bold text-slate-900 tabular-nums">
                    {formatINR(money.data.netWorth)}
                  </div>
                </div>
              </div>

              {money.data.comingUp.length > 0 && (
                <div className="mt-4 rounded-2xl border border-slate-200 bg-white p-4">
                  <div className="text-[11px] font-semibold text-slate-400">Coming up</div>
                  <div className="mt-2 divide-y divide-slate-100">
                    {money.data.comingUp.map((c, i) => (
                      <div key={i} className="flex items-center justify-between gap-3 py-2.5">
                        <div className="min-w-0">
                          <div className="truncate text-xs font-semibold text-slate-900">{c.payee}</div>
                          <div className="text-[11px] text-slate-500">
                            {c.state === 'missing' ? (
                              <span className="font-medium text-amber-700">Not seen yet, was due {c.dateLabel}</span>
                            ) : (
                              <>Expected {c.dateLabel}</>
                            )}
                          </div>
                        </div>
                        <span
                          className={`shrink-0 font-mono text-xs font-semibold tabular-nums ${
                            c.direction === 'in' ? 'text-emerald-700' : 'text-slate-900'
                          }`}
                        >
                          {formatINR(c.amount)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {(!isMobile || mobileAccountOpen) && activeAccount && (
            <motion.div
              key={activeAccount.id}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
              className={isMobile ? 'min-w-0' : 'col-span-8 min-w-0'}
            >
              <section className={`rounded-2xl border border-slate-200 bg-white ${isMobile ? 'p-4' : 'p-6'}`}>
                {isMobile && (
                  <button
                    type="button"
                    onClick={() => setMobileAccountOpen(false)}
                    className="mb-3 inline-flex items-center gap-1.5 text-xs font-medium text-indigo-600"
                  >
                    <ArrowLeft size={14} /> All accounts
                  </button>
                )}

                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="min-w-0">
                    <div className="text-xs text-slate-500">{activeAccount.subtitle}</div>
                    <h2 className="mt-1 font-display text-xl font-semibold text-slate-900">{activeAccount.name}</h2>
                  </div>
                  <div className={isMobile ? 'text-left' : 'text-right'}>
                    <div
                      className={`font-mono text-2xl font-bold tabular-nums ${
                        activeAccount.isLiability && activeAccount.balance > 0 ? 'text-rose-600' : 'text-slate-900'
                      }`}
                    >
                      {formatINR(activeAccount.balance, { decimals: 2 })}
                    </div>
                    <div className="text-[11px] text-slate-400">
                      {activeAccount.isLiability && activeAccount.balance > 0 ? 'to pay' : 'balance in the ledger'}
                    </div>
                  </div>
                </div>

                {chartPoints.length > 1 && (
                  <div className="mt-5 rounded-xl border border-slate-100 bg-slate-50/40 p-3">
                    <AccountLedgerChart
                      points={chartPoints}
                      accentColor={activeAccount.isLiability ? '#E11D48' : '#4F46E5'}
                    />
                  </div>
                )}

                <div className="mt-5 flex items-center gap-1.5 overflow-x-auto pb-1 no-scrollbar">
                  {(
                    [
                      { id: 'all', label: 'All lines' },
                      { id: 'in', label: 'Money in' },
                      { id: 'out', label: 'Money out' },
                      { id: 'transfers', label: 'Moves between accounts' },
                      { id: 'ask', label: 'Needs your answer' },
                    ] as const
                  ).map((f) => (
                    <button
                      key={f.id}
                      type="button"
                      onClick={() => setLedgerFilter(f.id)}
                      className={`shrink-0 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                        ledgerFilter === f.id
                          ? 'bg-slate-900 text-white'
                          : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                      }`}
                    >
                      {f.label}
                    </button>
                  ))}
                </div>

                {lines.error && <div className="mt-3"><ErrorNote text={lines.error} /></div>}
                <div className="mt-3 divide-y divide-slate-100">
                  {lines.loading && ledgerPage === 1 ? (
                    <Spinner />
                  ) : lineRows.length === 0 ? (
                    <div className="py-10 text-center text-xs text-slate-500">
                      No matching lines in {activeAccount.name}.
                    </div>
                  ) : (
                    lineRows.map((t) => <TxRow key={t.id} tx={t} onOpen={() => onEditTransaction(t)} />)
                  )}
                </div>
                {lines.data && lines.data.page < lines.data.pages && (
                  <button
                    type="button"
                    disabled={lines.loading}
                    onClick={() => setLedgerPage((p) => p + 1)}
                    className="mt-3 w-full rounded-xl border border-slate-200 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                  >
                    {lines.loading ? 'Loading…' : `Show more (${lines.data.total - lineRows.length} older)`}
                  </button>
                )}
              </section>
            </motion.div>
          )}
        </div>
      )}

      {/* TAB 2: ALL TRANSACTIONS */}
      {activeTab === 'transactions' && (
        <section className={`rounded-2xl border border-slate-200 bg-white ${isMobile ? 'p-4' : 'p-5'}`}>
          <div className={`flex gap-3 ${isMobile ? 'flex-col' : 'flex-row items-center justify-between'}`}>
            <div className={`relative ${isMobile ? 'w-full' : 'flex-1'}`}>
              <Search
                size={15}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
              />
              <input
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search payee, narration, or exact ₹ amount…"
                className="w-full rounded-xl border border-slate-200 bg-slate-50/50 py-2 pl-9 pr-3 text-base text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:outline-none md:text-xs"
              />
            </div>
            <div className={isMobile ? 'grid grid-cols-2 gap-2' : 'flex shrink-0 items-center gap-2'}>
              <select
                value={accountFilter}
                onChange={(e) => setAccountFilter(e.target.value)}
                className="w-full min-w-0 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700"
              >
                <option value="All">All accounts</option>
                {accounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
              <select
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
                className="w-full min-w-0 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700"
              >
                {categories.map((c) => (
                  <option key={c} value={c}>
                    {c === 'All' ? 'All categories' : c}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="mt-3 flex items-center justify-between gap-3 text-xs text-slate-500">
            <span>
              {q || categoryFilter !== 'All' || accountFilter !== 'All' ? 'Matching lines' : 'Last 90 days'},
              newest first
            </span>
            {(searchQuery || categoryFilter !== 'All' || accountFilter !== 'All') && (
              <button
                type="button"
                onClick={() => {
                  setSearchQuery('');
                  setCategoryFilter('All');
                  setAccountFilter('All');
                }}
                className="shrink-0 font-medium text-indigo-600 hover:underline"
              >
                Reset filters
              </button>
            )}
          </div>

          {tx.error && <div className="mt-3"><ErrorNote text={tx.error} /></div>}
          <div className="mt-3 divide-y divide-slate-100">
            {tx.loading && txPage === 1 ? (
              <Spinner />
            ) : txRows.length === 0 ? (
              <div className="py-12 text-center">
                <p className="text-sm font-medium text-slate-700">No matching transactions</p>
                <p className="mt-1 text-xs text-slate-500">Try a shorter search or clear the filters.</p>
              </div>
            ) : (
              txRows.map((t) => <TxRow key={t.id} tx={t} showAccount onOpen={() => onEditTransaction(t)} />)
            )}
          </div>
          {tx.data?.more && (
            <button
              type="button"
              disabled={tx.loading}
              onClick={() => setTxPage((p) => p + 1)}
              className="mt-3 w-full rounded-xl border border-slate-200 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
            >
              {tx.loading ? 'Loading…' : 'Show more'}
            </button>
          )}
        </section>
      )}

      {/* TAB 3: ACCOUNTS */}
      {activeTab === 'accounts' && money.data && (
        <section className={`rounded-2xl border border-slate-200 bg-white ${isMobile ? 'p-4' : 'p-5'}`}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-display text-base font-semibold text-slate-900">All accounts ({accounts.length})</h2>
              <p className="text-xs text-slate-500">Tap an account to see its lines</p>
            </div>
            <button
              type="button"
              onClick={() => onOpenAddAccount('account')}
              className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800"
            >
              <Plus size={14} /> Add account
            </button>
          </div>

          {isMobile ? (
            <div className="mt-4 divide-y divide-slate-100">
              {accounts.map((acc) => (
                <button
                  key={acc.id}
                  type="button"
                  onClick={() => {
                    onSelectAccount(acc.id);
                    onChangeTab('overview');
                    setMobileAccountOpen(true);
                  }}
                  className="flex w-full items-center justify-between gap-3 py-3.5 text-left"
                >
                  <div className="min-w-0">
                    <div className="truncate text-sm font-semibold text-slate-900">{acc.name}</div>
                    <div className="mt-0.5 truncate text-xs text-slate-500">
                      {acc.group} · {acc.lastUpdated ? `till ${acc.lastUpdated}` : 'no statement yet'}
                    </div>
                  </div>
                  <div className="shrink-0 text-right">
                    <div
                      className={`font-mono text-sm font-bold tabular-nums ${
                        acc.isLiability && acc.balance > 0 ? 'text-rose-600' : 'text-slate-900'
                      }`}
                    >
                      {formatINR(acc.balance)}
                    </div>
                    <div className="text-[11px] text-indigo-600">Open ledger</div>
                  </div>
                </button>
              ))}
            </div>
          ) : (
            <div className="mt-4 overflow-x-auto rounded-xl border border-slate-200">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-slate-500">
                  <tr>
                    <th className="px-4 py-3 font-medium">Account</th>
                    <th className="px-4 py-3 font-medium">Type</th>
                    <th className="px-4 py-3 font-medium">Statement till</th>
                    <th className="px-4 py-3 text-right font-medium">Balance</th>
                    <th className="px-4 py-3 text-right font-medium">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {accounts.map((acc) => (
                    <tr key={acc.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3 font-semibold text-slate-900">{acc.name}</td>
                      <td className="px-4 py-3 text-slate-600">{acc.group}</td>
                      <td className="px-4 py-3 text-slate-500">{acc.lastUpdated || '—'}</td>
                      <td
                        className={`px-4 py-3 text-right font-mono font-semibold tabular-nums ${
                          acc.isLiability && acc.balance > 0 ? 'text-rose-600' : 'text-slate-900'
                        }`}
                      >
                        {formatINR(acc.balance)}
                        {acc.isLiability && acc.balance > 0 ? ' due' : ''}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => {
                            onSelectAccount(acc.id);
                            onChangeTab('overview');
                          }}
                          className="font-medium text-indigo-600 hover:underline"
                        >
                          Open ledger
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* TAB 4: TRANSFERS */}
      {activeTab === 'transfers' && (
        <section className={`rounded-2xl border border-slate-200 bg-white ${isMobile ? 'p-4' : 'p-6'}`}>
          <div>
            <h2 className="font-display text-base font-semibold text-slate-900">Moves between your own accounts</h2>
            <p className="text-xs text-slate-500">
              Card bill payments and wallet top-ups don't count as spending. Last 90 days.
            </p>
          </div>
          {transfers.error && <div className="mt-3"><ErrorNote text={transfers.error} /></div>}
          <div className="mt-4 divide-y divide-slate-100">
            {transfers.loading ? (
              <Spinner />
            ) : (transfers.data?.transactions.length ?? 0) === 0 ? (
              <div className="py-10 text-center text-xs text-slate-500">No moves between your accounts lately.</div>
            ) : (
              transfers.data!.transactions.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => onEditTransaction(t)}
                  className="-mx-2 flex w-full items-center justify-between gap-3 rounded-xl px-2 py-3.5 text-left hover:bg-slate-50"
                >
                  <div className="flex min-w-0 items-start gap-3">
                    <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
                      <ArrowLeftRight size={15} />
                    </span>
                    <div className="min-w-0">
                      <div className="truncate text-xs font-semibold text-slate-900">
                        {t.accountName} → {t.toAccountName ?? 'not matched yet'}
                      </div>
                      <div className="mt-0.5 truncate font-mono text-[11px] text-slate-400">{t.rawNarration}</div>
                      <div className="mt-0.5 text-[11px] text-slate-500">{t.dateLabel}</div>
                    </div>
                  </div>
                  <span className="shrink-0 font-mono text-xs font-semibold text-slate-900 tabular-nums">
                    {formatINR(t.amount)}
                  </span>
                </button>
              ))
            )}
          </div>
        </section>
      )}
    </div>
  );
};
