import React, { useEffect, useState } from 'react';
import { AnimatePresence, motion, MotionConfig } from 'motion/react';
import {
  BarChart3,
  CheckCircle2,
  FileUp,
  Home,
  Inbox,
  Lock,
  MessageSquare,
  MoreHorizontal,
  Search,
  Settings,
  Target,
  TrendingUp,
  Users,
  Wallet,
  X,
} from 'lucide-react';
import {
  INITIAL_ACCOUNTS,
  INITIAL_BUDGETS,
  INITIAL_CATEGORY_GROUPS,
  INITIAL_GOALS,
  INITIAL_IMPORTS,
  INITIAL_INBOX_ITEMS,
  INITIAL_PEOPLE,
  INITIAL_RULES,
  INITIAL_TRANSACTIONS,
  RECURRING_CANDIDATES,
  STATEMENT_COVERAGE,
} from './data/hisabhData';
import {
  AccountItem,
  BudgetItem,
  CategoryGroup,
  GoalItem,
  ImportBatchItem,
  InboxBucketId,
  InboxQuestionItem,
  PersonItem,
  PrimaryNav,
  RecurringCandidate,
  RuleItem,
  TransactionItem,
} from './types/finance';
import { TodayView } from './views/TodayView';
import { InboxView } from './views/InboxView';
import { MoneyTab, MoneyView } from './views/MoneyView';
import { PeopleView } from './views/PeopleView';
import { InvestmentsView } from './views/InvestmentsView';
import { PlanView } from './views/PlanView';
import { ReportsView } from './views/ReportsView';
import { ImportView } from './views/ImportView';
import { SettingsTab, SettingsView } from './views/SettingsView';
import { TransactionEditorDrawer } from './components/TransactionEditorDrawer';
import {
  AddAccountModal,
  AddCashPaymentModal,
  PinLockOverlay,
} from './components/QuickActionModals';

