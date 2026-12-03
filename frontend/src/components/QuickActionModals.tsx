import React, { useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { Lock, ShieldCheck, X } from 'lucide-react';
import { AccountItem, AccountType, TransactionItem } from '../types/finance';
import { formatINR } from '../utils/format';

export const AddCashPaymentModal: React.FC<{
  open: boolean;
  categories: string[];
  onClose: () => void;
  onAdd: (tx: TransactionItem) => void;
}> = ({ open, categories, onClose, onAdd }) => {
  const [payee, setPayee] = useState('');
  const [amount, setAmount] = useState('');
  const [category, setCategory] = useState(categories[0] ?? 'Food & Dining');
  const [date, setDate] = useState('2026-11-30');
  const [note, setNote] = useState('');

  if (!open) return null;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const num = Math.max(1, Number(amount) || 0);
    onAdd({
      id: `cash-${Date.now()}`,
      date,
      dateLabel: '30 Nov 2026',
      payee: payee.trim() || 'Cash expense',
      rawNarration: `CASH PAYMENT / ${payee.trim() || 'Manual entry'}`,
      amount: num,
      direction: 'out',
      kind: 'Expense',
      accountId: 'cash-wallet',
      accountName: 'Cash in hand',
      category,
      paidBy: 'Cash',
      note,
    });
    setPayee('');
    setAmount('');
    setNote('');
    onClose();
  };

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: 0.15 }}
        className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 p-4 backdrop-blur-[2px]"
        onClick={onClose}
      >
        <motion.div
          initial={{ opacity: 0, scale: 0.96, y: 8 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.96, y: 8 }}
          transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
          className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-xl"
          onClick={(e) => e.stopPropagation()}
        >
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <h3 className="text-base font-semibold text-slate-900">Add cash payment</h3>
          <button
            type="button"
            onClick={onClose}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X size={17} />
          </button>
        </div>
        <form onSubmit={submit} className="mt-4 space-y-4">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-700">Paid to</label>
            <input
              type="text"
              required
              placeholder="e.g. Local vegetable market"
              value={payee}
              onChange={(e) => setPayee(e.target.value)}
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">Amount (₹)</label>
              <input
                type="number"
                required
                min={1}
                placeholder="450"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-sm tabular-nums focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">Date</label>
              <input
                type="date"
                value={date}
                onChange={(e) => setDate(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-700">Category</label>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
            >
              {categories.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-700">Note (optional)</label>
            <input
              type="text"
              placeholder="Dinner split, auto fare, etc."
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              Save cash payment
            </button>
          </div>
        </form>
        </motion.div>
      </motion.div>
    </AnimatePresence>
  );
};

export const AddAccountModal: React.FC<{
  open: boolean;
  initialMode?: 'account' | 'loan';
  onClose: () => void;
  onAdd: (account: AccountItem) => void;
}> = ({ open, initialMode = 'account', onClose, onAdd }) => {
  const [name, setName] = useState('');
  const [institution, setInstitution] = useState('');
  const [type, setType] = useState<AccountType>(initialMode === 'loan' ? 'loan' : 'bank');
  const [balance, setBalance] = useState('');

  if (!open) return null;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const num = Math.max(0, Number(balance) || 0);
    onAdd({
      id: `acc-${Date.now()}`,
      name: name.trim() || (type === 'loan' ? 'Home Loan' : 'New Bank Account'),
      institution: institution.trim() || 'Bank',
      type,
      balance: num,
      isLiability: type === 'credit_card' || type === 'loan',
      subtitle: type === 'loan' ? 'EMI tracked locally' : 'Added manually',
      lastUpdated: '30 Nov 2026',
    });
    setName('');
    setInstitution('');
    setBalance('');
    onClose();
  };

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: 0.15 }}
        className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 p-4 backdrop-blur-[2px]"
        onClick={onClose}
      >
        <motion.div
          initial={{ opacity: 0, scale: 0.96, y: 8 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.96, y: 8 }}
          transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
          className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-xl"
          onClick={(e) => e.stopPropagation()}
        >
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <h3 className="text-base font-semibold text-slate-900">
            {initialMode === 'loan' ? 'Add a loan' : 'Add account'}
          </h3>
          <button
            type="button"
            onClick={onClose}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X size={17} />
          </button>
        </div>
        <form onSubmit={submit} className="mt-4 space-y-4">
          <div className="grid grid-cols-2 gap-2">
            {(
              [
                { id: 'bank', label: 'Bank account' },
                { id: 'credit_card', label: 'Credit card' },
                { id: 'investment', label: 'Investment' },
                { id: 'loan', label: 'Loan / EMI' },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setType(opt.id)}
                className={`rounded-xl border px-3 py-2 text-xs font-medium transition-colors ${
                  type === opt.id
                    ? 'border-indigo-600 bg-indigo-50 text-indigo-700'
                    : 'border-slate-200 text-slate-600 hover:bg-slate-50'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-700">Account name</label>
            <input
              type="text"
              required
              placeholder={type === 'loan' ? 'e.g. Car Loan HDFC' : 'e.g. Kotak 811 Savings'}
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">Institution</label>
              <input
                type="text"
                placeholder="e.g. Kotak Bank"
                value={institution}
                onChange={(e) => setInstitution(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">
                {type === 'credit_card' || type === 'loan' ? 'Current due (₹)' : 'Opening balance (₹)'}
              </label>
              <input
                type="number"
                required
                min={0}
                placeholder="25000"
                value={balance}
                onChange={(e) => setBalance(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-sm tabular-nums focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              Add {type === 'loan' ? 'loan' : 'account'}
            </button>
          </div>
        </form>
        </motion.div>
      </motion.div>
    </AnimatePresence>
  );
};

export const PinLockOverlay: React.FC<{
  open: boolean;
  onUnlock: () => void;
  onFeedback: () => void;
}> = ({ open, onUnlock, onFeedback }) => {
  const [pin, setPin] = useState('1234');
  const [error, setError] = useState('');

  if (!open) return null;

  const handleUnlock = (e: React.FormEvent) => {
    e.preventDefault();
    if (pin.trim().length < 4) {
      setError('Enter your 4-digit PIN (e.g. 1234 for demo).');
      return;
    }
    setError('');
    onUnlock();
  };

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: 0.18 }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-100/95 p-4 backdrop-blur-md"
    >
      <motion.div
        initial={{ opacity: 0, scale: 0.96, y: 10 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }}
        className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-7 shadow-lg"
      >
        <div className="flex items-center justify-between">
          <span className="font-display text-xl font-bold tracking-tight text-slate-900">
            hisabh
          </span>
          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-700">
            <ShieldCheck size={14} /> Local vault
          </span>
        </div>

        <div className="mt-6">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
            <Lock size={18} />
          </div>
          <h2 className="mt-3 font-display text-lg font-semibold text-slate-900">
            Unlock Riya&apos;s workspace
          </h2>
          <p className="mt-1 text-xs leading-relaxed text-slate-500">
            Runs strictly on this laptop inside your encrypted local SQLite database. Nothing is uploaded.
          </p>
        </div>

        <form onSubmit={handleUnlock} className="mt-5 space-y-4">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-700">PIN</label>
            <input
              type="password"
              inputMode="numeric"
              maxLength={6}
              value={pin}
              onChange={(e) => {
                setPin(e.target.value);
                setError('');
              }}
              placeholder="••••"
              className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 font-mono text-base tracking-[0.3em] text-slate-900 focus:border-indigo-600 focus:outline-none focus:ring-2 focus:ring-indigo-600/15"
            />
            {error && <p className="mt-1.5 text-xs text-rose-600">{error}</p>}
          </div>

          <button
            type="submit"
            className="w-full rounded-xl bg-indigo-600 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-indigo-700"
          >
            Unlock
          </button>
        </form>

        <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3 text-xs text-slate-500">
          <span>Demo PIN prefilled ({formatINR(2196080)} tracked)</span>
          <button
            type="button"
            onClick={() => {
              onUnlock();
              onFeedback();
            }}
            className="font-medium text-indigo-600 hover:underline"
          >
            Stuck? Tell us
          </button>
        </div>
      </motion.div>
    </motion.div>
  );
};
