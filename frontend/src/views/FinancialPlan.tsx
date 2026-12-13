import React, { useMemo, useRef, useState } from 'react';
import { ChevronDown, ChevronUp, FileSpreadsheet, Plus, Trash2 } from 'lucide-react';
import { getJSON, sendFile, sendJSON } from '../api/client';
import { useLoad } from '../api/money';
import {
  BarsChart,
  Btn,
  Card,
  CardHead,
  ErrorNote,
  Field,
  Input,
  Meter,
  monthLabel,
  Note,
  Select,
  Spinner,
} from '../components/ui';
import { formatINR, formatINRCompact } from '../utils/format';
import { Dream, DreamScene, FutureFace } from '../components/FutureSelf';

// ------------------------------------------------------------------ what the page gets (rupees)
type ClassKey = 'equity_mf' | 'direct_equity' | 'intl_equity' | 'gold' | 'crypto' | 'debt' | 'cash';
const CLASS_ORDER: ClassKey[] = ['equity_mf', 'direct_equity', 'intl_equity', 'gold', 'crypto', 'debt', 'cash'];

interface Expense {
  name: string;
  monthly: number;
  inflation: number;
}
interface Goal {
  name: string;
  year: number;
  cost: number;
  inflation: number;
  every: number;
  until?: number;
}
interface ClassInput {
  current: number;
  sip: number;
  step_up: number;
  return: number;
}
interface Inputs {
  dob: string;
  retire_age: number;
  life_age: number;
  income: { monthly: number; growth: number; bonus_yearly: number };
  expenses: Expense[];
  post: { return: number; inflation: number; margin: number };
  classes: Record<ClassKey, ClassInput>;
  goals: Goal[];
  insurance: { life_cover: number; health_cover: number };
  loans: number;
  emergency_months: number;
  accounts: Record<string, string>;
  outside: Partial<Record<ClassKey, number>>;
  source: string;
}
interface Row {
  year: number;
  age: number;
  phase: 'start' | 'work' | 'retired';
  income: number;
  expenses: number;
  invest: number;
  goals: { name: string; amount: number }[];
  by_class: Partial<Record<ClassKey, number>>;
  total: number;
}
interface Projection {
  age: number;
  retire_in: number;
  retire_year: number;
  rows: Row[];
  at_retire: number;
  fire_number: number;
  fire_simple: number;
  gap: number;
  extra_sip: number;
  runs_out_age: number | null;
  fi_age: number | null;
  short_year: number | null;
  goals: { name: string; year: number; cost: number; inflated: number; years: number; sip: number; every: number }[];
  life_cover: { need: number; have: number; gap: number };
}
interface Part {
  key: string;
  name: string;
  points: number;
  max: number;
  detail: string;
  tip: string;
}
interface PlanPage {
  empty: boolean;
  suggested?: Inputs;
  inputs: Inputs;
  classes: Record<ClassKey, string>;
  start: string;
  today: string;
  actual: {
    by_class: Record<ClassKey, number>;
    accounts: { id: number; name: string; kind: string; class: string | null; value: number }[];
  };
  net_worth: number;
  plan_today: number;
  plan: Projection;
  heading: Projection;
  months: { month: string; income: number; expenses: number; invested: number }[];
  planned_sip: number;
  years: {
    year: number;
    to: string;
    income: number;
    expenses: number;
    saved: number;
    rate: number | null;
    invested: number;
    net_worth: number;
    growth: number | null;
  }[];
  score: { score: number; band: string; parts: Part[] };
  score_history: Record<string, number>;
  game: Game | null;
}

const pct = (x: number | null | undefined, d = 0) => (x === null || x === undefined ? '—' : `${(x * 100).toFixed(d)}%`);
const L = (x: number) => formatINRCompact(Math.round(x));

// ------------------------------------------------------------------ score
const BAND_TONE: Record<string, string> = {
  Excellent: 'text-emerald-700',
  Good: 'text-emerald-700',
  Fair: 'text-amber-700',
  'Needs work': 'text-rose-700',
};

const ScoreGauge: React.FC<{ score: number }> = ({ score }) => {
  // a half circle from 300 to 900
  const t = Math.min(1, Math.max(0, (score - 300) / 600));
  const r = 70;
  const cx = 90;
  const cy = 86;
  const angle = Math.PI * (1 - t);
  const x = cx + r * Math.cos(angle);
  const y = cy - r * Math.sin(angle);
  const color = score >= 750 ? '#059669' : score >= 600 ? '#D97706' : '#E11D48';
  return (
    <svg viewBox="0 0 180 100" className="h-28 w-48" role="img" aria-label={`Score ${score} of 900`}>
      <path
        d={`M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`}
        fill="none"
        stroke="#E2E8F0"
        strokeWidth={12}
        strokeLinecap="round"
      />
      <path
        d={`M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${x} ${y}`}
        fill="none"
        stroke={color}
        strokeWidth={12}
        strokeLinecap="round"
      />
      <text x={cx} y={cy - 12} textAnchor="middle" className="fill-slate-900 font-mono text-[30px] font-bold">
        {score}
      </text>
      <text x={cx - r} y={cy + 13} textAnchor="middle" className="fill-slate-400 text-[10px]">
        300
      </text>
      <text x={cx + r} y={cy + 13} textAnchor="middle" className="fill-slate-400 text-[10px]">
        900
      </text>
    </svg>
  );
};

