import React, { useCallback, useEffect, useState } from 'react';
import { MessageSquareText } from 'lucide-react';
import { getJSON, sendJSON } from '../api/client';
import { Btn, Card, CardHead, Note, Spinner } from './ui';

export interface SmsState {
  available: boolean; // the phone app can read SMS (an older app can't)
  permission: boolean; // Android allows it
  on: boolean; // you turned it on here
  lastRead: number; // newest SMS read, ms since 1970
  lines: number; // payments from SMS still waiting for their statement
  noAccount: { digits: string; sender: string; count: number; last: string }[];
}

interface ReadResult extends SmsState {
  added: number;
  read: number; // bank-looking SMS read from the phone
  notPayment: number;
  missingAccount: number; // a payment, but no account has those last digits
  onStatement: number; // already on an imported statement
  seen: number; // added before
  unreadable?: number; // SMS that broke the reader (skipped)
  error?: string; // what went wrong, if anything
  skipped?: Skipped[]; // SMS that mention money but weren't added, and why
}

interface Skipped {
  sender: string;
  text: string;
  at: number;
  why: string;
}

/** What one read found, in words: how many SMS, and why none were added if none were. */
export function readSummary(r: ReadResult): string {
  if (r.error && !r.read) return `Could not read SMS. ${r.error}`;
  const odd = r.unreadable ? ` ${r.unreadable} could not be read (${r.error}).` : '';
  if (r.added) return `Added ${r.added} payment${r.added === 1 ? '' : 's'} from SMS.${odd}`;
  if (!r.read) return 'No bank SMS found on this phone in the last 45 days.';
  const why = [
    r.seen && `${r.seen} added before`,
    r.onStatement && `${r.onStatement} already on a statement`,
    r.missingAccount && `${r.missingAccount} for an account whose last digits don't match`,
    r.notPayment && `${r.notPayment} not payments`,
  ].filter(Boolean);
  return `Read ${r.read} bank SMS, nothing new: ${why.join(', ') || 'none were payments'}.${odd}`;
}

/** Reads new bank SMS (the app calls this when it opens or comes back). Returns how many payments it added. */
export async function readSms(): Promise<number> {
  try {
    const r = await sendJSON<ReadResult>('POST', '/sms/read');
    return r.added ?? 0;
  } catch {
    return 0;
  }
}

const when = (ms: number) =>
  ms
    ? new Date(ms).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
    : 'not yet';

