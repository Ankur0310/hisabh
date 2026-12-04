export type PrimaryNav =
  | 'today'
  | 'inbox'
  | 'money'
  | 'people'
  | 'investments'
  | 'plan'
  | 'reports'
  | 'import'
  | 'settings'
  | 'feedback';

export type ViewportMode = 'desktop' | 'mobile';

export type AccountType = 'bank' | 'credit_card' | 'investment' | 'loan';

export interface AccountItem {
  id: string;
  group?: string; // ledger heading: Bank accounts, Cards, Investments, Loans…
  currency?: string;
  name: string;
  institution: string;
  type: AccountType;
  balance: number; // positive asset or positive credit card due (indicated by isLiability)
  isLiability?: boolean;
  subtitle: string;
  lastUpdated: string;
  holdingsCount?: number;
  creditLimit?: number;
  accountNumberMask?: string;
}

export type TxDirection = 'in' | 'out';
export type TxKind =
  | 'Expense'
  | 'Income'
  | 'Transfer'
  | 'Investment'
  | 'Lending'
  | 'Repayment'
  | 'Fee';

export interface TransactionItem {
  id: string;
  date: string; // ISO YYYY-MM-DD
  dateLabel: string; // e.g. "28 Nov 2026"
  payee: string;
  rawNarration: string;
  amount: number;
  direction: TxDirection;
  kind: TxKind;
  accountId: string;
  accountName: string;
  category: string;
  subcategory?: string;
  paidBy?: string;
  tags?: string[];
  note?: string;
  ruleApplied?: string;
  friendId?: string;
  splitEnabled?: boolean;
  // From the Python app:
  needsAnswer?: boolean;
  balanceAfter?: number;
  isCategory?: boolean;
  toAccountName?: string | null; // a transfer's other side
  fromSms?: boolean; // read from a bank SMS on the phone, until the statement takes its place
}

export type InboxBucketId = 'where' | 'payees' | 'repeat' | 'friends';

export interface InboxSampleRow {
  id: string;
  date: string;
  account: string;
  statementText: string;
  amount: number;
  direction: TxDirection;
}

export interface InboxQuestionItem {
  id: string;
  bucket: InboxBucketId;
  payeeCode: string;
  displayTitle: string;
  dateRange: string;
  rowCount: number;
  accountName: string;
  totalAmount: number;
  direction: TxDirection;
  promptLabel: string;
  suggestedAnswer: string;
  confidence?: number;
  options: string[];
  rows: InboxSampleRow[];
}

export interface PersonItem {
  id: string;
  initials: string;
  name: string;
  statusText: string;
  balance: number; // positive = owes you, negative = you owe / extra paid back
  openItems: number;
  aliases: string[];
  history: {
    id: string;
    date: string;
    description: string;
    narration: string;
    amount: number;
    direction: 'lent' | 'repaid' | 'share';
  }[];
}

export interface InvestmentPlatformSummary {
  id: string;
  name: string;
  shortName: string;
  color: string;
  holdingsCount: number;
  putIn: number;
  takenOut: number;
  netAdded: number;
  profitBooked: number | null;
}

export interface InvestmentHolding {
  id: string;
  platformId: string;
  symbol: string;
  name: string;
  assetClass: string;
  units: string;
  invested: number;
  avgPrice: string;
}

export interface InvestmentMonthlyPoint {
  month: string;
  indianStocksIn: number;
  mutualFundsIn: number;
  usStocksIn: number;
  coindcxIn: number;
  takenOut: number;
  net: number;
}

export interface BudgetItem {
  id: string;
  category: string;
  limit: number;
  spent: number;
}

export interface RecurringCandidate {
  id: string;
  payee: string;
  account: string;
  kindLabel: string;
  cadence: string;
  occurrences: string;
  amount: number;
  direction: TxDirection;
  enabled: boolean;
}

export interface GoalItem {
  id: string;
  name: string;
  targetAmount: number;
  targetDate: string;
  savedOutside: number;
  linkedAccountIds: string[];
  note: string;
}

export interface RuleItem {
  id: string;
  payeePattern: string;
  rawCode: string;
  becomesCategory: string;
  direction: 'out' | 'in';
  hits: number;
  paused: boolean;
}

export interface CategoryGroup {
  id: string;
  name: string;
  kind: 'Expense' | 'Income';
  children: string[];
}

export interface StatementCoverageRow {
  accountId: string;
  accountName: string;
  months: Record<string, 'read' | 'missing' | 'na'>;
}

export interface ImportBatchItem {
  id: number;
  type: string;
  status: 'collecting' | 'committed';
  files: number;
  added: number | null;
  when: string;
}
