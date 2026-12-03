import React, { useState } from 'react';
import {
  Check,
  ChevronRight,
  Cpu,
  Lock,
  MessageSquare,
  Pause,
  Play,
  Plus,
  QrCode,
  Search,
  Smartphone,
  Trash2,
} from 'lucide-react';
import { CategoryGroup, RuleItem } from '../types/finance';
import { CategoryIcon } from '../components/CategoryIcon';

export type SettingsTab = 'general' | 'rules' | 'categories' | 'phone' | 'feedback';

interface SettingsViewProps {
  isMobile: boolean;
  activeTab: SettingsTab;
  rules: RuleItem[];
  categoryGroups: CategoryGroup[];
  onChangeTab: (tab: SettingsTab) => void;
  onToggleRulePause: (id: string) => void;
  onDeleteRule: (id: string) => void;
  onAddRule: (rule: RuleItem) => void;
  onRenameCategoryGroup: (id: string, name: string) => void;
  onLockNow: () => void;
}

export const SettingsView: React.FC<SettingsViewProps> = ({
  isMobile,
  activeTab,
  rules,
  categoryGroups,
  onChangeTab,
  onToggleRulePause,
  onDeleteRule,
  onAddRule,
  onRenameCategoryGroup,
  onLockNow,
}) => {
  const [ruleSearch, setRuleSearch] = useState('');
  const [newPattern, setNewPattern] = useState('');
  const [newCat, setNewCat] = useState('Food & Dining · Cafés & Snacks');
  const [editingCatId, setEditingCatId] = useState<string | null>(null);
  const [catDraftName, setCatDraftName] = useState('');
  const [ollamaTested, setOllamaTested] = useState(false);
  const [feedbackSent, setFeedbackSent] = useState(false);
  const [feedbackText, setFeedbackText] = useState('');
  const [profileName, setProfileName] = useState('Riya Kapoor');

  const filteredRules = rules.filter(
    (r) =>
      r.payeePattern.toLowerCase().includes(ruleSearch.toLowerCase()) ||
      r.rawCode.toLowerCase().includes(ruleSearch.toLowerCase()) ||
      r.becomesCategory.toLowerCase().includes(ruleSearch.toLowerCase())
  );

  const handleCreateRule = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newPattern.trim()) return;
    onAddRule({
      id: `rule-${Date.now()}`,
      payeePattern: newPattern.trim(),
      rawCode: newPattern.trim().toUpperCase().replace(/\s+/g, ''),
      becomesCategory: newCat,
      direction: 'out',
      hits: 0,
      paused: false,
    });
    setNewPattern('');
  };

  return (
    <div className="space-y-5">
      {/* Scroll-safe Sub-nav */}
      <div className="-mx-1 flex items-center gap-1 overflow-x-auto px-1 no-scrollbar">
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1">
          {(
            [
              { id: 'general', label: 'Settings' },
              { id: 'rules', label: 'Rules & AI' },
              { id: 'categories', label: 'Categories' },
              { id: 'phone', label: 'Phone sync' },
              { id: 'feedback', label: 'Feedback' },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => onChangeTab(tab.id)}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors whitespace-nowrap shrink-0 ${
                activeTab === tab.id
                  ? 'bg-slate-900 text-white'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* GENERAL SETTINGS */}
      {activeTab === 'general' && (
        <div className={`grid gap-6 ${isMobile ? 'grid-cols-1' : 'grid-cols-1 lg:grid-cols-2'}`}>
          <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 space-y-4">
            <h2 className="font-display text-base font-semibold text-slate-900">
              Profile &amp; local database
            </h2>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">Your name</label>
              <input
                type="text"
                value={profileName}
                onChange={(e) => setProfileName(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">
                Database location (read-only)
              </label>
              <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-xs text-slate-600 truncate">
                ~/Library/Application Support/hisabh/finance.db
              </div>
            </div>
            <div className="flex items-center justify-between border-t border-slate-100 pt-4">
              <div>
                <div className="text-xs font-semibold text-slate-900">Workspace PIN lock</div>
                <div className="text-[11px] text-slate-500">Auto-locks after 15 mins idle</div>
              </div>
              <button
                type="button"
                onClick={onLockNow}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <Lock size={13} /> Lock now
              </button>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 space-y-3">
            <h2 className="font-display text-base font-semibold text-slate-900">Quick links</h2>
            {[
              { tab: 'rules' as const, title: 'Rules & Local AI', sub: `${246 + rules.length - 8} sorting rules active` },
              { tab: 'categories' as const, title: 'Categories', sub: `${categoryGroups.length} top-level groups` },
              { tab: 'phone' as const, title: 'Phone companion sync', sub: 'Read-only Wi-Fi pairing' },
              { tab: 'feedback' as const, title: 'Send feedback', sub: 'Report an issue or bank format' },
            ].map((item) => (
              <button
                key={item.tab}
                type="button"
                onClick={() => onChangeTab(item.tab)}
                className="flex w-full items-center justify-between rounded-xl border border-slate-100 p-3.5 text-left hover:bg-slate-50"
              >
                <div>
                  <div className="text-xs font-semibold text-slate-900">{item.title}</div>
                  <div className="text-[11px] text-slate-500">{item.sub}</div>
                </div>
                <ChevronRight size={15} className="text-slate-400" />
              </button>
            ))}
          </section>
        </div>
      )}

      {/* RULES & LOCAL AI */}
      {activeTab === 'rules' && (
        <div className="space-y-6">
          {/* Clean Local AI Panel (No raw Python tracebacks!) */}
          <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex items-start gap-3">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                  <Cpu size={17} />
                </span>
                <div>
                  <h2 className="font-display text-sm font-semibold text-slate-900">
                    Local AI (Ollama · qwen2.5:7b)
                  </h2>
                  <p className="mt-0.5 text-xs text-slate-500">
                    {ollamaTested
                      ? 'Connected on 127.0.0.1:11434 · auto-tagging enabled above 85% confidence.'
                      : 'Ollama app is currently stopped. Rules still sort 246 known payees offline.'}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setOllamaTested((t) => !t)}
                className={`rounded-xl px-3.5 py-2 text-xs font-semibold whitespace-nowrap ${
                  ollamaTested
                    ? 'border border-emerald-200 bg-emerald-50 text-emerald-700'
                    : 'bg-indigo-600 text-white hover:bg-indigo-700'
                }`}
              >
                {ollamaTested ? 'Connected locally' : 'Test local connection'}
              </button>
            </div>
          </section>

          <div className={`grid gap-6 ${isMobile ? 'grid-cols-1' : 'grid-cols-1 lg:grid-cols-12'}`}>
            {/* Rules Table */}
            <section className={`rounded-2xl border border-slate-200 bg-white p-5 ${isMobile ? '' : 'lg:col-span-8'}`}>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h3 className="font-display text-sm font-semibold text-slate-900">
                  Your rules ({246 + rules.length - 8})
                </h3>
                <div className={`relative ${isMobile ? 'w-full' : 'w-64'}`}>
                  <Search
                    size={14}
                    className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                  />
                  <input
                    type="text"
                    value={ruleSearch}
                    onChange={(e) => setRuleSearch(e.target.value)}
                    placeholder="Find a payee or category…"
                    className="w-full rounded-xl border border-slate-200 py-1.5 pl-8 pr-3 text-xs focus:border-indigo-500 focus:outline-none"
                  />
                </div>
              </div>

              <div className="mt-4 divide-y divide-slate-100">
                {filteredRules.map((rule) => (
                  <div
                    key={rule.id}
                    className={`flex flex-wrap items-center justify-between gap-3 py-3 ${
                      rule.paused ? 'opacity-50' : ''
                    }`}
                  >
                    <div className="flex items-start gap-2.5 min-w-0">
                      <CategoryIcon category={rule.becomesCategory} size={14} className="mt-0.5" />
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-slate-900">
                          {rule.payeePattern}
                        </div>
                        <div className="mt-0.5 font-mono text-[10px] text-slate-400">
                          {rule.rawCode}
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-600">
                          → {rule.becomesCategory}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => onToggleRulePause(rule.id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-50"
                      >
                        {rule.paused ? <Play size={11} /> : <Pause size={11} />}
                        {rule.paused ? 'Resume' : 'Pause'}
                      </button>
                      <button
                        type="button"
                        onClick={() => onDeleteRule(rule.id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] font-medium text-rose-600 hover:bg-rose-50"
                      >
                        <Trash2 size={11} /> Delete
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </section>

            {/* Add Rule Form */}
            <section className={`rounded-2xl border border-slate-200 bg-white p-5 h-fit ${isMobile ? '' : 'lg:col-span-4'}`}>
              <h3 className="font-display text-sm font-semibold text-slate-900">Add a rule</h3>
              <form onSubmit={handleCreateRule} className="mt-3 space-y-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">
                    Payee, as your bank shows it
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Third Wave Coffee"
                    value={newPattern}
                    onChange={(e) => setNewPattern(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">
                    Always becomes
                  </label>
                  <select
                    value={newCat}
                    onChange={(e) => setNewCat(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
                  >
                    <option value="Food & Dining · Cafés & Snacks">Food &amp; Dining · Cafés &amp; Snacks</option>
                    <option value="Food & Dining · Food Delivery">Food &amp; Dining · Food Delivery</option>
                    <option value="Shopping · Online Shopping">Shopping · Online Shopping</option>
                    <option value="Groceries & Quick Commerce">Groceries &amp; Quick Commerce</option>
                    <option value="Transport · Cabs">Transport · Cabs</option>
                    <option value="Bills & Utilities · Subscriptions">Bills &amp; Utilities · Subscriptions</option>
                  </select>
                </div>
                <button
                  type="submit"
                  className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-indigo-600 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
                >
                  <Plus size={14} /> Save rule
                </button>
              </form>
            </section>
          </div>
        </div>
      )}

      {/* CATEGORIES TREE (Fixes clunky input-box-per-row mobile UI!) */}
      {activeTab === 'categories' && (
        <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
          <div className="mb-4">
            <h2 className="font-display text-base font-semibold text-slate-900">Categories</h2>
            <p className="text-xs text-slate-500">
              Clean hierarchy with inline rename—no bloated input boxes cluttering every row.
            </p>
          </div>

          <div className="divide-y divide-slate-100">
            {categoryGroups.map((group) => {
              const isEditing = editingCatId === group.id;
              return (
                <div key={group.id} className="py-3.5">
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-3 min-w-0">
                      <CategoryIcon category={group.name} size={15} />
                      {isEditing ? (
                        <form
                          onSubmit={(e) => {
                            e.preventDefault();
                            if (catDraftName.trim()) {
                              onRenameCategoryGroup(group.id, catDraftName.trim());
                            }
                            setEditingCatId(null);
                          }}
                          className="flex items-center gap-2"
                        >
                          <input
                            type="text"
                            value={catDraftName}
                            onChange={(e) => setCatDraftName(e.target.value)}
                            className="rounded-lg border border-indigo-400 px-2.5 py-1 text-xs font-medium text-slate-900 focus:outline-none"
                            autoFocus
                          />
                          <button
                            type="submit"
                            className="rounded-lg bg-indigo-600 px-2.5 py-1 text-[11px] font-semibold text-white"
                          >
                            Save
                          </button>
                        </form>
                      ) : (
                        <div>
                          <div className="text-xs font-semibold text-slate-900">{group.name}</div>
                          <div className="text-[11px] text-slate-400">
                            {group.kind} · {group.children.join(' · ')}
                          </div>
                        </div>
                      )}
                    </div>

                    {!isEditing && (
                      <button
                        type="button"
                        onClick={() => {
                          setEditingCatId(group.id);
                          setCatDraftName(group.name);
                        }}
                        className="text-xs font-medium text-indigo-600 hover:underline shrink-0"
                      >
                        Rename
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* PHONE WI-FI SYNC */}
      {activeTab === 'phone' && (
        <section className="rounded-2xl border border-slate-200 bg-white p-6">
          <div className={`flex gap-6 ${isMobile ? 'flex-col' : 'flex-row items-center justify-between'}`}>
            <div className="max-w-md space-y-2">
              <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600">
                <Smartphone size={14} /> Android companion app
              </div>
              <h2 className="font-display text-lg font-semibold text-slate-900">
                Sync over local Wi-Fi
              </h2>
              <p className="text-xs leading-relaxed text-slate-500">
                Your phone connects directly to this laptop over your home network (<span className="font-mono text-slate-700">192.168.1.42:8443</span>). No cloud server sits in between.
              </p>
              <div className="pt-2 text-xs text-slate-600">
                Last synced: <strong className="text-slate-900">Today, 11:40 AM</strong> · 8 accounts up to date
              </div>
            </div>

            <div className="flex flex-col items-center rounded-2xl border border-slate-200 bg-slate-50 p-5">
              <QrCode size={88} className="text-slate-800" strokeWidth={1.5} />
              <span className="mt-2 font-mono text-[11px] text-slate-500">Pair code: 492-810</span>
            </div>
          </div>
        </section>
      )}

      {/* FEEDBACK */}
      {activeTab === 'feedback' && (
        <section className="max-w-xl rounded-2xl border border-slate-200 bg-white p-6">
          <div className="flex items-center gap-2">
            <MessageSquare size={16} className="text-indigo-600" />
            <h2 className="font-display text-base font-semibold text-slate-900">Send feedback</h2>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Found a bank statement PDF format that didn&apos;t parse cleanly, or want a UI tweak?
          </p>

          {feedbackSent ? (
            <div className="mt-4 flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-xs font-medium text-emerald-800">
              <Check size={15} /> Feedback recorded locally for GitHub submission.
            </div>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setFeedbackSent(true);
              }}
              className="mt-4 space-y-3"
            >
              <textarea
                rows={4}
                required
                value={feedbackText}
                onChange={(e) => setFeedbackText(e.target.value)}
                placeholder="Describe what happened or which bank statement format you imported…"
                className="w-full rounded-xl border border-slate-200 p-3 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
              />
              <button
                type="submit"
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
              >
                Prepare report
              </button>
            </form>
          )}
        </section>
      )}
    </div>
  );
};
