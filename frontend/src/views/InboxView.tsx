import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { ArrowLeft, Check, ChevronRight, Cpu, HelpCircle, Loader2, SkipForward, Sparkles } from 'lucide-react';
import { fetchInbox, InboxData } from '../api/inbox';
import { getJSON, postForm } from '../api/client';
import { formatINR } from '../utils/format';
import { QuestionForm } from '../components/QuestionForm';

interface InboxViewProps {
  isMobile: boolean;
  isPhone: boolean; // the phone app: no local AI there
  initialKind?: string;
  onCountChange?: (n: number) => void;
  onOpenRules: () => void;
  onToast: (msg: string) => void;
}

interface AIData {
  state: string;
  ready: boolean;
  chosen: string;
  note: string;
  error: string;
  embed: string;
  memoryGb: number | null;
  others: string[];
  models: { name: string; label: string }[];
  recommended: string[];
  alternative: string[];
  pull: { state: string; model: string; done: number; total: number; status: string; error: string };
  pending: number;
  run: Record<string, string | number | boolean>;
  proposals: {
    gid: number;
    name: string;
    text: string;
    count: number;
    total: number;
    dir: string;
    sure: boolean;
    conf: number;
    value: string;
    reason: string;
    why: string;
    groups: { label: string; options: { value: string; label: string }[] }[];
  }[];
  facts: string[];
  learning: boolean;
  smallLimit: string;
  threshold: number;
  skipped: number;
  knows: { auto_pct: number | null; builtin: number; common: number; own: number; rules: number; facts: number };
}

const Card: React.FC<{ children: React.ReactNode; className?: string }> = ({ children, className = '' }) => (
  <section className={`rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 ${className}`}>{children}</section>
);

