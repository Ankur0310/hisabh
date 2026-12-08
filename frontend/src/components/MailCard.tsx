import React, { useCallback, useEffect, useState } from 'react';
import { ExternalLink, Loader2, Mail, Undo2 } from 'lucide-react';
import { getJSON, sendJSON } from '../api/client';
import { Btn, Card, CardHead, Field, Input, Note, Select, Spinner } from './ui';

interface Entry {
  checked: string;
  sent: string;
  from: string;
  subject: string;
  file: string;
  status: 'imported' | 'already' | 'password' | 'no_account' | 'first' | 'older' | 'problem';
  account: string;
  added: number;
  note: string;
  batch: number | null;
  period: string;
  undone?: boolean;
  locked?: string; // a kept locked file, opened with a password typed here
  hint?: string; // what the email says the password is made of
}

interface Details {
  saved: boolean;
  name: string;
  dob: boolean;
  pan: string; // masked
  mobile: string; // masked
}

interface MailState {
  available: boolean; // laptop only
  connected: boolean;
  addresses: string[];
  on: boolean;
  address: string;
  lastCheck: string;
  error: string;
  checking: boolean;
  progress: {
    total: number;
    done: number;
    imported: number;
    step: string;
    now: string;
    seconds: number;
  };
  unlocked: boolean;
  everyHours: number;
  days: number;
  log: Entry[];
  details: Details;
  accounts: { id: number; name: string }[];
  rules: number;
}

type Opened = MailState & { opened: number; imported: number };

const openedSummary = (r: Opened) =>
  r.opened
    ? `Opened ${r.opened} locked file${r.opened === 1 ? '' : 's'}${r.imported ? `, imported ${r.imported}` : ''}.`
    : 'Saved. None of the waiting files opened with these yet.';

const APP_PASSWORDS = 'https://myaccount.google.com/apppasswords';
const TWO_STEP = 'https://myaccount.google.com/signinoptions/twosv';

const when = (iso: string) =>
  iso
    ? new Date(iso).toLocaleString('en-IN', {
        day: 'numeric',
        month: 'short',
        hour: 'numeric',
        minute: '2-digit',
      })
    : 'not yet';

const STATUS: Record<Entry['status'], { label: string; tone: string }> = {
  imported: { label: 'Imported', tone: 'text-emerald-700' },
  already: { label: 'Already in hisabh', tone: 'text-slate-500' },
  password: { label: 'Needs its password', tone: 'text-amber-700' },
  no_account: { label: 'No matching account', tone: 'text-amber-700' },
  first: { label: 'Add first statements in Import', tone: 'text-amber-700' },
  older: { label: 'Older than its history', tone: 'text-slate-500' },
  problem: { label: "Couldn't read it", tone: 'text-rose-700' },
};

const Unlock: React.FC<{
  e: Entry;
  onUnlock: (password: string) => Promise<boolean>;
}> = ({ e, onUnlock }) => {
  const [pw, setPw] = useState('');
  const [busy, setBusy] = useState(false);
  return (
    <div className="mt-2 space-y-2">
      {e.hint && (
        <p className="rounded-lg bg-slate-50 px-2.5 py-1.5 text-[12px] text-slate-600">
          <span className="font-semibold">The email says:</span> {e.hint}
        </p>
      )}
      <div className="flex max-w-sm gap-2">
        <Input
          type="password"
          autoComplete="off"
          placeholder="Password for this file"
          value={pw}
          onChange={(x) => setPw(x.target.value)}
        />
        <Btn
          busy={busy}
          disabled={!pw.trim()}
          onClick={async () => {
            setBusy(true);
            if (await onUnlock(pw)) setPw('');
            setBusy(false);
          }}
        >
          Open
        </Btn>
      </div>
    </div>
  );
};

const SKIP = 'skip';