export default function App() {
  const [nav, setNav] = useState<PrimaryNav>('today');
  const [isNarrowScreen, setIsNarrowScreen] = useState(false);

  // Domain state
  const [accounts, setAccounts] = useState<AccountItem[]>(INITIAL_ACCOUNTS);
  const [transactions, setTransactions] = useState<TransactionItem[]>(INITIAL_TRANSACTIONS);
  const [inboxItems, setInboxItems] = useState<InboxQuestionItem[]>(INITIAL_INBOX_ITEMS);
  const [unresolvedTotalCount, setUnresolvedTotalCount] = useState(27);
  const [people, setPeople] = useState<PersonItem[]>(INITIAL_PEOPLE);
  const [budgets, setBudgets] = useState<BudgetItem[]>(INITIAL_BUDGETS);
  const [recurring, setRecurring] = useState<RecurringCandidate[]>(RECURRING_CANDIDATES);
  const [goals, setGoals] = useState<GoalItem[]>(INITIAL_GOALS);
  const [rules, setRules] = useState<RuleItem[]>(INITIAL_RULES);
  const [categoryGroups, setCategoryGroups] = useState<CategoryGroup[]>(INITIAL_CATEGORY_GROUPS);
  const [importBatches, setImportBatches] = useState<ImportBatchItem[]>(INITIAL_IMPORTS);

  // Sub-navigation & cross-screen state
  const [inboxBucket, setInboxBucket] = useState<InboxBucketId>('where');
  const [moneyTab, setMoneyTab] = useState<MoneyTab>('overview');
  const [selectedAccountId, setSelectedAccountId] = useState<string>('');
  const [txSearchPrefill, setTxSearchPrefill] = useState<string>('');
  const [txCategoryPrefill, setTxCategoryPrefill] = useState<string>('All');
  const [settingsTab, setSettingsTab] = useState<SettingsTab>('general');
  const [globalSearch, setGlobalSearch] = useState('');

  // Overlays & Modals
  const [editingTx, setEditingTx] = useState<TransactionItem | null>(null);
  const [addCashOpen, setAddCashOpen] = useState(false);
  const [addAccountMode, setAddAccountMode] = useState<'account' | 'loan' | null>(null);
  const [locked, setLocked] = useState(false);
  // Lock = end the PIN session on the laptop/phone app; the PIN page brings you back here.
  const lockNow = () => {
    fetch('/logout', { method: 'POST', credentials: 'same-origin' }).finally(() => {
      window.location.href = '/login?next=/app';
    });
  };
  const [moreSheetOpen, setMoreSheetOpen] = useState(false);
  const [mobileSearchOpen, setMobileSearchOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    const check = () => setIsNarrowScreen(window.innerWidth < 768);
    check();
    window.addEventListener('resize', check);
    return () => window.removeEventListener('resize', check);
  }, []);

  const isMobileLayout = isNarrowScreen;

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 2600);
  };

  const handleGlobalSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setTxSearchPrefill(globalSearch);
    setTxCategoryPrefill('All');
    setMoneyTab('transactions');
    setNav('money');
    setMobileSearchOpen(false);
  };

  const handleResolveInbox = (id: string, answer: string, rememberRule: boolean) => {
    const target = inboxItems.find((i) => i.id === id);
    setInboxItems((prev) => prev.filter((i) => i.id !== id));
    setUnresolvedTotalCount((c) => Math.max(0, c - 1));
    if (rememberRule && target) {
      setRules((prev) => [
        {
          id: `rule-${Date.now()}`,
          payeePattern: target.displayTitle,
          rawCode: target.payeeCode,
          becomesCategory: answer,
          direction: target.direction,
          hits: target.rowCount,
          paused: false,
        },
        ...prev,
      ]);
    }
    showToast(
      rememberRule
        ? `Saved "${answer}" and added rule for ${target?.displayTitle ?? 'payee'}`
        : `Saved "${answer}"`
    );
  };

  const handleSkipInbox = (id: string) => {
    setInboxItems((prev) => {
      const idx = prev.findIndex((i) => i.id === id);
      if (idx === -1) return prev;
      const copy = [...prev];
      const [item] = copy.splice(idx, 1);
      copy.push(item);
      return copy;
    });
  };

  const handleSaveTransaction = (updated: TransactionItem, rememberRule: boolean) => {
    setTransactions((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    if (rememberRule) {
      showToast(`Updated ${updated.payee} and remembered rule`);
    } else {
      showToast(`Updated ${updated.payee}`);
    }
    setEditingTx(null);
  };

  const handleDeleteTransaction = (id: string) => {
    setTransactions((prev) => prev.filter((t) => t.id !== id));
    setEditingTx(null);
    showToast('Transaction removed from ledger');
  };

  const handleAddCashPayment = (tx: TransactionItem) => {
    setTransactions((prev) => [tx, ...prev]);
    showToast(`Added cash payment · ${tx.payee}`);
  };

  const handleAddAccount = (acc: AccountItem) => {
    setAccounts((prev) => [...prev, acc]);
    showToast(`Added ${acc.name}`);
  };

  const categoryNames = categoryGroups.map((g) => g.name);
  const peopleOwedTotal = people.reduce((s, p) => s + (p.balance > 0 ? p.balance : 0), 0);

  const primaryNavItems: {
    id: PrimaryNav;
    label: string;
    icon: React.ComponentType<{ size?: number }>;
    badge?: number;
  }[] = [
    { id: 'today', label: 'Today', icon: Home },
    { id: 'inbox', label: 'Inbox', icon: Inbox, badge: unresolvedTotalCount },
    { id: 'money', label: 'Money', icon: Wallet },
    { id: 'people', label: 'People', icon: Users },
    { id: 'investments', label: 'Investments', icon: TrendingUp },
    { id: 'plan', label: 'Plan', icon: Target },
    { id: 'reports', label: 'Reports', icon: BarChart3 },
  ];

  const navigateTo = (target: PrimaryNav) => {
    if (target === 'feedback') {
      setSettingsTab('feedback');
      setNav('settings');
    } else {
      setNav(target);
    }
    setMoreSheetOpen(false);
  };

  const LIVE: PrimaryNav[] = ['money'];
  const demoBanner = !LIVE.includes(nav) && (
    <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800">
      Sample numbers: this screen isn't connected to your data yet.{' '}
      <a href="/" className="font-semibold underline">Open the current screens</a>
    </div>
  );

  const renderScreen = () => {
    switch (nav) {
      case 'today':
        return (
          <TodayView
            isMobile={isMobileLayout}
            accounts={accounts}
            inboxItems={inboxItems}
            unresolvedTotalCount={unresolvedTotalCount}
            people={people}
            onNavigate={navigateTo}
            onOpenInboxBucket={(bucket) => {
              setInboxBucket(bucket);
              setNav('inbox');
            }}
            onSelectAccount={(id) => {
              setSelectedAccountId(id);
              setMoneyTab('overview');
              setNav('money');
            }}
            onInspectCategory={(cat) => {
              setTxCategoryPrefill(cat);
              setTxSearchPrefill('');
              setMoneyTab('transactions');
              setNav('money');
            }}
          />
        );
      case 'inbox':
        return (
          <InboxView
            isMobile={isMobileLayout}
            items={inboxItems}
            activeBucket={inboxBucket}
            unresolvedTotalCount={unresolvedTotalCount}
            onChangeBucket={setInboxBucket}
            onResolveItem={handleResolveInbox}
            onSkipItem={handleSkipInbox}
            onOpenSettingsAI={() => {
              setSettingsTab('rules');
              setNav('settings');
            }}
          />
        );
      case 'money':
        return (
          <MoneyView
            key={`${txSearchPrefill}-${txCategoryPrefill}`}
            isMobile={isMobileLayout}
            activeTab={moneyTab}
            selectedAccountId={selectedAccountId}
            initialSearch={txSearchPrefill}
            initialCategoryFilter={txCategoryPrefill}
            onAccountsLoaded={setAccounts}
            onChangeTab={setMoneyTab}
            onSelectAccount={setSelectedAccountId}
            onEditTransaction={setEditingTx}
            onOpenAddCash={() => setAddCashOpen(true)}
            onOpenAddAccount={(mode) => setAddAccountMode(mode)}
            onGoImport={() => setNav('import')}
          />
        );
      case 'people':
        return (
          <PeopleView
            isMobile={isMobileLayout}
            people={people}
            onRenamePerson={(id, name) => {
              setPeople((prev) => prev.map((p) => (p.id === id ? { ...p, name } : p)));
              showToast(`Updated name to ${name}`);
            }}
            onSettlePerson={(id) => {
              setPeople((prev) =>
                prev.map((p) =>
                  p.id === id
                    ? { ...p, balance: 0, openItems: 0, statusText: 'all square' }
                    : p
                )
              );
              showToast('Marked balance as settled');
            }}
          />
        );
      case 'investments':
        return <InvestmentsView isMobile={isMobileLayout} />;
      case 'plan':
        return (
          <PlanView
            isMobile={isMobileLayout}
            accounts={accounts}
            budgets={budgets}
            recurring={recurring}
            goals={goals}
            onUpdateBudget={(id, limit) => {
              setBudgets((prev) => prev.map((b) => (b.id === id ? { ...b, limit } : b)));
              showToast('Updated monthly budget');
            }}
            onToggleRecurring={(id) => {
              setRecurring((prev) =>
                prev.map((r) => (r.id === id ? { ...r, enabled: !r.enabled } : r))
              );
            }}
            onAddGoal={(g) => {
              setGoals((prev) => [...prev, g]);
              showToast(`Added goal · ${g.name}`);
            }}
          />
        );
      case 'reports':
        return (
          <ReportsView
            isMobile={isMobileLayout}
            accounts={accounts}
            transactions={transactions}
            peopleOwed={peopleOwedTotal}
            onInspectTransaction={setEditingTx}
          />
        );
      case 'import':
        return (
          <ImportView
            isMobile={isMobileLayout}
            coverage={STATEMENT_COVERAGE}
            batches={importBatches}
            onSimulateImport={() => {
              setImportBatches((prev) => [
                {
                  id: prev.length + 1,
                  type: 'Monthly statement',
                  status: 'committed',
                  files: 4,
                  added: 28,
                  when: 'Just now',
                },
                ...prev,
              ]);
            }}
          />
        );
      case 'settings':
        return (
          <SettingsView
            isMobile={isMobileLayout}
            activeTab={settingsTab}
            rules={rules}
            categoryGroups={categoryGroups}
            onChangeTab={setSettingsTab}
            onToggleRulePause={(id) =>
              setRules((prev) =>
                prev.map((r) => (r.id === id ? { ...r, paused: !r.paused } : r))
              )
            }
            onDeleteRule={(id) => {
              setRules((prev) => prev.filter((r) => r.id !== id));
              showToast('Rule deleted');
            }}
            onAddRule={(r) => {
              setRules((prev) => [r, ...prev]);
              showToast(`Added rule for ${r.payeePattern}`);
            }}
            onRenameCategoryGroup={(id, name) => {
              setCategoryGroups((prev) =>
                prev.map((c) => (c.id === id ? { ...c, name } : c))
              );
              showToast(`Renamed category to ${name}`);
            }}
            onLockNow={lockNow}
          />
        );
      default:
        return null;
    }
  };

  return (
    <MotionConfig reducedMotion="user">
    <div className="min-h-screen bg-slate-50 text-slate-900">
      {/* MOBILE APP PREVIEW SHELL (Active on mobile screens OR when Desktop user toggles "Mobile App") */}
      {isMobileLayout ? (
        <div
          className={
            isNarrowScreen
              ? 'flex min-h-screen flex-col bg-slate-50'
              : 'flex min-h-screen flex-col items-center justify-center bg-slate-200/70 px-4 py-6'
          }
        >

          {/* Device Frame (on desktop) or Full Viewport (on phone) */}
          <div
            className={
              isNarrowScreen
                ? 'relative flex min-h-screen w-full flex-col bg-slate-50'
                : 'relative flex h-[780px] w-full max-w-[400px] flex-col overflow-hidden rounded-[36px] border-[8px] border-slate-900 bg-slate-50 shadow-2xl'
            }
          >
            {/* Sticky Compact Mobile Header (52px) */}
            <header className="sticky top-0 z-30 flex h-[52px] shrink-0 items-center justify-between border-b border-slate-200 bg-white/95 px-4 backdrop-blur-md">
              <button
                type="button"
                onClick={() => navigateTo('today')}
                className="font-display text-lg font-bold tracking-tight text-slate-900 whitespace-nowrap"
              >
                hisabh
              </button>

              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setMobileSearchOpen((s) => !s)}
                  className="flex h-9 w-9 items-center justify-center rounded-lg text-slate-600 hover:bg-slate-100"
                  aria-label="Search transactions"
                >
                  <Search size={17} />
                </button>
                <button
                  type="button"
                  onClick={() => navigateTo('import')}
                  className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 whitespace-nowrap"
                >
                  Import
                </button>
              </div>
            </header>

            {mobileSearchOpen && (
              <form
                onSubmit={handleGlobalSearchSubmit}
                className="border-b border-slate-200 bg-white px-4 py-2.5"
              >
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    value={globalSearch}
                    onChange={(e) => setGlobalSearch(e.target.value)}
                    placeholder="Search payee, amount or person…"
                    className="flex-1 rounded-xl border border-slate-200 px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
                    autoFocus
                  />
                  <button
                    type="submit"
                    className="rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white"
                  >
                    Go
                  </button>
                </div>
              </form>
            )}

            {/* Scrollable Mobile Content */}
            <main className="flex-1 overflow-y-auto px-4 py-4 pb-20 thin-scrollbar">
              <AnimatePresence mode="wait">
                <motion.div
                  key={`mob-${nav}`}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -4 }}
                  transition={{ duration: 0.16, ease: [0.16, 1, 0.3, 1] }}
                >
                  {demoBanner}
                  {renderScreen()}
                </motion.div>
              </AnimatePresence>
            </main>

            {/* Fixed Bottom Tab Bar (64px) */}
            <nav
              aria-label="Mobile primary navigation"
              className="sticky bottom-0 z-30 grid h-16 shrink-0 grid-cols-5 items-center border-t border-slate-200 bg-white/95 backdrop-blur-md"
            >
              {(
                [
                  { id: 'today', label: 'Today', icon: Home },
                  { id: 'inbox', label: 'Inbox', icon: Inbox, badge: unresolvedTotalCount },
                  { id: 'money', label: 'Money', icon: Wallet },
                  { id: 'people', label: 'People', icon: Users },
                ] as const
              ).map((tab) => {
                const Icon = tab.icon;
                const active = nav === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => navigateTo(tab.id)}
                    className={`relative flex h-full flex-col items-center justify-center gap-1 transition-colors ${
                      active ? 'text-indigo-600' : 'text-slate-500 hover:text-slate-900'
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="mobile-tab-bar-top"
                        transition={{ type: 'spring', stiffness: 450, damping: 34 }}
                        className="absolute top-0 h-0.5 w-8 rounded-full bg-indigo-600"
                      />
                    )}
                    <div className="relative">
                      <Icon size={20} />
                      {'badge' in tab && tab.badge > 0 && (
                        <span className="absolute -right-2.5 -top-1.5 rounded-full bg-amber-400 px-1 font-mono text-[9px] font-bold text-slate-950 tabular-nums">
                          {tab.badge}
                        </span>
                      )}
                    </div>
                    <span className="text-[10px] font-semibold tracking-tight">{tab.label}</span>
                  </button>
                );
              })}

              <button
                type="button"
                onClick={() => setMoreSheetOpen(true)}
                className={`flex h-full flex-col items-center justify-center gap-1 transition-colors ${
                  ['investments', 'plan', 'reports', 'import', 'settings'].includes(nav)
                    ? 'text-indigo-600'
                    : 'text-slate-500 hover:text-slate-900'
                }`}
              >
                <MoreHorizontal size={20} />
                <span className="text-[10px] font-semibold tracking-tight">More</span>
              </button>
            </nav>

            {/* Mobile "More" Bottom Sheet */}
            <AnimatePresence>
              {moreSheetOpen && (
                <motion.div
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  transition={{ duration: 0.16 }}
                  className="absolute inset-0 z-40 flex items-end bg-slate-950/40 backdrop-blur-[1px]"
                  onClick={() => setMoreSheetOpen(false)}
                >
                  <motion.div
                    initial={{ y: '100%' }}
                    animate={{ y: 0 }}
                    exit={{ y: '100%' }}
                    transition={{ duration: 0.24, ease: [0.16, 1, 0.3, 1] }}
                    className="w-full rounded-t-3xl bg-white p-5 shadow-2xl"
                    onClick={(e) => e.stopPropagation()}
                  >
                  <div className="mx-auto mb-3 h-1.5 w-10 rounded-full bg-slate-200" />
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="font-display text-sm font-semibold text-slate-900">More</h3>
                    <button
                      type="button"
                      onClick={() => setMoreSheetOpen(false)}
                      className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
                    >
                      <X size={16} />
                    </button>
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    {[
                      { id: 'investments' as PrimaryNav, label: 'Investments', icon: TrendingUp },
                      { id: 'plan' as PrimaryNav, label: 'Plan & Budgets', icon: Target },
                      { id: 'reports' as PrimaryNav, label: 'Reports', icon: BarChart3 },
                      { id: 'import' as PrimaryNav, label: 'Import files', icon: FileUp },
                      { id: 'settings' as PrimaryNav, label: 'Settings', icon: Settings },
                    ].map((item) => {
                      const Icon = item.icon;
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => navigateTo(item.id)}
                          className="flex items-center gap-2.5 rounded-xl border border-slate-200 p-3 text-left text-xs font-semibold text-slate-800 hover:bg-slate-50"
                        >
                          <Icon size={15} className="text-indigo-600" />
                          <span>{item.label}</span>
                        </button>
                      );
                    })}
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setMoreSheetOpen(false);
                      lockNow();
                    }}
                    className="mt-3 flex w-full items-center justify-center gap-2 rounded-xl border border-slate-200 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    <Lock size={14} /> Lock app
                  </button>
                  </motion.div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </div>
      ) : (
        /* DESKTOP WEB SHELL (1440px Baseline Sidebar Workspace) */
        <div className="flex min-h-screen">
          {/* Fixed Left Sidebar (248px) */}
          <aside className="sticky top-0 flex h-screen w-[248px] shrink-0 flex-col justify-between border-r border-slate-200 bg-white px-4 py-5">
            <div className="space-y-6">
              {/* Brand */}
              <div className="px-2.5">
                <button
                  type="button"
                  onClick={() => navigateTo('today')}
                  className="font-display text-xl font-bold tracking-tight text-slate-900 whitespace-nowrap"
                >
                  hisabh
                </button>
              </div>

              {/* Primary Navigation */}
              <nav aria-label="Primary navigation" className="space-y-1">
                {primaryNavItems.map((item) => {
                  const Icon = item.icon;
                  const active = nav === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => navigateTo(item.id)}
                      className={`relative flex w-full items-center justify-between rounded-xl px-3 py-2 text-xs font-medium transition-colors whitespace-nowrap ${
                        active
                          ? 'font-semibold text-indigo-700'
                          : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
                      }`}
                    >
                      {active && (
                        <motion.span
                          layoutId="desktop-sidebar-active"
                          transition={{ type: 'spring', stiffness: 420, damping: 34 }}
                          className="absolute inset-0 rounded-xl bg-indigo-50/90"
                        />
                      )}
                      <span className="relative z-10 flex items-center gap-2.5">
                        <Icon size={16} />
                        <span>{item.label}</span>
                      </span>
                      {item.badge !== undefined && item.badge > 0 && (
                        <span className="relative z-10 rounded-full bg-amber-300/90 px-2 py-0.5 font-mono text-[10px] font-bold text-slate-950 tabular-nums">
                          {item.badge}
                        </span>
                      )}
                    </button>
                  );
                })}
              </nav>
            </div>

            {/* Utility Navigation & Viewport Switch */}
            <div className="space-y-4">
              <div className="space-y-1 border-t border-slate-100 pt-4">
                {[
                  { id: 'import' as PrimaryNav, label: 'Import statements', icon: FileUp },
                  { id: 'settings' as PrimaryNav, label: 'Settings', icon: Settings },
                  { id: 'feedback' as PrimaryNav, label: 'Feedback', icon: MessageSquare },
                ].map((item) => {
                  const Icon = item.icon;
                  const active = nav === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => navigateTo(item.id)}
                      className={`flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium transition-colors whitespace-nowrap ${
                        active
                          ? 'bg-slate-100 font-semibold text-slate-900'
                          : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
                      }`}
                    >
                      <Icon size={15} />
                      <span>{item.label}</span>
                    </button>
                  );
                })}
                <button
                  type="button"
                  onClick={lockNow}
                  className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900 whitespace-nowrap"
                >
                  <Lock size={15} />
                  <span>Lock</span>
                </button>
              </div>
            </div>
          </aside>

          {/* Main Workspace Canvas */}
          <div className="flex min-w-0 flex-1 flex-col">
            {/* Clean Top Bar */}
            <header className="sticky top-0 z-20 flex items-center justify-between gap-6 border-b border-slate-200 bg-white/90 px-6 py-3.5 backdrop-blur-md">
              <form onSubmit={handleGlobalSearchSubmit} className="relative w-full max-w-md">
                <Search
                  size={15}
                  className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                />
                <input
                  type="text"
                  value={globalSearch}
                  onChange={(e) => setGlobalSearch(e.target.value)}
                  placeholder="Search payee, amount or person…"
                  className="w-full rounded-xl border border-slate-200 bg-slate-50/70 py-2 pl-9 pr-3 text-xs text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:outline-none"
                />
              </form>

              <div className="flex items-center gap-3 shrink-0">
                <button
                  type="button"
                  onClick={() => setNav('import')}
                  className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-indigo-700 whitespace-nowrap"
                >
                  Import statement
                </button>
              </div>
            </header>

            <main className="mx-auto w-full max-w-[1200px] flex-1 px-6 py-6">
              <AnimatePresence mode="wait">
                <motion.div
                  key={`desk-${nav}`}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -4 }}
                  transition={{ duration: 0.16, ease: [0.16, 1, 0.3, 1] }}
                >
                  {demoBanner}
                  {renderScreen()}
                </motion.div>
              </AnimatePresence>
            </main>
          </div>
        </div>
      )}

      {/* Interactive Drawers & Modals */}
      <TransactionEditorDrawer
        key={editingTx?.id ?? 'closed'}
        transaction={editingTx}
        accounts={accounts}
        categories={categoryNames}
        onClose={() => setEditingTx(null)}
        onSave={handleSaveTransaction}
        onDelete={handleDeleteTransaction}
      />

      <AddCashPaymentModal
        open={addCashOpen}
        categories={categoryNames}
        onClose={() => setAddCashOpen(false)}
        onAdd={handleAddCashPayment}
      />

      <AddAccountModal
        open={addAccountMode !== null}
        initialMode={addAccountMode ?? 'account'}
        onClose={() => setAddAccountMode(null)}
        onAdd={handleAddAccount}
      />

      <PinLockOverlay
        open={locked}
        onUnlock={() => setLocked(false)}
        onFeedback={() => {
          setSettingsTab('feedback');
          setNav('settings');
        }}
      />

      {/* Subtle Toast Confirmation */}
      <AnimatePresence>
        {toast && (
          <motion.div
            initial={{ opacity: 0, y: 12, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 10, scale: 0.96 }}
            transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
            className="fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-900 px-4 py-2.5 text-xs font-medium text-white shadow-lg"
          >
            <CheckCircle2 size={14} className="text-emerald-400" />
            <span>{toast}</span>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
    </MotionConfig>
  );
}
