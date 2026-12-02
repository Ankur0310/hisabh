"""Database tables (see technical design §5). Money is integer paise; dates are ISO dates."""

import datetime as dt
from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Timestamps:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Account(Timestamps, Base):
    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    kind: Mapped[str] = mapped_column(String(20))  # bank/cash/credit_card/fd/investment/crypto
    institution: Mapped[str] = mapped_column(String(100), default="")
    source_parser: Mapped[str] = mapped_column(String(50), default="")
    last4: Mapped[str] = mapped_column(String(4), default="")
    opening_balance_paise: Mapped[int] = mapped_column(Integer, default=0)  # cards: outstanding
    opening_date: Mapped[date] = mapped_column(Date)
    credit_limit_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    statement_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    due_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    linked_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), nullable=True)
    asset_class: Mapped[str] = mapped_column(String(30), default="")
    currency: Mapped[str] = mapped_column(String(3), default="INR")  # amounts are in this currency's minor units
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    linked_account: Mapped[Optional["Account"]] = relationship(remote_side=[id])


class Category(Timestamps, Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("name", "parent_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(10))  # income / expense
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    key: Mapped[str] = mapped_column(String(40), default="")  # taxonomy key of a default category; "" = own

    parent: Mapped[Optional["Category"]] = relationship(remote_side=[id])

    @property
    def full_name(self) -> str:
        return f"{self.parent.name} › {self.name}" if self.parent else self.name


class Transaction(Timestamps, Base):
    __tablename__ = "transactions"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    value_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    amount_paise: Mapped[int] = mapped_column(Integer)  # always positive
    direction: Mapped[str] = mapped_column(String(3))  # in / out (relative to the account)
    txn_type: Mapped[str] = mapped_column(String(30), index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), nullable=True, index=True)
    description: Mapped[str] = mapped_column(String(300), default="")
    raw_narration: Mapped[str] = mapped_column(Text, default="")
    payment_method: Mapped[str] = mapped_column(String(20), default="other")
    reference: Mapped[str] = mapped_column(String(100), default="")
    fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    import_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    transfer_group_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    tag_source: Mapped[str] = mapped_column(String(20), default="manual")
    tag_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_status: Mapped[str] = mapped_column(String(20), default="reviewed")
    is_emi_conversion: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str] = mapped_column(Text, default="")
    counterparty_key: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    counterparty_name: Mapped[str] = mapped_column(String(80), default="")
    counterparty_kind: Mapped[str] = mapped_column(String(10), default="")
    ai_suggestion: Mapped[str] = mapped_column(String(80), default="")  # "type|category_id|confidence"
    series_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)  # recurring_items.id (L5)

    account: Mapped[Account] = relationship()
    category: Mapped[Category | None] = relationship()
    splits: Mapped[list["TransactionSplit"]] = relationship(cascade="all, delete-orphan", back_populates="transaction")
    tags: Mapped[list["Tag"]] = relationship(secondary="transaction_tags")


class TransactionSplit(Base):
    __tablename__ = "transaction_splits"
    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    amount_paise: Mapped[int] = mapped_column(Integer)

    transaction: Mapped[Transaction] = relationship(back_populates="splits")
    category: Mapped[Category] = relationship()


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)


class TransactionTag(Base):
    __tablename__ = "transaction_tags"
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id", ondelete="CASCADE"), primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True)


class ImportBatch(Timestamps, Base):
    """One import session: 'initial' (full history, sets starting balances) or 'monthly' (adds new rows)."""

    __tablename__ = "import_batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    mode: Mapped[str] = mapped_column(String(10))  # initial / monthly
    status: Mapped[str] = mapped_column(String(20), default="collecting")  # collecting / processed / committed / undone
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary_json: Mapped[str] = mapped_column(Text, default="{}")

    files: Mapped[list["ImportFile"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan", order_by="ImportFile.id"
    )


class ImportFile(Timestamps, Base):
    __tablename__ = "import_files"
    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    original_name: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(500))  # decrypted copy in data/statements/
    file_hash: Mapped[str] = mapped_column(String(64), index=True)  # hash of the uploaded (original) bytes
    kind: Mapped[str] = mapped_column(String(10), default="")  # pdf / csv / xlsx / xls / html
    status: Mapped[str] = mapped_column(String(20), default="stored")
    # stored / needs_password / parsed / failed / unsupported / committed / replaced / undone
    error: Mapped[str] = mapped_column(Text, default="")
    period_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    opening_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    closing_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rows_json: Mapped[str] = mapped_column(Text, default="[]")
    warnings_json: Mapped[str] = mapped_column(Text, default="[]")
    errors_json: Mapped[str] = mapped_column(Text, default="[]")
    n_rows: Mapped[int] = mapped_column(Integer, default=0)
    n_new: Mapped[int] = mapped_column(Integer, default=0)
    n_duplicate: Mapped[int] = mapped_column(Integer, default=0)
    extra_json: Mapped[str] = mapped_column(Text, default="{}")  # kind, holdings, orders, notes

    batch: Mapped[ImportBatch] = relationship(back_populates="files")
    account: Mapped[Account] = relationship()


class SavedPassword(Timestamps, Base):
    """Statement password, encrypted with the PIN-derived vault key."""

    __tablename__ = "saved_passwords"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), nullable=True, index=True)
    ciphertext: Mapped[str] = mapped_column(Text)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    account: Mapped[Account | None] = relationship()


