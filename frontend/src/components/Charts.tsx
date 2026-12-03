import React, { useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { formatINR, formatINRCompact } from '../utils/format';
import { CategoryIcon } from './CategoryIcon';
import { InvestmentMonthlyPoint } from '../types/finance';

export interface AllocationSlice {
  id: string;
  label: string;
  amount: number;
  color: string;
  percent: number;
}

const EASE_SETTLE: [number, number, number, number] = [0.16, 1, 0.3, 1];

export const CashflowBreakdownBar: React.FC<{
  income: number;
  slices: AllocationSlice[];
  isMobile?: boolean;
  onSelectCategory?: (label: string) => void;
}> = ({ income, slices, isMobile = false, onSelectCategory }) => {
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const activeSlice = slices.find((s) => s.id === hoveredId) ?? null;

  return (
    <div className="space-y-4">
      {/* Interactive Floating Readout when inspecting a slice */}
      <div className="relative">
        <AnimatePresence>
          {activeSlice && (
            <motion.div
              key={activeSlice.id}
              initial={{ opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 4 }}
              transition={{ duration: 0.14, ease: EASE_SETTLE }}
              className="mb-2 flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50/90 px-3 py-1.5 text-xs"
            >
              <span className="inline-flex items-center gap-2 font-medium text-slate-700">
                <span
                  className="h-2 w-2 rounded-full"
                  style={{ backgroundColor: activeSlice.color }}
                />
                {activeSlice.label}
              </span>
              <span className="font-mono font-semibold text-slate-900 tabular-nums">
                {formatINR(activeSlice.amount)} ({activeSlice.percent}%)
              </span>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Continuous stacked distribution bar with smooth left-to-right growth */}
        <div className="flex h-3.5 w-full overflow-hidden rounded-full bg-slate-100 p-0.5 ring-1 ring-slate-200/80">
          {slices.map((slice, idx) => {
            const widthPct = Math.max((slice.amount / income) * 100, 1.5);
            const isDimmed = hoveredId !== null && hoveredId !== slice.id;
            return (
              <motion.button
                key={`${slice.id}-${income}`}
                type="button"
                initial={{ scaleX: 0 }}
                animate={{ scaleX: 1, opacity: isDimmed ? 0.35 : 1 }}
                transition={{
                  scaleX: { duration: 0.45, delay: idx * 0.03, ease: EASE_SETTLE },
                  opacity: { duration: 0.15 },
                }}
                style={{
                  width: `${widthPct}%`,
                  backgroundColor: slice.color,
                  transformOrigin: 'left center',
                }}
                onMouseEnter={() => setHoveredId(slice.id)}
                onMouseLeave={() => setHoveredId(null)}
                onClick={() => onSelectCategory?.(slice.label)}
                title={`${slice.label}: ${formatINR(slice.amount)} (${slice.percent}%)`}
                className={`h-full focus:outline-none ${
                  idx === 0 ? 'rounded-l-full' : ''
                } ${idx === slices.length - 1 ? 'rounded-r-full' : ''}`}
              />
            );
          })}
        </div>
      </div>

      {/* Clean aligned breakdown items */}
      <div
        className={`grid gap-2.5 ${
          isMobile ? 'grid-cols-2' : 'grid-cols-2 md:grid-cols-4 gap-x-4 gap-y-3'
        }`}
      >
        {slices.map((slice, idx) => {
          const isHighlighted = hoveredId === slice.id;
          return (
            <motion.button
              key={slice.id}
              type="button"
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.24, delay: idx * 0.025, ease: EASE_SETTLE }}
              whileTap={{ scale: 0.98 }}
              onMouseEnter={() => setHoveredId(slice.id)}
              onMouseLeave={() => setHoveredId(null)}
              onClick={() => onSelectCategory?.(slice.label)}
              className={`group flex min-w-0 items-start gap-2 rounded-xl border p-2 text-left transition-colors ${
                isHighlighted
                  ? 'border-slate-200 bg-slate-50 shadow-2xs'
                  : 'border-transparent hover:bg-slate-50'
              }`}
            >
              <CategoryIcon category={slice.label} size={13} className="mt-0.5 shrink-0" />
              <div className="min-w-0 flex-1 overflow-hidden">
                <div className="flex items-center gap-1.5 min-w-0">
                  <span
                    className="inline-block h-2 w-2 shrink-0 rounded-full"
                    style={{ backgroundColor: slice.color }}
                  />
                  <span className="truncate text-[11px] font-medium text-slate-600 group-hover:text-slate-900">
                    {slice.label}
                  </span>
                </div>
                <div className="mt-0.5 flex flex-wrap items-baseline gap-x-1.5">
                  <span className="font-mono text-xs font-semibold text-slate-900 tabular-nums sm:text-[13px]">
                    {formatINR(slice.amount)}
                  </span>
                  <span className="text-[10px] text-slate-400 tabular-nums">
                    {slice.percent}%
                  </span>
                </div>
              </div>
            </motion.button>
          );
        })}
      </div>
    </div>
  );
};

