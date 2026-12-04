// Small shared pieces in the redesign's look: cards, buttons, tabs, fields, meters.
import React from 'react';
import { motion } from 'motion/react';
import { Loader2 } from 'lucide-react';
import { formatINR } from '../utils/format';

/** Paise from the Python app to rupees on screen. */
export const rs = (paise: number | null | undefined) => (paise ?? 0) / 100;
export const inr = (paise: number | null | undefined, decimals = 0) => formatINR(rs(paise), { decimals });

export const monthLabel = (ym: string, long = false) => {
  const [y, m] = ym.split('-').map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString('en-IN', { month: long ? 'long' : 'short', year: long ? 'numeric' : '2-digit' });
};
export const dayLabel = (iso: string | null | undefined) =>
  iso ? new Date(iso + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '';

export const Card: React.FC<{ children: React.ReactNode; className?: string; pad?: boolean }> = ({
  children,
  className = '',
  pad = true,
}) => (
  <section className={`min-w-0 rounded-2xl border border-slate-200 bg-white ${pad ? 'p-4 sm:p-5 md:p-6' : ''} ${className}`}>
    {children}
  </section>
);

export const CardHead: React.FC<{ title: React.ReactNode; sub?: React.ReactNode; right?: React.ReactNode }> = ({
  title,
  sub,
  right,
}) => (
  <div className="flex flex-wrap items-start justify-between gap-3">
    <div className="min-w-0">
      <h2 className="font-display text-base font-semibold text-slate-900">{title}</h2>
      {sub && <p className="mt-0.5 text-xs text-slate-500">{sub}</p>}
    </div>
    {right && <div className="flex shrink-0 flex-wrap items-center gap-2">{right}</div>}
  </div>
);

export const Btn: React.FC<{
  onClick?: () => void;
  primary?: boolean;
  danger?: boolean;
  dark?: boolean;
  busy?: boolean;
  disabled?: boolean;
  small?: boolean;
  type?: 'button' | 'submit';
  children: React.ReactNode;
  title?: string;
}> = ({ onClick, primary, danger, dark, busy, disabled, small, type = 'button', children, title }) => (
  <button
    type={type}
    title={title}
    onClick={onClick}
    disabled={busy || disabled}
    className={`inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-xl font-semibold transition-[background-color,border-color,color,transform] duration-150 active:scale-[0.97] disabled:opacity-60 ${
      small ? 'px-3 py-1.5 text-[12px]' : 'px-4 py-2 text-xs'
    } ${
      primary
        ? 'bg-indigo-600 text-white hover:bg-indigo-700'
        : dark
          ? 'bg-slate-900 text-white hover:bg-slate-800'
          : danger
            ? 'border border-rose-200 bg-white text-rose-600 hover:bg-rose-50'
            : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
    }`}
  >
    {busy && <Loader2 size={13} className="animate-spin" />}
    {children}
  </button>
);

export function SubTabs<T extends string>({
  tabs,
  value,
  onChange,
  id,
}: {
  tabs: { id: NoInfer<T>; label: React.ReactNode }[];
  value: T;
  onChange: (t: NoInfer<T>) => void;
  id: string;
}) {
  return (
    <div className="flex max-w-full items-center overflow-x-auto no-scrollbar">
      <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => onChange(t.id)}
            className={`relative shrink-0 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
              value === t.id ? 'text-white' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            {value === t.id && (
              <motion.span
                layoutId={`${id}-pill`}
                transition={{ type: 'spring', stiffness: 450, damping: 34 }}
                className="absolute inset-0 rounded-lg bg-slate-900"
              />
            )}
            <span className="relative z-10">{t.label}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

export const Spinner = () => (
  <div className="flex items-center justify-center py-12 text-slate-400">
    <Loader2 size={18} className="animate-spin" />
  </div>
);

export const ErrorNote: React.FC<{ text: string }> = ({ text }) => (
  <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">Could not load this: {text}</div>
);

export const Note: React.FC<{ children: React.ReactNode; tone?: 'amber' | 'indigo' | 'emerald' }> = ({
  children,
  tone = 'amber',
}) => {
  const t = {
    amber: 'border-amber-200 bg-amber-50/70 text-amber-900',
    indigo: 'border-indigo-200 bg-indigo-50/60 text-indigo-900',
    emerald: 'border-emerald-200 bg-emerald-50/60 text-emerald-900',
  }[tone];
  return <div className={`rounded-xl border px-4 py-2.5 text-xs ${t}`}>{children}</div>;
};

export const Empty: React.FC<{ title: string; children?: React.ReactNode }> = ({ title, children }) => (
  <div className="py-10 text-center">
    <p className="text-sm font-medium text-slate-700">{title}</p>
    {children && <div className="mx-auto mt-1 max-w-md text-xs text-slate-500">{children}</div>}
  </div>
);

export const Stat: React.FC<{ label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: string }> = ({
  label,
  value,
  sub,
  tone = 'text-slate-900',
}) => (
  <div className="min-w-0 rounded-2xl border border-slate-200 bg-white p-4">
    <div className="truncate text-[12px] font-medium text-slate-500">{label}</div>
    <div className={`mt-1 truncate font-mono text-lg font-bold tabular-nums ${tone}`}>{value}</div>
    {sub && <div className="mt-0.5 truncate text-[12px] text-slate-500">{sub}</div>}
  </div>
);

export const Meter: React.FC<{ pct: number; level?: 'ok' | 'warn' | 'over' }> = ({ pct, level }) => {
  const l = level ?? (pct >= 1 ? 'over' : pct >= 0.8 ? 'warn' : 'ok');
  const c = { ok: 'bg-emerald-500', warn: 'bg-amber-500', over: 'bg-rose-500' }[l];
  return (
    <div className="h-2 overflow-hidden rounded-full bg-slate-100">
      <motion.div
        initial={{ width: 0 }}
        animate={{ width: `${Math.min(100, Math.max(0, pct * 100))}%` }}
        transition={{ duration: 0.5, ease: [0.23, 1, 0.32, 1] }}
        className={`h-full rounded-full ${c}`}
      />
    </div>
  );
};

const fieldCls =
  'w-full min-w-0 rounded-xl border border-slate-200 bg-white px-3 py-2 text-base text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none md:text-xs';

export const Field: React.FC<{ label: string; hint?: string; children: React.ReactNode; className?: string }> = ({
  label,
  hint,
  children,
  className = '',
}) => (
  <label className={`block min-w-0 ${className}`}>
    <span className="mb-1.5 block text-xs font-medium text-slate-700">{label}</span>
    {children}
    {hint && <span className="mt-1 block text-[12px] text-slate-500">{hint}</span>}
  </label>
);

export const Input: React.FC<React.InputHTMLAttributes<HTMLInputElement>> = (p) => (
  <input {...p} className={`${fieldCls} ${p.className ?? ''}`} />
);

export const Select: React.FC<React.SelectHTMLAttributes<HTMLSelectElement>> = (p) => (
  <select {...p} className={`${fieldCls} ${p.className ?? ''}`} />
);

export const Textarea: React.FC<React.TextareaHTMLAttributes<HTMLTextAreaElement>> = (p) => (
  <textarea {...p} className={`${fieldCls} ${p.className ?? ''}`} />
);

export const Amount: React.FC<{ paise: number; signed?: boolean; className?: string; decimals?: number }> = ({
  paise,
  signed,
  className = '',
  decimals = 0,
}) => (
  <span
    className={`font-mono font-semibold tabular-nums ${signed ? (paise > 0 ? 'text-emerald-700' : 'text-slate-900') : ''} ${className}`}
  >
    {signed && paise > 0 ? '+' : ''}
    {formatINR(rs(paise), { decimals })}
  </span>
);

/** Labelled bars for a few months: positive stacks up, negative down, with a hover tooltip. */
export const BarsChart: React.FC<{
  labels: string[];
  series: { name: string; color: string; values: number[] }[]; // rupees
  line?: { name: string; values: number[] };
  height?: number;
}> = ({ labels, series, line, height = 200 }) => {
  const [hover, setHover] = React.useState<number | null>(null);
  const W = 600;
  const H = height;
  const left = 54;
  const top = 12;
  const bottom = 24;
  const n = Math.max(labels.length, 1);
  const pos = labels.map((_, i) => series.reduce((s, x) => s + Math.max(0, x.values[i] ?? 0), 0));
  const neg = labels.map((_, i) => series.reduce((s, x) => s + Math.min(0, x.values[i] ?? 0), 0));
  const lineVals = line?.values ?? [];
  const max = Math.max(1, ...pos, ...lineVals) * 1.15;
  const min = Math.min(0, ...neg, ...lineVals) * 1.15;
  const y = (v: number) => top + ((max - v) / (max - min)) * (H - top - bottom);
  const slot = (W - left - 8) / n;
  const bw = Math.min(36, slot * 0.62);
  const compact = new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 });
  const ticks = [max / 1.15, max / 2.3, 0, ...(min < 0 ? [min / 1.15] : [])];
  const step = Math.ceil(n / 8);
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" style={{ height: H }}>
        {ticks.map((t, i) => (
          <g key={i}>
            <line x1={left} x2={W - 6} y1={y(t)} y2={y(t)} stroke="#E2E8F0" strokeDasharray={t === 0 ? undefined : '3 3'} />
            <text x={left - 6} y={y(t) + 3} textAnchor="end" className="fill-slate-400 font-mono text-[11px]">
              {t === 0 ? '₹0' : `₹${compact.format(t)}`}
            </text>
          </g>
        ))}
        {labels.map((lab, i) => {
          const cx = left + slot * i + slot / 2;
          let up = 0;
          let down = 0;
          return (
            <g key={i} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onClick={() => setHover(i)}>
              <rect x={cx - slot / 2} y={top} width={slot} height={H - top - bottom} fill={hover === i ? '#F1F5F9' : 'transparent'} />
              {series.map((s) => {
                const v = s.values[i] ?? 0;
                if (!v) return null;
                const from = v > 0 ? up : down;
                const to = from + v;
                if (v > 0) up = to;
                else down = to;
                const y1 = y(Math.max(from, to));
                const h = Math.max(1, Math.abs(y(from) - y(to)));
                return (
                  <motion.rect
                    key={s.name}
                    initial={{ scaleY: 0 }}
                    animate={{ scaleY: 1 }}
                    transition={{ duration: 0.45, ease: [0.23, 1, 0.32, 1], delay: Math.min(i * 0.02, 0.3) }}
                    style={{ transformOrigin: `${cx}px ${y(0)}px` }}
                    x={cx - bw / 2}
                    y={y1}
                    width={bw}
                    height={h}
                    rx={3}
                    fill={s.color}
                    stroke="#fff"
                    strokeWidth={1}
                  />
                );
              })}
              {i % step === 0 && (
                <text x={cx} y={H - 6} textAnchor="middle" className="fill-slate-400 text-[11px]">
                  {lab}
                </text>
              )}
            </g>
          );
        })}
        {line && lineVals.length > 1 && (
          <path
            d={lineVals.map((v, i) => `${i ? 'L' : 'M'} ${left + slot * i + slot / 2} ${y(v)}`).join(' ')}
            fill="none"
            stroke="#0F172A"
            strokeWidth={2}
            strokeLinejoin="round"
          />
        )}
      </svg>
      {hover !== null && (
        <div className="pointer-events-none absolute left-1/2 top-0 z-10 -translate-x-1/2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-[12px] shadow-lg">
          <div className="font-semibold text-slate-900">{labels[hover]}</div>
          {series.map((s) => (
            <div key={s.name} className="flex items-center justify-between gap-4">
              <span className="inline-flex items-center gap-1.5 text-slate-600">
                <span className="h-2 w-2 rounded-sm" style={{ background: s.color }} />
                {s.name}
              </span>
              <span className="font-mono tabular-nums">{formatINR(s.values[hover] ?? 0)}</span>
            </div>
          ))}
          {line && (
            <div className="flex items-center justify-between gap-4 border-t border-slate-100 pt-1">
              <span className="text-slate-600">{line.name}</span>
              <span className="font-mono font-semibold tabular-nums">{formatINR(line.values[hover] ?? 0)}</span>
            </div>
          )}
        </div>
      )}
      <div className="mt-2 flex flex-wrap gap-3 text-[12px] text-slate-600">
        {series.map((s) => (
          <span key={s.name} className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: s.color }} />
            {s.name}
          </span>
        ))}
        {line && (
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-3 bg-slate-900" />
            {line.name}
          </span>
        )}
      </div>
    </div>
  );
};

export const PALETTE = ['#4F46E5', '#D97706', '#DB2777', '#0284C7', '#EA580C', '#0D9488', '#7C3AED', '#65A30D', '#64748B'];
