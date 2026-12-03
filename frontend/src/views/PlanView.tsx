import React, { useState } from 'react';
import { motion } from 'motion/react';
import { AlertTriangle, CalendarClock, Check, Plus, Target } from 'lucide-react';
import { AccountItem, BudgetItem, GoalItem, RecurringCandidate } from '../types/finance';
import { formatINR } from '../utils/format';
import { CategoryIcon } from '../components/CategoryIcon';

interface PlanViewProps {
  isMobile: boolean;
  accounts: AccountItem[];
  budgets: BudgetItem[];
  recurring: RecurringCandidate[];
  goals: GoalItem[];
  onUpdateBudget: (id: string, limit: number) => void;
  onToggleRecurring: (id: string) => void;
  onAddGoal: (goal: GoalItem) => void;
}

export const PlanView: React.FC<PlanViewProps> = ({
  isMobile,
  accounts,
  budgets,
  recurring,
  goals,
  onUpdateBudget,
  onToggleRecurring,
  onAddGoal,
}) => {
  const [subTab, setSubTab] = useState<'plan' | 'budgets' | 'goals'>('budgets');
  const [editingBudgetId, setEditingBudgetId] = useState<string | null>(null);
  const [draftLimit, setDraftLimit] = useState('');
  const [showNewGoal, setShowNewGoal] = useState(false);

  // New goal form state
  const [goalName, setGoalName] = useState('');
  const [goalTarget, setGoalTarget] = useState('');
  const [goalDate, setGoalDate] = useState('2027-12-31');
  const [goalOutside, setGoalOutside] = useState('0');
  const [goalLinkedIds, setGoalLinkedIds] = useState<string[]>(['hdfc-savings']);
  const [goalNote, setGoalNote] = useState('');

  // Only allow asset accounts to be linked toward savings goals (fixes bug where credit cards appeared as savings!)
  const assetAccounts = accounts.filter((a) => !a.isLiability);

  const overallBudget = budgets.find((b) => b.category.startsWith('Overall'));
  const activeRecurringCount = recurring.filter((r) => r.enabled).length;

  const computeGoalSaved = (g: GoalItem) => {
    const linkedSum = g.linkedAccountIds.reduce((sum, id) => {
      const acct = accounts.find((a) => a.id === id);
      return sum + (acct && !acct.isLiability ? acct.balance : 0);
    }, 0);
    return linkedSum + g.savedOutside;
  };

  const handleCreateGoal = (e: React.FormEvent) => {
    e.preventDefault();
    const target = Math.max(1000, Number(goalTarget) || 100000);
    onAddGoal({
      id: `goal-${Date.now()}`,
      name: goalName.trim() || 'New savings goal',
      targetAmount: target,
      targetDate: goalDate,
      savedOutside: Math.max(0, Number(goalOutside) || 0),
      linkedAccountIds: goalLinkedIds,
      note: goalNote.trim(),
    });
    setGoalName('');
    setGoalTarget('');
    setGoalNote('');
    setShowNewGoal(false);
  };

  return (
    <div className="space-y-5">
      {/* Sub-nav */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1">
          {(
            [
              { id: 'plan', label: 'My plan' },
              { id: 'budgets', label: 'Budgets' },
              { id: 'goals', label: 'Goals' },
            ] as const
          ).map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setSubTab(t.id)}
              className={`relative rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors whitespace-nowrap ${
                subTab === t.id ? 'text-white' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {subTab === t.id && (
                <motion.span
                  layoutId="plan-subtab-pill"
                  transition={{ type: 'spring', stiffness: 450, damping: 34 }}
                  className="absolute inset-0 rounded-lg bg-slate-900"
                />
              )}
              <span className="relative z-10">{t.label}</span>
            </button>
          ))}
        </div>

        <span className="text-xs text-slate-500">
          Checked against real imported statements · transfers excluded
        </span>
      </div>

      {/* TAB 1: MY PLAN OVERVIEW */}
      {subTab === 'plan' && (
        <div className="space-y-6">
          <div className={`grid gap-4 ${isMobile ? 'grid-cols-1' : 'grid-cols-1 md:grid-cols-3'}`}>
            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <div className="text-xs font-medium text-slate-500">Monthly spending cap</div>
              <div className="mt-1.5 font-mono text-2xl font-bold text-slate-900 tabular-nums">
                {formatINR(overallBudget?.spent ?? 76722)}
              </div>
              <div className="mt-1 text-xs text-slate-500">
                of {formatINR(overallBudget?.limit ?? 90000)} Nov budget (85% used)
              </div>
              <button
                type="button"
                onClick={() => setSubTab('budgets')}
                className="mt-4 text-xs font-semibold text-indigo-600 hover:underline"
              >
                Adjust category budgets →
              </button>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <div className="text-xs font-medium text-slate-500">Recurring bills &amp; SIPs</div>
              <div className="mt-1.5 font-mono text-2xl font-bold text-slate-900 tabular-nums">
                {activeRecurringCount} tracked
              </div>
              <div className="mt-1 text-xs text-slate-500">
                {recurring.length - activeRecurringCount} more detected in history
              </div>
              <button
                type="button"
                onClick={() => setSubTab('budgets')}
                className="mt-4 text-xs font-semibold text-indigo-600 hover:underline"
              >
                Review recurring items →
              </button>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5">
              <div className="text-xs font-medium text-slate-500">Active savings goals</div>
              <div className="mt-1.5 font-mono text-2xl font-bold text-emerald-700 tabular-nums">
                {goals.length} goals
              </div>
              <div className="mt-1 text-xs text-slate-500">
                Linked directly to your savings &amp; investment balances
              </div>
              <button
                type="button"
                onClick={() => setSubTab('goals')}
                className="mt-4 text-xs font-semibold text-indigo-600 hover:underline"
              >
                Manage goals →
              </button>
            </div>
          </div>

          <section className="rounded-2xl border border-slate-200 bg-white p-6">
            <h2 className="font-display text-base font-semibold text-slate-900">
              November 2026 checkpoint
            </h2>
            <p className="mt-1 text-xs text-slate-500">
              You stayed within your overall spending plan by {formatINR(13278)}, though Miscellaneous (Toit Brewpub split pending) ran ₹6,000 above cap.
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => setSubTab('budgets')}
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
              >
                Inspect category budgets
              </button>
              <button
                type="button"
                onClick={() => {
                  setSubTab('goals');
                  setShowNewGoal(true);
                }}
                className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Add a new goal
              </button>
            </div>
          </section>
        </div>
      )}

      {/* TAB 2: BUDGETS & RECURRING */}
      {subTab === 'budgets' && (
        <div className={`grid gap-6 ${isMobile ? 'grid-cols-1' : 'grid-cols-1 lg:grid-cols-12'}`}>
          {/* Category Budgets */}
          <div className={isMobile ? '' : 'lg:col-span-7'}>
            <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <div>
                  <h2 className="font-display text-base font-semibold text-slate-900">
                    November 2026 budgets
                  </h2>
                  <p className="mt-0.5 text-xs text-slate-500">
                    Click any limit to update monthly target · investments &amp; lending excluded
                  </p>
                </div>
              </div>

              <div className="mt-5 space-y-4">
                {budgets.map((b) => {
                  const pct = Math.min(Math.round((b.spent / Math.max(b.limit, 1)) * 100), 100);
                  const over = b.spent > b.limit;
                  const isEditing = editingBudgetId === b.id;

                  return (
                    <div
                      key={b.id}
                      className="rounded-xl border border-slate-100 bg-slate-50/50 p-3.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2.5">
                          <CategoryIcon category={b.category} size={14} />
                          <span className="text-xs font-semibold text-slate-900">
                            {b.category}
                          </span>
                        </div>

                        {isEditing ? (
                          <form
                            onSubmit={(e) => {
                              e.preventDefault();
                              onUpdateBudget(b.id, Math.max(500, Number(draftLimit) || b.limit));
                              setEditingBudgetId(null);
                            }}
                            className="flex items-center gap-1.5"
                          >
                            <input
                              type="number"
                              value={draftLimit}
                              onChange={(e) => setDraftLimit(e.target.value)}
                              className="w-24 rounded-lg border border-indigo-400 bg-white px-2 py-1 text-right font-mono text-xs tabular-nums focus:outline-none"
                              autoFocus
                            />
                            <button
                              type="submit"
                              className="rounded-lg bg-indigo-600 px-2.5 py-1 text-[11px] font-semibold text-white"
                            >
                              Save
                            </button>
                          </form>
                        ) : (
                          <button
                            type="button"
                            onClick={() => {
                              setEditingBudgetId(b.id);
                              setDraftLimit(String(b.limit));
                            }}
                            className="font-mono text-xs text-slate-600 hover:text-indigo-600 tabular-nums"
                          >
                            <strong className={over ? 'text-rose-600' : 'text-slate-900'}>
                              {formatINR(b.spent)}
                            </strong>{' '}
                            / {formatINR(b.limit)}
                          </button>
                        )}
                      </div>

                      <div className="mt-2.5 h-2 w-full overflow-hidden rounded-full bg-slate-200/80">
                        <motion.div
                          initial={{ scaleX: 0 }}
                          animate={{ scaleX: 1 }}
                          transition={{ duration: 0.45, ease: [0.16, 1, 0.3, 1] }}
                          className={`h-full rounded-full ${
                            over
                              ? 'bg-rose-500'
                              : pct >= 85
                              ? 'bg-amber-500'
                              : 'bg-indigo-600'
                          }`}
                          style={{ width: `${pct}%`, transformOrigin: 'left' }}
                        />
                      </div>

                      <div className="mt-1.5 flex items-center justify-between text-[11px]">
                        {over ? (
                          <span className="inline-flex items-center gap-1 font-medium text-rose-600">
                            <AlertTriangle size={12} /> Over by {formatINR(b.spent - b.limit)}
                          </span>
                        ) : (
                          <span className="text-slate-500">
                            {formatINR(b.limit - b.spent)} remaining
                          </span>
                        )}
                        <span className="font-mono text-slate-400 tabular-nums">
                          {Math.round((b.spent / Math.max(b.limit, 1)) * 100)}%
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          </div>

          {/* Recurring Detection */}
          <div className={isMobile ? '' : 'lg:col-span-5'}>
            <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
              <div className="flex items-center gap-2">
                <CalendarClock size={16} className="text-indigo-600" />
                <h2 className="font-display text-base font-semibold text-slate-900">
                  Detected recurring items
                </h2>
              </div>
              <p className="mt-1 text-xs text-slate-500">
                Expected monthly items shown for planning—they never change balances until the statement line arrives.
              </p>

              <div className="mt-4 divide-y divide-slate-100">
                {recurring.map((r) => (
                  <label
                    key={r.id}
                    className="flex cursor-pointer items-start justify-between gap-3 py-3"
                  >
                    <div className="flex items-start gap-2.5 min-w-0">
                      <input
                        type="checkbox"
                        checked={r.enabled}
                        onChange={() => onToggleRecurring(r.id)}
                        className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600"
                      />
                      <div className="min-w-0">
                        <div className="truncate text-xs font-semibold text-slate-900">
                          {r.payee}
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-500">
                          {r.account} · {r.kindLabel}
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-400">
                          {r.cadence} · {r.occurrences}
                        </div>
                      </div>
                    </div>
                    <span
                      className={`font-mono text-xs font-semibold tabular-nums shrink-0 ${
                        r.direction === 'in' ? 'text-emerald-700' : 'text-slate-900'
                      }`}
                    >
                      {formatINR(r.amount)}
                    </span>
                  </label>
                ))}
              </div>
            </section>
          </div>
        </div>
      )}

      {/* TAB 3: GOALS */}
      {subTab === 'goals' && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-slate-500">
              Saved = balance of linked asset accounts + any outside savings. Credit card dues are excluded automatically.
            </p>
            <button
              type="button"
              onClick={() => setShowNewGoal((s) => !s)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700 whitespace-nowrap"
            >
              <Plus size={14} /> {showNewGoal ? 'Close form' : 'New goal'}
            </button>
          </div>

          {showNewGoal && (
            <form
              onSubmit={handleCreateGoal}
              className="rounded-2xl border border-indigo-200 bg-white p-5 sm:p-6 space-y-4"
            >
              <h3 className="font-display text-base font-semibold text-slate-900">Create goal</h3>
              <div className={`grid gap-4 ${isMobile ? 'grid-cols-1' : 'grid-cols-2'}`}>
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-slate-700">
                    Goal name
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Shimla café fund"
                    value={goalName}
                    onChange={(e) => setGoalName(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-slate-700">
                    Target (₹)
                  </label>
                  <input
                    type="number"
                    required
                    placeholder="1000000"
                    value={goalTarget}
                    onChange={(e) => setGoalTarget(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-sm tabular-nums focus:border-indigo-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-slate-700">
                    Target date
                  </label>
                  <input
                    type="date"
                    value={goalDate}
                    onChange={(e) => setGoalDate(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-slate-700">
                    Saved outside linked accounts (₹)
                  </label>
                  <input
                    type="number"
                    value={goalOutside}
                    onChange={(e) => setGoalOutside(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-sm tabular-nums focus:border-indigo-500 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <div className="mb-2 text-xs font-medium text-slate-700">
                  Link asset accounts (their balance counts toward this goal)
                </div>
                <div className="flex flex-wrap gap-2">
                  {assetAccounts.map((acc) => {
                    const checked = goalLinkedIds.includes(acc.id);
                    return (
                      <button
                        key={acc.id}
                        type="button"
                        onClick={() =>
                          setGoalLinkedIds((prev) =>
                            checked ? prev.filter((id) => id !== acc.id) : [...prev, acc.id]
                          )
                        }
                        className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs transition-colors ${
                          checked
                            ? 'border-indigo-600 bg-indigo-50 font-medium text-indigo-800'
                            : 'border-slate-200 text-slate-600 hover:bg-slate-50'
                        }`}
                      >
                        {checked && <Check size={12} />}
                        <span>{acc.name}</span>
                        <span className="font-mono text-[11px] text-slate-500">
                          {formatINR(acc.balance)}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700">Note</label>
                <input
                  type="text"
                  value={goalNote}
                  onChange={(e) => setGoalNote(e.target.value)}
                  placeholder="Optional reminder"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                />
              </div>

              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowNewGoal(false)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-medium text-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
                >
                  Add goal
                </button>
              </div>
            </form>
          )}

          <div className={`grid gap-4 ${isMobile ? 'grid-cols-1' : 'grid-cols-1 md:grid-cols-2'}`}>
            {goals.map((g) => {
              const saved = computeGoalSaved(g);
              const pct = Math.min(Math.round((saved / Math.max(g.targetAmount, 1)) * 100), 100);
              const remaining = Math.max(0, g.targetAmount - saved);

              return (
                <section
                  key={g.id}
                  className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-start gap-2.5">
                      <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
                        <Target size={16} />
                      </span>
                      <div>
                        <h3 className="font-display text-sm font-semibold text-slate-900">
                          {g.name}
                        </h3>
                        <p className="text-[11px] text-slate-500">
                          Target by {g.targetDate} · {g.linkedAccountIds.length} linked accounts
                        </p>
                      </div>
                    </div>
                    <span className="font-mono text-xs font-semibold text-indigo-700 tabular-nums">
                      {pct}%
                    </span>
                  </div>

                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                    <motion.div
                      initial={{ scaleX: 0 }}
                      animate={{ scaleX: 1 }}
                      transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
                      className="h-full rounded-full bg-emerald-600"
                      style={{ width: `${pct}%`, transformOrigin: 'left' }}
                    />
                  </div>

                  <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs">
                    <span className="font-mono font-semibold text-slate-900 tabular-nums">
                      {formatINR(saved)}{' '}
                      <span className="font-sans font-normal text-slate-500">
                        of {formatINR(g.targetAmount)}
                      </span>
                    </span>
                    <span className="text-[11px] text-slate-500">
                      {remaining === 0 ? 'Goal funded' : `${formatINR(remaining)} to go`}
                    </span>
                  </div>
                </section>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};
