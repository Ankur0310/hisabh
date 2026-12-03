import React, { useState } from 'react';
import { CheckCircle2, FileSpreadsheet, RotateCcw, Upload } from 'lucide-react';
import { MONTHS_12 } from '../data/hisabhData';
import { ImportBatchItem, StatementCoverageRow } from '../types/finance';

interface ImportViewProps {
  isMobile: boolean;
  coverage: StatementCoverageRow[];
  batches: ImportBatchItem[];
  onSimulateImport: () => void;
}

export const ImportView: React.FC<ImportViewProps> = ({
  isMobile,
  coverage,
  batches,
  onSimulateImport,
}) => {
  const [importedBanner, setImportedBanner] = useState(false);

  const triggerImport = () => {
    onSimulateImport();
    setImportedBanner(true);
    setTimeout(() => setImportedBanner(false), 3000);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-xl font-semibold text-slate-900">Import statements</h1>
        <p className="mt-1 text-xs text-slate-500">
          Bank, card, and INDmoney statements are parsed strictly on your laptop. PDF, CSV, and Excel supported; locked PDFs open with your saved passwords.
        </p>
      </div>

      {/* Dropzone Card */}
      <section className="rounded-2xl border-2 border-dashed border-indigo-200 bg-indigo-50/30 p-6 text-center sm:p-8">
        <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl bg-indigo-100 text-indigo-600">
          <Upload size={20} />
        </div>
        <h2 className="mt-3 font-display text-base font-semibold text-slate-900">
          Add this month&apos;s statements
        </h2>
        <p className="mx-auto mt-1 max-w-lg text-xs text-slate-500">
          Only new lines are added—overlapping date ranges are deduplicated automatically. Any ambiguous merchants route to Inbox.
        </p>

        <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
          <button
            type="button"
            onClick={triggerImport}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700 whitespace-nowrap"
          >
            <FileSpreadsheet size={14} /> Add December statements
          </button>
          <button
            type="button"
            onClick={triggerImport}
            className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 whitespace-nowrap"
          >
            Import full history
          </button>
        </div>

        {importedBanner && (
          <div className="mx-auto mt-4 inline-flex items-center gap-1.5 rounded-lg bg-emerald-50 px-3 py-1.5 text-xs font-medium text-emerald-700">
            <CheckCircle2 size={14} /> Simulated Dec 2026 statement batch queued locally!
          </div>
        )}
      </section>

      {/* Fixed Coverage Matrix (Zero Horizontal Clipping on Mobile!) */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2 className="font-display text-base font-semibold text-slate-900">
              2026 statement coverage
            </h2>
            <p className="mt-0.5 text-xs text-slate-500">
              4 missing in Dec 2026 (HDFC savings, HDFC card, ICICI card, Axis card)
            </p>
          </div>
          <div className="flex items-center gap-4 text-[11px] text-slate-600">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-xs bg-indigo-600" /> Read
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-xs bg-amber-400" /> Missing
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-xs bg-slate-200" /> Before opening
            </span>
          </div>
        </div>

        {isMobile ? (
          /* Mobile-native 12-letter compact grid per account — fits 390px cleanly without clipping! */
          <div className="mt-4 divide-y divide-slate-100">
            {coverage.map((row) => (
              <div key={row.accountId} className="py-3">
                <div className="mb-2 flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-900">{row.accountName}</span>
                  <span className="text-[11px] text-slate-400">
                    {Object.values(row.months).filter((m) => m === 'read').length} mos read
                  </span>
                </div>
                <div className="grid grid-cols-12 gap-1">
                  {MONTHS_12.map((m) => {
                    const status = row.months[m];
                    return (
                      <div key={m} className="flex flex-col items-center gap-1">
                        <div
                          title={`${row.accountName} · ${m}: ${status}`}
                          className={`h-5 w-full rounded-xs ${
                            status === 'read'
                              ? 'bg-indigo-600'
                              : status === 'missing'
                              ? 'bg-amber-400'
                              : 'bg-slate-100'
                          }`}
                        />
                        <span className="text-[9px] font-medium text-slate-400">{m[0]}</span>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="text-slate-400">
                  <th className="py-2 pr-4 font-medium">Account</th>
                  {MONTHS_12.map((m) => (
                    <th key={m} className="px-1 py-2 text-center font-medium">
                      {m}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {coverage.map((row) => (
                  <tr key={row.accountId}>
                    <td className="py-2.5 pr-4 font-medium text-slate-800 whitespace-nowrap">
                      {row.accountName}
                    </td>
                    {MONTHS_12.map((m) => {
                      const st = row.months[m];
                      return (
                        <td key={m} className="px-1 py-2">
                          <div
                            title={`${row.accountName} · ${m}: ${st}`}
                            className={`mx-auto h-5 w-full max-w-[34px] rounded-md ${
                              st === 'read'
                                ? 'bg-indigo-600'
                                : st === 'missing'
                                ? 'bg-amber-400'
                                : 'bg-slate-100'
                            }`}
                          />
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Recent Imports (Unclipped Cards on Mobile + Clean Table on Desktop) */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
        <h2 className="font-display text-base font-semibold text-slate-900">Recent imports</h2>

        <div className="mt-3 divide-y divide-slate-100">
          {batches.map((b) => (
            <div
              key={b.id}
              className="flex flex-wrap items-center justify-between gap-3 py-3.5"
            >
              <div>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-slate-400">#{b.id}</span>
                  <span className="text-xs font-semibold text-slate-900">{b.type}</span>
                  <span className="text-[11px] text-slate-400">·</span>
                  <span
                    className={`text-xs font-medium ${
                      b.status === 'committed' ? 'text-emerald-700' : 'text-amber-700'
                    }`}
                  >
                    {b.status === 'committed' ? 'Committed' : 'Collecting'}
                  </span>
                </div>
                <div className="mt-0.5 text-[11px] text-slate-500">
                  {b.files} files · {b.added !== null ? `${b.added} rows added` : 'no rows yet'} ·{' '}
                  {b.when}
                </div>
              </div>

              <button
                type="button"
                onClick={triggerImport}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-semibold text-indigo-600 hover:bg-indigo-50 whitespace-nowrap"
              >
                {b.status === 'collecting' ? (
                  'Continue'
                ) : (
                  <>
                    <RotateCcw size={12} /> Undo
                  </>
                )}
              </button>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
};
