import React, { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { X } from 'lucide-react';
import { getJSON, sendJSON } from '../api/client';
import { Btn, Field, Input, Select } from './ui';

const Modal: React.FC<{ open: boolean; title: string; sub?: string; onClose: () => void; children: React.ReactNode; footer: React.ReactNode }> = ({
  open,
  title,
  sub,
  onClose,
  children,
  footer,
}) => (
  <AnimatePresence>
    {open && (
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: 0.16 }}
        className="fixed inset-0 z-50 flex items-end justify-center bg-slate-950/45 backdrop-blur-[2px] sm:items-center sm:p-4"
        onClick={onClose}
      >
        <motion.div
          initial={{ opacity: 0, y: 24, scale: 0.98 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={{ opacity: 0, y: 16, scale: 0.98 }}
          transition={{ duration: 0.22, ease: [0.23, 1, 0.32, 1] }}
          className="flex max-h-[92vh] w-full max-w-md flex-col overflow-hidden rounded-t-2xl bg-white shadow-2xl sm:rounded-2xl"
          onClick={(e) => e.stopPropagation()}
        >
          <div className="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
            <div className="min-w-0">
              <h2 className="text-base font-semibold text-slate-900">{title}</h2>
              {sub && <p className="mt-0.5 text-xs text-slate-500">{sub}</p>}
            </div>
            <button type="button" onClick={onClose} aria-label="Close" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100">
              <X size={18} />
            </button>
          </div>
          <div className="flex-1 space-y-3 overflow-y-auto p-5 thin-scrollbar">{children}</div>
          <div className="flex justify-end gap-2 border-t border-slate-200 px-5 py-4">{footer}</div>
        </motion.div>
      </motion.div>
    )}
  </AnimatePresence>
);

const today = () => new Date().toISOString().slice(0, 10);

/** Add an account, or (mode loan) a loan you are repaying. */
export const AddAccountModal: React.FC<{
  open: boolean;
  mode: 'account' | 'loan';
  onClose: () => void;
  onSaved: (message: string) => void;
  edit?: { id: number; values: Record<string, string> } | null; // an existing account to change
}> = ({ open, mode, onClose, onSaved, edit }) => {
  const [kinds, setKinds] = useState<{ key: string; label: string }[]>([]);
  const [classes, setClasses] = useState<{ key: string; label: string }[]>([]);
  const blank = { name: '', kind: 'bank', institution: '', last4: '', opening_balance: '0', opening_date: today(), credit_limit: '', statement_day: '', due_day: '', asset_class: '' };
  const [a, setA] = useState(blank);
  const [l, setL] = useState({ name: '', lender: '', digits: '', owed: '', date: today(), rate: '', emi: '' });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) setA(edit ? { ...blank, ...edit.values } : blank);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, edit]);

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (mode === 'account' && !kinds.length) {
      getJSON<{ kinds: { key: string; label: string }[]; assetClasses: { key: string; label: string }[] }>('/account-form')
        .then((r) => {
          setKinds(r.kinds);
          setClasses(r.assetClasses);
        })
        .catch((e) => setError(String(e.message)));
    }
  }, [open, mode, kinds.length]);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const r =
        mode === 'loan'
          ? await sendJSON<{ message: string }>('POST', '/loans', l)
          : await sendJSON<{ message: string }>('POST', edit ? `/accounts/${edit.id}` : '/accounts', edit ? { ...edit.values, ...a } : a);
      onSaved(r.message);
      onClose();
      setA({ ...a, name: '', last4: '', institution: '' });
      setL({ ...l, name: '', lender: '', digits: '', owed: '', rate: '', emi: '' });
    } catch (e) {
      setError(String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={mode === 'loan' ? 'Add a loan you are repaying' : edit ? `Edit ${edit.values.name}` : 'Add an account'}
      sub={mode === 'loan' ? 'EMIs in your statements are then split into interest and principal.' : 'Each statement you import belongs to an account.'}
      footer={
        <>
          <Btn onClick={onClose}>Cancel</Btn>
          <Btn primary busy={busy} onClick={save} disabled={mode === 'loan' ? !l.name.trim() : !a.name.trim()}>
            {mode === 'loan' ? 'Add loan' : edit ? 'Save' : 'Add account'}
          </Btn>
        </>
      }
    >
      {error && <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700">{error}</div>}
      {mode === 'loan' ? (
        <>
          <Field label="Name">
            <Input value={l.name} placeholder="e.g. Home loan" onChange={(e) => setL({ ...l, name: e.target.value })} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Lender">
              <Input value={l.lender} placeholder="e.g. HDFC" onChange={(e) => setL({ ...l, lender: e.target.value })} />
            </Field>
            <Field label="Last digits" hint="as on the EMI line">
              <Input value={l.digits} inputMode="numeric" onChange={(e) => setL({ ...l, digits: e.target.value })} />
            </Field>
            <Field label="Still owed (₹)">
              <Input value={l.owed} inputMode="decimal" onChange={(e) => setL({ ...l, owed: e.target.value })} />
            </Field>
            <Field label="On">
              <Input type="date" value={l.date} onChange={(e) => setL({ ...l, date: e.target.value })} />
            </Field>
            <Field label="Interest rate (%)">
              <Input value={l.rate} inputMode="decimal" placeholder="e.g. 8.5" onChange={(e) => setL({ ...l, rate: e.target.value })} />
            </Field>
            <Field label="EMI (₹)">
              <Input value={l.emi} inputMode="decimal" onChange={(e) => setL({ ...l, emi: e.target.value })} />
            </Field>
          </div>
        </>
      ) : (
        <>
          <Field label="Name">
            <Input value={a.name} placeholder="e.g. HDFC savings" onChange={(e) => setA({ ...a, name: e.target.value })} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Type">
              <Select value={a.kind} onChange={(e) => setA({ ...a, kind: e.target.value })}>
                {kinds.map((k) => (
                  <option key={k.key} value={k.key}>
                    {k.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Bank or app">
              <Input value={a.institution} onChange={(e) => setA({ ...a, institution: e.target.value })} />
            </Field>
            <Field label="Last 4 digits" hint="never the full number">
              <Input value={a.last4} inputMode="numeric" maxLength={4} onChange={(e) => setA({ ...a, last4: e.target.value })} />
            </Field>
            <Field label="Balance before your statements (₹)">
              <Input value={a.opening_balance} inputMode="decimal" onChange={(e) => setA({ ...a, opening_balance: e.target.value })} />
            </Field>
          </div>
          {a.kind === 'credit_card' && (
            <div className="grid grid-cols-3 gap-3">
              <Field label="Limit (₹)">
                <Input value={a.credit_limit} inputMode="decimal" onChange={(e) => setA({ ...a, credit_limit: e.target.value })} />
              </Field>
              <Field label="Statement day">
                <Input value={a.statement_day} inputMode="numeric" onChange={(e) => setA({ ...a, statement_day: e.target.value })} />
              </Field>
              <Field label="Due day">
                <Input value={a.due_day} inputMode="numeric" onChange={(e) => setA({ ...a, due_day: e.target.value })} />
              </Field>
            </div>
          )}
          {(a.kind === 'investment' || a.kind === 'crypto') && (
            <Field label="What it holds">
              <Select value={a.asset_class} onChange={(e) => setA({ ...a, asset_class: e.target.value })}>
                {classes.map((c) => (
                  <option key={c.key} value={c.key}>
                    {c.label}
                  </option>
                ))}
              </Select>
            </Field>
          )}
        </>
      )}
    </Modal>
  );
};