export interface TrendMonthPoint {
  month: string;
  income: number;
  spent: number;
  invested: number;
}

export const MonthlyTrendChart: React.FC<{
  data: TrendMonthPoint[];
}> = ({ data }) => {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const [showTable, setShowTable] = useState(false);

  const maxRaw = Math.max(
    ...data.flatMap((d) => [d.income, d.spent, d.invested]),
    50000
  );
  const yMax = Math.ceil((maxRaw * 1.2) / 50000) * 50000;
  const ticks = [0, yMax * 0.25, yMax * 0.5, yMax * 0.75, yMax];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-4 text-xs text-slate-600">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-indigo-600" />
            Money in
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-amber-500" />
            Spent
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-teal-600" />
            Invested
          </span>
        </div>
        <button
          type="button"
          onClick={() => setShowTable((prev) => !prev)}
          className="text-xs font-medium text-indigo-600 hover:text-indigo-700 whitespace-nowrap"
        >
          {showTable ? 'View chart' : 'See the numbers'}
        </button>
      </div>

      <AnimatePresence mode="wait">
        {showTable ? (
          <motion.div
            key="table"
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.16, ease: EASE_SETTLE }}
            className="overflow-x-auto rounded-lg border border-slate-200"
          >
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-500">
                <tr>
                  <th className="px-3 py-2 font-medium">Month</th>
                  <th className="px-3 py-2 text-right font-medium">Money in</th>
                  <th className="px-3 py-2 text-right font-medium">Spent</th>
                  <th className="px-3 py-2 text-right font-medium">Invested</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.map((row) => (
                  <tr key={row.month} className="hover:bg-slate-50/70">
                    <td className="px-3 py-2 font-medium text-slate-800">{row.month}</td>
                    <td className="px-3 py-2 text-right font-mono text-emerald-700 tabular-nums">
                      {formatINR(row.income)}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-slate-800 tabular-nums">
                      {formatINR(row.spent)}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-indigo-700 tabular-nums">
                      {formatINR(row.invested)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </motion.div>
        ) : (
          <motion.div
            key="chart"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.16 }}
            className="relative"
          >
            <svg
              viewBox="0 0 540 210"
              className="h-52 w-full overflow-visible"
              role="img"
              aria-label="Monthly income, spending, and investment comparison"
            >
              {ticks.map((t) => {
                const y = 175 - (t / yMax) * 150;
                return (
                  <g key={t}>
                    <line
                      x1="54"
                      x2="525"
                      y1={y}
                      y2={y}
                      stroke="#E2E8F0"
                      strokeDasharray={t === 0 ? undefined : '3 3'}
                      strokeWidth="1"
                    />
                    <text
                      x="46"
                      y={y + 4}
                      textAnchor="end"
                      className="fill-slate-400 font-mono text-[10px] tabular-nums"
                    >
                      {t === 0 ? '₹0' : formatINRCompact(t)}
                    </text>
                  </g>
                );
              })}

              {data.map((d, idx) => {
                const slotWidth = 460 / data.length;
                const centerX = 62 + idx * slotWidth + slotWidth / 2;
                const barW = Math.min(20, slotWidth * 0.22);
                const gap = 4;

                const hIn = (d.income / yMax) * 150;
                const hSp = (d.spent / yMax) * 150;
                const hIv = (d.invested / yMax) * 150;
                const isHover = hoveredIdx === idx;

                return (
                  <g
                    key={d.month}
                    onMouseEnter={() => setHoveredIdx(idx)}
                    onMouseLeave={() => setHoveredIdx(null)}
                    className="cursor-pointer"
                  >
                    {isHover && (
                      <motion.rect
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        x={centerX - slotWidth * 0.42}
                        y={16}
                        width={slotWidth * 0.84}
                        height={162}
                        rx={8}
                        fill="#F1F5F9"
                      />
                    )}
                    <motion.rect
                      initial={{ scaleY: 0 }}
                      animate={{ scaleY: 1 }}
                      transition={{ duration: 0.42, delay: idx * 0.06, ease: EASE_SETTLE }}
                      style={{ transformOrigin: `${centerX}px 175px` }}
                      x={centerX - barW * 1.5 - gap}
                      y={175 - hIn}
                      width={barW}
                      height={Math.max(hIn, 2)}
                      rx={3}
                      fill="#4F46E5"
                    />
                    <motion.rect
                      initial={{ scaleY: 0 }}
                      animate={{ scaleY: 1 }}
                      transition={{ duration: 0.42, delay: idx * 0.06 + 0.04, ease: EASE_SETTLE }}
                      style={{ transformOrigin: `${centerX}px 175px` }}
                      x={centerX - barW * 0.5}
                      y={175 - hSp}
                      width={barW}
                      height={Math.max(hSp, 2)}
                      rx={3}
                      fill="#F59E0B"
                    />
                    <motion.rect
                      initial={{ scaleY: 0 }}
                      animate={{ scaleY: 1 }}
                      transition={{ duration: 0.42, delay: idx * 0.06 + 0.08, ease: EASE_SETTLE }}
                      style={{ transformOrigin: `${centerX}px 175px` }}
                      x={centerX + barW * 0.5 + gap}
                      y={175 - hIv}
                      width={barW}
                      height={Math.max(hIv, 2)}
                      rx={3}
                      fill="#0D9488"
                    />
                    <text
                      x={centerX}
                      y={195}
                      textAnchor="middle"
                      className={`text-[11px] font-medium ${
                        isHover ? 'fill-slate-900' : 'fill-slate-500'
                      }`}
                    >
                      {d.month}
                    </text>
                  </g>
                );
              })}
            </svg>

            <AnimatePresence>
              {hoveredIdx !== null && data[hoveredIdx] && (
                <motion.div
                  initial={{ opacity: 0, y: 4, scale: 0.97 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: 4, scale: 0.97 }}
                  transition={{ duration: 0.14, ease: EASE_SETTLE }}
                  className="pointer-events-none absolute right-2 top-1 rounded-lg border border-slate-200 bg-white/95 px-3 py-2 text-xs shadow-sm backdrop-blur-sm"
                >
                  <div className="font-semibold text-slate-900">{data[hoveredIdx].month}</div>
                  <div className="mt-1 space-y-0.5 font-mono tabular-nums">
                    <div className="text-indigo-600">In: {formatINR(data[hoveredIdx].income)}</div>
                    <div className="text-amber-600">Spent: {formatINR(data[hoveredIdx].spent)}</div>
                    <div className="text-teal-700">Inv: {formatINR(data[hoveredIdx].invested)}</div>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
};

export const AccountLedgerChart: React.FC<{
  points: { label: string; balance: number }[];
  accentColor?: string;
}> = ({ points, accentColor = '#4F46E5' }) => {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const maxVal = Math.max(...points.map((p) => p.balance), 10000);
  const yMax = Math.ceil((maxVal * 1.18) / 50000) * 50000;
  const ticks = [0, yMax * 0.5, yMax];

  const coords = points.map((pt, i) => {
    const x = 52 + (i / Math.max(points.length - 1, 1)) * 428;
    const y = 132 - (pt.balance / yMax) * 112;
    return { ...pt, x, y };
  });

  const linePath = coords
    .map((c, idx) => `${idx === 0 ? 'M' : 'L'} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`)
    .join(' ');
  const areaPath = `${linePath} L ${coords[coords.length - 1].x.toFixed(1)} 132 L ${coords[0].x.toFixed(1)} 132 Z`;

  return (
    <div className="relative">
      <svg viewBox="0 0 500 154" className="h-36 w-full overflow-visible">
        <defs>
          <linearGradient id="acctAreaGrad" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor={accentColor} stopOpacity="0.18" />
            <stop offset="100%" stopColor={accentColor} stopOpacity="0.01" />
          </linearGradient>
        </defs>

        {ticks.map((t) => {
          const y = 132 - (t / yMax) * 112;
          return (
            <g key={t}>
              <line
                x1="50"
                x2="485"
                y1={y}
                y2={y}
                stroke="#E2E8F0"
                strokeDasharray={t === 0 ? undefined : '3 3'}
              />
              <text
                x="44"
                y={y + 3}
                textAnchor="end"
                className="fill-slate-400 font-mono text-[10px] tabular-nums"
              >
                {t === 0 ? '₹0' : formatINRCompact(t)}
              </text>
            </g>
          );
        })}

        <motion.path
          key={`area-${accentColor}-${points.length}`}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 0.45 }}
          d={areaPath}
          fill="url(#acctAreaGrad)"
        />
        <motion.path
          key={`line-${accentColor}-${points.length}`}
          initial={{ pathLength: 0 }}
          animate={{ pathLength: 1 }}
          transition={{ duration: 0.65, ease: EASE_SETTLE }}
          d={linePath}
          fill="none"
          stroke={accentColor}
          strokeWidth="2.2"
          strokeLinejoin="round"
          strokeLinecap="round"
        />

        {coords.map((c, idx) => (
          <g
            key={idx}
            onMouseEnter={() => setHoverIdx(idx)}
            onMouseLeave={() => setHoverIdx(null)}
            className="cursor-pointer"
          >
            <circle cx={c.x} cy={c.y} r="10" fill="transparent" />
            <motion.circle
              cx={c.x}
              cy={c.y}
              initial={{ scale: 0 }}
              animate={{ scale: 1 }}
              transition={{ delay: Math.min(0.25 + idx * 0.03, 0.7), duration: 0.2 }}
              r={hoverIdx === idx ? 4.5 : 2.5}
              fill="#FFFFFF"
              stroke={accentColor}
              strokeWidth="2"
            />
            {(idx === 0 || idx === Math.floor(coords.length / 2) || idx === coords.length - 1) && (
              <text
                x={c.x}
                y={149}
                textAnchor={idx === 0 ? 'start' : idx === coords.length - 1 ? 'end' : 'middle'}
                className="fill-slate-400 text-[10px]"
              >
                {c.label}
              </text>
            )}
          </g>
        ))}
      </svg>

      <AnimatePresence>
        {hoverIdx !== null && coords[hoverIdx] && (
          <motion.div
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 4 }}
            transition={{ duration: 0.14 }}
            className="pointer-events-none absolute right-2 top-0 rounded-lg border border-slate-200 bg-white/95 px-2.5 py-1.5 text-xs shadow-sm"
          >
            <span className="text-slate-500">{coords[hoverIdx].label}: </span>
            <span className="font-mono font-semibold text-slate-900 tabular-nums">
              {formatINR(coords[hoverIdx].balance)}
            </span>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
};

export const InvestmentsFlowChart: React.FC<{
  data: InvestmentMonthlyPoint[];
  activePlatformId: string | 'all';
}> = ({ data, activePlatformId }) => {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  const getTotals = (d: InvestmentMonthlyPoint) => {
    if (activePlatformId === 'ind-indian-stocks') {
      return { segments: [{ color: '#4F46E5', val: d.indianStocksIn, label: 'Indian stocks' }], putIn: d.indianStocksIn };
    }
    if (activePlatformId === 'ind-mutual-funds') {
      return { segments: [{ color: '#D97706', val: d.mutualFundsIn, label: 'Mutual funds' }], putIn: d.mutualFundsIn };
    }
    if (activePlatformId === 'ind-us-stocks') {
      return { segments: [{ color: '#DB2777', val: d.usStocksIn, label: 'US stocks' }], putIn: d.usStocksIn };
    }
    if (activePlatformId === 'coindcx') {
      return { segments: [{ color: '#0284C7', val: d.coindcxIn, label: 'CoinDCX' }], putIn: d.coindcxIn };
    }
    return {
      segments: [
        { color: '#4F46E5', val: d.indianStocksIn, label: 'Indian stocks' },
        { color: '#D97706', val: d.mutualFundsIn, label: 'Mutual funds' },
        { color: '#DB2777', val: d.usStocksIn, label: 'US stocks' },
        { color: '#0284C7', val: d.coindcxIn, label: 'CoinDCX' },
      ],
      putIn: d.indianStocksIn + d.mutualFundsIn + d.usStocksIn + d.coindcxIn,
    };
  };

  const posMax = 150000;
  const negMax = -50000;
  const baselineY = 148;
  const posScale = 128 / posMax;
  const negScale = 44 / Math.abs(negMax);

  const yTicks = [150000, 100000, 50000, 0, -50000];

  const netPoints = data.map((d, idx) => {
    const slotW = 610 / data.length;
    const x = 56 + idx * slotW + slotW / 2;
    const totals = getTotals(d);
    const netVal = activePlatformId === 'all' ? d.net : totals.putIn;
    const y = baselineY - netVal * posScale;
    return { x, y, netVal, putIn: totals.putIn, takenOut: d.takenOut, month: d.month };
  });

  const netPath = netPoints
    .map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
    .join(' ');

  return (
    <div className="relative space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5 font-medium text-slate-800">
            <span className="h-2.5 w-2.5 rounded-full border-2 border-slate-700 bg-white" />
            Net
          </span>
          {(activePlatformId === 'all' || activePlatformId === 'ind-indian-stocks') && (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-indigo-600" /> Indian stocks
            </span>
          )}
          {(activePlatformId === 'all' || activePlatformId === 'ind-mutual-funds') && (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-amber-600" /> Mutual funds
            </span>
          )}
          {(activePlatformId === 'all' || activePlatformId === 'ind-us-stocks') && (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-pink-600" /> US stocks
            </span>
          )}
          {(activePlatformId === 'all' || activePlatformId === 'coindcx') && (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-sky-600" /> CoinDCX
            </span>
          )}
        </div>
        <span className="text-[11px] text-slate-400">
          Above line = put in · Below = taken out
        </span>
      </div>

      <div className="overflow-x-auto thin-scrollbar">
        <svg viewBox="0 0 680 218" className="h-56 min-w-[540px] w-full">
          {yTicks.map((t) => {
            const y =
              t >= 0 ? baselineY - t * posScale : baselineY + Math.abs(t) * negScale;
            return (
              <g key={t}>
                <line
                  x1="50"
                  x2="668"
                  y1={y}
                  y2={y}
                  stroke={t === 0 ? '#94A3B8' : '#E2E8F0'}
                  strokeDasharray={t === 0 ? undefined : '3 3'}
                />
                <text
                  x="44"
                  y={y + 3}
                  textAnchor="end"
                  className="fill-slate-400 font-mono text-[10px] tabular-nums"
                >
                  {t === 0 ? '₹0' : formatINRCompact(t)}
                </text>
              </g>
            );
          })}

          {data.map((d, idx) => {
            const slotW = 610 / data.length;
            const centerX = 56 + idx * slotW + slotW / 2;
            const barW = Math.min(14, slotW * 0.62);
            const { segments } = getTotals(d);

            let currentTopY = baselineY;
            const stackedRects = segments.map((seg) => {
              const h = seg.val * posScale;
              currentTopY -= h;
              return { ...seg, y: currentTopY, h };
            });

            const outH = activePlatformId === 'all' ? Math.abs(d.takenOut) * negScale : 0;
            const showLabel = idx % 4 === 0 || idx === data.length - 1;

            return (
              <g
                key={d.month}
                onMouseEnter={() => setHoverIdx(idx)}
                onMouseLeave={() => setHoverIdx(null)}
                className="cursor-pointer"
              >
                {hoverIdx === idx && (
                  <rect
                    x={centerX - slotW / 2}
                    y={14}
                    width={slotW}
                    height={182}
                    rx={4}
                    fill="#F1F5F9"
                  />
                )}
                {stackedRects.map((r) => (
                  <motion.rect
                    key={`${r.label}-${activePlatformId}`}
                    initial={{ scaleY: 0 }}
                    animate={{ scaleY: 1 }}
                    transition={{ duration: 0.35, delay: idx * 0.014, ease: EASE_SETTLE }}
                    style={{ transformOrigin: `${centerX}px ${baselineY}px` }}
                    x={centerX - barW / 2}
                    y={r.y}
                    width={barW}
                    height={Math.max(r.h - 1, 0)}
                    rx={1.5}
                    fill={r.color}
                    opacity={hoverIdx !== null && hoverIdx !== idx ? 0.55 : 0.95}
                  />
                ))}
                {outH > 0 && (
                  <motion.rect
                    initial={{ scaleY: 0 }}
                    animate={{ scaleY: 1 }}
                    transition={{ duration: 0.35, delay: idx * 0.014, ease: EASE_SETTLE }}
                    style={{ transformOrigin: `${centerX}px ${baselineY}px` }}
                    x={centerX - barW / 2}
                    y={baselineY + 1}
                    width={barW}
                    height={outH}
                    rx={1.5}
                    fill="#F43F5E"
                    opacity={0.45}
                  />
                )}
                {showLabel && (
                  <text
                    x={centerX}
                    y={210}
                    textAnchor="middle"
                    className="fill-slate-500 text-[10px]"
                  >
                    {d.month}
                  </text>
                )}
              </g>
            );
          })}

          {/* Net line overlay with smooth pathLength trace */}
          <motion.path
            key={`net-line-${activePlatformId}`}
            initial={{ pathLength: 0 }}
            animate={{ pathLength: 1 }}
            transition={{ duration: 0.7, ease: EASE_SETTLE }}
            d={netPath}
            fill="none"
            stroke="#0F172A"
            strokeWidth="1.75"
            strokeLinejoin="round"
          />
          {netPoints.map((p, idx) => (
            <circle
              key={p.month}
              cx={p.x}
              cy={p.y}
              r={hoverIdx === idx ? 4.2 : 2.4}
              fill="#FFFFFF"
              stroke="#0F172A"
              strokeWidth="1.75"
              className="pointer-events-none"
            />
          ))}
        </svg>
      </div>

      <AnimatePresence>
        {hoverIdx !== null && netPoints[hoverIdx] && (
          <motion.div
            initial={{ opacity: 0, y: 4, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 4, scale: 0.97 }}
            transition={{ duration: 0.14 }}
            className="pointer-events-none absolute right-2 top-8 rounded-lg border border-slate-200 bg-white/95 px-3 py-2 text-xs shadow-sm backdrop-blur-sm"
          >
            <div className="font-semibold text-slate-900">{netPoints[hoverIdx].month}</div>
            <div className="mt-1 space-y-0.5 font-mono tabular-nums">
              <div className="text-slate-700">Put in: {formatINR(netPoints[hoverIdx].putIn)}</div>
              {activePlatformId === 'all' && netPoints[hoverIdx].takenOut < 0 && (
                <div className="text-rose-600">
                  Taken out: {formatINR(Math.abs(netPoints[hoverIdx].takenOut))}
                </div>
              )}
              <div className="font-semibold text-indigo-700">
                Net added: {formatINR(netPoints[hoverIdx].netVal)}
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
};

export const CategoryTrendChart: React.FC<{
  data: { label: string; amount: number }[];
  color?: string;
}> = ({ data, color = '#4F46E5' }) => {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const maxVal = Math.max(...data.map((d) => d.amount), 1000);
  const yMax = Math.ceil((maxVal * 1.22) / 500) * 500;
  const ticks = [0, Math.round(yMax * 0.33), Math.round(yMax * 0.66), yMax];

  return (
    <div className="relative">
      <svg viewBox="0 0 540 190" className="h-48 w-full">
        {ticks.map((t) => {
          const y = 158 - (t / yMax) * 134;
          return (
            <g key={t}>
              <line
                x1="56"
                x2="524"
                y1={y}
                y2={y}
                stroke="#E2E8F0"
                strokeDasharray={t === 0 ? undefined : '3 3'}
              />
              <text
                x="48"
                y={y + 3}
                textAnchor="end"
                className="fill-slate-400 font-mono text-[10px] tabular-nums"
              >
                {formatINR(t)}
              </text>
            </g>
          );
        })}

        {data.map((d, idx) => {
          const slotW = 460 / data.length;
          const x = 64 + idx * slotW + slotW / 2;
          const barW = Math.min(34, slotW * 0.48);
          const h = (d.amount / yMax) * 134;
          const y = 158 - h;
          return (
            <g
              key={`${d.label}-${d.amount}`}
              onMouseEnter={() => setHoverIdx(idx)}
              onMouseLeave={() => setHoverIdx(null)}
              className="cursor-pointer"
            >
              <motion.rect
                initial={{ scaleY: 0 }}
                animate={{ scaleY: 1 }}
                transition={{ duration: 0.4, delay: idx * 0.06, ease: EASE_SETTLE }}
                style={{ transformOrigin: `${x}px 158px` }}
                x={x - barW / 2}
                y={y}
                width={barW}
                height={Math.max(h, 2)}
                rx={4}
                fill={color}
                opacity={hoverIdx === idx ? 1 : 0.85}
              />
              <motion.text
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                transition={{ delay: 0.22 + idx * 0.05 }}
                x={x}
                y={y - 6}
                textAnchor="middle"
                className="fill-slate-600 font-mono text-[10px] font-medium tabular-nums"
              >
                {d.amount > 0 ? formatINR(d.amount) : ''}
              </motion.text>
              <text
                x={x}
                y={176}
                textAnchor="middle"
                className="fill-slate-500 text-[11px]"
              >
                {d.label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
};
