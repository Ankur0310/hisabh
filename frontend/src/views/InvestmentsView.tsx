import React, { useState } from 'react';
import { ArrowLeft, ChevronRight, Layers } from 'lucide-react';
import {
  INVESTMENT_MONTHLY_DATA,
  INVESTMENT_PLATFORMS,
  SAMPLE_HOLDINGS,
} from '../data/hisabhData';
import { formatINR } from '../utils/format';
import { InvestmentsFlowChart } from '../components/Charts';

export const InvestmentsView: React.FC<{ isMobile: boolean }> = ({ isMobile }) => {
  const [selectedPlatform, setSelectedPlatform] = useState<string>('all');
  const [mobileDrill, setMobileDrill] = useState(false);

  const activePlatformObj = INVESTMENT_PLATFORMS.find((p) => p.id === selectedPlatform);
  const holdings =
    selectedPlatform === 'all'
      ? SAMPLE_HOLDINGS
      : SAMPLE_HOLDINGS.filter((h) => h.platformId === selectedPlatform);

  return (
    <div className="space-y-6">
      {/* Explanation Header */}
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="font-display text-xl font-semibold text-slate-900">Investments</h1>
          <p className="mt-0.5 text-xs text-slate-500">
            Tracks net capital invested (money put in minus money taken out), not fluctuating daily market value.
          </p>
        </div>
      </div>

      {/* 5-card KPI Strip */}
      <div className={`grid gap-3 ${isMobile ? 'grid-cols-2' : 'grid-cols-2 md:grid-cols-5'}`}>
        {[
          {
            label: 'Total invested',
            value: formatINR(1860000),
            sub: 'across 4 platforms',
            accent: 'text-slate-900',
          },
          {
            label: 'Dec 26 so far',
            value: formatINR(0),
            sub: 'put in ₹0 · taken out ₹0',
            accent: 'text-slate-900',
          },
          {
            label: 'Put in, 12 months',
            value: formatINR(960000),
            sub: 'taken out ₹47,000 · net ₹9,13,000',
            accent: 'text-indigo-700',
          },
          {
            label: 'Average month (net)',
            value: formatINR(83000),
            sub: '23 months in a row adding',
            accent: 'text-emerald-700',
          },
          {
            label: 'Profit booked, 12m',
            value: formatINR(0),
            sub: 'realized gain on sales',
            accent: 'text-slate-900',
          },
        ].map((kpi) => (
          <div
            key={kpi.label}
            className="rounded-2xl border border-slate-200 bg-white p-4"
          >
            <div className="text-[11px] font-medium text-slate-500">{kpi.label}</div>
            <div className={`mt-1.5 font-mono text-lg font-bold tabular-nums ${kpi.accent}`}>
              {kpi.value}
            </div>
            <div className="mt-1 text-[11px] text-slate-400 leading-snug">{kpi.sub}</div>
          </div>
        ))}
      </div>

      {/* Main Split: Platforms Rail + Chart/Holdings */}
      <div className={`grid gap-6 ${isMobile ? 'grid-cols-1' : 'grid-cols-1 lg:grid-cols-12'}`}>
        {(!isMobile || !mobileDrill) && (
          <div className={`space-y-2 ${isMobile ? '' : 'lg:col-span-4'}`}>
            <div className="px-1 text-xs font-semibold text-slate-700">Platforms</div>
            <div className="space-y-2">
              <button
                type="button"
                onClick={() => {
                  setSelectedPlatform('all');
                  if (isMobile) setMobileDrill(true);
                }}
                className={`flex w-full items-center justify-between rounded-2xl border p-4 text-left transition-colors ${
                  selectedPlatform === 'all' && !isMobile
                    ? 'border-indigo-600 bg-indigo-50/60'
                    : 'border-slate-200 bg-white hover:border-slate-300'
                }`}
              >
                <div>
                  <div className="text-xs font-semibold text-slate-900">All platforms</div>
                  <div className="mt-0.5 text-[11px] text-slate-500">
                    Month by month &amp; platform totals
                  </div>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <span className="font-mono text-xs font-semibold text-slate-900 tabular-nums">
                    {formatINR(1860000)}
                  </span>
                  {isMobile && <ChevronRight size={14} className="text-slate-400" />}
                </div>
              </button>

              {INVESTMENT_PLATFORMS.map((p) => {
                const isSel = selectedPlatform === p.id && !isMobile;
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => {
                      setSelectedPlatform(p.id);
                      if (isMobile) setMobileDrill(true);
                    }}
                    className={`flex w-full items-center justify-between rounded-2xl border p-4 text-left transition-colors ${
                      isSel
                        ? 'border-indigo-600 bg-indigo-50/60'
                        : 'border-slate-200 bg-white hover:border-slate-300'
                    }`}
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <span
                        className="h-3 w-3 shrink-0 rounded-sm"
                        style={{ backgroundColor: p.color }}
                      />
                      <div className="min-w-0">
                        <div className="truncate text-xs font-semibold text-slate-900">
                          {p.name}
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-500">
                          {p.holdingsCount} holdings
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span className="font-mono text-xs font-semibold text-slate-900 tabular-nums">
                        {formatINR(p.netAdded)}
                      </span>
                      {isMobile && <ChevronRight size={14} className="text-slate-400" />}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {(!isMobile || mobileDrill) && (
          <div className={`space-y-6 ${isMobile ? '' : 'lg:col-span-8'}`}>
            {isMobile && (
              <button
                type="button"
                onClick={() => setMobileDrill(false)}
                className="inline-flex items-center gap-1.5 text-xs font-medium text-indigo-600"
              >
                <ArrowLeft size={14} /> All platforms
              </button>
            )}

            {/* Chart Card */}
            <section className="rounded-2xl border border-slate-200 bg-white p-5">
              <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="font-display text-base font-semibold text-slate-900">
                  {activePlatformObj
                    ? `${activePlatformObj.name} · Month by month`
                    : 'Month by month cashflow'}
                </h2>
                <span className="text-[11px] text-slate-400">Jan 2025 – Nov 2026</span>
              </div>

              <InvestmentsFlowChart
                data={INVESTMENT_MONTHLY_DATA}
                activePlatformId={selectedPlatform}
              />

              {/* Platform Totals Summary */}
              {selectedPlatform === 'all' && (
                <div className="mt-6 border-t border-slate-100 pt-4">
                  <h3 className="mb-3 text-xs font-semibold text-slate-800">
                    By platform, all months
                  </h3>

                  {isMobile ? (
                    <div className="space-y-2.5">
                      {INVESTMENT_PLATFORMS.map((p) => (
                        <div
                          key={p.id}
                          className="rounded-xl border border-slate-100 bg-slate-50/70 p-3"
                        >
                          <div className="flex items-center justify-between">
                            <span className="inline-flex items-center gap-2 text-xs font-semibold text-slate-900">
                              <span
                                className="h-2.5 w-2.5 rounded-sm"
                                style={{ backgroundColor: p.color }}
                              />
                              {p.shortName}
                            </span>
                            <span className="font-mono text-xs font-bold text-slate-900 tabular-nums">
                              {formatINR(p.netAdded)}
                            </span>
                          </div>
                          <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-500 font-mono tabular-nums">
                            <span>Put in {formatINR(p.putIn)}</span>
                            <span>Taken out {formatINR(p.takenOut)}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-slate-200 text-slate-500">
                          <tr>
                            <th className="py-2 font-medium">Platform</th>
                            <th className="py-2 text-right font-medium">Put in</th>
                            <th className="py-2 text-right font-medium">Taken out</th>
                            <th className="py-2 text-right font-medium">Net added</th>
                            <th className="py-2 text-right font-medium">Profit booked</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {INVESTMENT_PLATFORMS.map((p) => (
                            <tr key={p.id} className="hover:bg-slate-50/70">
                              <td className="py-2.5 font-medium text-slate-900">
                                <span className="inline-flex items-center gap-2">
                                  <span
                                    className="h-2.5 w-2.5 rounded-sm"
                                    style={{ backgroundColor: p.color }}
                                  />
                                  {p.shortName}
                                </span>
                              </td>
                              <td className="py-2.5 text-right font-mono text-slate-700 tabular-nums">
                                {formatINR(p.putIn)}
                              </td>
                              <td className="py-2.5 text-right font-mono text-slate-600 tabular-nums">
                                {formatINR(p.takenOut)}
                              </td>
                              <td className="py-2.5 text-right font-mono font-semibold text-slate-900 tabular-nums">
                                {formatINR(p.netAdded)}
                              </td>
                              <td className="py-2.5 text-right font-mono text-slate-400">–</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}
            </section>

            {/* Holdings List */}
            <section className="rounded-2xl border border-slate-200 bg-white p-5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Layers size={15} className="text-indigo-600" />
                  <h3 className="font-display text-sm font-semibold text-slate-900">
                    Top holdings {activePlatformObj ? `· ${activePlatformObj.shortName}` : ''}
                  </h3>
                </div>
                <span className="text-[11px] text-slate-400">{holdings.length} shown</span>
              </div>

              <div className="mt-3 divide-y divide-slate-100">
                {holdings.map((h) => (
                  <div
                    key={h.id}
                    className="flex items-center justify-between gap-3 py-3"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-indigo-700">
                          {h.symbol}
                        </span>
                        <span className="truncate text-xs font-medium text-slate-900">
                          {h.name}
                        </span>
                      </div>
                      <div className="mt-0.5 text-[11px] text-slate-500">
                        {h.assetClass} · {h.units} · avg {h.avgPrice}
                      </div>
                    </div>
                    <div className="text-right font-mono text-xs font-semibold text-slate-900 tabular-nums shrink-0">
                      {formatINR(h.invested)}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          </div>
        )}
      </div>
    </div>
  );
};