/** For a waiting email: which account it's for, or skip emails like it. Remembered for the same sender and subject. */
const Assign: React.FC<{
  e: Entry;
  accounts: MailState['accounts'];
  onAssign: (account: number | null) => Promise<void>;
}> = ({ e, accounts, onAssign }) => {
  const [pick, setPick] = useState('');
  const [busy, setBusy] = useState(false);
  return (
    <div className="mt-2 flex max-w-md gap-2">
      <Select value={pick} onChange={(x) => setPick(x.target.value)}>
        <option value="">{e.status === 'password' ? 'Not needed?' : 'Which account is this for?'}</option>
        {e.status !== 'password' &&
          accounts.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        <option value={SKIP}>Not a statement: skip emails like this</option>
      </Select>
      <Btn
        busy={busy}
        disabled={!pick}
        onClick={async () => {
          setBusy(true);
          await onAssign(pick === SKIP ? null : Number(pick));
          setBusy(false);
        }}
      >
        Save
      </Btn>
    </div>
  );
};

const Row: React.FC<{
  e: Entry;
  busy: boolean;
  accounts: MailState['accounts'];
  onUndo: () => void;
  onUnlock: (password: string) => Promise<boolean>;
  onAssign: (account: number | null) => Promise<void>;
}> = ({ e, busy, accounts, onUndo, onUnlock, onAssign }) => {
  const s = STATUS[e.status] ?? STATUS.problem;
  return (
    <li className="flex items-start justify-between gap-3 py-2.5">
      <div className="min-w-0">
        <p className="truncate text-xs font-medium text-slate-800">{e.subject || e.file}</p>
        <p className="truncate text-[12px] text-slate-500">
          {e.from}
          {e.sent && ` · ${new Date(e.sent).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}`} · {e.file}
        </p>
        <p className={`mt-0.5 text-[12px] ${e.undone ? 'text-slate-400 line-through' : s.tone}`}>
          {e.status === 'imported'
            ? `Added ${e.added} line${e.added === 1 ? '' : 's'} to ${e.account}${e.period ? ` (${e.period})` : ''}`
            : `${s.label}${e.account ? ` · ${e.account}` : ''}`}
          {e.undone && ' · undone'}
        </p>
        {e.note && !e.undone && e.status !== 'password' && <p className="mt-0.5 text-[12px] text-slate-500">{e.note}</p>}
        {e.status === 'password' && e.locked && <Unlock e={e} onUnlock={onUnlock} />}
        {(e.status === 'password' || e.status === 'no_account') && e.locked && (
          <Assign e={e} accounts={accounts} onAssign={onAssign} />
        )}
      </div>
      {e.status === 'imported' && e.batch && !e.undone && (
        <Btn busy={busy} onClick={onUndo}>
          <Undo2 size={12} /> Undo
        </Btn>
      )}
    </li>
  );
};

const DetailsForm: React.FC<{
  d: Details;
  open: boolean;
  onToast: (m: string) => void;
  onSaved: (s: MailState) => void;
}> = ({ d, open, onToast, onSaved }) => {
  const [editing, setEditing] = useState(open && !d.saved);
  const [f, setF] = useState({ name: d.name, dob: '', pan: '', mobile: '' });
  const [busy, setBusy] = useState('');
  const [problem, setProblem] = useState('');
  if (!editing) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 px-3 py-2.5">
        <p className="text-[12px] text-slate-600">
          <span className="font-semibold text-slate-800">Details for locked statements: </span>
          {d.saved
            ? [d.name, d.dob && 'date of birth', d.pan && `PAN ${d.pan}`, d.mobile && `mobile ${d.mobile}`]
                .filter(Boolean)
                .join(' · ')
            : 'none yet. Banks lock statements with your PAN, date of birth or name; add them once and hisabh opens those files itself.'}
        </p>
        <Btn onClick={() => setEditing(true)}>{d.saved ? 'Change' : 'Add details'}</Btn>
      </div>
    );
  }
  const save = async () => {
    setProblem('');
    setBusy('save');
    try {
      const r = await sendJSON<Opened>('POST', '/mail/details', f);
      onSaved(r);
      onToast(openedSummary(r));
      setEditing(false);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'That did not work.');
    } finally {
      setBusy('');
    }
  };
  return (
    <div className="space-y-3 rounded-xl border border-slate-200 p-3">
      <div>
        <p className="font-semibold text-slate-800">Details for locked statements</p>
        <p className="mt-0.5 text-[12px] text-slate-500">
          Banks build the password from these (for example your PAN, or the first four letters of your name and your date of
          birth). hisabh tries the usual patterns and remembers the one that opens each bank's files. Fill in only what you want;{' '}
          {d.saved ? 'typing new values replaces the saved ones.' : 'you can change them later.'}
        </p>
      </div>
      <div className="grid max-w-xl gap-3 sm:grid-cols-2">
        <Field label="Name as your bank has it">
          <Input autoComplete="off" value={f.name} onChange={(e) => setF((x) => ({ ...x, name: e.target.value }))} />
        </Field>
        <Field label="Date of birth">
          <Input type="date" value={f.dob} onChange={(e) => setF((x) => ({ ...x, dob: e.target.value }))} />
        </Field>
        <Field label="PAN">
          <Input
            autoComplete="off"
            placeholder="ABCDE1234F"
            value={f.pan}
            onChange={(e) => setF((x) => ({ ...x, pan: e.target.value.toUpperCase() }))}
          />
        </Field>
        <Field label="Mobile number" hint="The one your bank has. Optional.">
          <Input
            inputMode="numeric"
            autoComplete="off"
            value={f.mobile}
            onChange={(e) => setF((x) => ({ ...x, mobile: e.target.value }))}
          />
        </Field>
      </div>
      {problem && <p className="rounded-xl bg-rose-50 px-3 py-2 text-xs text-rose-700">{problem}</p>}
      <div className="flex flex-wrap gap-2">
        <Btn primary busy={busy === 'save'} onClick={save}>
          Save and open locked files
        </Btn>
        <Btn onClick={() => setEditing(false)}>Cancel</Btn>
        {d.saved && (
          <Btn
            busy={busy === 'forget'}
            onClick={async () => {
              setBusy('forget');
              try {
                onSaved(await sendJSON<MailState>('POST', '/mail/details/forget'));
                onToast('Details removed. Passwords that already worked stay saved.');
                setEditing(false);
              } finally {
                setBusy('');
              }
            }}
          >
            Remove details
          </Btn>
        )}
      </div>
      <p className="text-[12px] text-slate-500">
        Kept on this laptop, encrypted with your PIN. Never synced, sent or shown in full.
      </p>
    </div>
  );
};

