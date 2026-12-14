import React, { useRef, useState } from 'react';
import { ArrowLeft, CheckCircle2, FileUp, Lock, Loader2, Trash2, Upload } from 'lucide-react';
import { getJSON, Locked, postForm } from '../api/client';
import { useLoad } from '../api/money';
import { MailCard } from '../components/MailCard';
import { Btn, Card, CardHead, Empty, ErrorNote, Input, inr, Note, Spinner } from '../components/ui';

interface GridCell {
  state: 'in' | 'part' | 'gap' | 'current' | 'none';
  stmt: number; // share of the month a statement covers
  sms: number; // share covered only by bank SMS
  gap: number; // share missing
  label: string;
}

interface Landing {
  history: {
    id: number;
    mode: string;
    status: string;
    committed_at: string | null;
    created_at: string;
    summary: { accounts?: Record<string, { name: string; new: number }> };
    files: number;
  }[];
  accounts: { id: number; name: string; kind: string }[];
  modes: Record<string, string>;
  kept: { id: number; name: string; account: string }[];
  gridMonths: string[];
  grid: [string, GridCell[]][];
}

interface FileRow {
  id: number;
  name: string;
  status: string;
  error: string;
  rows: number;
  duplicates: number;
  from: string | null;
  to: string | null;
}
interface Batch {
  noAccounts?: boolean;
  mode: string;
  label: string;
  batch: { id: number; status: string; files: number };
  buckets: {
    label: string;
    accounts: { id: number; name: string; parser: string; currency: string; supported: boolean; files: FileRow[] }[];
  }[];
  log: {
    id: number;
    name: string;
    format: string;
    account: string;
    status: string;
    words: string;
    ok: boolean;
    rows: number;
    period: string;
    error: string;
  }[];
  toRead: number[];
  summary: {
    ready?: boolean;
    needs_password?: number;
    failed_files?: number;
    unsupported?: number;
    accounts?: Record<
      string,
      {
        name: string;
        failed: number;
        notes: string[];
        info?: string[];
        from?: string;
        to?: string;
        t0_opening?: number | null;
        t0_date?: string;
        statement_opening?: number | null;
        app_balance_before?: number;
        closing?: number | null;
        new: number;
        duplicates: number;
        auto: number;
        review: number;
      }
    >;
  };
}

