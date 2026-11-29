"""Phase 1 ledger tables (see the Platform Redesign doc, "Phase 1 data model").

Money is integer paise. Postings are debit-positive and every entry's postings sum to zero;
the store refuses anything else (SQLite cannot check a sum across rows itself).
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from pfos.db.models import Base, utcnow


class LedgerAccountRow(Base):
    __tablename__ = "ledger_accounts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    type: Mapped[str] = mapped_column(String(10), nullable=False)  # asset liability income expense equity
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("ledger_accounts.id"))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    person_id: Mapped[int | None] = mapped_column(ForeignKey("people.id"))
    legacy_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )  # V0 account it replaces
    legacy_category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL")
    )  # V0 category it replaces
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EntryRow(Base):
    __tablename__ = "entries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    reverses_id: Mapped[int | None] = mapped_column(ForeignKey("entries.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    postings: Mapped[list[PostingRow]] = relationship(back_populates="entry", cascade="all, delete-orphan")


class StatementLineRow(Base):
    __tablename__ = "statement_lines"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    import_file_id: Mapped[int | None] = mapped_column(ForeignKey("import_files.id", ondelete="SET NULL"))
    ledger_account_id: Mapped[int] = mapped_column(ForeignKey("ledger_accounts.id"), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)  # always positive
    direction: Mapped[str] = mapped_column(String(3), nullable=False)  # in | out
    raw_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    legacy_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id", ondelete="SET NULL"))
    __table_args__ = (UniqueConstraint("ledger_account_id", "fingerprint", name="uq_statement_line_fp"),)


class PostingRow(Base):
    __tablename__ = "postings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id"), nullable=False, index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("ledger_accounts.id"), nullable=False, index=True)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)  # debit-positive, never 0
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="confirmed")
    statement_line_id: Mapped[int | None] = mapped_column(ForeignKey("statement_lines.id"), unique=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    foreign_amount_minor: Mapped[int | None] = mapped_column(Integer)
    fx_rate_micro: Mapped[int | None] = mapped_column(Integer)
    memo: Mapped[str] = mapped_column(Text, nullable=False, default="")
    entry: Mapped[EntryRow] = relationship(back_populates="postings")


class PersonRow(Base):
    __tablename__ = "people"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("people.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PersonAliasRow(Base):
    __tablename__ = "person_aliases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # upi | phone | name
    value: Mapped[str] = mapped_column(String(120), nullable=False)  # normalized
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    __table_args__ = (UniqueConstraint("kind", "value", name="uq_alias"),)


class SplitRow(Base):
    __tablename__ = "splits"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id"), nullable=False, unique=True)
    method: Mapped[str] = mapped_column(String(10), nullable=False)  # equal | exact | percent


class SplitShareRow(Base):
    __tablename__ = "split_shares"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    split_id: Mapped[int] = mapped_column(ForeignKey("splits.id"), nullable=False, index=True)
    person_id: Mapped[int | None] = mapped_column(ForeignKey("people.id"))  # null = me
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)


class ObligationRow(Base):
    __tablename__ = "obligations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id"), nullable=False, index=True)
    direction: Mapped[str] = mapped_column(String(12), nullable=False)  # they_owe_me | i_owe
    kind: Mapped[str] = mapped_column(String(12), nullable=False)  # split | loan | subscription | overpayment
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    opened_on: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="open")
    split_share_id: Mapped[int | None] = mapped_column(ForeignKey("split_shares.id"))
    source_entry_id: Mapped[int | None] = mapped_column(ForeignKey("entries.id"))
    written_off_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")


class SettlementRow(Base):
    __tablename__ = "settlements"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    obligation_id: Mapped[int] = mapped_column(ForeignKey("obligations.id"), nullable=False, index=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id"), nullable=False)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)


class EventRow(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    details_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")


class RoutingRuleRow(Base):
    """Owner's answer for a payee whose money had no known other side ("INDMONEY out -> INDmoney wallet")."""

    __tablename__ = "routing_rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    counterparty_key: Mapped[str] = mapped_column(String(60), nullable=False)
    direction: Mapped[str] = mapped_column(String(3), nullable=False)
    target_code: Mapped[str] = mapped_column(String(200), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("counterparty_key", "direction", name="uq_routing_rule"),)


class PersonDecisionRow(Base):
    """Owner answers about people: two people are the same / different, or a person was named."""

    __tablename__ = "person_decisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    a: Mapped[str] = mapped_column(String(120), nullable=False)
    b: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("kind", "a", "b", name="uq_person_decision"),)


class ShareAnswerRow(Base):
    """Owner answer for money from a friend that matched no loan, keyed by statement-line fingerprints
    so it survives rebuilds: their share of a bill I paid, a loan from before my statements, or income."""

    __tablename__ = "share_answers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payment_fp: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    bill_fp: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("payment_fp", "bill_fp", name="uq_share_answer"),)


class WaitingAnswerRow(Base):
    """Owner's answer for one waiting row that was not made into a payee rule (only the ticked rows),
    keyed by the row's statement-line fingerprint so the ledger can be rebuilt without losing it."""

    __tablename__ = "waiting_answers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    line_fp: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    target_code: Mapped[str] = mapped_column(String(200), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LoanRow(Base):
    """Terms of a loan the owner is repaying. The loan itself is an Account of kind "loan" whose opening
    balance is the amount owed on its opening date."""

    __tablename__ = "loans"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, unique=True)
    ref_digits: Mapped[str] = mapped_column(String(20), nullable=False, default="")
    rate_bp: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    emi_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LoanEventRow(Base):
    """A new interest rate from a date, or the outstanding amount the lender showed on a date."""

    __tablename__ = "loan_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    on_date: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    value: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RelationRow(Base):
    """Who a payee is to the owner, answered once during onboarding (or later on People)."""

    __tablename__ = "relations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    counterparty_key: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    relation: Mapped[str] = mapped_column(String(12), nullable=False)  # family | friend | me | work | other
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
