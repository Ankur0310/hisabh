import React, { useCallback, useEffect, useState } from 'react';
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
import { PrimaryNav, TransactionItem } from './types/finance';
import { getJSON } from './api/client';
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
import { AddAccountModal } from './components/QuickActionModals';

const NAVS: PrimaryNav[] = ['today', 'inbox', 'money', 'people', 'investments', 'plan', 'reports', 'import', 'settings', 'feedback'];

/** /app/money/transactions → ('money', 'transactions'); the address follows the screen, so Back and refresh work. */
function readPath(): { nav: PrimaryNav; sub: string } {
  const parts = window.location.pathname.replace(/^\/app\/?/, '').split('/').filter(Boolean);
  const nav = (NAVS as string[]).includes(parts[0]) ? (parts[0] as PrimaryNav) : 'today';
  return { nav, sub: parts[1] ?? '' };
}

export default function App() {
  const start = readPath();
  const [nav, setNavState] = useState<PrimaryNav>(start.nav === 'feedback' ? 'settings' : start.nav);
  const [isNarrowScreen, setIsNarrowScreen] = useState(() => window.innerWidth < 768);
  const [device, setDevice] = useState<string>('laptop');
  const [questions, setQuestions] = useState(0);

  const [inboxKind, setInboxKind] = useState<string | undefined>(start.nav === 'inbox' ? start.sub || undefined : undefined);
  const [moneyTab, setMoneyTab] = useState<MoneyTab>(
    start.nav === 'money' && ['overview', 'transactions', 'accounts', 'transfers'].includes(start.sub) ? (start.sub as MoneyTab) : 'overview'
  );
  const [selectedAccountId, setSelectedAccountId] = useState<string>('');
  const [txSearchPrefill, setTxSearchPrefill] = useState('');
  const [txCategoryPrefill, setTxCategoryPrefill] = useState('All');
  const [settingsTab, setSettingsTab] = useState<SettingsTab>(
    start.nav === 'feedback'
      ? 'feedback'
      : start.nav === 'settings' && ['general', 'rules', 'categories', 'phone', 'feedback'].includes(start.sub)
        ? (start.sub as SettingsTab)
        : 'general'
  );
  const [firstRun] = useState(() => new URLSearchParams(window.location.search).get('first') === '1');
  const [globalSearch, setGlobalSearch] = useState('');
  const [refresh, setRefresh] = useState(0);

  const [editing, setEditing] = useState<{ txnId: number | null; entryId: number | null } | null>(null);
  const [addAccountMode, setAddAccountMode] = useState<'account' | 'loan' | null>(null);
  const [moreSheetOpen, setMoreSheetOpen] = useState(false);
  const [mobileSearchOpen, setMobileSearchOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    const check = () => setIsNarrowScreen(window.innerWidth < 768);
    window.addEventListener('resize', check);
    return () => window.removeEventListener('resize', check);
  }, []);

  useEffect(() => {
    getJSON<{ device: string; questions: number }>('/me')
      .then((m) => {
        setDevice(m.device);
        if (m.questions) setQuestions(m.questions);
      })
      .catch(() => undefined);
  }, []);

  // Keep the address in step with the screen
  const sub = nav === 'money' ? moneyTab : nav === 'settings' ? settingsTab : nav === 'inbox' ? inboxKind ?? '' : '';
  useEffect(() => {
    const path = `/app/${nav}${sub && !(nav === 'money' && sub === 'overview') && !(nav === 'settings' && sub === 'general') ? `/${sub}` : ''}`;
    if (window.location.pathname !== path) window.history.pushState(null, '', path);
  }, [nav, sub]);
  useEffect(() => {
    const back = () => {
      const p = readPath();
      setNavState(p.nav === 'feedback' ? 'settings' : p.nav);
      if (p.nav === 'money') setMoneyTab((['overview', 'transactions', 'accounts', 'transfers'].includes(p.sub) ? p.sub : 'overview') as MoneyTab);
      if (p.nav === 'settings') setSettingsTab((['general', 'rules', 'categories', 'phone', 'feedback'].includes(p.sub) ? p.sub : 'general') as SettingsTab);
      if (p.nav === 'feedback') setSettingsTab('feedback');
    };
    window.addEventListener('popstate', back);
    return () => window.removeEventListener('popstate', back);
  }, []);

  const isMobileLayout = isNarrowScreen;
  const isPhone = device === 'phone';

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast((t) => (t === msg ? null : t)), 3200);
  }, []);

  const lockNow = () => {
    fetch('/logout', { method: 'POST', credentials: 'same-origin' }).finally(() => {
      window.location.href = '/login?next=/app';
    });
  };

  const navigateTo = (target: PrimaryNav) => {
    if (target === 'feedback') {
      setSettingsTab('feedback');
      setNavState('settings');
    } else {
      setNavState(target);
    }
    setMoreSheetOpen(false);
    window.scrollTo({ top: 0 });
  };

  const handleGlobalSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setTxSearchPrefill(globalSearch);
    setTxCategoryPrefill('All');
    setMoneyTab('transactions');
    navigateTo('money');
    setMobileSearchOpen(false);
  };

  const openTx = (tx: TransactionItem) => {
    // Ledger lines (Money › an account) carry a running balance and an entry id; statement rows carry their own id
    if (tx.balanceAfter !== undefined) setEditing({ txnId: null, entryId: Number(tx.id) });
    else setEditing({ txnId: Number(tx.id), entryId: null });
  };

  const afterChange = (msg: string) => {
    if (msg) showToast(msg);
    setRefresh((r) => r + 1);
  };

  const primaryNavItems: { id: PrimaryNav; label: string; icon: React.ComponentType<{ size?: number }>; badge?: number }[] = [
    { id: 'today', label: 'Today', icon: Home },
    { id: 'inbox', label: 'Inbox', icon: Inbox, badge: questions },
    { id: 'money', label: 'Money', icon: Wallet },
    { id: 'people', label: 'People', icon: Users },
    { id: 'investments', label: 'Investments', icon: TrendingUp },
    { id: 'plan', label: 'Plan', icon: Target },
    { id: 'reports', label: 'Reports', icon: BarChart3 },
  ];

  const renderScreen = () => {
    switch (nav) {
      case 'today':
        return (
          <TodayView
            key={refresh}
            isMobile={isMobileLayout}
            onNavigate={navigateTo}
            onOpenInboxKind={(k) => {
              setInboxKind(k);
              navigateTo('inbox');
            }}
            onSelectAccount={(code) => {
              setSelectedAccountId(code);
              setMoneyTab('overview');
              navigateTo('money');
            }}
            onInspectCategory={(cat) => {
              setTxCategoryPrefill(cat);
              setTxSearchPrefill('');
              setMoneyTab('transactions');
              navigateTo('money');
            }}
          />
        );
      case 'inbox':
        return (
          <InboxView
            key={refresh}
            isMobile={isMobileLayout}
            isPhone={isPhone}
            initialKind={inboxKind}
            onCountChange={setQuestions}
            onOpenRules={() => {
              setSettingsTab('rules');
              navigateTo('settings');
            }}
            onToast={showToast}
          />
        );
      case 'money':
        return (
          <MoneyView
            key={`${txSearchPrefill}-${txCategoryPrefill}-${refresh}`}
            isMobile={isMobileLayout}
            activeTab={moneyTab}
            selectedAccountId={selectedAccountId}
            initialSearch={txSearchPrefill}
            initialCategoryFilter={txCategoryPrefill}
            onChangeTab={setMoneyTab}
            onSelectAccount={setSelectedAccountId}
            onEditTransaction={openTx}
            onOpenAddCash={() => setEditing({ txnId: 0, entryId: null })}
            onOpenAddAccount={(mode) => setAddAccountMode(mode)}
            onGoImport={() => navigateTo("import")}
            onToast={showToast}
          />
        );
      case 'people':
        return <PeopleView key={refresh} isMobile={isMobileLayout} onToast={showToast} />;
      case 'investments':
        return <InvestmentsView key={refresh} isMobile={isMobileLayout} onToast={showToast} />;
      case 'plan':
        return <PlanView key={refresh} isMobile={isMobileLayout} onToast={showToast} />;
      case 'reports':
        return <ReportsView key={refresh} isMobile={isMobileLayout} />;
      case 'import':
        return <ImportView key={refresh} isMobile={isMobileLayout} onToast={showToast} onGoInbox={() => navigateTo('inbox')} onAddAccount={() => setAddAccountMode('account')} />;
      case 'settings':
        return (
          <SettingsView
            key={refresh}
            isMobile={isMobileLayout}
            isPhone={isPhone}
            activeTab={settingsTab}
            onChangeTab={setSettingsTab}
            onToast={showToast}
            onLockNow={lockNow}
            firstRun={firstRun}
          />
        );
      default:
        return null;
    }
  };

  const moreItems: { id: PrimaryNav; label: string; icon: React.ComponentType<{ size?: number; className?: string }> }[] = [
    { id: 'investments', label: 'Investments', icon: TrendingUp },
    { id: 'plan', label: 'Plan & budgets', icon: Target },
    { id: 'reports', label: 'Reports', icon: BarChart3 },
    { id: 'import', label: 'Import statements', icon: FileUp },
    { id: 'settings', label: 'Settings', icon: Settings },
    { id: 'feedback', label: 'Feedback', icon: MessageSquare },
  ];

  return (
    <MotionConfig reducedMotion="user">
      <div className="min-h-screen bg-slate-50 text-slate-900">
        {isMobileLayout ? (
          <div className="flex min-h-screen flex-col bg-slate-50">
            <div className="relative flex min-h-screen w-full flex-col bg-slate-50">
              <header className="sticky top-0 z-30 flex h-[52px] shrink-0 items-center justify-between border-b border-slate-200 bg-white/95 px-4 pt-[env(safe-area-inset-top)] backdrop-blur-md">
                <button type="button" onClick={() => navigateTo('today')} className="font-display text-lg font-bold tracking-tight text-slate-900">
                  hisabh
                </button>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setMobileSearchOpen((s) => !s)}
                    className="flex h-10 w-10 items-center justify-center rounded-lg text-slate-600 active:bg-slate-100"
                    aria-label="Search transactions"
                  >
                    <Search size={18} />
                  </button>
                  <button
                    type="button"
                    onClick={() => navigateTo('import')}
                    className="rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white transition-transform active:scale-[0.97]"
                  >
                    Import
                  </button>
                </div>
              </header>

              <AnimatePresence>
                {mobileSearchOpen && (
                  <motion.form
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: 'auto', opacity: 1 }}
                    exit={{ height: 0, opacity: 0 }}
                    transition={{ duration: 0.18, ease: [0.23, 1, 0.32, 1] }}
                    onSubmit={handleGlobalSearchSubmit}
                    className="overflow-hidden border-b border-slate-200 bg-white"
                  >
                    <div className="flex items-center gap-2 px-4 py-2.5">
                      <input
                        type="search"
                        value={globalSearch}
                        onChange={(e) => setGlobalSearch(e.target.value)}
                        placeholder="Search payee, amount or person…"
                        className="min-w-0 flex-1 rounded-xl border border-slate-200 px-3 py-2 text-base focus:border-indigo-500 focus:outline-none"
                        autoFocus
                      />
                      <button type="submit" className="rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white">
                        Go
                      </button>
                    </div>
                  </motion.form>
                )}
              </AnimatePresence>

              <main className="flex-1 px-4 py-4 pb-24">
                <AnimatePresence mode="wait">
                  <motion.div
                    key={`mob-${nav}`}
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -4 }}
                    transition={{ duration: 0.16, ease: [0.16, 1, 0.3, 1] }}
                  >
                    {renderScreen()}
                  </motion.div>
                </AnimatePresence>
              </main>

              <nav
                aria-label="Main"
                className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 items-center border-t border-slate-200 bg-white/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-md"
              >
                {(
                  [
                    { id: 'today', label: 'Today', icon: Home },
                    { id: 'inbox', label: 'Inbox', icon: Inbox, badge: questions },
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
                      aria-current={active ? 'page' : undefined}
                      className={`relative flex h-16 flex-col items-center justify-center gap-1 transition-colors ${active ? 'text-indigo-600' : 'text-slate-500'}`}
                    >
                      {active && (
                        <motion.span
                          layoutId="mobile-tab-bar-top"
                          transition={{ type: 'spring', stiffness: 450, damping: 34 }}
                          className="absolute top-0 h-0.5 w-8 rounded-full bg-indigo-600"
                        />
                      )}
                      <div className="relative">
                        <Icon size={21} />
                        {'badge' in tab && tab.badge > 0 && (
                          <span className="absolute -right-3 -top-1.5 rounded-full bg-amber-400 px-1.5 font-mono text-[9px] font-bold text-slate-950 tabular-nums">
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
                  className={`flex h-16 flex-col items-center justify-center gap-1 transition-colors ${
                    ['investments', 'plan', 'reports', 'import', 'settings'].includes(nav) ? 'text-indigo-600' : 'text-slate-500'
                  }`}
                >
                  <MoreHorizontal size={21} />
                  <span className="text-[10px] font-semibold tracking-tight">More</span>
                </button>
              </nav>

              <AnimatePresence>
                {moreSheetOpen && (
                  <motion.div
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0 }}
                    transition={{ duration: 0.16 }}
                    className="fixed inset-0 z-40 flex items-end bg-slate-950/40 backdrop-blur-[1px]"
                    onClick={() => setMoreSheetOpen(false)}
                  >
                    <motion.div
                      initial={{ y: '100%' }}
                      animate={{ y: 0 }}
                      exit={{ y: '100%' }}
                      transition={{ duration: 0.26, ease: [0.32, 0.72, 0, 1] }}
                      className="w-full rounded-t-3xl bg-white p-5 pb-[calc(env(safe-area-inset-bottom)+20px)] shadow-2xl"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <div className="mx-auto mb-3 h-1.5 w-10 rounded-full bg-slate-200" />
                      <div className="mb-3 flex items-center justify-between">
                        <h3 className="font-display text-sm font-semibold text-slate-900">More</h3>
                        <button type="button" onClick={() => setMoreSheetOpen(false)} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100" aria-label="Close">
                          <X size={16} />
                        </button>
                      </div>
                      <div className="grid grid-cols-2 gap-2">
                        {moreItems.map((item) => {
                          const Icon = item.icon;
                          return (
                            <button
                              key={item.id}
                              type="button"
                              onClick={() => navigateTo(item.id)}
                              className="flex items-center gap-2.5 rounded-xl border border-slate-200 p-3.5 text-left text-xs font-semibold text-slate-800 transition-transform active:scale-[0.98] active:bg-slate-50"
                            >
                              <Icon size={16} className="text-indigo-600" />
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
                        className="mt-3 flex w-full items-center justify-center gap-2 rounded-xl border border-slate-200 py-3 text-xs font-semibold text-slate-700 active:bg-slate-50"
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
          <div className="flex min-h-screen">
            <aside className="sticky top-0 flex h-screen w-[248px] shrink-0 flex-col justify-between border-r border-slate-200 bg-white px-4 py-5">
              <div className="space-y-6">
                <div className="px-2.5">
                  <button type="button" onClick={() => navigateTo('today')} className="font-display text-xl font-bold tracking-tight text-slate-900">
                    hisabh
                  </button>
                </div>
                <nav aria-label="Main" className="space-y-1">
                  {primaryNavItems.map((item) => {
                    const Icon = item.icon;
                    const active = nav === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => navigateTo(item.id)}
                        aria-current={active ? 'page' : undefined}
                        className={`relative flex w-full items-center justify-between whitespace-nowrap rounded-xl px-3 py-2 text-xs font-medium transition-colors ${
                          active ? 'font-semibold text-indigo-700' : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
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
              <div className="space-y-1 border-t border-slate-100 pt-4">
                {[
                  { id: 'import' as PrimaryNav, label: 'Import statements', icon: FileUp },
                  { id: 'settings' as PrimaryNav, label: 'Settings', icon: Settings },
                  { id: 'feedback' as PrimaryNav, label: 'Feedback', icon: MessageSquare },
                ].map((item) => {
                  const Icon = item.icon;
                  const active = item.id === 'feedback' ? nav === 'settings' && settingsTab === 'feedback' : nav === item.id && !(item.id === 'settings' && settingsTab === 'feedback');
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        if (item.id === 'settings') setSettingsTab('general');
                        navigateTo(item.id);
                      }}
                      className={`flex w-full items-center gap-2.5 whitespace-nowrap rounded-xl px-3 py-2 text-xs font-medium transition-colors ${
                        active ? 'bg-slate-100 font-semibold text-slate-900' : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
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
                  className="flex w-full items-center gap-2.5 whitespace-nowrap rounded-xl px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                >
                  <Lock size={15} />
                  <span>Lock</span>
                </button>
              </div>
            </aside>

            <div className="flex min-w-0 flex-1 flex-col">
              <header className="sticky top-0 z-20 flex items-center justify-between gap-6 border-b border-slate-200 bg-white/90 px-6 py-3.5 backdrop-blur-md">
                <form onSubmit={handleGlobalSearchSubmit} className="relative w-full max-w-md">
                  <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                  <input
                    type="search"
                    value={globalSearch}
                    onChange={(e) => setGlobalSearch(e.target.value)}
                    placeholder="Search payee, amount or person…"
                    className="w-full rounded-xl border border-slate-200 bg-slate-50/70 py-2 pl-9 pr-3 text-xs text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:outline-none"
                  />
                </form>
                <button
                  type="button"
                  onClick={() => navigateTo('import')}
                  className="shrink-0 whitespace-nowrap rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition-[background-color,transform] hover:bg-indigo-700 active:scale-[0.97]"
                >
                  Import statement
                </button>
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
                    {renderScreen()}
                  </motion.div>
                </AnimatePresence>
              </main>
            </div>
          </div>
        )}

        <TransactionEditorDrawer
          open={editing !== null}
          txnId={editing?.txnId ?? null}
          entryId={editing?.entryId ?? null}
          onClose={() => setEditing(null)}
          onSaved={afterChange}
        />

        <AddAccountModal open={addAccountMode !== null} mode={addAccountMode ?? 'account'} onClose={() => setAddAccountMode(null)} onSaved={afterChange} />

        <AnimatePresence>
          {toast && (
            <motion.div
              initial={{ opacity: 0, y: 12, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 10, scale: 0.96 }}
              transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
              className={`fixed z-50 flex max-w-[calc(100vw-2rem)] items-start gap-2 rounded-xl border border-slate-800 bg-slate-900 px-4 py-2.5 text-xs font-medium text-white shadow-lg ${
                isMobileLayout ? 'inset-x-4 bottom-20' : 'bottom-5 right-5 max-w-md'
              }`}
              role="status"
            >
              <CheckCircle2 size={14} className="mt-px shrink-0 text-emerald-400" />
              <span>{toast}</span>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </MotionConfig>
  );
}