const STATUS_TONE: Record<string, string> = {
  stored: 'bg-slate-100 text-slate-600',
  parsed: 'bg-emerald-50 text-emerald-700',
  committed: 'bg-emerald-50 text-emerald-700',
  failed: 'bg-rose-50 text-rose-700',
  needs_password: 'bg-amber-50 text-amber-800',
  unsupported: 'bg-slate-100 text-slate-600',
  replaced: 'bg-slate-100 text-slate-500',
};
const mon = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString('en-IN', { month: 'short' });
const day = (iso: string | null) =>
  iso ? new Date(iso + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '';

const BatchScreen: React.FC<{
  mode: string;
  isMobile: boolean;
  onBack: () => void;
  onToast: (m: string) => void;
  onDone: (go: 'inbox' | 'import') => void;
  onAddAccount: () => void;
}> = ({ mode, isMobile, onBack, onToast, onDone, onAddAccount }) => {
  const [reload, setReload] = useState(0);
  const { data: d, error } = useLoad<Batch>(() => getJSON(`/imports/${mode}`), [reload]);
  const [busy, setBusy] = useState<string | null>(null);
  const [pw, setPw] = useState<Record<number, string>>({});
  const [remember, setRemember] = useState(true);
  const [force, setForce] = useState(false);
  const [reading, setReading] = useState<{ done: number; total: number; rows: number } | null>(null);
  const inputs = useRef<Record<number, HTMLInputElement | null>>({});
  const refresh = () => setReload((r) => r + 1);

  const act = async (key: string, action: string, fields: [string, string][] = []) => {
    setBusy(key);
    try {
      const m = await postForm(action, fields);
      if (m) onToast(m);
      refresh();
      return m;
    } catch (e) {
      onToast(String((e as Error).message));
      return null;
    } finally {
      setBusy(null);
    }
  };

  const upload = async (accountId: number, files: FileList | null) => {
    if (!d || !files?.length) return;
    const body = new FormData();
    Array.from(files).forEach((f) => body.append('files', f));
    setBusy(`up${accountId}`);
    try {
      const res = await fetch(`/import/batch/${d.batch.id}/upload/${accountId}`, {
        method: 'POST',
        body,
        credentials: 'same-origin',
      });
      if (res.redirected && new URL(res.url).pathname === '/login') {
        window.location.href = '/login?next=/app';
        throw new Locked('locked');
      }
      const m = new URL(res.url).searchParams.get('msg');
      if (m) onToast(m);
    } catch (e) {
      onToast(String((e as Error).message));
    } finally {
      setBusy(null);
      if (inputs.current[accountId]) inputs.current[accountId]!.value = '';
      refresh();
    }
  };

  const process = async () => {
    if (!d) return;
    const ids = d.toRead;
    setReading({ done: 0, total: ids.length, rows: 0 });
    let rows = 0;
    for (let i = 0; i < ids.length; i++) {
      try {
        const r = await fetch(`/import/batch/${d.batch.id}/read/${ids[i]}`, {
          method: 'POST',
          credentials: 'same-origin',
          headers: { Accept: 'application/json' },
        });
        const x = await r.json();
        rows += x.rows || 0;
      } catch {
        /* the log shows it */
      }
      setReading({ done: i + 1, total: ids.length, rows });
    }
    try {
      await fetch(`/import/batch/${d.batch.id}/check`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { Accept: 'application/json' },
      });
    } catch {
      /* shown on reload */
    }
    setReading(null);
    onToast(`Read ${ids.length} file(s): ${rows} rows.`);
    refresh();
  };

  const commit = async () => {
    if (!d) return;
    setBusy('commit');
    try {
      const res = await fetch(`/import/batch/${d.batch.id}/commit`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams(force ? { force: '1' } : {}),
      });
      const u = new URL(res.url);
      const err = u.searchParams.get('error');
      if (err) {
        onToast(err);
        refresh();
      } else {
        onToast(u.searchParams.get('msg') ?? 'Imported.');
        onDone(u.pathname.startsWith('/app/inbox') ? 'inbox' : 'import');
      }
    } catch (e) {
      onToast(String((e as Error).message));
    } finally {
      setBusy(null);
    }
  };

  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;
  if (d.noAccounts) {
    return (
      <Card>
        <Empty title="Add your accounts first">
          Each statement belongs to an account: add your banks, cards and investment apps.
        </Empty>
        <div className="flex justify-center">
          <Btn primary onClick={onAddAccount}>
            Add an account
          </Btn>
        </div>
      </Card>
    );
  }
  const summary = d.summary;
  const nRead = d.log.filter((x) => !['stored', 'needs_password'].includes(x.status)).length;

  return (
    <div className="space-y-5">
      <button type="button" onClick={onBack} className="inline-flex items-center gap-1.5 text-xs font-medium text-indigo-600">
        <ArrowLeft size={14} /> Import statements
      </button>
      <Card>
        <CardHead
          title={d.label}
          sub={
            mode === 'initial'
              ? 'Add every statement for each account (for example 12 monthly PDFs), read them, check the summary, then import. Re-running a full history replaces what was imported before for those accounts.'
              : 'One new statement per account. Only new lines are added; overlapping months are fine.'
          }
        />
      </Card>

      <div className={`grid gap-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-12'}`}>
        <div className={`min-w-0 space-y-5 ${isMobile ? '' : 'col-span-8'}`}>
          {d.buckets.map((b) => (
            <Card key={b.label}>
              <h2 className="font-display text-sm font-semibold text-slate-900">{b.label}</h2>
              <div className="mt-3 divide-y divide-slate-100">
                {b.accounts.map((a) => (
                  <div key={a.id} className="py-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="truncate text-xs font-semibold text-slate-900">{a.name}</div>
                        <div className="text-[12px] text-slate-500">
                          {a.parser === 'manual'
                            ? 'Value typed by you; no statements needed'
                            : ['generic_bank', 'generic_card', ''].includes(a.parser)
                              ? 'PDF, CSV or Excel'
                              : a.supported
                                ? 'Reads its PDF'
                                : 'CSV or Excel export'}
                          {a.currency && a.currency !== 'INR' ? ` · ${a.currency}` : ''}
                        </div>
                      </div>
                      {a.parser !== 'manual' && (
                        <>
                          <input
                            ref={(el) => {
                              inputs.current[a.id] = el;
                            }}
                            type="file"
                            multiple
                            accept=".pdf,.csv,.xlsx,.xls,.txt,.html"
                            className="hidden"
                            onChange={(e) => upload(a.id, e.target.files)}
                          />
                          <Btn small busy={busy === `up${a.id}`} onClick={() => inputs.current[a.id]?.click()}>
                            <Upload size={12} /> Add files
                          </Btn>
                        </>
                      )}
                    </div>
                    {a.files.length > 0 && (
                      <div className="mt-2 space-y-2">
                        {a.files.map((f) => (
                          <div key={f.id} className="rounded-xl border border-slate-200 p-2.5">
                            <div className="flex items-start justify-between gap-2">
                              <div className="min-w-0">
                                <div className="truncate text-[12px] font-medium text-slate-800">{f.name}</div>
                                <div className="text-[12px] text-slate-500">
                                  {f.from ? `${day(f.from)} – ${day(f.to)}` : ''}
                                  {f.rows ? ` · ${f.rows} rows` : ''}
                                  {f.duplicates ? ` · ${f.duplicates} already in` : ''}
                                </div>
                              </div>
                              <div className="flex shrink-0 items-center gap-1.5">
                                <span
                                  className={`rounded-md px-1.5 py-0.5 text-[11px] font-semibold ${STATUS_TONE[f.status] ?? 'bg-slate-100'}`}
                                >
                                  {f.status.replace('_', ' ')}
                                </span>
                                {f.rows > 0 && (
                                  <a
                                    href={`/import/file/${f.id}/original`}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="text-[12px] text-indigo-600 hover:underline"
                                  >
                                    Open
                                  </a>
                                )}
                                {f.status !== 'committed' && (
                                  <button
                                    type="button"
                                    aria-label={`Remove ${f.name}`}
                                    onClick={() => act(`rm${f.id}`, `/import/file/${f.id}/remove`)}
                                    className="rounded-md p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                                  >
                                    <Trash2 size={13} />
                                  </button>
                                )}
                              </div>
                            </div>
                            {f.error && (
                              <div
                                className={`mt-1 text-[12px] ${['failed', 'needs_password'].includes(f.status) ? 'text-rose-600' : 'text-slate-500'}`}
                              >
                                {f.error}
                              </div>
                            )}
                            {f.status === 'needs_password' && (
                              <div className="mt-2 flex flex-wrap items-center gap-2">
                                <Input
                                  type="password"
                                  placeholder="File password"
                                  value={pw[f.id] ?? ''}
                                  onChange={(e) => setPw((p) => ({ ...p, [f.id]: e.target.value }))}
                                  className="!w-48"
                                />
                                <label className="inline-flex items-center gap-1.5 text-[12px] text-slate-600">
                                  <input
                                    type="checkbox"
                                    checked={remember}
                                    onChange={(e) => setRemember(e.target.checked)}
                                    className="h-3.5 w-3.5 rounded"
                                  />
                                  Remember
                                </label>
                                <Btn
                                  small
                                  busy={busy === `pw${f.id}`}
                                  disabled={!pw[f.id]}
                                  onClick={() =>
                                    act(`pw${f.id}`, `/import/file/${f.id}/password`, [
                                      ['password', pw[f.id] ?? ''],
                                      ...(remember ? ([['remember', '1']] as [string, string][]) : []),
                                    ]).then(() => setPw((p) => ({ ...p, [f.id]: '' })))
                                  }
                                >
                                  <Lock size={12} /> Unlock
                                </Btn>
                                <p className="w-full text-[11px] text-slate-500">
                                  Banks lock statements with a password, often made from your name, PAN or date of birth. It is used only to
                                  open this file on this computer. Remember keeps it encrypted with your PIN, here only, so next month&apos;s
                                  statement opens by itself.
                                </p>
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </Card>
          ))}
        </div>

        <div className={`min-w-0 ${isMobile ? '' : 'col-span-4'}`}>
          <div className={isMobile ? '' : 'sticky top-20'}>
            <Card>
              <div className="flex items-baseline justify-between gap-2">
                <h2 className="font-display text-sm font-semibold text-slate-900">Reading your files</h2>
                <span className="text-[12px] text-slate-500">
                  {reading ? `${reading.done} of ${reading.total}` : `${nRead} of ${d.log.length}`} read
                </span>
              </div>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-100">
                <div
                  className="h-full rounded-full bg-indigo-600 transition-[width] duration-300"
                  style={{
                    width: `${reading ? (100 * reading.done) / Math.max(1, reading.total) : (100 * nRead) / Math.max(1, d.log.length)}%`,
                  }}
                />
              </div>
              {d.log.length === 0 ? (
                <p className="mt-3 text-xs text-slate-500">
                  Add statement files for your accounts. Each file shows here with how many rows it held.
                </p>
              ) : (
                <ol className="mt-3 max-h-80 space-y-2 overflow-y-auto thin-scrollbar">
                  {d.log.map((x) => (
                    <li key={x.id} className="flex items-start gap-2 text-[12px]">
                      <span className="mt-0.5 shrink-0 rounded bg-slate-100 px-1 font-mono text-[10px] font-semibold text-slate-600">
                        {x.format}
                      </span>
                      <span className="min-w-0">
                        <span className="block truncate font-medium text-slate-800">{x.name}</span>
                        <span
                          className={`block ${x.ok ? 'text-emerald-700' : x.status === 'failed' ? 'text-rose-600' : 'text-slate-500'}`}
                        >
                          {x.words}
                          {x.rows ? `, ${x.rows} rows` : ''}
                          {x.period ? `, ${x.period}` : ''}
                        </span>
                      </span>
                    </li>
                  ))}
                </ol>
              )}
              <div className="mt-4">
                <Btn primary disabled={!d.log.length || !!reading} busy={!!reading} onClick={process}>
                  {reading ? 'Reading…' : d.batch.status === 'processed' ? 'Read again' : 'Read the files'}
                </Btn>
              </div>
            </Card>
          </div>
        </div>
      </div>

      {d.batch.status === 'processed' && summary.accounts && (
        <Card>
          <CardHead title="Summary" sub="Check the balances and counts, then import." />
          {!!summary.needs_password && (
            <div className="mt-3">
              <Note>{summary.needs_password} file(s) still need a password.</Note>
            </div>
          )}
          {!!summary.failed_files && (
            <div className="mt-3">
              <Note>{summary.failed_files} file(s) failed. Fix or remove them, or tick “Import anyway”.</Note>
            </div>
          )}
          <div className="mt-4 divide-y divide-slate-100">
            {Object.entries(summary.accounts).map(([aid, a]) => (
              <div key={aid} className="py-3">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-900">{a.name}</span>
                  <span className="text-[12px] text-slate-500">{a.from ? `${a.from} → ${a.to}` : ''}</span>
                </div>
                <div className="mt-1.5 grid grid-cols-2 gap-2 text-[12px] sm:grid-cols-5">
                  <span>
                    <span className="block text-slate-500">New lines</span>
                    <span className="font-mono font-semibold">{a.new}</span>
                  </span>
                  <span>
                    <span className="block text-slate-500">Already in</span>
                    <span className="font-mono">{a.duplicates}</span>
                  </span>
                  <span>
                    <span className="block text-slate-500">Sorted</span>
                    <span className="font-mono text-emerald-700">{a.auto}</span>
                  </span>
                  <span>
                    <span className="block text-slate-500">To ask</span>
                    <span className="font-mono">{a.review}</span>
                  </span>
                  <span>
                    <span className="block text-slate-500">{mode === 'initial' ? 'Starting balance' : 'Closing'}</span>
                    <span className="font-mono">
                      {mode === 'initial' && a.t0_opening != null
                        ? inr(a.t0_opening, 2)
                        : a.closing != null
                          ? inr(a.closing, 2)
                          : '–'}
                    </span>
                  </span>
                </div>
                {mode !== 'initial' && a.statement_opening != null && (
                  <div className="mt-1 text-[12px] text-slate-500">
                    Balance in the app {inr(a.app_balance_before ?? 0, 2)} → statement opening {inr(a.statement_opening, 2)}
                  </div>
                )}
                {a.notes.map((n, i) => (
                  <div key={i} className="mt-1 text-[12px] text-rose-600">
                    {n}
                  </div>
                ))}
                {(a.info ?? []).map((n, i) => (
                  <div key={i} className="mt-1 text-[12px] text-slate-500">
                    {n}
                  </div>
                ))}
              </div>
            ))}
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4">
            {!summary.ready && (
              <label className="inline-flex items-center gap-2 text-xs text-slate-700">
                <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} className="h-4 w-4 rounded" />
                Import anyway (failed files with rows are imported as read)
              </label>
            )}
            <Btn primary busy={busy === 'commit'} onClick={commit}>
              Import into the app
            </Btn>
          </div>
        </Card>
      )}
    </div>
  );
};

export const ImportView: React.FC<{
  isMobile: boolean;
  onToast: (m: string) => void;
  onGoInbox: () => void;
  onAddAccount: () => void;
}> = ({ isMobile, onToast, onGoInbox, onAddAccount }) => {
  const [mode, setMode] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const { data: d, error } = useLoad<Landing | null>(() => (mode ? Promise.resolve(null) : getJSON('/imports')), [mode, reload]);
  const [busy, setBusy] = useState<string | null>(null);

  if (mode) {
    return (
      <BatchScreen
        mode={mode}
        isMobile={isMobile}
        onBack={() => setMode(null)}
        onToast={onToast}
        onAddAccount={onAddAccount}
        onDone={(go) => {
          setMode(null);
          if (go === 'inbox') onGoInbox();
        }}
      />
    );
  }
  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;

  const act = async (key: string, action: string) => {
    setBusy(key);
    try {
      const m = await postForm(action, []);
      if (m) onToast(m);
      setReload((r) => r + 1);
    } catch (e) {
      onToast(String((e as Error).message));
    } finally {
      setBusy(null);
    }
  };
  const missing = d.grid.reduce((s, [, cells]) => s + cells.filter((c) => c.state === 'gap' || c.state === 'part').length, 0);

  return (
    <div className="space-y-6">
      <Card>
        <CardHead
          title="Import statements"
          sub="Bank, card and investment statements are read on this device. Nothing is uploaded anywhere. PDF, CSV and Excel work; locked PDFs open with your saved passwords."
        />
        <div className="mt-5 rounded-2xl border-2 border-dashed border-indigo-200 bg-indigo-50/40 p-5">
          <div className="flex items-center gap-2 font-display text-base font-semibold text-slate-900">
            <FileUp size={17} className="text-indigo-600" /> Add this month's statements
          </div>
          <p className="mt-1 text-xs text-slate-600">
            One new statement per account. Only new lines are added. New questions go to the Inbox.
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Btn primary onClick={() => setMode('monthly')}>
              Add statements
            </Btn>
            <Btn onClick={() => setMode('initial')}>Import full history</Btn>
          </div>
        </div>
        {d.kept.length > 0 && (
          <div className="mt-4">
            <Note tone="indigo">
              {d.kept.length} file(s) were kept from before, waiting to be read.{' '}
              <button
                type="button"
                className="font-semibold underline"
                onClick={() => act('kept', '/import/kept').then(() => setMode('initial'))}
              >
                {busy === 'kept' ? 'Moving…' : 'Read them now'}
              </button>
            </Note>
          </div>
        )}
      </Card>
      <MailCard onToast={onToast} />

      {d.grid.length > 0 && (
        <Card>
          <CardHead
            title="Which months are in"
            sub={
              missing
                ? `${missing} month(s) not fully covered by a statement. Gmail fills these when the statement email comes; otherwise add them here.`
                : 'Every month is covered by a statement'
            }
          />
          <div className="mt-4 overflow-x-auto thin-scrollbar">
            <table className="w-full min-w-[560px] border-separate border-spacing-1 text-left text-[12px]">
              <thead>
                <tr>
                  <th className="sticky left-0 bg-white pr-2 font-medium text-slate-500" />
                  {d.gridMonths.map((m) => (
                    <th key={m} className="text-center font-medium text-slate-500">
                      {mon(m)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {d.grid.map(([name, cells]) => (
                  <tr key={name}>
                    <td className="sticky left-0 max-w-[150px] truncate bg-white pr-2 font-medium text-slate-700">{name}</td>
                    {cells.map((c, i) => (
                      <td key={i} title={c.label}>
                        <div
                          className={`mx-auto flex h-5 w-full min-w-[22px] overflow-hidden rounded-md ${
                            c.state === 'none' || c.state === 'current' ? 'border border-slate-200 bg-white' : 'bg-slate-100'
                          }`}
                        >
                          <span className="h-full bg-indigo-600" style={{ width: `${c.stmt * 100}%` }} />
                          <span className="h-full bg-sky-300" style={{ width: `${c.sms * 100}%` }} />
                          <span className="h-full bg-amber-300" style={{ width: `${c.gap * 100}%` }} />
                        </div>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex flex-wrap gap-4 text-[12px] text-slate-600">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-3 w-3 rounded bg-indigo-600" /> Statement (days it covers)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-3 w-3 rounded bg-sky-300" /> Only bank SMS
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-3 w-3 rounded bg-amber-300" /> Missing
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-3 w-3 rounded border border-slate-200" /> Before the first statement, or still to come
            </span>
          </div>
        </Card>
      )}

      {d.history.length > 0 && (
        <Card>
          <CardHead title="Recent imports" />
          <div className="mt-3 divide-y divide-slate-100">
            {d.history.map((b) => {
              const added = Object.values(b.summary.accounts ?? {}).reduce((s, a) => s + (a.new ?? 0), 0);
              return (
                <div key={b.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 text-xs font-semibold text-slate-900">
                      {b.status === 'committed' ? (
                        <CheckCircle2 size={13} className="text-emerald-600" />
                      ) : (
                        <Loader2 size={13} className="text-slate-400" />
                      )}
                      {d.modes[b.mode] ?? b.mode} #{b.id}
                    </div>
                    <div className="text-[12px] text-slate-500">
                      {b.files} file(s){b.status === 'committed' ? ` · ${added} lines added` : ' · still collecting'} ·{' '}
                      {day((b.committed_at ?? b.created_at).slice(0, 10))}
                    </div>
                  </div>
                  <div className="flex shrink-0 gap-2">
                    {b.status !== 'committed' && (
                      <Btn small onClick={() => setMode(b.mode)}>
                        Continue
                      </Btn>
                    )}
                    {b.status === 'committed' && (
                      <Btn
                        small
                        danger
                        busy={busy === `undo${b.id}`}
                        onClick={() => {
                          if (window.confirm(`Undo import #${b.id}? Its lines are removed from the app.`))
                            act(`undo${b.id}`, `/import/batch/${b.id}/undo`);
                        }}
                      >
                        Undo
                      </Btn>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </Card>
      )}
    </div>
  );
};
