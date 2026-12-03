import React, { useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { ChevronDown, ChevronUp, Plus, Trash2, X } from 'lucide-react';
import { AccountItem, TransactionItem, TxKind } from '../types/finance';
import { formatINR } from '../utils/format';

interface TransactionEditorDrawerProps {
  transaction: TransactionItem | null;
  accounts: AccountItem[];
  categories: string[];
  onClose: () => void;
  onSave: (updated: TransactionItem, rememberRule: boolean) => void;
  onDelete: (id: string) => void;
}

const TX_KINDS: TxKind[] = [
  'Expense',
  'Income',
  'Transfer',
  'Investment',
  'Lending',
  'Repayment',
  'Fee',
];

export const TransactionEditorDrawer: React.FC<TransactionEditorDrawerProps> = ({
  transaction,
  accounts,
  categories,
  onClose,
  onSave,
  onDelete,
}) => {
  const [kind, setKind] = useState<TxKind>(transaction?.kind ?? 'Expense');
  const [payee, setPayee] = useState(transaction?.payee ?? '');
  const [amount, setAmount] = useState(String(transaction?.amount ?? 0));
  const [date, setDate] = useState(transaction?.date ?? '2026-11-28');
  const [accountId, setAccountId] = useState(transaction?.accountId ?? 'hdfc-savings');
  const [category, setCategory] = useState(transaction?.category ?? 'Rent & Housing');
  const [paidBy, setPaidBy] = useState(transaction?.paidBy ?? 'UPI');
  const [tags, setTags] = useState(transaction?.tags?.join(', ') ?? '');
  const [note, setNote] = useState(transaction?.note ?? '');
  const [splitEnabled, setSplitEnabled] = useState(transaction?.splitEnabled ?? false);
  const [splitRows, setSplitRows] = useState<{ category: string; amount: string }[]>([
    { category: transaction?.category ?? 'Food & Dining', amount: String(Math.round((transaction?.amount ?? 1000) / 2)) },
    { category: 'Miscellaneous', amount: String(Math.round((transaction?.amount ?? 1000) / 2)) },
  ]);
  const [rememberRule, setRememberRule] = useState(true);
  const [showRaw, setShowRaw] = useState(false);

  if (!transaction) return null;

  const numericAmount = Math.max(0, Number(amount) || 0);
  const selectedAcct = accounts.find((a) => a.id === accountId);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onSave(
      {
        ...transaction,
        kind,
        payee: payee.trim() || transaction.payee,
        amount: numericAmount,
        date,
        accountId,
        accountName: selectedAcct?.name ?? transaction.accountName,
        category,
        paidBy,
        tags: tags
          .split(',')
          .map((t) => t.trim())
          .filter(Boolean),
        note,
        splitEnabled,
      },
      rememberRule
    );
  };

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: 0.16 }}
        className="fixed inset-0 z-50 flex items-end justify-end bg-slate-950/40 backdrop-blur-[2px] sm:items-stretch"
        onClick={onClose}
      >
        <motion.div
          initial={{ x: 40, opacity: 0.6 }}
          animate={{ x: 0, opacity: 1 }}
          exit={{ x: 40, opacity: 0 }}
          transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }}
          className="flex max-h-[92vh] w-full flex-col overflow-hidden rounded-t-2xl bg-white shadow-2xl sm:max-h-screen sm:max-w-lg sm:rounded-l-2xl sm:rounded-tr-none"
          onClick={(e) => e.stopPropagation()}
        >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Edit transaction</h2>
            <p className="text-xs text-slate-500">
              {transaction.direction === 'in' ? 'Money in' : 'Money out'} · {transaction.dateLabel}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="flex h-9 w-9 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-900"
            aria-label="Close editor"
          >
            <X size={18} />
          </button>
        </div>

        {/* Scrollable body */}
        <form onSubmit={handleSubmit} className="flex-1 space-y-5 overflow-y-auto p-5 thin-scrollbar">
          {/* Collapsible raw bank statement narration */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
            <button
              type="button"
              onClick={() => setShowRaw((prev) => !prev)}
              className="flex w-full items-center justify-between text-left"
            >
              <div>
                <span className="text-xs font-medium text-slate-700">
                  Original statement text
                </span>
                <span className="ml-2 text-[11px] text-slate-400">kept unchanged</span>
              </div>
              {showRaw ? <ChevronUp size={15} className="text-slate-400" /> : <ChevronDown size={15} className="text-slate-400" />}
            </button>
            <p className="mt-1.5 truncate font-mono text-xs text-slate-600">
              {transaction.rawNarration}
            </p>
            {showRaw && transaction.ruleApplied && (
              <div className="mt-2.5 border-t border-slate-200 pt-2 text-xs text-slate-500">
                Sorted by: <span className="font-medium text-slate-700">{transaction.ruleApplied}</span>
              </div>
            )}
          </div>

          {/* Type selector */}
          <div>
            <label className="mb-2 block text-xs font-medium text-slate-700">Type</label>
            <div className="flex flex-wrap gap-1.5">
              {TX_KINDS.map((k) => {
                const active = kind === k;
                return (
                  <button
                    key={k}
                    type="button"
                    onClick={() => setKind(k)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap ${
                      active
                        ? 'bg-slate-900 text-white'
                        : 'border border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:text-slate-900'
                    }`}
                  >
                    {k}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Payee & Amount */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">Payee name</label>
              <input
                type="text"
                value={payee}
                onChange={(e) => setPayee(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/15"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">Amount (₹)</label>
              <input
                type="number"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 font-mono text-sm font-semibold text-slate-900 tabular-nums focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/15"
              />
            </div>
          </div>

          {/* Date & Account */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">Date</label>
              <input
                type="date"
                value={date}
                onChange={(e) => setDate(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/15"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">Account</label>
              <select
                value={accountId}
                onChange={(e) => setAccountId(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/15"
              >
                {accounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Category & Paid by */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">Category</label>
              <select
                value={category}
                disabled={splitEnabled}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 disabled:bg-slate-50 disabled:text-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/15"
              >
                {categories.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">Paid by</label>
              <select
                value={paidBy}
                onChange={(e) => setPaidBy(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/15"
              >
                <option value="UPI">UPI</option>
                <option value="Credit Card">Credit Card</option>
                <option value="NEFT">NEFT / IMPS</option>
                <option value="NetBanking">NetBanking</option>
                <option value="Cash">Cash</option>
              </select>
            </div>
          </div>

          {/* Fixed Split Across Categories Control (replaces broken border checkbox!) */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/50 p-3.5">
            <div className="flex items-center justify-between">
              <div>
                <div className="text-xs font-semibold text-slate-800">Split across categories</div>
                <div className="text-[11px] text-slate-500">
                  Assign portions of {formatINR(numericAmount)} to multiple categories
                </div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={splitEnabled}
                onClick={() => setSplitEnabled((s) => !s)}
                className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${
                  splitEnabled ? 'bg-indigo-600' : 'bg-slate-200'
                }`}
              >
                <span
                  className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform ${
                    splitEnabled ? 'translate-x-5' : 'translate-x-0'
                  }`}
                />
              </button>
            </div>

            {splitEnabled && (
              <div className="mt-3 space-y-2 border-t border-slate-200 pt-3">
                {splitRows.map((row, idx) => (
                  <div key={idx} className="flex items-center gap-2">
                    <select
                      value={row.category}
                      onChange={(e) => {
                        const next = [...splitRows];
                        next[idx].category = e.target.value;
                        setSplitRows(next);
                      }}
                      className="flex-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800"
                    >
                      {categories.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                    <input
                      type="number"
                      value={row.amount}
                      onChange={(e) => {
                        const next = [...splitRows];
                        next[idx].amount = e.target.value;
                        setSplitRows(next);
                      }}
                      className="w-24 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-right font-mono text-xs text-slate-900 tabular-nums"
                    />
                  </div>
                ))}
                <button
                  type="button"
                  onClick={() =>
                    setSplitRows([...splitRows, { category: 'Shopping', amount: '0' }])
                  }
                  className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-700"
                >
                  <Plus size={13} /> Add split line
                </button>
              </div>
            )}
          </div>

          {/* Tags & Note */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">Tags</label>
              <input
                type="text"
                value={tags}
                placeholder="e.g. goa trip, office"
                onChange={(e) => setTags(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/15"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">Note</label>
              <input
                type="text"
                value={note}
                placeholder="e.g. Dinner at Truffles"
                onChange={(e) => setNote(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/15"
              />
            </div>
          </div>

          {/* Rule scope */}
          <div className="space-y-2 rounded-xl border border-slate-200 p-3.5 text-xs">
            <label className="flex cursor-pointer items-center gap-2.5">
              <input
                type="radio"
                checked={rememberRule}
                onChange={() => setRememberRule(true)}
                className="h-4 w-4 text-indigo-600 focus:ring-indigo-500"
              />
              <span className="font-medium text-slate-800">
                Every line from {payee} (remember as a rule)
              </span>
            </label>
            <label className="flex cursor-pointer items-center gap-2.5">
              <input
                type="radio"
                checked={!rememberRule}
                onChange={() => setRememberRule(false)}
                className="h-4 w-4 text-indigo-600 focus:ring-indigo-500"
              />
              <span className="text-slate-600">Only this transaction</span>
            </label>
          </div>

          {/* Footer actions */}
          {(transaction.editUrl || transaction.balanceAfter !== undefined) ? (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
            <p className="text-xs text-slate-500">Saving from the new screens comes next.</p>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Close
              </button>
              {transaction.editUrl && (
                <a
                  href={transaction.editUrl}
                  className="rounded-xl bg-indigo-600 px-5 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
                >
                  Edit in current screen
                </a>
              )}
            </div>
          </div>
          ) : (
          <div className="flex items-center justify-between border-t border-slate-200 pt-4">
            <button
              type="button"
              onClick={() => onDelete(transaction.id)}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-medium text-rose-600 hover:bg-rose-50"
            >
              <Trash2 size={14} /> Delete line
            </button>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-xl bg-indigo-600 px-5 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
              >
                Save changes
              </button>
            </div>
          </div>
          )}
        </form>
        </motion.div>
      </motion.div>
    </AnimatePresence>
  );
};
