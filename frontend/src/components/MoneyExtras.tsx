// Money: managing accounts, a loan's details, and transfers between your own accounts.
import React, { useState } from 'react';
import { Archive, ArrowLeftRight, Link2, Pencil, Plus, Scale, Unlink } from 'lucide-react';
import { getJSON, postForm } from '../api/client';
import { useLoad } from '../api/money';
import { AddAccountModal } from './QuickActionModals';
import { Btn, Card, CardHead, dayLabel, Empty, ErrorNote, Field, inr, Input, Note, Spinner } from './ui';

const useAct = (onToast: (m: string) => void, after: () => void) => {
  const [busy, setBusy] = useState<string | null>(null);
  const act = async (key: string, action: string, fields: [string, string][] = []) => {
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

interface Managed {
  accounts: { id: number; name: string; kind: string; archived: boolean; balance: number; currency: string; manual: boolean; values: Record<string, string> }[];
  kinds: { key: string; label: string }[];
}

export const AccountsPanel: React.FC<{
  isMobile: boolean;
  onToast: (m: string) => void;
  onOpenLedger: (name: string) => void;
  onAdd: () => void;
}> = ({ isMobile, onToast, onOpenLedger, onAdd }) => {
  const [reload, setReload] = useState(0);
  const { data: d, error } = useLoad<Managed>(() => getJSON('/accounts/manage'), [reload]);
  const { busy, act } = useAct(onToast, () => setReload((r) => r + 1));
  const [edit, setEdit] = useState<{ id: number; values: Record<string, string> } | null>(null);
  const [match, setMatch] = useState<{ id: number; amount: string; on: string } | null>(null);
  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;
  const label = (k: string) => d.kinds.find((x) => x.key === k)?.label ?? (k === 'loan' ? 'Loan' : k);
  return (
    <Card pad={false}>
      <div className="p-4 sm:p-5">
        <CardHead
          title={`Accounts (${d.accounts.filter((a) => !a.archived).length})`}
          sub="Edit an account's details, archive one you closed, or match an investment to the value your platform shows."
          right={
            <Btn dark onClick={onAdd}>
              <Plus size={14} /> Add account
            </Btn>
          }
        />
      </div>
      <div className="divide-y divide-slate-100 border-t border-slate-100">
        {d.accounts.map((a) => (
          <div key={a.id} className={`px-4 py-3 sm:px-5 ${a.archived ? 'opacity-50' : ''}`}>
            <div className="flex items-start justify-between gap-3">
              <button type="button" onClick={() => onOpenLedger(a.name)} className="min-w-0 text-left">
                <span className="block truncate text-sm font-semibold text-slate-900">{a.name}</span>
                <span className="block truncate text-xs text-slate-500">
                  {label(a.kind)}
                  {a.values.institution ? ` · ${a.values.institution}` : ''}
                  {a.values.last4 ? ` · ••${a.values.last4}` : ''}
                  {a.archived ? ' · archived' : ''}
                </span>
              </button>
              <span className="shrink-0 font-mono text-sm font-bold tabular-nums">{inr(a.balance)}</span>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <Btn small onClick={() => setEdit({ id: a.id, values: a.values })}>
                <Pencil size={12} /> Edit
              </Btn>
              {(['investment', 'crypto'].includes(a.kind) || a.manual) && !a.archived && (
                <Btn small onClick={() => setMatch({ id: a.id, amount: '', on: new Date().toISOString().slice(0, 10) })}>
                  <Scale size={12} /> {a.manual ? 'Update value' : 'Match platform value'}
                </Btn>
              )}
              <Btn small busy={busy === `ar${a.id}`} onClick={() => act(`ar${a.id}`, `/accounts/${a.id}/archive`)}>
                <Archive size={12} /> {a.archived ? 'Bring back' : 'Archive'}
              </Btn>
            </div>
            {match?.id === a.id && (
              <div className={`mt-3 grid gap-2 rounded-xl border border-slate-200 p-3 ${isMobile ? 'grid-cols-1' : 'grid-cols-3'}`}>
                <Field label={a.manual ? 'Value now' : 'Invested value the platform shows'}>
                  <Input inputMode="decimal" value={match.amount} onChange={(e) => setMatch({ ...match, amount: e.target.value })} />
                </Field>
                <Field label="On">
                  <Input type="date" value={match.on} onChange={(e) => setMatch({ ...match, on: e.target.value })} />
                </Field>
                <div className="flex items-end gap-2">
                  <Btn
                    primary
                    busy={busy === `m${a.id}`}
                    disabled={!match.amount}
                    onClick={() => act(`m${a.id}`, `/accounts/${a.id}/reconcile`, [['amount', match.amount], ['on', match.on]]).then((ok) => ok && setMatch(null))}
                  >
                    Save
                  </Btn>
                  <Btn onClick={() => setMatch(null)}>Cancel</Btn>
                </div>
                <p className="text-[11px] text-slate-500 sm:col-span-3">One adjustment for the difference is added on that date; history stays.</p>
              </div>
            )}
          </div>
        ))}
      </div>
      <AddAccountModal
        open={edit !== null}
        mode="account"
        edit={edit}
        onClose={() => setEdit(null)}
        onSaved={(m) => {
          onToast(m);
          setReload((r) => r + 1);
        }}
      />
    </Card>
  );
};

interface Loan {
  accountId: number;
  name: string;
  lender: string;
  digits: string;
  rate: string;
  emi: number;
  start: string;
  owedAtStart: number;
  owedNow: number;
  interestDue: number;
  principalPaid: number;
  interestPaid: number;
  payments: number;
  lastPayment: string | null;
  matchesPayments: boolean;
  emisLeft: number | null;
  lastEmi: string | null;
  interestByFy: [string, number][];
  events: { id: number; on: string; kind: string; value: number }[];
}

export const LoanPanel: React.FC<{ code: string; isMobile: boolean; onToast: (m: string) => void }> = ({ code, isMobile, onToast }) => {
  const [reload, setReload] = useState(0);
  const { data: l, error } = useLoad<Loan>(() => getJSON(`/loans/${encodeURIComponent(code)}`), [code, reload]);
  const { busy, act } = useAct(onToast, () => setReload((r) => r + 1));
  const [terms, setTerms] = useState<{ digits: string; rate: string; emi: string } | null>(null);
  const [ev, setEv] = useState({ rateOn: '', rate: '', balOn: '', bal: '' });
  if (error) return <ErrorNote text={error} />;
  if (!l) return null;
  const t = terms ?? { digits: l.digits, rate: l.rate, emi: l.emi ? String(l.emi / 100) : '' };
  return (
    <div className="mt-5 space-y-4 rounded-xl border border-slate-200 p-4">
      {!l.matchesPayments && (
        <Note>Add the last digits of the loan number below, so EMIs in your statements are found by themselves.</Note>
      )}
      <div className={`grid gap-3 ${isMobile ? 'grid-cols-2' : 'grid-cols-4'}`}>
        {[
          ['Owed now', inr(l.owedNow), `of ${inr(l.owedAtStart)} on ${dayLabel(l.start)}`],
          ['Principal repaid', inr(l.principalPaid), `in ${l.payments} payment${l.payments === 1 ? '' : 's'}`],
          ['Interest paid', inr(l.interestPaid), l.interestDue ? `${inr(l.interestDue)} more built up` : 'so far'],
          ['EMIs left', l.emisLeft ?? '–', l.lastEmi ? `last about ${dayLabel(l.lastEmi)}` : ''],
        ].map(([k, v, s]) => (
          <div key={String(k)} className="min-w-0">
            <div className="text-[11px] text-slate-500">{k}</div>
            <div className="font-mono text-sm font-bold tabular-nums">{v}</div>
            <div className="truncate text-[11px] text-slate-500">{s}</div>
          </div>
        ))}
      </div>
      {l.interestByFy.length > 0 && (
        <div className="text-xs">
          <div className="font-semibold text-slate-700">Interest paid by financial year</div>
          {l.interestByFy.map(([fy, v]) => (
            <div key={fy} className="flex justify-between py-1">
              <span>{fy}</span>
              <span className="font-mono">{inr(v, 2)}</span>
            </div>
          ))}
        </div>
      )}
      <div className={`grid gap-4 border-t border-slate-100 pt-4 ${isMobile ? 'grid-cols-1' : 'grid-cols-3'}`}>
        <div className="space-y-2">
          <div className="text-xs font-semibold text-slate-800">Loan details</div>
          <Field label="Last digits of the loan number">
            <Input inputMode="numeric" value={t.digits} onChange={(e) => setTerms({ ...t, digits: e.target.value })} />
          </Field>
          <Field label="Interest rate (% a year)">
            <Input inputMode="decimal" value={t.rate} onChange={(e) => setTerms({ ...t, rate: e.target.value })} />
          </Field>
          <Field label="EMI (₹)">
            <Input inputMode="decimal" value={t.emi} onChange={(e) => setTerms({ ...t, emi: e.target.value })} />
          </Field>
          <Btn busy={busy === 'terms'} onClick={() => act('terms', `/loans/${l.accountId}/terms`, [['digits', t.digits], ['rate', t.rate], ['emi', t.emi]])}>
            Save details
          </Btn>
        </div>
        <div className="space-y-2">
          <div className="text-xs font-semibold text-slate-800">The rate changed</div>
          <Field label="From">
            <Input type="date" value={ev.rateOn} onChange={(e) => setEv({ ...ev, rateOn: e.target.value })} />
          </Field>
          <Field label="New rate (% a year)">
            <Input inputMode="decimal" value={ev.rate} onChange={(e) => setEv({ ...ev, rate: e.target.value })} />
          </Field>
          <Btn busy={busy === 'rate'} disabled={!ev.rateOn || !ev.rate} onClick={() => act('rate', `/loans/${l.accountId}/event`, [['kind', 'rate'], ['on', ev.rateOn], ['value', ev.rate]])}>
            Add the new rate
          </Btn>
        </div>
        <div className="space-y-2">
          <div className="text-xs font-semibold text-slate-800">What my lender shows</div>
          <Field label="On">
            <Input type="date" value={ev.balOn} onChange={(e) => setEv({ ...ev, balOn: e.target.value })} />
          </Field>
          <Field label="Amount owed (₹)">
            <Input inputMode="decimal" value={ev.bal} onChange={(e) => setEv({ ...ev, bal: e.target.value })} />
          </Field>
          <Btn busy={busy === 'bal'} disabled={!ev.balOn || !ev.bal} onClick={() => act('bal', `/loans/${l.accountId}/event`, [['kind', 'balance'], ['on', ev.balOn], ['value', ev.bal]])}>
            Use the lender's figure
          </Btn>
        </div>
      </div>
      {l.events.length > 0 && (
        <div className="divide-y divide-slate-100 border-t border-slate-100 pt-2 text-xs">
          {l.events.map((e) => (
            <div key={e.id} className="flex items-center justify-between py-2">
              <span>
                {dayLabel(e.on)}: {e.kind === 'rate' ? `rate ${(e.value / 100).toFixed(2)}% a year` : `lender showed ${inr(e.value, 2)} owed`}
              </span>
              <button type="button" onClick={() => act(`ev${e.id}`, `/loans/${l.accountId}/event/${e.id}/remove`)} className="text-[11px] font-medium text-rose-600 hover:underline">
                Remove
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

interface Side {
  id: number;
  date: string;
  account: string;
  text: string;
  amount: number;
}
interface TransfersData {
  sure: number;
  maybe: { out: Side; in: Side }[];
  pairs: { gid: string; out: Side; in: Side | null; type: string; imported: boolean }[];
}

export const TransfersPanel: React.FC<{ onToast: (m: string) => void }> = ({ onToast }) => {
  const [reload, setReload] = useState(0);
  const { data: d, error } = useLoad<TransfersData>(() => getJSON('/transfers'), [reload]);
  const { busy, act } = useAct(onToast, () => setReload((r) => r + 1));
  const [ticked, setTicked] = useState<Record<string, boolean>>({});
  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;
  return (
    <div className="space-y-5">
      <Card>
        <CardHead
          title="Moves between your own accounts"
          sub="Both sides of a transfer (a bank paying a card bill, SBI → Kotak) are linked, so neither counts as income or spending. Linking never changes a balance."
          right={
            <Btn primary busy={busy === 'auto'} onClick={() => act('auto', '/transfers/auto')}>
              <Link2 size={13} /> Find &amp; link transfers
            </Btn>
          }
        />
        {d.sure > 0 && (
          <div className="mt-3">
            <Note tone="emerald">{d.sure} clear pair(s) found: “Find &amp; link transfers” links them.</Note>
          </div>
        )}
      </Card>
      {d.maybe.length > 0 && (
        <Card>
          <CardHead title={`Please confirm (${d.maybe.length})`} sub="Same amount, opposite direction, different accounts, within 2 days, but no clear sign it's your own money moving. Tick the real transfers." />
          <div className="mt-3 divide-y divide-slate-100">
            {d.maybe.map((p) => {
              const k = `${p.out.id}-${p.in.id}`;
              return (
                <label key={k} className="flex cursor-pointer items-start gap-3 py-3">
                  <input type="checkbox" checked={!!ticked[k]} onChange={(e) => setTicked((t) => ({ ...t, [k]: e.target.checked }))} className="mt-0.5 h-4 w-4 shrink-0 rounded" />
                  <span className="min-w-0 flex-1 text-xs">
                    <span className="block font-semibold text-slate-900">
                      {p.out.account} → {p.in.account} · {inr(p.out.amount)}
                    </span>
                    <span className="block truncate font-mono text-[11px] text-slate-400">{p.out.text}</span>
                    <span className="block truncate font-mono text-[11px] text-slate-400">{p.in.text}</span>
                    <span className="block text-[11px] text-slate-500">
                      {dayLabel(p.out.date)} / {dayLabel(p.in.date)}
                    </span>
                  </span>
                </label>
              );
            })}
          </div>
          <div className="mt-3">
            <Btn
              primary
              busy={busy === 'confirm'}
              disabled={!Object.values(ticked).some(Boolean)}
              onClick={() => act('confirm', '/transfers/confirm', Object.entries(ticked).filter(([, v]) => v).map(([k]) => ['pair', k] as [string, string])).then(() => setTicked({}))}
            >
              Link ticked pairs
            </Btn>
          </div>
        </Card>
      )}
      <Card>
        <CardHead title={`Linked (${d.pairs.length})`} />
        {d.pairs.length === 0 && <Empty title="No linked transfers yet" />}
        <div className="mt-3 divide-y divide-slate-100">
          {d.pairs.map((p) => (
            <div key={p.gid} className="flex items-center justify-between gap-3 py-3">
              <div className="flex min-w-0 items-start gap-3">
                <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
                  <ArrowLeftRight size={15} />
                </span>
                <div className="min-w-0">
                  <div className="truncate text-xs font-semibold text-slate-900">
                    {p.out.account} → {p.in?.account ?? '?'}
                  </div>
                  <div className="truncate font-mono text-[11px] text-slate-400">{p.out.text}</div>
                  <div className="text-[11px] text-slate-500">
                    {dayLabel(p.out.date)} · {p.type}
                  </div>
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <span className="font-mono text-xs font-semibold tabular-nums">{inr(p.out.amount)}</span>
                {p.imported && (
                  <button type="button" aria-label="Unlink" title="Unlink" onClick={() => act(`u${p.gid}`, `/transfers/${p.gid}/unlink`)} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700">
                    <Unlink size={14} />
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
};
