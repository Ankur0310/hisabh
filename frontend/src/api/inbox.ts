import { getJSON } from './client';

export interface Option {
  value: string;
  label: string;
  hint?: string | null;
  more?: boolean; // weaker answers, behind "show more"
}
export interface OptionGroup {
  label: string;
  options: Option[];
}
export interface ShowIf {
  field: string;
  equals?: string;
  prefix?: string;
}
export interface QForm {
  action: string;
  hidden: Record<string, string | string[]>;
  guess?: { label: string; hint?: string; name: string; value: string } | null;
  radios?: { name: string; label: string; options: Option[]; default?: string } | null;
  selects: {
    name: string;
    label: string;
    placeholder?: string;
    required?: boolean;
    labelField?: string; // a hidden field that gets the chosen option's words
    groups: OptionGroup[];
    showIf?: ShowIf;
  }[];
  texts: { name: string; label: string; value?: string; placeholder?: string; required?: boolean; showIf?: ShowIf }[];
  checks: { name: string; value: string; label: string; checked: boolean }[];
  tick?: { name: string; scopeField?: string; checked?: boolean };
  buttons?: { label: string; primary?: boolean; name?: string; value?: string; skipChecks?: boolean }[];
}
export interface QRow {
  id: string;
  date: string;
  account: string;
  text: string;
  amount: number;
}
export interface Question {
  id: string;
  kind: string;
  group: string;
  title: string;
  sub: string;
  amount: number;
  badge: string;
  heading: string;
  rows: QRow[];
  note: string | null;
  paymentNote?: string;
  joinFirst: string | null;
  people?: { key: string; name: string; lines: { date: string; side: string; text: string; amount: number }[]; more: number }[];
  form: QForm;
}
export interface InboxData {
  kinds: { kind: string; label: string; count: number; total: number; about: string }[];
  questions: Question[];
  ai: { ready: boolean; state: string; model: string; run: Record<string, string | number | boolean> };
}

export const fetchInbox = () => getJSON<InboxData>('/inbox');