const Btn: React.FC<{
  onClick: () => void;
  primary?: boolean;
  busy?: boolean;
  children: React.ReactNode;
  disabled?: boolean;
}> = ({ onClick, primary, busy, children, disabled }) => (
  <button
    type="button"
    onClick={onClick}
    disabled={busy || disabled}
    className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-xl px-4 py-2 text-xs font-semibold transition-colors disabled:opacity-60 ${
      primary ? 'bg-indigo-600 text-white hover:bg-indigo-700' : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
    }`}
  >
    {busy && <Loader2 size={14} className="animate-spin" />}
    {children}
  </button>
);

/** Local AI: set it up, let it sort, OK its answers, and tell it things in your own words. */
const LocalAIPanel: React.FC<{ isMobile: boolean; onToast: (m: string) => void; onOpenRules: () => void; onChanged: () => void }> = ({
  isMobile,
  onToast,
  onOpenRules,
  onChanged,
}) => {
  const [ai, setAi] = useState<AIData | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [fact, setFact] = useState('');
  const [limit, setLimit] = useState('');
  const [picks, setPicks] = useState<Record<number, string>>({});
  const [ticks, setTicks] = useState<Record<number, boolean>>({});

  const load = useCallback(() => getJSON<AIData>('/ai').then((d) => {
    setAi(d);
    setLimit(d.smallLimit);
    setPicks(Object.fromEntries(d.proposals.map((p) => [p.gid, p.value])));
    setTicks(Object.fromEntries(d.proposals.map((p) => [p.gid, p.sure])));
  }), []);
  useEffect(() => {
    load().catch((e) => onToast(String(e.message)));
  }, [load, onToast]);

  // While it downloads or sorts, follow along
  const active = ai && (ai.pull.state === 'pulling' || ai.state === 'pulling' || ai.run.state === 'running');
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => load().catch(() => undefined), 1500);
    return () => clearInterval(t);
  }, [active, load]);

  const act = async (key: string, action: string, fields: [string, string][]) => {
    setBusy(key);
    try {
      const msg = await postForm(action, [['next', '/ai'], ...fields]);
      if (msg) onToast(msg);
      await load();
      onChanged();
    } catch (e) {
      onToast(String((e as Error).message));
    } finally {
      setBusy(null);
    }
  };

  if (!ai) {
    return (
      <Card>
        <div className="flex justify-center py-8 text-slate-400">
          <Loader2 className="animate-spin" size={18} />
        </div>
      </Card>
    );
  }
  const run = ai.run;
  const steps = [
    { label: 'Ollama installed', done: ai.state !== 'missing' },
    { label: 'Running', done: !['missing', 'stopped'].includes(ai.state) },
    { label: 'A model', done: ai.ready },
  ];

  return (
    <div className="space-y-5">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl">
            <div className="flex items-center gap-2">
              <Sparkles size={16} className="text-indigo-600" />
              <h2 className="font-display text-lg font-semibold text-slate-900">
                {ai.ready ? 'Local AI is ready' : ai.state === 'pulling' ? 'Downloading a model' : 'Set up the local AI'}
              </h2>
            </div>
            <p className="mt-1 text-sm text-slate-600">
              It runs on this computer with Ollama. Your statements never leave it.
            </p>
          </div>
          <ol className="flex flex-wrap gap-2 text-[12px]">
            {steps.map((s) => (
              <li
                key={s.label}
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 font-medium ${
                  s.done ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-500'
                }`}
              >
                {s.done && <Check size={12} />} {s.label}
              </li>
            ))}
          </ol>
        </div>

        {ai.state === 'missing' && (
          <div className="mt-5 rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-900">
            <div className="font-semibold">Ollama isn't installed yet</div>
            <p className="mt-1">
              Download Ollama from ollama.com, open it once, then check again. Without it everything still works: lines
              the rules can't sort become questions here.
            </p>
            <div className="mt-3">
              <Btn onClick={() => load()} primary>
                Check again
              </Btn>
            </div>
          </div>
        )}
        {ai.state === 'stopped' && (
          <div className="mt-5 rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-900">
            <div className="font-semibold">Ollama is installed but not running</div>
            <p className="mt-1">Open the Ollama app (on a Mac it sits in the menu bar), then check again.</p>
            <div className="mt-3">
              <Btn onClick={() => load()} primary>
                Check again
              </Btn>
            </div>
          </div>
        )}
        {(ai.state === 'pulling' || ai.pull.state === 'pulling') && (
          <div className="mt-5">
            <div className="text-xs text-slate-700">
              Downloading <strong>{ai.pull.model}</strong>, once. You can keep using the app.
            </div>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100">
              <div
                className="h-full rounded-full bg-indigo-600 transition-[width] duration-500"
                style={{ width: `${ai.pull.total ? Math.round((100 * ai.pull.done) / ai.pull.total) : 3}%` }}
              />
            </div>
            <div className="mt-1 font-mono text-[12px] text-slate-500">
              {ai.pull.status}
              {ai.pull.total ? `: ${(ai.pull.done / 1e9).toFixed(1)} of ${(ai.pull.total / 1e9).toFixed(1)} GB` : ''}
            </div>
          </div>
        )}
        {ai.state === 'empty' && (
          <div className="mt-5 space-y-3">
            <p className="text-xs text-slate-700">
              Ollama is running, but it has no model that can sort transactions. Download one; it takes a few minutes,
              once.{ai.memoryGb ? ` This computer has ${Math.round(ai.memoryGb)} GB of memory.` : ''}
            </p>
            <div className={`grid gap-3 ${isMobile ? 'grid-cols-1' : 'grid-cols-2'}`}>
              {[ai.recommended, ai.alternative].map((m, i) => (
                <div key={m[0]} className={`rounded-xl border p-3.5 ${i === 0 ? 'border-indigo-300 bg-indigo-50/40' : 'border-slate-200'}`}>
                  <div className="flex items-center gap-2 font-mono text-xs font-semibold text-slate-900">
                    {m[0]}
                    {i === 0 && <span className="rounded-full bg-emerald-100 px-2 py-0.5 font-sans text-[11px] text-emerald-700">suggested</span>}
                  </div>
                  <div className="mt-0.5 text-[12px] text-slate-500">
                    {m[1]}, {m[2]}
                  </div>
                  <div className="mt-2.5">
                    <Btn primary={i === 0} busy={busy === `pull-${m[0]}`} onClick={() => act(`pull-${m[0]}`, '/ai/pull', [['model', m[0]]])}>
                      Download
                    </Btn>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
        {ai.state === 'choose' && (
          <div className="mt-5 space-y-2">
            <p className="text-xs text-slate-700">Pick the model to use:</p>
            {ai.models.map((m) => (
              <div key={m.name} className="flex items-center justify-between gap-3 rounded-xl border border-slate-200 px-3 py-2.5">
                <div className="min-w-0 text-xs">
                  <span className="font-mono font-semibold">{m.name}</span>{' '}
                  <span className="text-slate-500">{m.label}</span>
                </div>
                <Btn busy={busy === `m-${m.name}`} onClick={() => act(`m-${m.name}`, '/ai/model', [['model', m.name]])}>
                  Use this
                </Btn>
              </div>
            ))}
          </div>
        )}
        {ai.ready && (
          <div className="mt-5 space-y-4">
            <p className="text-xs text-slate-700">
              Using <span className="font-mono font-semibold">{ai.chosen}</span>, on this computer only.
              {ai.note && <span className="text-slate-500"> {ai.note}</span>}
            </p>
            {ai.models.length > 1 && (
              <div className="flex flex-wrap gap-2">
                {ai.models.filter((m) => m.name !== ai.chosen).map((m) => (
                  <Btn key={m.name} busy={busy === `m-${m.name}`} onClick={() => act(`m-${m.name}`, '/ai/model', [['model', m.name]])}>
                    Switch to {m.name}
                  </Btn>
                ))}
              </div>
            )}
            {!ai.embed && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 p-3.5 text-xs text-slate-600">
                <span className="min-w-0 flex-1">
                  With nomic-embed-text (270 MB) it also spots payees like ones you already answered.
                </span>
                <Btn busy={busy === 'embed'} onClick={() => act('embed', '/ai/pull', [['model', 'nomic-embed-text']])}>
                  Download
                </Btn>
              </div>
            )}
            {run.state === 'running' ? (
              <div className="rounded-xl border border-indigo-200 bg-indigo-50/60 p-4 text-xs text-indigo-900">
                <div className="flex items-center gap-2 font-semibold">
                  <Loader2 size={14} className="animate-spin" /> Sorting… {String(run.done)} of {String(run.groups)} payees
                </div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-indigo-100">
                  <div
                    className="h-full rounded-full bg-indigo-600 transition-[width] duration-500"
                    style={{ width: `${Number(run.groups) ? Math.round((100 * Number(run.done)) / Number(run.groups)) : 5}%` }}
                  />
                </div>
              </div>
            ) : ai.pending > 0 ? (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 p-3.5">
                <span className="text-xs text-slate-700">
                  {ai.pending} payee group{ai.pending === 1 ? '' : 's'} waiting for the AI.
                </span>
                <Btn primary busy={busy === 'run'} onClick={() => act('run', '/ai/run', [])}>
                  Sort them now
                </Btn>
              </div>
            ) : (
              <p className="text-xs text-slate-500">Nothing waiting for the AI right now.</p>
            )}
            {run.error && <p className="text-xs text-rose-600">{String(run.error)}</p>}
          </div>
        )}
        {ai.error && !ai.ready && ai.state !== 'missing' && ai.state !== 'stopped' && (
          <p className="mt-3 text-xs text-rose-600">{ai.error}</p>
        )}
      </Card>

      {ai.proposals.length > 0 && (
        <Card>
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="font-display text-base font-semibold text-slate-900">The AI's answers, waiting for your OK</h2>
            <span className="text-xs text-slate-500">Nothing is saved yet.</span>
          </div>
          <div className="mt-4 divide-y divide-slate-100">
            {ai.proposals.map((p) => (
              <div key={p.gid} className="flex flex-col gap-2 py-3">
                <div className="flex items-start justify-between gap-3">
                  <label className="flex min-w-0 cursor-pointer items-start gap-2.5">
                    <input
                      type="checkbox"
                      checked={!!ticks[p.gid]}
                      onChange={(e) => setTicks((t) => ({ ...t, [p.gid]: e.target.checked }))}
                      className="mt-0.5 h-4 w-4 shrink-0 rounded border-slate-300 text-indigo-600"
                    />
                    <span className="min-w-0">
                      <span className="block truncate text-xs font-semibold text-slate-900">{p.name}</span>
                      <span className="block truncate font-mono text-[12px] text-slate-400">{p.text}</span>
                    </span>
                  </label>
                  <span className="shrink-0 text-right">
                    <span className="block font-mono text-xs font-semibold tabular-nums">
                      {p.dir === 'in' ? '+' : ''}
                      {formatINR(p.total)}
                    </span>
                    <span className="block text-[12px] text-slate-500">
                      {p.count} line{p.count === 1 ? '' : 's'} · {Math.round(p.conf * 100)}% sure
                    </span>
                  </span>
                </div>
                <select
                  value={picks[p.gid] ?? p.value}
                  onChange={(e) => {
                    setPicks((x) => ({ ...x, [p.gid]: e.target.value }));
                    setTicks((t) => ({ ...t, [p.gid]: true }));
                  }}
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-base md:text-xs"
                >
                  {p.groups.map((g) => (
                    <optgroup key={g.label} label={g.label}>
                      {g.options.map((o) => (
                        <option key={o.value} value={o.value}>
                          {o.label}
                        </option>
                      ))}
                    </optgroup>
                  ))}
                </select>
                {(p.reason || p.why) && <p className="text-[12px] text-slate-500">{p.reason ? `AI: “${p.reason}”` : p.why}</p>}
              </div>
            ))}
          </div>
          <p className="mt-2 text-[12px] text-slate-500">
            Ticked answers are saved and become rules for their payees. Unticked ones stay as best guesses for the Inbox.
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Btn
              primary
              busy={busy === 'save'}
              onClick={() =>
                act(
                  'save',
                  '/ai/save',
                  ai.proposals.flatMap((p): [string, string][] =>
                    ticks[p.gid] ? [['g', String(p.gid)], [`c_${p.gid}`, picks[p.gid] ?? p.value]] : []
                  )
                )
              }
            >
              Save the ticked answers
            </Btn>
            <Btn busy={busy === 'discard'} onClick={() => act('discard', '/ai/discard', [])}>
              Drop them all
            </Btn>
          </div>
        </Card>
      )}

      <Card>
        <h2 className="font-display text-base font-semibold text-slate-900">Teach it in your own words</h2>
        <p className="mt-1 text-xs text-slate-500">
          Facts it keeps in mind when sorting, like “Ramesh is my driver” or “Payments to Acme are my rent”.
        </p>
        <div className="mt-3 flex gap-2">
          <input
            value={fact}
            onChange={(e) => setFact(e.target.value)}
            maxLength={200}
            placeholder="Something the AI should know"
            className="min-w-0 flex-1 rounded-xl border border-slate-200 px-3 py-2 text-base focus:border-indigo-500 focus:outline-none md:text-xs"
          />
          <Btn
            primary
            busy={busy === 'fact'}
            disabled={!fact.trim()}
            onClick={() => act('fact', '/train/fact', [['fact', fact]]).then(() => setFact(''))}
          >
            Save
          </Btn>
        </div>
        {ai.facts.length > 0 && (
          <ul className="mt-3 divide-y divide-slate-100">
            {ai.facts.map((f, i) => (
              <li key={i} className="flex items-center justify-between gap-3 py-2 text-xs text-slate-700">
                <span className="min-w-0">{f}</span>
                <button
                  type="button"
                  onClick={() => act(`fd-${i}`, `/train/fact/${i}/delete`, [])}
                  className="shrink-0 text-[12px] font-medium text-rose-600 hover:underline"
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
        )}

        <div className={`mt-6 grid gap-4 border-t border-slate-100 pt-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-2'}`}>
          <div>
            <div className="text-xs font-semibold text-slate-800">Learning mode</div>
            <p className="mt-0.5 text-[12px] text-slate-500">
              {ai.learning
                ? 'On: the AI only suggests; nothing is tagged without you.'
                : `Off: the AI tags on its own when at least ${Math.round(ai.threshold * 100)}% sure.`}
            </p>
            <div className="mt-2">
              <Btn busy={busy === 'mode'} onClick={() => act('mode', '/train/mode', [['learning', ai.learning ? '0' : '1']])}>
                Turn {ai.learning ? 'off' : 'on'}
              </Btn>
            </div>
          </div>
          <div>
            <div className="text-xs font-semibold text-slate-800">Small daily spends</div>
            <p className="mt-0.5 text-[12px] text-slate-500">UPI payments under this amount are filed as small spends (0 = off).</p>
            <div className="mt-2 flex gap-2">
              <input
                value={limit}
                onChange={(e) => setLimit(e.target.value)}
                inputMode="numeric"
                className="w-28 rounded-xl border border-slate-200 px-3 py-2 font-mono text-base md:text-xs"
              />
              <Btn busy={busy === 'small'} onClick={() => act('small', '/train/small', [['limit', limit]])}>
                Save
              </Btn>
            </div>
          </div>
        </div>
        <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4 text-xs">
          <span className="text-slate-500">
            It starts from {ai.knows.rules} saved rules
            {ai.knows.auto_pct !== null ? `; ${ai.knows.auto_pct}% of imported lines are sorted without asking` : ''}.
          </span>
          <div className="flex flex-wrap gap-2">
            {ai.ready && (
              <Btn busy={busy === 'recheck'} onClick={() => act('recheck', '/train/recheck', [])}>
                Re-check undecided lines
              </Btn>
            )}
            {ai.skipped > 0 && (
              <Btn busy={busy === 'unskip'} onClick={() => act('unskip', '/train/unskip', [])}>
                Bring back {ai.skipped} skipped
              </Btn>
            )}
            <Btn onClick={onOpenRules}>Manage rules</Btn>
          </div>
        </div>
      </Card>
    </div>
  );
};

export const InboxView: React.FC<InboxViewProps> = ({ isMobile, isPhone, initialKind, onCountChange, onOpenRules, onToast }) => {
  const [data, setData] = useState<InboxData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [subTab, setSubTab] = useState<'questions' | 'local-ai'>('questions');
  const [kind, setKind] = useState<string | undefined>(initialKind);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [mobileDrillOpen, setMobileDrillOpen] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const load = useCallback(
    () =>
      fetchInbox()
        .then((d) => {
          setData(d);
          setError(null);
          onCountChange?.(d.questions.length);
        })
        .catch((e) => setError(String(e.message))),
    [onCountChange]
  );
  useEffect(() => {
    load();
  }, [load]);

  const activeKind = kind && data?.kinds.some((k) => k.kind === kind) ? kind : data?.kinds[0]?.kind;
  const list = useMemo(() => data?.questions.filter((q) => q.kind === activeKind) ?? [], [data, activeKind]);
  const current = list.find((q) => q.id === selectedId) ?? list[0] ?? null;
  const idx = current ? list.indexOf(current) : -1;

  useEffect(() => setProblem(null), [current?.id]);

  // J / K move, on a keyboard
  useEffect(() => {
    if (isMobile || subTab !== 'questions') return;
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (['INPUT', 'SELECT', 'TEXTAREA'].includes(t.tagName) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (!list.length) return;
      if (e.key === 'j') setSelectedId(list[(idx + 1) % list.length].id);
      if (e.key === 'k') setSelectedId(list[(idx - 1 + list.length) % list.length].id);
    };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [isMobile, subTab, list, idx]);

  const afterSave = (msg: string) => {
    if (msg) onToast(msg);
    const next = list[idx + 1]?.id ?? null;
    setSelectedId(next);
    load();
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1">
          {(
            [
              { id: 'questions', label: `Questions (${data?.questions.length ?? '…'})` },
              ...(isPhone ? [] : [{ id: 'local-ai', label: 'Local AI' }]),
            ] as { id: 'questions' | 'local-ai'; label: string }[]
          ).map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setSubTab(t.id)}
              className={`relative inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                subTab === t.id ? 'text-white' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {subTab === t.id && (
                <motion.span
                  layoutId="inbox-subtab-pill"
                  transition={{ type: 'spring', stiffness: 450, damping: 34 }}
                  className="absolute inset-0 rounded-lg bg-slate-900"
                />
              )}
              {t.id === 'local-ai' && <Cpu size={13} className="relative z-10" />}
              <span className="relative z-10">{t.label}</span>
            </button>
          ))}
        </div>
        {!isMobile && <span className="text-xs text-slate-500">One answer can settle many rows · everything stays on this device</span>}
      </div>

      {subTab === 'local-ai' ? (
        <LocalAIPanel isMobile={isMobile} onToast={onToast} onOpenRules={onOpenRules} onChanged={load} />
      ) : !data ? (
        error ? (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">Could not load the Inbox: {error}</div>
        ) : (
          <div className="flex justify-center py-12 text-slate-400">
            <Loader2 size={18} className="animate-spin" />
          </div>
        )
      ) : (
        <>
          {!isPhone && !data.ai.ready && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200/80 bg-amber-50/70 px-4 py-2.5 text-xs text-amber-900">
              <span>
                {data.ai.state === 'pulling'
                  ? 'The local AI model is downloading. Once it is ready it answers many of these for you.'
                  : "The local AI isn't set up yet, so lines the rules can't sort all come here."}
              </span>
              <button
                type="button"
                onClick={() => setSubTab('local-ai')}
                className="whitespace-nowrap font-semibold text-amber-950 underline underline-offset-2 hover:text-indigo-700"
              >
                Set up Local AI
              </button>
            </div>
          )}

          {data.questions.length === 0 ? (
            <Card className="text-center">
              <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-emerald-50 text-emerald-600">
                <Check size={18} />
              </div>
              <h3 className="mt-3 font-display text-base font-semibold text-slate-900">Nothing to answer</h3>
              <p className="mt-1 text-xs text-slate-500">
                Every line has both sides, every friend's payment is explained and every payee has a category. New
                questions appear here after the next import.
              </p>
            </Card>
          ) : (
            <>
              <div className={`grid gap-3 ${isMobile ? 'grid-cols-2' : 'grid-cols-2 lg:grid-cols-4'}`}>
                {data.kinds.map((k) => {
                  const on = activeKind === k.kind;
                  return (
                    <button
                      key={k.kind}
                      type="button"
                      onClick={() => {
                        setKind(k.kind);
                        setSelectedId(null);
                        setMobileDrillOpen(false);
                      }}
                      className={`rounded-2xl border p-3.5 text-left transition-colors ${
                        on ? 'border-indigo-600 bg-indigo-50/50 ring-1 ring-indigo-600/20' : 'border-slate-200 bg-white hover:border-slate-300'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-xs font-semibold leading-snug text-slate-800">{k.label}</span>
                        <span className={`shrink-0 font-mono text-xs font-semibold tabular-nums ${on ? 'text-indigo-700' : 'text-amber-700'}`}>
                          {k.count}
                        </span>
                      </div>
                      {k.total > 0 && <div className="mt-2 font-mono text-sm font-bold text-slate-900 tabular-nums">{formatINR(k.total)}</div>}
                      {!isMobile && <div className="mt-1 truncate text-[12px] text-slate-500">{k.about}</div>}
                    </button>
                  );
                })}
              </div>

              <div className={`grid gap-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-12'}`}>
                {(!isMobile || !mobileDrillOpen) && (
                  <div className={`min-w-0 space-y-2 ${isMobile ? '' : 'col-span-4'}`}>
                    <div className="flex items-center justify-between px-1 text-xs text-slate-500">
                      <span className="font-medium text-slate-700">
                        {list[0]?.group} ({list.length})
                      </span>
                      {!isMobile && <span className="font-mono text-[12px]">J / K</span>}
                    </div>
                    <div className="divide-y divide-slate-100 overflow-hidden rounded-2xl border border-slate-200 bg-white">
                      {list.map((item) => {
                        const sel = current?.id === item.id && !isMobile;
                        return (
                          <button
                            key={item.id}
                            type="button"
                            onClick={() => {
                              setSelectedId(item.id);
                              if (isMobile) setMobileDrillOpen(true);
                            }}
                            className={`flex w-full items-center justify-between gap-3 p-3.5 text-left transition-colors ${
                              sel ? 'bg-indigo-50/70' : 'hover:bg-slate-50'
                            }`}
                          >
                            <div className="min-w-0 flex-1">
                              <div className="truncate text-xs font-semibold text-slate-900">{item.title}</div>
                              <div className="mt-0.5 truncate text-[12px] text-slate-500">{item.sub}</div>
                            </div>
                            <div className="flex shrink-0 items-center gap-1.5">
                              {item.amount > 0 && (
                                <span className="font-mono text-xs font-semibold text-slate-900 tabular-nums">{formatINR(item.amount)}</span>
                              )}
                              {isMobile && <ChevronRight size={14} className="text-slate-400" />}
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}

                {(!isMobile || mobileDrillOpen) && current && (
                  <div className={isMobile ? 'min-w-0' : 'col-span-8 min-w-0'}>
                    <AnimatePresence mode="wait">
                      <motion.section
                        key={current.id}
                        initial={{ opacity: 0, x: 12 }}
                        animate={{ opacity: 1, x: 0 }}
                        exit={{ opacity: 0, x: -12 }}
                        transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
                        className={`rounded-2xl border border-slate-200 bg-white ${isMobile ? 'p-4' : 'p-6'}`}
                      >
                        {isMobile && (
                          <button
                            type="button"
                            onClick={() => setMobileDrillOpen(false)}
                            className="mb-3 inline-flex items-center gap-1.5 text-xs font-medium text-indigo-600"
                          >
                            <ArrowLeft size={14} /> Back to the list
                          </button>
                        )}
                        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-amber-800">
                          <HelpCircle size={13} />
                          {current.badge}
                        </span>
                        <h2 className="mt-2 font-display text-lg font-semibold leading-snug text-slate-900 [text-wrap:pretty]">
                          {current.heading}
                        </h2>
                        {current.joinFirst && (
                          <div className="mt-3 rounded-xl border border-indigo-200 bg-indigo-50/60 px-3.5 py-2.5 text-xs text-indigo-900">
                            This name may be the same person as another.{' '}
                            <button
                              type="button"
                              className="font-semibold underline"
                              onClick={() => {
                                const target = data.questions.find((x) => x.id === current.joinFirst);
                                if (target) {
                                  setKind(target.kind);
                                  setSelectedId(target.id);
                                }
                              }}
                            >
                              Answer that first
                            </button>
                            : joining merges their payments and may answer this one.
                          </div>
                        )}
                        {problem && (
                          <div className="mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-700">{problem}</div>
                        )}
                        <div className="mt-4">
                          <QuestionForm q={current} isMobile={isMobile} onSaved={afterSave} onError={setProblem} />
                        </div>
                        {list.length > 1 && (
                          <div className="mt-3 flex items-center justify-between gap-2 text-xs">
                            <button
                              type="button"
                              disabled={idx <= 0}
                              onClick={() => setSelectedId(list[idx - 1].id)}
                              className="font-medium text-slate-500 hover:text-slate-900 disabled:opacity-40"
                            >
                              Previous
                            </button>
                            <button
                              type="button"
                              onClick={() => setSelectedId(list[(idx + 1) % list.length].id)}
                              className="inline-flex items-center gap-1 font-medium text-slate-500 hover:text-slate-900"
                            >
                              <SkipForward size={13} /> Skip for now
                            </button>
                          </div>
                        )}
                      </motion.section>
                    </AnimatePresence>
                  </div>
                )}
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
};