class Holding(Timestamps, Base):
    """Latest holdings snapshot per investment account (from holdings reports)."""

    __tablename__ = "holdings"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    identifier: Mapped[str] = mapped_column(String(40))  # ISIN / ticker / coin
    name: Mapped[str] = mapped_column(String(200), default="")
    quantity: Mapped[str] = mapped_column(String(40), default="0")
    invested_paise: Mapped[int] = mapped_column(Integer, default=0)
    current_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    as_of: Mapped[date] = mapped_column(Date)
    import_file_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class InvestmentOrder(Timestamps, Base):
    """Buy/sell orders from platform reports (INR or USD)."""

    __tablename__ = "investment_orders"
    __table_args__ = (UniqueConstraint("account_id", "order_ref"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    identifier: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200), default="")
    side: Mapped[str] = mapped_column(String(4))  # buy / sell
    quantity: Mapped[str] = mapped_column(String(40))
    price: Mapped[str] = mapped_column(String(40))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    amount_minor: Mapped[int] = mapped_column(Integer)  # paise or cents
    fees_minor: Mapped[int] = mapped_column(Integer, default=0)
    order_ref: Mapped[str] = mapped_column(String(80))
    executed_at: Mapped[date] = mapped_column(Date)
    import_file_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)


class Rule(Timestamps, Base):
    """Learned from the owner's choices: same payee + same direction → same type/category (D41/D42)."""

    __tablename__ = "rules"
    __table_args__ = (UniqueConstraint("counterparty_key", "direction", "account_kind"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    counterparty_key: Mapped[str] = mapped_column(String(40), index=True)
    counterparty_name: Mapped[str] = mapped_column(String(80), default="")
    direction: Mapped[str] = mapped_column(String(3))  # in / out
    account_kind: Mapped[str] = mapped_column(String(20), default="")  # "" = any account; "credit_card" = cards only
    txn_type: Mapped[str] = mapped_column(String(30))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    times_applied: Mapped[int] = mapped_column(Integer, default=0)
    last_applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    category: Mapped[Category | None] = relationship()


class DecisionRow(Base):
    """Parakh: which layer decided a line, what, how sure and why. Append-only: a correction adds a row and the
    newest row is what the line is now (design doc, section 2)."""

    __tablename__ = "decisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id", ondelete="CASCADE"), index=True)
    layer: Mapped[str] = mapped_column(String(8))  # preset, L1..L8
    key: Mapped[str] = mapped_column(String(40), default="")  # parakh.taxonomy key; "" = not decided
    txn_type: Mapped[str] = mapped_column(String(30))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    why: Mapped[str] = mapped_column(String(200), default="")
    source_ref: Mapped[str] = mapped_column(String(80), default="")
    saved: Mapped[str] = mapped_column(String(12))  # auto / parked / suggested / owner
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RecurringItem(Timestamps, Base):
    """A repeating payment/receipt (salary, rent, SIP, weekly crypto buy)."""

    __tablename__ = "recurring_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    counterparty_key: Mapped[str] = mapped_column(String(40), default="", index=True)
    direction: Mapped[str] = mapped_column(String(3))
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), nullable=True)
    txn_type: Mapped[str] = mapped_column(String(30))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), nullable=True)
    amount_paise: Mapped[int] = mapped_column(Integer)
    tolerance_pct: Mapped[int] = mapped_column(Integer, default=15)
    frequency: Mapped[str] = mapped_column(String(10), default="monthly")  # monthly / weekly / yearly
    day: Mapped[int] = mapped_column(Integer, default=1)  # day of month, or weekday 0-6
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # "plan": saved on the Plan page (expected only); "inbox": a series answered in the Inbox, which is also a
    # rule for its payee, bounded by amount (Parakh L5 -> L1)
    source: Mapped[str] = mapped_column(String(10), default="plan")
    key: Mapped[str] = mapped_column(String(40), default="")  # taxonomy key of the answer: housing.rent

    @property
    def counterparty_name(self) -> str:  # so a series rule reads like a payee rule
        return self.name

    account: Mapped[Account | None] = relationship()
    category: Mapped[Category | None] = relationship()


class Budget(Timestamps, Base):
    """Monthly budget per category (category_id null = overall). Applies to every month."""

    __tablename__ = "budgets"
    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), nullable=True, unique=True)
    amount_paise: Mapped[int] = mapped_column(Integer)

    category: Mapped[Category | None] = relationship()


class Goal(Timestamps, Base):
    __tablename__ = "goals"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    target_paise: Mapped[int] = mapped_column(Integer)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    account_ids: Mapped[str] = mapped_column(String(200), default="")  # comma-separated account ids
    manual_paise: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = mapped_column(Text, default="")


class EmbeddingRow(Base):
    """Parakh L6: a cleaned payee text turned into a vector by a local embedding model, kept so the next run
    does not work it out again. Payee words only (no amounts, dates or accounts)."""

    __tablename__ = "embeddings"
    model: Mapped[str] = mapped_column(String(60), primary_key=True)
    text: Mapped[str] = mapped_column(String(200), primary_key=True)
    vector: Mapped[bytes] = mapped_column(LargeBinary)