const Progress: React.FC<{ p: MailState['progress']; days: number }> = ({ p, days }) => {
  const pct = p.total ? Math.round((p.done / p.total) * 100) : 0;
  const mins = Math.floor(p.seconds / 60);
  return (
    <div className="rounded-xl bg-indigo-50/70 p-3 text-indigo-900">
      <p className="flex items-center gap-2 font-semibold">
        <Loader2 size={14} className="animate-spin" /> {p.step || `Looking through the last ${days} days of email`}
      </p>
      {p.total > 0 && (
        <>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-indigo-100">
            <div className="h-full rounded-full bg-indigo-600 transition-[width]" style={{ width: `${pct}%` }} />
          </div>
          <p className="mt-1.5 text-[12px]">
            {p.done} of {p.total} emails read
            {p.imported ? ` · ${p.imported} imported` : ''}
            {p.seconds > 0 && ` · ${mins ? `${mins} min ` : ''}${p.seconds % 60} s`}
          </p>
          {p.now && <p className="mt-0.5 truncate text-[12px] text-indigo-700">Now: {p.now}</p>}
        </>
      )}
      <p className="mt-1.5 text-[12px] text-indigo-700">
        The first check reads every statement email once; later checks only read new ones.
      </p>
    </div>
  );
};

/** Connect a Gmail: steps to make an app password, then address + app password. Used for the first and for more. */
const ConnectForm: React.FC<{
  onToast: (m: string) => void;
  onDone: (s: MailState) => void;
  onCancel?: () => void;
}> = ({ onToast, onDone, onCancel }) => {
  const [address, setAddress] = useState('');
  const [password, setPassword] = useState('');
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  return (
    <>
      <ol className="mt-4 list-decimal space-y-1.5 pl-5 text-xs text-slate-700">
        <li>
          Turn on{' '}
          <a href={TWO_STEP} target="_blank" rel="noreferrer" className="font-semibold text-indigo-600 hover:underline">
            2-Step Verification
          </a>{' '}
          in your Google account, if it isn't on.
        </li>
        <li>
          Open{' '}
          <a
            href={APP_PASSWORDS}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-0.5 font-semibold text-indigo-600 hover:underline"
          >
            App passwords <ExternalLink size={11} />
          </a>
          , make one named “hisabh” and copy the 16 letters Google shows.
        </li>
        <li>Enter your Gmail address and that app password here.</li>
      </ol>
      <div className="mt-4 max-w-md space-y-3">
        <Field label="Gmail address">
          <Input
            type="email"
            autoComplete="off"
            value={address}
            onChange={(e) => setAddress(e.target.value)}
            placeholder="you@gmail.com"
          />
        </Field>
        <Field label="App password" hint="16 letters; spaces don't matter. Not your Google password.">
          <Input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        {problem && <p className="rounded-xl bg-rose-50 px-3 py-2 text-xs text-rose-700">{problem}</p>}
        <div className="flex gap-2">
          <Btn
            primary
            busy={busy}
            disabled={!address.trim() || !password.trim()}
            onClick={async () => {
              setProblem('');
              setBusy(true);
              try {
                onDone(
                  await sendJSON<MailState>('POST', '/mail/connect', {
                    address,
                    password,
                  }),
                );
                setPassword('');
                onToast(`${address.trim()} connected. Looking for statements now.`);
                setAddress('');
              } catch (e) {
                setProblem(e instanceof Error ? e.message : 'That did not work.');
              } finally {
                setBusy(false);
              }
            }}
          >
            Connect Gmail
          </Btn>
          {onCancel && <Btn onClick={onCancel}>Cancel</Btn>}
        </div>
      </div>
      <div className="mt-4">
        <Note tone="indigo">
          Read only: hisabh searches for statement emails and downloads their attachments. Nothing is sent, deleted or marked
          read. The app password stays on this laptop, locked with your PIN, and you can remove it at any time in your Google
          account.
        </Note>
      </div>
    </>
  );
};