const ScoreCard: React.FC<{ d: PlanPage; isMobile: boolean }> = ({ d, isMobile }) => {
  const hist = Object.entries(d.score_history ?? {}).sort();
  const prev = hist.length > 1 ? hist[hist.length - 2][1] : null;
  return (
    <Card>
      <CardHead
        title="Progress score"
        sub="How well your money follows your plan, from 300 to 900. It moves after every import."
      />
      <div className={`mt-3 grid gap-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-[13rem_1fr]'}`}>
        <div className="flex flex-col items-center">
          <ScoreGauge score={d.score.score} />
          <div className={`text-sm font-semibold ${BAND_TONE[d.score.band] ?? 'text-slate-700'}`}>{d.score.band}</div>
          {prev !== null && (
            <div className="mt-0.5 text-[12px] text-slate-500">
              {d.score.score - prev >= 0 ? '▲' : '▼'} {Math.abs(d.score.score - prev)} since{' '}
              {monthLabel(hist[hist.length - 2][0])}
            </div>
          )}
          {hist.length > 1 && (
            <div className="mt-2 flex items-end gap-1" aria-label="Score each month">
              {hist.slice(-12).map(([m, v]) => (
                <div
                  key={m}
                  title={`${monthLabel(m)}: ${v}`}
                  className="w-2.5 rounded-sm bg-indigo-200"
                  style={{ height: `${8 + ((v - 300) / 600) * 32}px` }}
                />
              ))}
            </div>
          )}
        </div>
        <ul className="space-y-3">
          {d.score.parts.map((p) => (
            <li key={p.key}>
              <div className="flex items-baseline justify-between gap-3">
                <span className="text-xs font-semibold text-slate-900">{p.name}</span>
                <span className="font-mono text-[12px] tabular-nums text-slate-500">
                  {p.points} / {p.max}
                </span>
              </div>
              <div className="mt-1">
                <Meter
                  pct={p.points / p.max}
                  level={p.points / p.max >= 0.75 ? 'ok' : p.points / p.max >= 0.45 ? 'warn' : 'over'}
                />
              </div>
              <p className="mt-1 text-[12px] text-slate-600">{p.detail}</p>
              <p className="text-[12px] font-medium text-indigo-700">{p.tip}</p>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
};

// ------------------------------------------------------------------ this month's story: the game as a short video script
interface Story {
  month: string;
  before: number;
  free_at: number;
  seconds: number;
  script: string;
  scenes: { title: string; narration: string; visual: string; age: number; seconds: number }[];
}

const StoryStrip: React.FC<{ s: Story; dream: Dream; stage: number; fill: number; onToast: (m: string) => void }> = ({
  s,
  dream,
  stage,
  fill,
  onToast,
}) => {
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(false);
  const timer = useRef<number | null>(null);
  const stop = () => {
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = null;
    setPlaying(false);
    try {
      window.speechSynthesis?.cancel();
    } catch {
      /* no voice here */
    }
  };
  const show = (i: number) => {
    setAt(i);
    const sc = s.scenes[i];
    try {
      const u = new SpeechSynthesisUtterance(sc.narration);
      u.lang = 'en-IN';
      window.speechSynthesis?.speak(u);
    } catch {
      /* reading aloud is a nicety */
    }
    timer.current = window.setTimeout(() => (i + 1 < s.scenes.length ? show(i + 1) : setPlaying(false)), sc.seconds * 1000 + 600);
  };
  const sc = s.scenes[at];
  const download = () => {
    const blob = new Blob([JSON.stringify({ ...s, dream }, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `hisabh-story-${s.month}.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  return (
    <div className="mt-5 border-t border-slate-100 pt-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <div className="text-xs font-semibold text-slate-900">Your story for {monthLabel(s.month)}</div>
          <div className="text-[12px] text-slate-500">
            {s.scenes.length} scenes, {s.seconds} seconds
          </div>
        </div>
        <div className="flex gap-2">
          <Btn
            primary
            onClick={() => {
              if (playing) return stop();
              stop();
              setPlaying(true);
              show(0);
            }}
          >
            {playing ? 'Stop' : 'Play'}
          </Btn>
          <Btn
            onClick={() =>
              navigator.clipboard?.writeText(s.script).then(
                () => onToast('Script copied'),
                () => onToast("Couldn't copy here"),
              )
            }
          >
            Copy script
          </Btn>
          <Btn onClick={download}>Download for video</Btn>
        </div>
      </div>
      <div className="mt-3 grid gap-4 sm:grid-cols-[15rem_1fr]">
        <div className="flex aspect-[9/16] w-full max-w-[15rem] flex-col overflow-hidden rounded-xl bg-slate-900 text-white" aria-live="polite">
          <DreamScene dream={dream} age={sc.age} stage={stage} fill={fill} className="mt-10 w-full" />
          <div className="flex flex-1 flex-col justify-end p-4">
            <div className="text-[11px] opacity-70">
              {at + 1} / {s.scenes.length} · {sc.title}
            </div>
            <div className="mt-1 text-[15px] font-semibold leading-snug">{sc.narration}</div>
          </div>
        </div>
        <ol className="space-y-1.5">
          {s.scenes.map((x, i) => (
            <li key={i}>
              <button
                type="button"
                onClick={() => {
                  stop();
                  setAt(i);
                }}
                className={`w-full rounded-md px-2 py-1.5 text-left text-xs ${i === at ? 'bg-indigo-50 text-indigo-950' : 'text-slate-700 hover:bg-slate-50'}`}
              >
                <strong>{x.title}</strong> ({x.seconds}s): {x.narration}
                <span className="mt-0.5 block text-[12px] text-slate-500">On screen: {x.visual}</span>
              </button>
            </li>
          ))}
        </ol>
      </div>
      <p className="pt-2 text-[12px] text-slate-500">
        The script has no amounts from your statements, no names and no accounts: only ages, time and the life you wrote, so it
        can go to a video tool.
      </p>
    </div>
  );
};

// ------------------------------------------------------------------ the life you wrote: the same scene every month
const TEMPLATES: { key: Dream['template']; label: string; about: string; d: Partial<Dream> }[] = [
  { key: 'hills', label: 'A hill station', about: 'A Maggi café in Kasol', d: { place_name: 'Kasol', home: 'cafe', name: 'Maggi Point', with: ['partner'], scenery: 'hills' } },
  { key: 'parents', label: 'At home with my parents', about: 'Back home, everyone together', d: { place_name: 'my hometown', home: 'house', name: '', with: ['parents', 'partner'], scenery: 'town' } },
  { key: 'abroad', label: 'Settled abroad', about: 'A new city, a new life', d: { place_name: 'Lisbon', home: 'apartment', name: '', with: ['partner'], scenery: 'city' } },
  { key: 'custom', label: 'My own dream', about: 'Write it your way', d: { place_name: '', home: 'house', name: '', with: [], scenery: 'sea' } },
];

const DreamEditor: React.FC<{ dream: Dream; onSaved: (d: PlanPage) => void; onToast: (m: string) => void; onClose: () => void }> = ({
  dream,
  onSaved,
  onToast,
  onClose,
}) => {
  const [v, setV] = useState<Dream>(dream);
  const [busy, setBusy] = useState(false);
  const toggle = (w: Dream['with'][number]) => setV({ ...v, with: v.with.includes(w) ? v.with.filter((x) => x !== w) : [...v.with, w] });
  return (
    <div className="mt-3 rounded-lg border border-slate-200 p-3">
      <div className="text-xs font-semibold text-slate-900">Your dream life</div>
      <p className="text-[12px] text-slate-500">Pick one and make it yours. Your real numbers build it, stage by stage, every month.</p>
      <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {TEMPLATES.map((tp) => (
          <button
            key={tp.key}
            type="button"
            onClick={() => setV({ ...v, ...tp.d, template: tp.key } as Dream)}
            className={`rounded-lg border p-2 text-left ${v.template === tp.key ? 'border-indigo-500 bg-indigo-50' : 'border-slate-200 hover:bg-slate-50'}`}
          >
            <DreamScene dream={{ ...v, ...tp.d, template: tp.key } as Dream} age={46} stage={4} fill={1} className="w-full rounded" />
            <div className="mt-1 text-xs font-semibold text-slate-900">{tp.label}</div>
            <div className="text-[11px] text-slate-500">{tp.about}</div>
          </button>
        ))}
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        <Field label="Place">
          <Input value={v.place_name} maxLength={40} onChange={(e) => setV({ ...v, place_name: e.target.value })} placeholder="Kasol" />
        </Field>
        <Field label="Home">
          <Select value={v.home} onChange={(e) => setV({ ...v, home: e.target.value as Dream['home'] })}>
            <option value="cafe">My own café</option>
            <option value="house">A house</option>
            <option value="apartment">An apartment</option>
          </Select>
        </Field>
        <Field label={v.home === 'cafe' ? "Your café's name" : 'Name on the gate (optional)'}>
          <Input value={v.name} maxLength={30} onChange={(e) => setV({ ...v, name: e.target.value })} placeholder={v.home === 'cafe' ? 'Maggi Point' : ''} />
        </Field>
        <Field label="You">
          <Select value={v.me} onChange={(e) => setV({ ...v, me: e.target.value as Dream['me'] })}>
            <option value="man">A man</option>
            <option value="woman">A woman</option>
          </Select>
        </Field>
        {v.template === 'custom' && (
          <Field label="Around you">
            <Select value={v.scenery} onChange={(e) => setV({ ...v, scenery: e.target.value as Dream['scenery'] })}>
              <option value="hills">Hills</option>
              <option value="sea">The sea</option>
              <option value="town">A small town</option>
              <option value="city">A city</option>
            </Select>
          </Field>
        )}
        <fieldset className="text-xs text-slate-700">
          <legend className="mb-1 font-medium text-slate-900">Who lives with you</legend>
          {(['partner', 'kids', 'parents'] as const).map((w) => (
            <label key={w} className="mr-3 inline-flex items-center gap-1">
              <input type="checkbox" checked={v.with.includes(w)} onChange={() => toggle(w)} />
              {w === 'partner' ? 'Partner' : w === 'kids' ? 'Children' : 'Parents'}
            </label>
          ))}
        </fieldset>
      </div>
      <Field label="In your words (goes into the story)">
        <Input value={v.text} maxLength={400} onChange={(e) => setV({ ...v, text: e.target.value })} placeholder="Maggi and chai for trekkers, music on Fridays." />
      </Field>
      <div className="mt-3 flex gap-2">
        <Btn
          primary
          busy={busy}
          onClick={async () => {
            setBusy(true);
            try {
              onSaved(await sendJSON<PlanPage>('POST', '/fplan/dream', { dream: v }));
              onToast('Your dream is saved');
              onClose();
            } catch (e) {
              onToast(String((e as Error).message || e));
            } finally {
              setBusy(false);
            }
          }}
        >
          Save my dream
        </Btn>
        <Btn onClick={onClose}>Cancel</Btn>
      </div>
    </div>
  );
};

// ------------------------------------------------------------------ the freedom game (hisabh Plus): the future you, ageing month by month
interface Level {
  index: number;
  name: string;
  shows: string;
  fill: number;
  next: string | null;
  next_at: number | null;
}
interface Game {
  dream: Dream;
  chosen: boolean;
  progress: number;
  shown_progress: number;
  level: Level;
  savings_rate: number | null;
  step: { kind: string; text: string } | null;
  facts: { dream: string } & Record<string, unknown>;
  narration: string;
  narrated_by: 'ai' | 'ours';
  timeline: { month: string; free_at: number; change: number }[];
  target: number;
  life: number;
  free_at: number | null;
  free_years: number;
  ahead: number | null;
  age: number;
  hearts: { total: number; left: number; year: number };
  per: number;
  days_per: number | null;
  months: { month: string; saved: number | null; planned: number | null; months: number | null }[];
  levels: { name: string; got: boolean; life: string }[];
  life_at: { name: string; year: number; age: number }[];
  history: Record<string, number>;
  needs: string[];
  story: Story | null;
}

const ageText = (a: number) => {
  const y = Math.floor(a);
  const m = Math.round((a - y) * 12);
  return m === 12 ? `${y + 1}` : m ? `${y} years ${m} month${m === 1 ? '' : 's'}` : `${y}`;
};
const span = (months: number) => {
  const m = Math.abs(months);
  if (m < 0.25) return 'a few days';
  if (m < 1) return `${Math.round(m * 4.35)} week${Math.round(m * 4.35) === 1 ? '' : 's'}`;
  if (m >= 12) return `${(m / 12).toFixed(1).replace(/\.0$/, '')} years`;
  const r = Math.round(m);
  return `${r} month${r === 1 ? '' : 's'}`;
};
const STAGES = ['A glimpse', 'The foundation', 'Taking shape', 'Family arrives', 'Full freedom'];

const LevelLadder: React.FC<{ g: Game }> = ({ g }) => (
  <div className="mt-4">
    <ol className="flex gap-1" aria-label="Stages of your dream">
      {STAGES.map((name, i) => (
        <li key={name} className="flex-1">
          <div className="h-1.5 overflow-hidden rounded-full bg-slate-200">
            <div
              className="h-full rounded-full bg-indigo-500"
              style={{ width: `${i < g.level.index ? 100 : i === g.level.index ? Math.round(g.level.fill * 100) : 0}%` }}
            />
          </div>
          <div className={`mt-1 text-[11px] ${i === g.level.index ? 'font-semibold text-slate-900' : 'text-slate-500'}`}>{name}</div>
        </li>
      ))}
    </ol>
    <p className="mt-2 text-xs text-slate-700">
      <strong>{Math.round(g.progress * 100)}%</strong> of your FIRE number
      {g.savings_rate !== null ? <>, saving <strong>{g.savings_rate}%</strong> of what came in last month</> : null}
      {g.level.next ? `. ${g.level.next} at ${g.level.next_at}%.` : '. You made it.'}
    </p>
    {g.step && (
      <p className="mt-2 rounded-md bg-emerald-50 px-3 py-2 text-xs text-emerald-950">
        <strong>Your step for next month:</strong> {g.step.text.replace(/^Next month, /, '')} The scene stepped back a little this month; this
        brings it back.
      </p>
    )}
  </div>
);

const Narration: React.FC<{ g: Game; onToast: (m: string) => void }> = ({ g, onToast }) => {
  const [text, setText] = useState(g.narration);
  const [by, setBy] = useState(g.narrated_by);
  const [busy, setBusy] = useState(false);
  return (
    <div className="mt-3 rounded-lg bg-slate-50 p-3">
      <p className="text-sm italic leading-relaxed text-slate-800">{text}</p>
      <div className="mt-2 flex items-center justify-between gap-2 text-[12px] text-slate-500">
        <span>{by === 'ai' ? 'Written by the AI on this laptop, from your numbers.' : 'From your numbers.'}</span>
        {by !== 'ai' && (
          <Btn
            busy={busy}
            onClick={async () => {
              setBusy(true);
              try {
                const r = await sendJSON<{ text: string; by: 'ai' | 'ours'; note?: string }>('POST', '/fplan/story/narrate');
                setText(r.text);
                setBy(r.by);
                if (r.note) onToast(r.note);
              } catch (e) {
                onToast(String((e as Error).message || e));
              } finally {
                setBusy(false);
              }
            }}
          >
            Write it with the local AI
          </Btn>
        )}
      </div>
    </div>
  );
};

const GameCard: React.FC<{ g: Game; isMobile: boolean; onToast: (m: string) => void; onSaved: (d: PlanPage) => void }> = ({
  g,
  isMobile,
  onToast,
  onSaved,
}) => {
  const [allLevels, setAllLevels] = useState(false);
  const [editDream, setEditDream] = useState(false);
  const [seen, setSeen] = useState<number | null>(null); // a month picked in the strip
  const shown = g.months.filter((m) => m.saved !== null).slice(-6).reverse();
  const got = g.levels.filter((l) => l.got);
  const next = g.levels.find((l) => !l.got);
  const last = g.timeline.length > 1 ? g.timeline[g.timeline.length - 2] : null;
  const picked = seen !== null ? g.timeline[seen] : null;
  const age = picked ? picked.free_at : g.free_at;
  return (
    <Card>
      <CardHead
        title="Freedom game"
        sub="The life you want, and how old you'll be when you get there. Every month moves that age."
        right={<span className="rounded-full bg-indigo-600 px-2 py-0.5 text-[11px] font-semibold text-white">Plus · free in beta</span>}
      />
      {g.needs.length > 0 && (
        <p className="mt-3 rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-900">
          Add {g.needs.join(' and ')} in the plan below to play: the game needs them to work out when you'll be free.
        </p>
      )}
      <div className={`mt-3 grid gap-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-[1.3fr_1fr]'}`}>
        <div>
          {age !== null ? (
            <DreamScene dream={g.dream} age={age} stage={g.level.index} fill={g.level.fill} className="w-full rounded-xl" />
          ) : (
            <div className="flex aspect-[400/260] items-center justify-center rounded-xl bg-slate-100 p-6 text-center text-sm text-slate-600">
              At this pace you won't get here before {g.life}. Every month that saves more than the plan brings it back.
            </div>
          )}
          <div className="mt-1 flex items-center justify-between text-[12px] text-slate-500">
            <span>
              {picked ? `After ${monthLabel(picked.month)}` : 'Today'}: {g.facts.dream}
              {age !== null ? `, you at ${ageText(age)}` : ''}.
            </span>
            <button type="button" className="font-medium text-indigo-700 hover:underline" onClick={() => setEditDream(!editDream)}>
              {g.chosen ? 'Change your dream' : 'Pick your dream'}
            </button>
          </div>
          {!g.chosen && !editDream && (
            <p className="mt-2 rounded-md bg-indigo-50 px-3 py-2 text-xs text-indigo-950">
              This is an example dream. <button type="button" className="font-semibold underline" onClick={() => setEditDream(true)}>Pick yours</button>: at home
              with your parents, settled abroad, a café in the hills, or your own words.
            </p>
          )}
          {editDream && <DreamEditor dream={g.dream} onSaved={onSaved} onToast={onToast} onClose={() => setEditDream(false)} />}
          <LevelLadder g={g} />
          <Narration key={g.narration} g={g} onToast={onToast} />
        </div>
        <div>
          {g.free_at !== null && (
            <>
              <div className="text-[12px] text-slate-500">You get this life at</div>
              <div className="font-mono text-2xl font-bold text-slate-900">{ageText(g.free_at)}</div>
              <p className="mt-0.5 text-sm text-slate-700">
                {g.ahead !== null &&
                  (g.ahead >= 0 ? `${span(g.ahead * 12)} before your target of ${g.target}. ` : `${span(-g.ahead * 12)} after your target of ${g.target}. `)}
                Then <strong>{g.free_years.toFixed(1).replace(/\.0$/, '')} years</strong> of it.
              </p>
              {last && Math.abs(g.free_at - last.free_at) * 12 >= 0.1 && (
                <p className={`mt-2 text-sm font-semibold ${g.free_at > last.free_at ? 'text-rose-700' : 'text-emerald-700'}`}>
                  {g.free_at > last.free_at
                    ? `This month aged you ${span((g.free_at - last.free_at) * 12)}.`
                    : `This month made you ${span((last.free_at - g.free_at) * 12)} younger.`}
                </p>
              )}
            </>
          )}
          {g.days_per !== null && g.days_per > 0 && (
            <p className="mt-3 rounded-lg bg-slate-900 px-3 py-2 text-sm text-white">
              Every {L(g.per)} you don't spend gets you there <strong>{Math.round(g.days_per)} days</strong> sooner.
            </p>
          )}
          {g.timeline.length > 1 && (
            <div className="mt-4">
              <div className="text-xs font-semibold text-slate-900">You, month by month</div>
              <div className="mt-1.5 flex gap-1.5 overflow-x-auto pb-1">
                {g.timeline.slice(-8).map((t) => {
                  const i = g.timeline.indexOf(t);
                  return (
                    <button
                      key={t.month}
                      type="button"
                      onClick={() => setSeen(seen === i ? null : i)}
                      className={`shrink-0 rounded-lg p-0.5 text-center ${seen === i ? 'ring-2 ring-indigo-500' : ''}`}
                      title={`${monthLabel(t.month)}: you'd get there at ${ageText(t.free_at)}`}
                    >
                      <FutureFace dream={g.dream} age={t.free_at} className="h-12 w-12 rounded-md" />
                      <div className="text-[11px] text-slate-500">{monthLabel(t.month).split(' ')[0]}</div>
                      <div className={`text-[11px] font-semibold ${t.change > 0.1 ? 'text-rose-700' : t.change < -0.1 ? 'text-emerald-700' : 'text-slate-600'}`}>
                        {Math.floor(t.free_at)}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
          <div className="mt-3 text-xs text-slate-600">
            {g.hearts.left.toFixed(1).replace(/\.0$/, '')} of {g.hearts.total} hearts left in {g.hearts.year} (one heart = a month).
          </div>
        </div>
      </div>
      <div className={`mt-5 grid gap-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-2'}`}>
        <div>
          <div className="text-xs font-semibold text-slate-900">What each month did</div>
          {shown.length === 0 ? (
            <p className="mt-1 text-xs text-slate-500">Months appear here as your statements come in.</p>
          ) : (
            <ul className="mt-1.5 divide-y divide-slate-100">
              {shown.map((m) => {
                const diff = (m.saved ?? 0) - (m.planned ?? 0);
                const cost = m.months;
                const none = cost === null || Math.abs(cost) < 0.1;
                return (
                  <li key={m.month} className="flex items-baseline justify-between gap-3 py-1.5 text-xs">
                    <span className="text-slate-700">
                      <strong className="text-slate-900">{monthLabel(m.month)}</strong>: saved {L(m.saved ?? 0)},{' '}
                      {Math.abs(diff) < 500 ? 'as planned' : `${L(Math.abs(diff))} ${diff > 0 ? 'more' : 'less'} than the plan`}
                    </span>
                    <span className={`shrink-0 font-semibold ${none ? 'text-slate-500' : cost! > 0 ? 'text-rose-700' : 'text-emerald-700'}`}>
                      {none ? 'no change' : cost! > 0 ? `aged you ${span(cost!)}` : `${span(cost!)} younger`}
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
        <div>
          <div className="text-xs font-semibold text-slate-900">
            Levels: {got.length} of {g.levels.length}
          </div>
          {next && (
            <p className="mt-1 text-xs text-slate-700">
              Next: <strong>{next.name}</strong>. {next.life}
            </p>
          )}
          <ul className="mt-1.5 flex flex-wrap gap-1.5">
            {(allLevels ? g.levels : g.levels.slice(0, 6)).map((l) => (
              <li
                key={l.name}
                title={l.life}
                className={`rounded-full px-2 py-0.5 text-[12px] ${l.got ? 'bg-emerald-100 text-emerald-900' : 'bg-slate-100 text-slate-500'}`}
              >
                {l.got ? '✓ ' : ''}
                {l.name}
              </li>
            ))}
          </ul>
          {g.levels.length > 6 && (
            <button type="button" className="mt-1 text-[12px] font-medium text-indigo-700 hover:underline" onClick={() => setAllLevels(!allLevels)}>
              {allLevels ? 'Show fewer' : `Show all ${g.levels.length}`}
            </button>
          )}
          {g.life_at.length > 0 && (
            <ul className="mt-3 space-y-1 text-xs text-slate-700">
              {g.life_at.map((x) => (
                <li key={x.name + x.year}>
                  On the way, at {x.age}: {x.name}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      {g.story && <StoryStrip s={g.story} dream={g.dream} stage={g.level.index} fill={g.level.fill} onToast={onToast} />}
    </Card>
  );
};

// ------------------------------------------------------------------ the path: plan vs heading vs you today
const PathChart: React.FC<{ d: PlanPage }> = ({ d }) => {
  const [hover, setHover] = useState<number | null>(null);
  const planRows = d.plan.rows.filter((r) => r.phase !== 'retired' || r.age <= d.inputs.life_age);
  const headRows = d.heading.rows;
  const W = 640;
  const H = 240;
  const left = 58;
  const right = 12;
  const top = 14;
  const bottom = 26;
  const ages = [...planRows.map((r) => r.age), ...headRows.map((r) => r.age)];
  const a0 = Math.min(...ages);
  const a1 = Math.max(...ages);
  const max =
    Math.max(d.plan.fire_number, d.heading.fire_number, ...planRows.map((r) => r.total), ...headRows.map((r) => r.total)) * 1.08;
  const x = (age: number) => left + ((age - a0) / Math.max(1, a1 - a0)) * (W - left - right);
  const y = (v: number) => top + ((max - Math.max(0, v)) / max) * (H - top - bottom);
  const path = (rows: Row[]) => rows.map((r, i) => `${i ? 'L' : 'M'} ${x(r.age).toFixed(1)} ${y(r.total).toFixed(1)}`).join(' ');
  const nowAge = d.heading.age;
  const retireX = x(d.inputs.retire_age);
  const ticks = [0, max / 4, max / 2, (3 * max) / 4];
  const hr = hover !== null ? headRows[hover] : null;
  const pr = hr
    ? planRows.reduce((best, r) => (Math.abs(r.age - hr.age) < Math.abs(best.age - hr.age) ? r : best), planRows[0])
    : null;
  return (
    <div className="relative">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full"
        style={{ height: 'auto', aspectRatio: `${W} / ${H}` }}
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const box = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
          const age = a0 + ((((e.clientX - box.left) / box.width) * W - left) / (W - left - right)) * (a1 - a0);
          let best = 0;
          headRows.forEach((r, i) => {
            if (Math.abs(r.age - age) < Math.abs(headRows[best].age - age)) best = i;
          });
          setHover(best);
        }}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line x1={left} x2={W - right} y1={y(t)} y2={y(t)} stroke="#E2E8F0" strokeDasharray={t ? '3 3' : undefined} />
            <text x={left - 6} y={y(t) + 3} textAnchor="end" className="fill-slate-400 font-mono text-[11px]">
              {t ? L(t) : '₹0'}
            </text>
          </g>
        ))}
        <line x1={retireX} x2={retireX} y1={top} y2={H - bottom} stroke="#94A3B8" strokeDasharray="4 4" />
        <text x={retireX + 4} y={top + 10} className="fill-slate-500 text-[11px]">
          retire at {d.inputs.retire_age}
        </text>
        <line
          x1={left}
          x2={W - right}
          y1={y(d.heading.fire_number)}
          y2={y(d.heading.fire_number)}
          stroke="#059669"
          strokeDasharray="6 4"
        />
        <text x={W - right - 2} y={y(d.heading.fire_number) - 4} textAnchor="end" className="fill-emerald-700 text-[11px]">
          FIRE number {L(d.heading.fire_number)}
        </text>
        <path d={path(planRows)} fill="none" stroke="#94A3B8" strokeWidth={2} />
        <path d={path(headRows)} fill="none" stroke="#4F46E5" strokeWidth={2} />
        <circle cx={x(nowAge)} cy={y(d.net_worth)} r={5} fill="#4F46E5" stroke="#fff" strokeWidth={2} />
        {[...Array(Math.floor((a1 - a0) / 10) + 1)].map((_, i) => {
          const age = Math.ceil(a0 / 10) * 10 + i * 10;
          return age <= a1 ? (
            <text key={age} x={x(age)} y={H - 8} textAnchor="middle" className="fill-slate-400 text-[11px]">
              age {age}
            </text>
          ) : null;
        })}
        {hr && <line x1={x(hr.age)} x2={x(hr.age)} y1={top} y2={H - bottom} stroke="#CBD5E1" />}
      </svg>
      {hr && (
        <div className="pointer-events-none absolute left-1/2 top-0 z-10 -translate-x-1/2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-[12px] shadow-lg">
          <div className="font-semibold text-slate-900">
            {hr.year} · age {Math.floor(hr.age)}
          </div>
          <div className="flex justify-between gap-4">
            <span className="text-slate-600">Where you're heading</span>
            <span className="font-mono tabular-nums">{formatINR(hr.total)}</span>
          </div>
          {pr && (
            <div className="flex justify-between gap-4">
              <span className="text-slate-600">The plan</span>
              <span className="font-mono tabular-nums">{formatINR(pr.total)}</span>
            </div>
          )}
          {hr.goals.length > 0 && (
            <div className="mt-1 text-slate-500">Pays: {hr.goals.map((g) => `${g.name} ${L(g.amount)}`).join(', ')}</div>
          )}
        </div>
      )}
      <div className="mt-2 flex flex-wrap gap-4 text-[12px] text-slate-600">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-indigo-600" /> Where you're heading (from today's money, same SIPs)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-slate-400" /> The plan as made
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-indigo-600" /> You today
        </span>
      </div>
    </div>
  );
};

// ------------------------------------------------------------------ the editor
const num = (v: string) => (v.trim() === '' ? 0 : Number(v.replace(/,/g, '')) || 0);

const NumIn: React.FC<{ value: number; onChange: (v: number) => void; percent?: boolean; label?: string }> = ({
  value,
  onChange,
  percent,
  label,
}) => {
  const [text, setText] = useState(percent ? String(+(value * 100).toFixed(2)) : String(Math.round(value)));
  return (
    <Input
      aria-label={label}
      inputMode="decimal"
      value={text}
      onChange={(e) => {
        setText(e.target.value);
        onChange(percent ? num(e.target.value) / 100 : num(e.target.value));
      }}
    />
  );
};

const Editor: React.FC<{
  d: PlanPage;
  isMobile: boolean;
  onSaved: (x: PlanPage) => void;
  onClose: () => void;
  onToast: (m: string) => void;
}> = ({ d, isMobile, onSaved, onClose, onToast }) => {
  const [p, setP] = useState<Inputs>(() => JSON.parse(JSON.stringify(d.inputs)));
  const [restart, setRestart] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const set = (fn: (x: Inputs) => void) =>
    setP((old) => {
      const x = JSON.parse(JSON.stringify(old)) as Inputs;
      fn(x);
      return x;
    });
  const grid = isMobile ? 'grid-cols-1' : 'grid-cols-3';
  return (
    <Card>
      <CardHead
        title="Edit your plan"
        sub="Every number the plan uses. Percentages are a year."
        right={<Btn onClick={onClose}>Close</Btn>}
      />
      <div className="mt-4 space-y-6 text-xs">
        <section>
          <h3 className="mb-2 font-semibold text-slate-900">You</h3>
          <div className={`grid gap-3 ${grid}`}>
            <Field label="Date of birth">
              <Input type="date" value={p.dob} onChange={(e) => set((x) => void (x.dob = e.target.value))} />
            </Field>
            <Field label="Retire at age">
              <NumIn value={p.retire_age} onChange={(v) => set((x) => void (x.retire_age = v))} />
            </Field>
            <Field label="Plan until age">
              <NumIn value={p.life_age} onChange={(v) => set((x) => void (x.life_age = v))} />
            </Field>
            <Field label="Take-home pay a month (₹)">
              <NumIn value={p.income.monthly} onChange={(v) => set((x) => void (x.income.monthly = v))} />
            </Field>
            <Field label="Pay rise a year (%)">
              <NumIn percent value={p.income.growth} onChange={(v) => set((x) => void (x.income.growth = v))} />
            </Field>
            <Field label="Bonus a year (₹)">
              <NumIn value={p.income.bonus_yearly} onChange={(v) => set((x) => void (x.income.bonus_yearly = v))} />
            </Field>
          </div>
        </section>

        <section>
          <h3 className="mb-2 font-semibold text-slate-900">Monthly expenses</h3>
          <div className="space-y-2">
            {p.expenses.map((e, i) => (
              <div key={i} className="grid grid-cols-[1fr_8rem_6rem_2rem] items-center gap-2">
                <Input
                  aria-label="Expense"
                  value={e.name}
                  onChange={(v) => set((x) => void (x.expenses[i].name = v.target.value))}
                />
                <NumIn label="₹ a month" value={e.monthly} onChange={(v) => set((x) => void (x.expenses[i].monthly = v))} />
                <NumIn
                  label="Inflation %"
                  percent
                  value={e.inflation}
                  onChange={(v) => set((x) => void (x.expenses[i].inflation = v))}
                />
                <button
                  type="button"
                  aria-label="Remove"
                  className="text-slate-400 hover:text-rose-600"
                  onClick={() => set((x) => void x.expenses.splice(i, 1))}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
            <p className="text-[12px] text-slate-500">Name · ₹ a month · inflation % a year</p>
            <Btn onClick={() => set((x) => void x.expenses.push({ name: '', monthly: 0, inflation: 0.06 }))}>
              <Plus size={12} /> Add expense
            </Btn>
          </div>
        </section>

        <section>
          <h3 className="mb-2 font-semibold text-slate-900">Investments</h3>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[34rem] text-left">
              <thead className="text-[12px] text-slate-500">
                <tr>
                  <th className="py-1 font-medium">Kind</th>
                  <th className="py-1 font-medium">SIP a month (₹)</th>
                  <th className="py-1 font-medium">SIP rise a year (%)</th>
                  <th className="py-1 font-medium">Expected return (%)</th>
                  <th className="py-1 font-medium">Held outside the app (₹)</th>
                </tr>
              </thead>
              <tbody>
                {CLASS_ORDER.map((k) => (
                  <tr key={k}>
                    <td className="py-1 pr-2 font-medium text-slate-800">{d.classes[k]}</td>
                    <td className="py-1 pr-2">
                      {k !== 'cash' && (
                        <NumIn label="SIP" value={p.classes[k].sip} onChange={(v) => set((x) => void (x.classes[k].sip = v))} />
                      )}
                    </td>
                    <td className="py-1 pr-2">
                      {k !== 'cash' && (
                        <NumIn
                          label="Step-up"
                          percent
                          value={p.classes[k].step_up}
                          onChange={(v) => set((x) => void (x.classes[k].step_up = v))}
                        />
                      )}
                    </td>
                    <td className="py-1 pr-2">
                      <NumIn
                        label="Return"
                        percent
                        value={p.classes[k].return}
                        onChange={(v) => set((x) => void (x.classes[k].return = v))}
                      />
                    </td>
                    <td className="py-1">
                      <NumIn label="Outside" value={p.outside[k] ?? 0} onChange={(v) => set((x) => void (x.outside[k] = v))} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-1 text-[12px] text-slate-500">
            What you hold comes from your accounts. Add here what isn't in the app: EPF, ESOPs, physical gold.
          </p>
        </section>

        <section>
          <h3 className="mb-2 font-semibold text-slate-900">Goals</h3>
          <div className="space-y-2">
            {p.goals.map((g, i) => (
              <div
                key={i}
                className={`grid items-center gap-2 ${isMobile ? 'grid-cols-2' : 'grid-cols-[1fr_6rem_8rem_6rem_6rem_2rem]'}`}
              >
                <Input aria-label="Goal" value={g.name} onChange={(v) => set((x) => void (x.goals[i].name = v.target.value))} />
                <NumIn label="Year" value={g.year} onChange={(v) => set((x) => void (x.goals[i].year = v))} />
                <NumIn label="Cost today ₹" value={g.cost} onChange={(v) => set((x) => void (x.goals[i].cost = v))} />
                <NumIn
                  label="Inflation %"
                  percent
                  value={g.inflation}
                  onChange={(v) => set((x) => void (x.goals[i].inflation = v))}
                />
                <Select
                  aria-label="How often"
                  value={String(g.every || 0)}
                  onChange={(v) => set((x) => void (x.goals[i].every = Number(v.target.value)))}
                >
                  <option value="0">Once</option>
                  <option value="1">Every year</option>
                  <option value="2">Every 2 years</option>
                  <option value="3">Every 3 years</option>
                  <option value="5">Every 5 years</option>
                </Select>
                <button
                  type="button"
                  aria-label="Remove"
                  className="text-slate-400 hover:text-rose-600"
                  onClick={() => set((x) => void x.goals.splice(i, 1))}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
            <p className="text-[12px] text-slate-500">Name · year · cost in today's rupees · inflation % · how often</p>
            <Btn
              onClick={() =>
                set(
                  (x) => void x.goals.push({ name: '', year: new Date().getFullYear() + 5, cost: 0, inflation: 0.06, every: 0 }),
                )
              }
            >
              <Plus size={12} /> Add goal
            </Btn>
          </div>
        </section>

        <section>
          <h3 className="mb-2 font-semibold text-slate-900">After you retire, safety and insurance</h3>
          <div className={`grid gap-3 ${grid}`}>
            <Field label="Return after retiring (%)">
              <NumIn percent value={p.post.return} onChange={(v) => set((x) => void (x.post.return = v))} />
            </Field>
            <Field label="Inflation after retiring (%)">
              <NumIn percent value={p.post.inflation} onChange={(v) => set((x) => void (x.post.inflation = v))} />
            </Field>
            <Field label="Extra on top of expenses (%)" hint="For the unexpected, as advisers add.">
              <NumIn percent value={p.post.margin} onChange={(v) => set((x) => void (x.post.margin = v))} />
            </Field>
            <Field label="Life cover (₹)">
              <NumIn value={p.insurance.life_cover} onChange={(v) => set((x) => void (x.insurance.life_cover = v))} />
            </Field>
            <Field label="Health cover (₹)">
              <NumIn value={p.insurance.health_cover} onChange={(v) => set((x) => void (x.insurance.health_cover = v))} />
            </Field>
            <Field label="Emergency fund (months of expenses)">
              <NumIn value={p.emergency_months} onChange={(v) => set((x) => void (x.emergency_months = v))} />
            </Field>
          </div>
        </section>

        <section>
          <h3 className="mb-2 font-semibold text-slate-900">Which kind each account counts as</h3>
          <div className={`grid gap-2 ${isMobile ? 'grid-cols-1' : 'grid-cols-2'}`}>
            {d.actual.accounts.map((a) => (
              <label key={a.id} className="flex items-center justify-between gap-2">
                <span className="truncate text-slate-700">
                  {a.name} <span className="text-slate-400">{L(a.value)}</span>
                </span>
                <Select
                  className="max-w-[12rem]"
                  value={p.accounts[String(a.id)] ?? ''}
                  onChange={(e) =>
                    set((x) => {
                      if (e.target.value) x.accounts[String(a.id)] = e.target.value;
                      else delete x.accounts[String(a.id)];
                    })
                  }
                >
                  <option value="">Guess ({a.class ? d.classes[a.class as ClassKey] : 'not counted'})</option>
                  {CLASS_ORDER.map((k) => (
                    <option key={k} value={k}>
                      {d.classes[k]}
                    </option>
                  ))}
                  <option value="none">Don't count</option>
                </Select>
              </label>
            ))}
          </div>
        </section>

        <label className="flex items-start gap-2">
          <input type="checkbox" className="mt-0.5" checked={restart} onChange={(e) => setRestart(e.target.checked)} />
          <span>
            Measure from today: what you hold now becomes the plan's starting point. Leave it off to keep measuring from{' '}
            {new Date(d.start).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}.
          </span>
        </label>
        {problem && <p className="rounded-xl bg-rose-50 px-3 py-2 text-rose-700">{problem}</p>}
        <div className="flex gap-2">
          <Btn
            primary
            busy={busy}
            onClick={async () => {
              setProblem('');
              setBusy(true);
              try {
                onSaved(await sendJSON<PlanPage>('POST', '/fplan', { plan: p, restart }));
                onToast('Plan saved.');
                onClose();
              } catch (e) {
                setProblem(e instanceof Error ? e.message : 'That did not work.');
              } finally {
                setBusy(false);
              }
            }}
          >
            Save plan
          </Btn>
          <Btn onClick={onClose}>Cancel</Btn>
        </div>
      </div>
    </Card>
  );
};

// ------------------------------------------------------------------ the page
const ImportButton: React.FC<{
  onDone: (d: PlanPage) => void;
  onToast: (m: string) => void;
  primary?: boolean;
  label?: string;
}> = ({ onDone, onToast, primary, label = "Import adviser's Excel" }) => {
  const ref = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  return (
    <>
      <input
        ref={ref}
        type="file"
        accept=".xlsx,.xlsm"
        className="hidden"
        onChange={async (e) => {
          const f = e.target.files?.[0];
          e.target.value = '';
          if (!f) return;
          setBusy(true);
          try {
            onDone(await sendFile<PlanPage>('/fplan/import', f));
            onToast('Plan read from the Excel. Check the numbers under Edit plan.');
          } catch (x) {
            onToast(x instanceof Error ? x.message : 'Could not read that file.');
          } finally {
            setBusy(false);
          }
        }}
      />
      <Btn primary={primary} busy={busy} onClick={() => ref.current?.click()}>
        <FileSpreadsheet size={13} /> {label}
      </Btn>
    </>
  );
};

export const FinancialPlan: React.FC<{ isMobile: boolean; onToast: (m: string) => void; below?: React.ReactNode }> = ({
  isMobile,
  onToast,
  below,
}) => {
  const [fresh, setFresh] = useState<PlanPage | null>(null);
  const { data: loaded, error } = useLoad<PlanPage>(() => getJSON('/fplan'), []);
  const d = fresh ?? loaded;
  const [editing, setEditing] = useState(false);
  const [showYears, setShowYears] = useState(false);
  const [busy, setBusy] = useState(false);

  const invest = useMemo(() => d?.months ?? [], [d]);
  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;

  if (d.empty) {
    return (
      <div className="space-y-6">
        <Card>
          <CardHead
            title="Your financial plan"
            sub="Retirement (FIRE), goals, investments and insurance, year by year, with a progress score that moves with every import."
          />
          <div className="mt-4 space-y-3 text-xs text-slate-700">
            <p>
              Start from your adviser's planning Excel, or from what the app already knows about your money. You can change every
              number after.
            </p>
            <div className="flex flex-wrap gap-2">
              <ImportButton primary onDone={setFresh} onToast={onToast} />
              <Btn
                busy={busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    setFresh(await sendJSON<PlanPage>('POST', '/fplan/from-app'));
                    setEditing(true);
                  } catch (x) {
                    onToast(x instanceof Error ? x.message : 'That did not work.');
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                Start from my numbers
              </Btn>
            </div>
            <Note>The Excel is read on this laptop and not kept; only the plan's numbers are saved.</Note>
          </div>
        </Card>
        {below}
      </div>
    );
  }

  const ahead = d.net_worth - d.plan_today;
  const h = d.heading;
  const onTrack = h.at_retire >= h.fire_number;
  const lastMonths = invest.slice(-6);
  const retireRow = h.rows.find((r) => r.phase === 'work' && Math.round(r.age) >= d.inputs.retire_age) ?? h.rows[h.retire_in];
  const stats = isMobile ? 'grid-cols-2' : 'grid-cols-4';

  return (
    <div className="space-y-6">
      {editing && <Editor d={d} isMobile={isMobile} onSaved={setFresh} onClose={() => setEditing(false)} onToast={onToast} />}

      <div className={`grid gap-3 ${stats}`}>
        <Card className="col-span-2 sm:col-span-1">
          <div className="text-[12px] text-slate-500">Net worth today</div>
          <div className="mt-1 font-mono text-xl font-bold tabular-nums">{L(d.net_worth)}</div>
          <div className={`mt-1 text-[12px] ${ahead >= 0 ? 'text-emerald-700' : 'text-rose-600'}`}>
            {ahead >= 0 ? 'Ahead of plan by ' : 'Behind plan by '}
            {L(Math.abs(ahead))} ({pct(d.plan_today ? d.net_worth / d.plan_today : 1)} of {L(d.plan_today)})
          </div>
        </Card>
        <Card>
          <div className="text-[12px] text-slate-500">FIRE number at {d.inputs.retire_age}</div>
          <div className="mt-1 font-mono text-xl font-bold tabular-nums">{L(h.fire_number)}</div>
          <div className="text-[12px] text-slate-500">
            {h.retire_in} years to go · 25× today's spend {L(h.fire_simple)}
          </div>
        </Card>
        <Card>
          <div className="text-[12px] text-slate-500">You're heading for</div>
          <div className={`mt-1 font-mono text-xl font-bold tabular-nums ${onTrack ? 'text-emerald-700' : 'text-rose-600'}`}>
            {L(h.at_retire)}
          </div>
          <div className="text-[12px] text-slate-500">
            {onTrack
              ? `${pct(h.at_retire / h.fire_number)} of the FIRE number`
              : `Short by ${L(h.gap)}: +${L(h.extra_sip)} SIP a month`}
          </div>
        </Card>
        <Card>
          <div className="text-[12px] text-slate-500">Free to stop working at</div>
          <div className="mt-1 font-mono text-xl font-bold">
            {h.fi_age ? `age ${Math.floor(h.fi_age)}` : 'not before ' + d.inputs.retire_age}
          </div>
          <div className="text-[12px] text-slate-500">
            {h.runs_out_age ? `Money runs out at ${h.runs_out_age}` : `Money lasts to ${d.inputs.life_age}`}
          </div>
        </Card>
      </div>

      {d.game && <GameCard g={d.game} isMobile={isMobile} onToast={onToast} onSaved={setFresh} />}

      <ScoreCard d={d} isMobile={isMobile} />

      <Card>
        <CardHead
          title="Plan vs where you're heading"
          sub={`Plan made ${new Date(d.start).toLocaleDateString('en-IN', { month: 'short', year: 'numeric' })}${d.inputs.source ? ` · ${d.inputs.source}` : ''}`}
          right={
            <>
              <ImportButton onDone={setFresh} onToast={onToast} label="Import Excel" />
              <Btn primary onClick={() => setEditing(true)}>
                Edit plan
              </Btn>
            </>
          }
        />
        <div className="mt-4">
          <PathChart d={d} />
        </div>
        {h.short_year && (
          <div className="mt-3">
            <Note tone="amber">
              In {h.short_year} the plan spends and invests more than comes in: the bank balance goes below zero. Lower a SIP or
              an expense, or add the bonus.
            </Note>
          </div>
        )}
      </Card>

      <Card>
        <CardHead title="Investing vs plan" sub={`The plan's SIPs today: ${formatINR(Math.round(d.planned_sip))} a month`} />
        <div className="mt-4">
          <BarsChart
            labels={lastMonths.map((m) => monthLabel(m.month))}
            series={[
              { name: 'Invested from your banks', color: '#4F46E5', values: lastMonths.map((m) => Math.max(0, m.invested)) },
            ]}
            line={{ name: 'Plan', values: lastMonths.map(() => Math.round(d.planned_sip)) }}
          />
        </div>
      </Card>

      <Card>
        <CardHead title="Your investments" sub={`Today vs the plan, and what each grows to by ${d.inputs.retire_age}`} />
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[36rem] text-left text-xs">
            <thead className="text-[12px] text-slate-500">
              <tr>
                <th className="py-1.5 font-medium">Kind</th>
                <th className="py-1.5 text-right font-medium">You have</th>
                <th className="py-1.5 text-right font-medium">SIP a month</th>
                <th className="py-1.5 text-right font-medium">Return</th>
                <th className="py-1.5 text-right font-medium">At {d.inputs.retire_age}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {CLASS_ORDER.map((k) => (
                <tr key={k}>
                  <td className="py-1.5 font-medium text-slate-800">{d.classes[k]}</td>
                  <td className="py-1.5 text-right font-mono tabular-nums">{L(d.actual.by_class[k] ?? 0)}</td>
                  <td className="py-1.5 text-right font-mono tabular-nums">
                    {k === 'cash' ? '—' : formatINR(d.inputs.classes[k].sip)}
                  </td>
                  <td className="py-1.5 text-right font-mono tabular-nums">{pct(d.inputs.classes[k].return, 1)}</td>
                  <td className="py-1.5 text-right font-mono tabular-nums">{L(retireRow?.by_class[k] ?? 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className={`grid gap-6 ${isMobile ? 'grid-cols-1' : 'grid-cols-2'}`}>
        <Card>
          <CardHead title="Goals" sub="Cost in that year's rupees, and the SIP that would fund each on its own" />
          {h.goals.length ? (
            <ul className="mt-3 divide-y divide-slate-100 text-xs">
              {h.goals.map((g) => (
                <li key={`${g.name}-${g.year}`} className="flex items-center justify-between gap-3 py-2">
                  <div className="min-w-0">
                    <div className="truncate font-medium text-slate-800">{g.name}</div>
                    <div className="text-[12px] text-slate-500">
                      {g.year}
                      {g.every ? `, every ${g.every === 1 ? 'year' : `${g.every} years`}` : ''} · {L(g.cost)} today
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="font-mono font-semibold tabular-nums">{L(g.inflated)}</div>
                    <div className="text-[12px] text-slate-500">{g.sip ? `${formatINR(g.sip)}/month` : 'this year'}</div>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-3 text-xs text-slate-500">No goals yet. Add them under Edit plan.</p>
          )}
        </Card>
        <Card>
          <CardHead title="Insurance" sub="Life cover your family would need if your income stopped (human life value)" />
          <div className="mt-3 space-y-2 text-xs">
            <div className="flex justify-between">
              <span className="text-slate-600">Life cover needed</span>
              <span className="font-mono font-semibold tabular-nums">{L(h.life_cover.need)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-600">Life cover you have</span>
              <span className="font-mono tabular-nums">{L(h.life_cover.have)}</span>
            </div>
            <Meter pct={h.life_cover.need ? h.life_cover.have / h.life_cover.need : 1} level={h.life_cover.gap ? 'warn' : 'ok'} />
            <div className="flex justify-between pt-2">
              <span className="text-slate-600">Health cover</span>
              <span className="font-mono tabular-nums">{L(d.inputs.insurance.health_cover)}</span>
            </div>
            {h.life_cover.gap > 0 && (
              <p className="text-[12px] text-amber-700">A term plan of about {L(h.life_cover.gap)} more would close the gap.</p>
            )}
          </div>
        </Card>
      </div>

      {d.years.length > 0 && (
        <Card>
          <CardHead
            title="Year on year"
            sub="From your statements: what came in, went out, was saved and invested, and net worth at year end"
          />
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[40rem] text-left text-xs">
              <thead className="text-[12px] text-slate-500">
                <tr>
                  <th className="py-1.5 font-medium">Year</th>
                  <th className="py-1.5 text-right font-medium">Income</th>
                  <th className="py-1.5 text-right font-medium">Spent</th>
                  <th className="py-1.5 text-right font-medium">Saved</th>
                  <th className="py-1.5 text-right font-medium">Invested</th>
                  <th className="py-1.5 text-right font-medium">Net worth</th>
                  <th className="py-1.5 text-right font-medium">Growth</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {d.years.map((y) => (
                  <tr key={y.year}>
                    <td className="py-1.5 font-medium text-slate-800">
                      {y.year}
                      {y.to.slice(5) !== '12-31' ? ' (so far)' : ''}
                    </td>
                    <td className="py-1.5 text-right font-mono tabular-nums">{L(y.income)}</td>
                    <td className="py-1.5 text-right font-mono tabular-nums">{L(y.expenses)}</td>
                    <td className="py-1.5 text-right font-mono tabular-nums">
                      {L(y.saved)} <span className="text-slate-400">{pct(y.rate)}</span>
                    </td>
                    <td className="py-1.5 text-right font-mono tabular-nums">{L(y.invested)}</td>
                    <td className="py-1.5 text-right font-mono tabular-nums">{L(y.net_worth)}</td>
                    <td
                      className={`py-1.5 text-right font-mono tabular-nums ${(y.growth ?? 0) >= 0 ? 'text-emerald-700' : 'text-rose-600'}`}
                    >
                      {pct(y.growth)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <Card>
        <button
          type="button"
          className="flex w-full items-center justify-between text-left"
          onClick={() => setShowYears((v) => !v)}
        >
          <span>
            <span className="font-display text-base font-semibold text-slate-900">The plan, year by year</span>
            <span className="mt-0.5 block text-xs text-slate-500">
              Income, expenses, investing, goals paid, and the corpus, to age {d.inputs.life_age}
            </span>
          </span>
          {showYears ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>
        {showYears && (
          <div className="mt-3 max-h-[28rem] overflow-auto">
            <table className="w-full min-w-[40rem] text-left text-xs">
              <thead className="sticky top-0 bg-white text-[12px] text-slate-500">
                <tr>
                  <th className="py-1.5 font-medium">Year</th>
                  <th className="py-1.5 font-medium">Age</th>
                  <th className="py-1.5 text-right font-medium">Income</th>
                  <th className="py-1.5 text-right font-medium">Expenses</th>
                  <th className="py-1.5 text-right font-medium">Invested</th>
                  <th className="py-1.5 font-medium">Goals paid</th>
                  <th className="py-1.5 text-right font-medium">Corpus</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {h.rows.slice(1).map((r) => (
                  <tr key={r.year} className={r.phase === 'retired' ? 'bg-slate-50/60' : ''}>
                    <td className="py-1 font-mono">{r.year}</td>
                    <td className="py-1 font-mono">{Math.floor(r.age)}</td>
                    <td className="py-1 text-right font-mono tabular-nums">{r.income ? L(r.income) : '—'}</td>
                    <td className="py-1 text-right font-mono tabular-nums">{L(r.expenses)}</td>
                    <td className="py-1 text-right font-mono tabular-nums">{r.invest ? L(r.invest) : '—'}</td>
                    <td className="py-1 text-[12px] text-slate-600">
                      {r.goals.map((g) => `${g.name} ${L(g.amount)}`).join(', ')}
                    </td>
                    <td className={`py-1 text-right font-mono tabular-nums ${r.total < 0 ? 'text-rose-600' : ''}`}>
                      {L(r.total)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {below}
    </div>
  );
};
