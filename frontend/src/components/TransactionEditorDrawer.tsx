import React, { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { ChevronDown, ChevronUp, Loader2, Plus, Trash2, X } from 'lucide-react';
import { getJSON, sendJSON } from '../api/client';
import { Btn, Field, Input, Select } from './ui';

interface FormData_ {
  id: number;
  values: {
    txn_type: string;
    date: string;
    amount: number | '';
    account_id: number;
    to_account_id: number | null;
    category_id: number | null;
    description: string;
    payment_method: string;
    note: string;
    tags: string;
    splits: { category_id: number; amount: number }[];
  };
  types: { key: string; label: string; category: string; pair: boolean }[];
  oneSided: boolean;
  direction: string;
  imported: boolean;
  raw: string;
  payee: string;
  accounts: { id: number; name: string; kind: string }[];
  categories: { income: { id: number; name: string }[]; expense: { id: number; name: string }[] };
  methods: { key: string; label: string }[];
}

/** Edit one transaction, or add a cash payment (txnId 0). Opened by id; ledger lines pass their entry id. */
export const TransactionEditorDrawer: React.FC<{
  open: boolean;
  txnId: number | null; // 0 = new
  entryId?: number | null; // a ledger line: its statement row is looked up first
  title?: string;
  onClose: () => void;
  onSaved: (message: string) => void;
}> = ({ open, txnId, entryId, title, onClose, onSaved }) => {
  const [d, setD] = useState<FormData_ | null>(null);
  const [v, setV] = useState<FormData_['values'] | null>(null);
  const [useSplits, setUseSplits] = useState(false);
  const [scope, setScope] = useState<'rule' | 'line'>('rule');
  const [showRaw, setShowRaw] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<'save' | 'delete' | null>(null);
  const [notEditable, setNotEditable] = useState(false);

  useEffect(() => {
    if (!open) return;
    setD(null);
    setV(null);
    setError(null);
    setNotEditable(false);
    let live = true;
    (async () => {
      let id = txnId;
      if (entryId) {
        const r = await getJSON<{ txnId: number | null }>(`/txn-of-entry/${entryId}`);
        id = r.txnId;
        if (!id) {
          if (live) setNotEditable(true);
          return;
        }
      }
      const f = await getJSON<FormData_>(`/txn/${id ?? 0}`);
      if (!live) return;
      setD(f);
      setV(f.values);
      setUseSplits(f.values.splits.length > 0);
      setScope('rule');
    })().catch((e) => live && setError(String(e.message)));
    return () => {
      live = false;
    };
  }, [open, txnId, entryId]);

  const type = d?.types.find((t) => t.key === v?.txn_type);
  const catKind = type?.category as 'income' | 'expense' | '';
  const set = <K extends keyof FormData_['values']>(k: K, val: FormData_['values'][K]) => setV((x) => (x ? { ...x, [k]: val } : x));

  const save = async () => {
    if (!d || !v) return;
    setBusy('save');
    setError(null);
    const body: Record<string, unknown> = {
      txn_type: v.txn_type,
      date: v.date,
      amount: v.amount,
      account_id: v.account_id,
      description: v.description,
      payment_method: v.payment_method,
      note: v.note,
      tags: v.tags,
      scope,
    };
    if (type?.pair && v.to_account_id) body.to_account_id = v.to_account_id;
    if (catKind) body[`category_${catKind}`] = v.category_id ?? '';
    if (catKind === 'expense' && useSplits && v.splits.length) {
      body.use_splits = true;
      body.split_category = v.splits.map((s) => s.category_id);
      body.split_amount = v.splits.map((s) => s.amount);
    }
    try {
      const r = await sendJSON<{ message: string }>('POST', `/txn/${d.id}`, body);
      onSaved(r.message);
      onClose();
    } catch (e) {
      setError(String((e as Error).message));
    } finally {
      setBusy(null);
    }
  };

  const remove = async () => {
    if (!d || !window.confirm('Delete this transaction?')) return;
    setBusy('delete');
    try {
      const r = await sendJSON<{ message: string }>('DELETE', `/txn/${d.id}`);
      onSaved(r.message);
      onClose();
    } catch (e) {
      setError(String((e as Error).message));
    } finally {
      setBusy(null);
    }
  };

  const splitTotal = v?.splits.reduce((s, x) => s + (Number(x.amount) || 0), 0) ?? 0;

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.16 }}
          className="fixed inset-0 z-50 flex items-end justify-end bg-slate-950/40 backdrop-blur-[2px] sm:items-stretch"
          onClick={onClose}
        >
          <motion.div
            initial={{ y: 40, opacity: 0.6 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 40, opacity: 0 }}
            transition={{ duration: 0.24, ease: [0.32, 0.72, 0, 1] }}
            className="flex max-h-[92vh] w-full flex-col overflow-hidden rounded-t-2xl bg-white shadow-2xl sm:max-h-screen sm:max-w-lg sm:rounded-l-2xl sm:rounded-tr-none"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
              <div className="min-w-0">
                <h2 className="text-base font-semibold text-slate-900">
                  {title ?? (d && d.id ? 'Edit transaction' : 'Add a cash payment')}
                </h2>
                {d?.payee && <p className="truncate text-xs text-slate-500">{d.payee}</p>}
              </div>
              <button
                type="button"
                onClick={onClose}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                aria-label="Close"
              >
                <X size={18} />
              </button>
            </div>

            <div className="flex-1 space-y-4 overflow-y-auto p-5 thin-scrollbar">
              {notEditable && (
                <p className="text-sm text-slate-600">
                  This line comes from a move the app made itself (an opening balance, a loan split or a matched transfer), so
                  there is nothing to edit here. Change it through the Inbox or the transaction it came from.
                </p>
              )}
              {!d && !notEditable && !error && (
                <div className="flex justify-center py-10 text-slate-400">
                  <Loader2 size={18} className="animate-spin" />
                </div>
              )}
              {error && <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700">{error}</div>}
              {d && v && (
                <>
                  {d.raw && (
                    <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                      <button type="button" onClick={() => setShowRaw((p) => !p)} className="flex w-full items-center justify-between text-left">
                        <span className="text-xs font-medium text-slate-700">
                          Statement text <span className="ml-1 text-[11px] font-normal text-slate-400">kept as the bank wrote it</span>
                        </span>
                        {showRaw ? <ChevronUp size={15} className="text-slate-400" /> : <ChevronDown size={15} className="text-slate-400" />}
                      </button>
                      <p className={`mt-1.5 font-mono text-xs text-slate-600 ${showRaw ? 'break-words' : 'truncate'}`}>{d.raw}</p>
                    </div>
                  )}

                  <Field label="Type">
                    <Select value={v.txn_type} onChange={(e) => set('txn_type', e.target.value)}>
                      {d.types.map((t) => (
                        <option key={t.key} value={t.key}>
                          {t.label}
                        </option>
                      ))}
                    </Select>
                  </Field>

                  {catKind && !(catKind === 'expense' && useSplits) && (
                    <Field label="Category">
                      <Select value={v.category_id ?? ''} onChange={(e) => set('category_id', e.target.value ? Number(e.target.value) : null)}>
                        <option value="">Choose…</option>
                        {d.categories[catKind].map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name}
                          </option>
                        ))}
                      </Select>
                    </Field>
                  )}

                  <div className="grid grid-cols-2 gap-3">
                    <Field label="Amount (₹)">
                      <Input
                        inputMode="decimal"
                        value={v.amount}
                        disabled={d.imported}
                        onChange={(e) => set('amount', e.target.value as unknown as number)}
                      />
                    </Field>
                    <Field label="Date">
                      <Input type="date" value={v.date} disabled={d.imported} onChange={(e) => set('date', e.target.value)} />
                    </Field>
                  </div>

                  {!d.oneSided && (
                    <div className={`grid gap-3 ${type?.pair ? 'grid-cols-2' : 'grid-cols-1'}`}>
                      <Field label={type?.pair ? 'From' : 'Account'}>
                        <Select value={v.account_id} disabled={d.imported} onChange={(e) => set('account_id', Number(e.target.value))}>
                          {d.accounts.map((a) => (
                            <option key={a.id} value={a.id}>
                              {a.name}
                            </option>
                          ))}
                        </Select>
                      </Field>
                      {type?.pair && (
                        <Field label="To">
                          <Select value={v.to_account_id ?? ''} onChange={(e) => set('to_account_id', e.target.value ? Number(e.target.value) : null)}>
                            <option value="">Choose…</option>
                            {d.accounts
                              .filter((a) => a.id !== v.account_id)
                              .map((a) => (
                                <option key={a.id} value={a.id}>
                                  {a.name}
                                </option>
                              ))}
                          </Select>
                        </Field>
                      )}
                    </div>
                  )}

                  {!d.imported && (
                    <div className="grid grid-cols-2 gap-3">
                      <Field label="What it was">
                        <Input value={v.description} onChange={(e) => set('description', e.target.value)} />
                      </Field>
                      <Field label="Paid by">
                        <Select value={v.payment_method} onChange={(e) => set('payment_method', e.target.value)}>
                          {d.methods.map((m) => (
                            <option key={m.key} value={m.key}>
                              {m.label}
                            </option>
                          ))}
                        </Select>
                      </Field>
                    </div>
                  )}

                  {catKind === 'expense' && (
                    <div className="rounded-xl border border-slate-200 p-3.5">
                      <label className="flex cursor-pointer items-center gap-2.5 text-xs font-medium text-slate-800">
                        <input
                          type="checkbox"
                          checked={useSplits}
                          onChange={(e) => {
                            setUseSplits(e.target.checked);
                            if (e.target.checked && !v.splits.length) {
                              const half = Math.round((Number(v.amount) || 0) / 2);
                              set('splits', [
                                { category_id: v.category_id ?? d.categories.expense[0]?.id, amount: half },
                                { category_id: d.categories.expense[0]?.id, amount: (Number(v.amount) || 0) - half },
                              ]);
                            }
                          }}
                          className="h-4 w-4 rounded border-slate-300 text-indigo-600"
                        />
                        Split across categories
                      </label>
                      {useSplits && (
                        <div className="mt-3 space-y-2">
                          {v.splits.map((sp, i) => (
                            <div key={i} className="flex items-center gap-2">
                              <Select
                                value={sp.category_id}
                                onChange={(e) => set('splits', v.splits.map((x, j) => (j === i ? { ...x, category_id: Number(e.target.value) } : x)))}
                                className="flex-1"
                              >
                                {d.categories.expense.map((c) => (
                                  <option key={c.id} value={c.id}>
                                    {c.name}
                                  </option>
                                ))}
                              </Select>
                              <Input
                                inputMode="decimal"
                                value={sp.amount}
                                onChange={(e) => set('splits', v.splits.map((x, j) => (j === i ? { ...x, amount: e.target.value as unknown as number } : x)))}
                                className="!w-24"
                              />
                              <button
                                type="button"
                                aria-label="Remove this part"
                                onClick={() => set('splits', v.splits.filter((_, j) => j !== i))}
                                className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                              >
                                <Trash2 size={14} />
                              </button>
                            </div>
                          ))}
                          <div className="flex items-center justify-between text-[11px]">
                            <button
                              type="button"
                              onClick={() => set('splits', [...v.splits, { category_id: d.categories.expense[0]?.id, amount: 0 }])}
                              className="inline-flex items-center gap-1 font-medium text-indigo-600"
                            >
                              <Plus size={12} /> Add a part
                            </button>
                            <span className={Math.abs(splitTotal - (Number(v.amount) || 0)) > 0.005 ? 'text-rose-600' : 'text-slate-500'}>
                              Parts add up to ₹{splitTotal.toLocaleString('en-IN')} of ₹{(Number(v.amount) || 0).toLocaleString('en-IN')}
                            </span>
                          </div>
                        </div>
                      )}
                    </div>
                  )}

                  <div className="grid grid-cols-2 gap-3">
                    <Field label="Tags">
                      <Input value={v.tags} placeholder="trip, office" onChange={(e) => set('tags', e.target.value)} />
                    </Field>
                    <Field label="Note">
                      <Input value={v.note} onChange={(e) => set('note', e.target.value)} />
                    </Field>
                  </div>

                  {d.imported && (
                    <fieldset className="space-y-2 rounded-xl border border-slate-200 p-3.5 text-xs">
                      <legend className="px-1 font-medium text-slate-700">Apply the answer to</legend>
                      <label className="flex cursor-pointer items-center gap-2.5">
                        <input type="radio" checked={scope === 'rule'} onChange={() => setScope('rule')} className="h-4 w-4 text-indigo-600" />
                        Every line from this payee (remember as a rule)
                      </label>
                      <label className="flex cursor-pointer items-center gap-2.5">
                        <input type="radio" checked={scope === 'line'} onChange={() => setScope('line')} className="h-4 w-4 text-indigo-600" />
                        Only this line
                      </label>
                    </fieldset>
                  )}
                </>
              )}
            </div>

            {d && v && (
              <div className="flex items-center justify-between gap-2 border-t border-slate-200 px-5 py-4">
                {d.id ? (
                  <button
                    type="button"
                    onClick={remove}
                    className="inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-medium text-rose-600 hover:bg-rose-50"
                  >
                    {busy === 'delete' ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />} Delete
                  </button>
                ) : (
                  <span />
                )}
                <div className="flex items-center gap-2">
                  <Btn onClick={onClose}>Cancel</Btn>
                  <Btn primary busy={busy === 'save'} onClick={save}>
                    Save
                  </Btn>
                </div>
              </div>
            )}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
};