/** Statements from Gmail: connect once with an app password; statement emails are then imported by themselves. */
export const MailCard: React.FC<{ onToast: (m: string) => void }> = ({ onToast }) => {
  const [st, setSt] = useState<MailState | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [showAll, setShowAll] = useState(false);

  const load = useCallback(() => {
    getJSON<MailState>('/mail')
      .then(setSt)
      .catch(() => undefined);
  }, []);

  useEffect(load, [load]);

  // while a check runs, look again every two seconds; tell what it found when it ends
  const checking = st?.checking ?? false;
  useEffect(() => {
    if (!checking) return;
    const before = st?.log.length ?? 0;
    const t = window.setInterval(async () => {
      const next = await getJSON<MailState>('/mail').catch(() => null);
      if (!next) return;
      setSt(next);
      if (!next.checking) {
        window.clearInterval(t);
        const fresh = next.log.filter((e) => e.checked >= (st?.lastCheck ?? ''));
        const added = fresh.filter((e) => e.status === 'imported').length;
        onToast(
          next.error
            ? next.error
            : added
              ? `Imported ${added} statement${added === 1 ? '' : 's'} from Gmail.`
              : next.log.length > before
                ? 'Checked Gmail: nothing new to import.'
                : 'Checked Gmail: no new statement emails.',
        );
      }
    }, 2000);
    return () => window.clearInterval(t);
  }, [checking]);

  const run = async (key: string, fn: () => Promise<MailState>) => {
    setBusy(key);
    try {
      setSt(await fn());
    } catch (e) {
      onToast(e instanceof Error ? e.message : 'That did not work.');
    } finally {
      setBusy(null);
    }
  };

  if (!st) {
    return (
      <Card>
        <Spinner />
      </Card>
    );
  }
  if (!st.available) return null;

  const title = (
    <span className="inline-flex items-center gap-2">
      <Mail size={15} /> Statements from Gmail
    </span>
  );

  if (!st.connected) {
    return (
      <Card>
        <CardHead title={title} sub="Bank statements and card bills that come by email are imported by themselves." />
        <ConnectForm onToast={onToast} onDone={setSt} />
      </Card>
    );
  }

  const waiting = st.log.filter((e) => ['password', 'no_account', 'first'].includes(e.status));
  const asks = (e: Entry) => Boolean(e.locked) && (e.status === 'password' || e.status === 'no_account');
  const ordered = [...st.log.filter(asks), ...st.log.filter((e) => !asks(e))];
  const shown = showAll ? ordered : ordered.slice(0, 6);

  return (
    <Card>
      <CardHead
        title={title}
        sub={`Checks every ${st.everyHours} hours while hisabh is unlocked. Last check ${when(st.lastCheck)}.`}
      />
      <ul className="mt-3 divide-y divide-slate-100 rounded-xl border border-slate-200 text-xs">
        {st.addresses.map((a) => (
          <li key={a} className="flex items-center justify-between gap-2 px-3 py-2">
            <span className="truncate font-medium text-slate-800">{a}</span>
            <button
              type="button"
              className="text-[12px] font-semibold text-slate-500 hover:text-rose-600"
              onClick={() =>
                run(`off${a}`, () =>
                  sendJSON<MailState>('POST', '/mail/disconnect', {
                    address: a,
                  }),
                )
              }
            >
              Remove
            </button>
          </li>
        ))}
      </ul>
      {adding ? (
        <div className="mt-3 rounded-xl border border-slate-200 p-3">
          <p className="text-xs font-semibold text-slate-800">Add another Gmail</p>
          <ConnectForm
            onToast={onToast}
            onCancel={() => setAdding(false)}
            onDone={(x) => {
              setSt(x);
              setAdding(false);
            }}
          />
        </div>
      ) : (
        <button
          type="button"
          className="mt-2 text-[12px] font-semibold text-indigo-600 hover:underline"
          onClick={() => setAdding(true)}
        >
          + Add another Gmail
        </button>
      )}
      <div className="mt-3 space-y-3 text-xs text-slate-700">
        {st.checking && <Progress p={st.progress} days={st.days} />}
        {st.error && !st.checking && <p className="rounded-xl bg-rose-50 px-3 py-2 text-rose-700">{st.error}</p>}
        {!st.unlocked && <p className="text-amber-700">Checks wait until you unlock hisabh with your PIN.</p>}
        {waiting.length > 0 && (
          <div className="rounded-xl bg-amber-50 p-3 text-amber-900">
            <p className="font-semibold">
              {waiting.length} statement{waiting.length === 1 ? '' : 's'} waiting for you
            </p>
            <p className="mt-1 text-[12px] text-amber-800">
              Locked ones: type the password once (the email usually says what it is), or add your details. Unclear ones: pick the
              account, or skip emails like it. Each answer is remembered for that sender's next emails.
            </p>
          </div>
        )}
        <DetailsForm
          key={st.details.saved ? 'saved' : 'new'}
          d={st.details}
          open={st.log.some((e) => e.status === 'password')}
          onToast={onToast}
          onSaved={setSt}
        />
        <div className="flex flex-wrap gap-2">
          <Btn
            primary
            busy={busy === 'check' || st.checking}
            onClick={() => run('check', () => sendJSON<MailState>('POST', '/mail/check'))}
          >
            Check now
          </Btn>
        </div>
        {st.log.length > 0 ? (
          <>
            <ul className="divide-y divide-slate-100 border-t border-slate-100">
              {shown.map((e) => (
                <Row
                  key={`${e.checked}-${e.file}-${e.subject}`}
                  e={e}
                  busy={busy === `undo${e.batch}`}
                  onUndo={() =>
                    run(`undo${e.batch}`, async () => {
                      const r = await sendJSON<MailState & { removed: number }>('POST', `/mail/undo/${e.batch}`);
                      onToast(`Undone: removed ${r.removed} line${r.removed === 1 ? '' : 's'}.`);
                      return r;
                    })
                  }
                  accounts={st.accounts}
                  onAssign={async (account) => {
                    try {
                      const r = await sendJSON<MailState & { done: number; imported: number }>('POST', '/mail/assign', {
                        token: e.locked,
                        account,
                      });
                      setSt(r);
                      onToast(
                        account === null
                          ? 'Skipped. Emails like this are skipped from now on.'
                          : `Saved: emails like this go to that account.${r.imported ? ` Imported ${r.imported}.` : ''}`,
                      );
                    } catch (x) {
                      onToast(x instanceof Error ? x.message : 'That did not work.');
                    }
                  }}
                  onUnlock={async (password) => {
                    try {
                      const r = await sendJSON<Opened>('POST', '/mail/unlock', {
                        token: e.locked,
                        password,
                      });
                      setSt(r);
                      onToast(`${openedSummary(r)} The password is saved for next time.`);
                      return true;
                    } catch (x) {
                      onToast(x instanceof Error ? x.message : 'That did not work.');
                      return false;
                    }
                  }}
                />
              ))}
            </ul>
            {st.log.length > 6 && (
              <button type="button" className="text-[12px] font-semibold text-indigo-600" onClick={() => setShowAll((v) => !v)}>
                {showAll ? 'Show fewer' : `Show all ${st.log.length}`}
              </button>
            )}
          </>
        ) : (
          !st.checking && <p className="text-slate-500">No statement emails found yet.</p>
        )}
      </div>
    </Card>
  );
};