export const SmsCard: React.FC<{ onToast: (m: string) => void; onAddAccount?: () => void }> = ({ onToast, onAddAccount }) => {
  const [st, setSt] = useState<SmsState | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [skipped, setSkipped] = useState<Skipped[] | null>(null);
  const [showSkipped, setShowSkipped] = useState(false);

  const load = useCallback(() => {
    getJSON<SmsState>('/sms').then(setSt).catch(() => undefined);
  }, []);

  useEffect(() => {
    load();
    // Android's "Allow?" question takes you out of the page: look again when you come back
    const back = () => document.visibilityState === 'visible' && load();
    document.addEventListener('visibilitychange', back);
    window.addEventListener('focus', back);
    return () => {
      document.removeEventListener('visibilitychange', back);
      window.removeEventListener('focus', back);
    };
  }, [load]);

  const run = async (key: string, fn: () => Promise<void>) => {
    setBusy(key);
    try {
      await fn();
    } catch (e) {
      onToast(e instanceof Error ? e.message : 'That did not work.');
    } finally {
      setBusy(null);
      load();
    }
  };

  if (!st) {
    return (
      <Card>
        <Spinner />
      </Card>
    );
  }

  const title = (
    <span className="inline-flex items-center gap-2">
      <MessageSquareText size={15} /> Bank SMS
    </span>
  );

  if (!st.available) {
    return (
      <Card>
        <CardHead title={title} sub="Update the hisabh app to read payments from your bank's SMS." />
      </Card>
    );
  }

  return (
    <Card>
      <CardHead
        title={title}
        sub={
          st.on && st.permission
            ? `On. Last read ${when(st.lastRead)}.`
            : 'Your spends show up the day they happen, before the statement.'
        }
      />
      <div className="mt-3 space-y-3 text-xs text-slate-700">
        {!st.on && (
          <>
            <p>
              hisabh reads the payment SMS your bank sends (debits, credits, card spends) and adds each one to its account
              straight away. When you import that month's statement, the statement's line takes its place, and anything you
              answered stays.
            </p>
            <Btn primary busy={busy === 'on'} onClick={() => run('on', async () => void (await sendJSON('POST', '/sms/on', { on: true })))}>
              Turn on
            </Btn>
          </>
        )}

        {st.on && !st.permission && (
          <>
            <p>Android needs your OK first. Tap Allow, then choose “Allow” for SMS.</p>
            <div className="flex flex-wrap gap-2">
              <Btn primary busy={busy === 'ask'} onClick={() => run('ask', async () => void (await sendJSON('POST', '/sms/ask')))}>
                Allow
              </Btn>
              <Btn onClick={() => run('settings', async () => void (await sendJSON('POST', '/sms/open-settings')))}>
                Open app settings
              </Btn>
            </div>
            <p className="text-[12px] text-slate-500">If Android doesn't ask any more, turn on SMS under Permissions in the app settings.</p>
          </>
        )}

        {st.on && st.permission && (
          <>
            <p>
              {st.lines
                ? `${st.lines} payment${st.lines === 1 ? '' : 's'} from SMS, marked “SMS” in Money until the statement arrives.`
                : 'No payments from SMS waiting for a statement.'}
            </p>
            <div className="flex flex-wrap gap-2">
              <Btn
                primary
                busy={busy === 'read'}
                onClick={() =>
                  run('read', async () => {
                    const r = await sendJSON<ReadResult>('POST', '/sms/read');
                    setSkipped(r.skipped ?? []);
                    onToast(readSummary(r));
                  })
                }
              >
                Read now
              </Btn>
              <Btn busy={busy === 'off'} onClick={() => run('off', async () => void (await sendJSON('POST', '/sms/on', { on: false })))}>
                Turn off
              </Btn>
            </div>
          </>
        )}

        {skipped && skipped.length > 0 && (
          <div className="rounded-xl border border-slate-200 p-3">
            <button type="button" className="w-full text-left font-semibold text-slate-800" onClick={() => setShowSkipped((v) => !v)}>
              {skipped.length} SMS mention money but weren't added {showSkipped ? '▴' : '▾'}
            </button>
            <p className="mt-0.5 text-[12px] text-slate-500">
              To check nothing is missed. Most are offers, reminders or balance alerts. If a real payment is here, tell us its
              wording (without your numbers) so the reader learns it.
            </p>
            {showSkipped && (
              <ul className="mt-2 max-h-96 divide-y divide-slate-100 overflow-y-auto">
                {skipped.map((m, i) => (
                  <li key={`${m.at}-${i}`} className="py-2">
                    <p className="text-[12px] text-slate-500">
                      {m.sender} · {when(m.at)} · <span className="font-semibold text-amber-700">{m.why}</span>
                    </p>
                    <p className="mt-0.5 whitespace-pre-line break-words text-[12px] text-slate-700">{m.text}</p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {st.noAccount.length > 0 && (
          <div className="rounded-xl bg-amber-50 p-3">
            <p className="font-semibold text-amber-900">Payments for accounts you haven't added</p>
            <ul className="mt-1.5 space-y-1 text-amber-900">
              {st.noAccount.slice(0, 5).map((n) => (
                <li key={n.digits}>
                  Ending {n.digits} ({n.sender}): {n.count} payment{n.count === 1 ? '' : 's'}
                </li>
              ))}
            </ul>
            <p className="mt-1.5 text-[12px] text-amber-800">
              Add the account with these last digits and its next SMS will be read.
              {onAddAccount && (
                <>
                  {' '}
                  <button type="button" className="font-semibold underline" onClick={onAddAccount}>
                    Add an account
                  </button>
                </>
              )}
            </p>
          </div>
        )}

        <Note>Read on this phone only. Only bank payments are kept (amount, payee, reference); OTPs and other messages are skipped.</Note>
      </div>
    </Card>
  );
};
