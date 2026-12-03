"""Learned rules: your choices become rules for that payee, applied to similar transactions (D41, D42, D45).

- Your own edits (tag_source 'owner' / 'manual') are never overwritten by rules or the AI.
- Lending rules (lent / borrowed / repayments) for a person apply only to amounts ≥ ₹3,000, so small
  payments to the same friend (tea, auto fare) aren't turned into loans.
"""

import re
from datetime import datetime, timezone

from sqlalchemy import or_, select

from pfos import settings_store
from pfos.db.models import Account, RecurringItem, Rule, Transaction
from pfos.tagging.counterparty import extract

PROTECTED = ("owner", "manual")
LENDING = {"lent", "lent_repayment", "borrowed", "borrowed_repayment"}
PERSON_REVIEW_PAISE = 3_000_00

# Fuzzy payee aliases: a shop whose name the bank prints a little differently ("NEW BALAJI MEDICAL" /
# "NEW BALAJI MEDICALS") gets your rule for it. Shops only, never people ("RAMESH KUMAR" and "RAMESH KUMARI"
# are two people), never for loans or own-account transfers, and only for names long enough to compare.
FUZZY_MIN = 92  # rapidfuzz ratio, 0-100
FUZZY_LEN = 8
NO_FUZZY = LENDING | {"transfer"}
UNDECIDED = (None, "none", "ai", "builtin_rule")


_SUFFIX = re.compile(r"(PVTLTD|PRIVATELIMITED|LIMITED|LTD|PVT|PRIVATE|INDIA|LLP)+$")


def _core(key: str) -> str:
    """'APOLLOPHARMACYLTD' → 'APOLLOPHARMACY': company endings say nothing about which shop it is."""
    return _SUFFIX.sub("", key) or key


def similar_key(key: str, other: str) -> bool:
    from pfos.compat_fuzz import fuzz

    a, b = _core(key), _core(other)
    return key != other and min(len(a), len(b)) >= FUZZY_LEN and fuzz.ratio(a, b, score_cutoff=FUZZY_MIN) >= FUZZY_MIN


class RuleMap(dict):
    """(payee key, direction) → your rule, with a fuzzy look-up for shops."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._keys: dict[str, list[str]] | None = None
        self.series: dict[tuple[str, str], list[RecurringItem]] = {}

    def similar(self, key: str, direction: str) -> Rule | None:
        from pfos.compat_fuzz import fuzz, process

        if len(key) < FUZZY_LEN:
            return None
        if self._keys is None:
            self._keys = {}
            for (k, d), r in self.items():
                if r.txn_type not in NO_FUZZY and len(k) >= FUZZY_LEN:
                    self._keys.setdefault(d, []).append(k)
        if len(_core(key)) < FUZZY_LEN:
            return None
        hit = process.extractOne(
            key, self._keys.get(direction, []), scorer=fuzz.ratio, processor=_core, score_cutoff=FUZZY_MIN
        )
        return self[(hit[0], direction)] if hit else None


def fill_counterparty(t: Transaction) -> None:
    if t.counterparty_key or not (t.raw_narration or "").strip():
        return
    cp = extract(t.raw_narration)
    t.counterparty_key, t.counterparty_name, t.counterparty_kind = cp.key, cp.name[:80], cp.kind


def _rule_fits(rule: Rule, t: Transaction) -> bool:
    if rule.txn_type in LENDING and t.amount_paise < PERSON_REVIEW_PAISE:
        return False
    return True


def rules_map(s) -> RuleMap:
    rmap = RuleMap(
        {(r.counterparty_key, r.direction): r for r in s.scalars(select(Rule).where(Rule.is_enabled.is_(True)))}
    )
    rmap.series = series_map(s)
    return rmap


def series_map(s) -> dict[tuple[str, str], list[RecurringItem]]:
    """Series answered in the Inbox: (payee key, direction) -> its series rules, each bounded by amount."""
    out: dict[tuple[str, str], list[RecurringItem]] = {}
    q = select(RecurringItem).where(
        RecurringItem.source == "inbox", RecurringItem.is_active.is_(True), RecurringItem.txn_type != "unclassified"
    )
    for it in s.scalars(q):
        out.setdefault((it.counterparty_key, it.direction), []).append(it)
    return out


def series_fit(item: RecurringItem, amount_paise: int) -> bool:
    return abs(amount_paise - item.amount_paise) <= item.amount_paise * item.tolerance_pct / 100


def series_for(rmap, key: str, direction: str, amount_paise: int) -> RecurringItem | None:
    """The series rule of yours this line fits, if any (a series rule comes before the payee rule)."""
    for it in getattr(rmap, "series", {}).get((key, direction), ()):
        if series_fit(it, amount_paise):
            return it
    return None


def apply_series(s, item: RecurringItem, exclude_ids=()) -> int:
    """A series rule on every line of its payee that fits its amounts and that you haven't set yourself."""
    q = select(Transaction).where(
        Transaction.counterparty_key == item.counterparty_key,
        Transaction.direction == item.direction,
        Transaction.transfer_group_id.is_(None),
        or_(Transaction.tag_source.is_(None), Transaction.tag_source.notin_(PROTECTED)),
    )
    n = 0
    for t in s.scalars(q):
        if t.id in exclude_ids or t.splits or not series_fit(item, t.amount_paise):
            continue
        if t.series_id == item.id and t.tag_source == "learned_rule":
            continue
        t.txn_type, t.category_id, t.series_id = item.txn_type, item.category_id, item.id
        t.tag_source, t.tag_confidence, t.review_status = "learned_rule", 1.0, "auto_ok"
        t.ai_suggestion, t.note = "", f"Your rule: {item.name} (series)"
        if t.id is not None:
            from pfos.parakh.record import record_answer

            record_answer(s, t, "L1", "auto", t.note, 1.0, f"series:{item.id}", key=item.key)
        n += 1
    return n


def match(rmap: dict, key: str, direction: str, amount_paise: int, kind: str = ""):
    """Your rule for this payee (a series rule first, when the amount fits one); for a shop, also your rule for
    a shop with a near-identical name."""
    sr = series_for(rmap, key, direction, amount_paise)
    if sr is not None:
        return sr
    r = rmap.get((key, direction))
    if r is None and kind == "business" and isinstance(rmap, RuleMap):
        r = rmap.similar(key, direction)
    if r and not (r.txn_type in LENDING and amount_paise < PERSON_REVIEW_PAISE):
        return r
    return None


def apply_rule(s, rule: Rule, exclude_ids=()) -> int:
    """Apply a rule to every similar transaction that you haven't set yourself. Returns how many changed."""
    q = select(Transaction).where(
        Transaction.counterparty_key == rule.counterparty_key,
        Transaction.direction == rule.direction,
        Transaction.transfer_group_id.is_(None),
        or_(Transaction.tag_source.is_(None), Transaction.tag_source.notin_(PROTECTED)),
    )
    n = 0
    for t in s.scalars(q):
        if t.id in exclude_ids or t.splits or not _rule_fits(rule, t):
            continue
        if t.txn_type == rule.txn_type and t.category_id == rule.category_id and t.tag_source == "learned_rule":
            continue
        t.txn_type, t.category_id = rule.txn_type, rule.category_id
        t.tag_source, t.tag_confidence, t.review_status = "learned_rule", 1.0, "auto_ok"
        t.ai_suggestion = ""
        _note(s, t, "L1", f"Your rule: {rule.counterparty_name}", 1.0, rule)
        n += 1
    n += _apply_to_similar_shops(s, rule, exclude_ids)
    if n:
        rule.times_applied += n
        rule.last_applied_at = datetime.now(timezone.utc)
    return n


def _apply_to_similar_shops(s, rule: Rule, exclude_ids=()) -> int:
    """Shops with a near-identical name that nobody decided yet, and that have no rule of their own."""
    if rule.txn_type in NO_FUZZY or len(rule.counterparty_key) < FUZZY_LEN:
        return 0
    own = {k for (k,) in s.execute(select(Rule.counterparty_key).where(Rule.direction == rule.direction))}
    q = select(Transaction).where(
        Transaction.direction == rule.direction,
        Transaction.counterparty_kind == "business",
        Transaction.counterparty_key != rule.counterparty_key,
        Transaction.transfer_group_id.is_(None),
        Transaction.review_status != "reviewed",
        or_(Transaction.tag_source.is_(None), Transaction.tag_source.in_(UNDECIDED[1:])),
    )
    n = 0
    for t in s.scalars(q):
        if t.id in exclude_ids or t.splits or t.counterparty_key in own:
            continue
        if not similar_key(t.counterparty_key, rule.counterparty_key):
            continue
        t.txn_type, t.category_id = rule.txn_type, rule.category_id
        t.tag_source, t.tag_confidence, t.review_status = "learned_rule", 0.95, "auto_ok"
        t.ai_suggestion, t.note = "", f"Your rule: {rule.counterparty_name} (similar name)"
        _note(s, t, "L4", t.note, 0.95, rule)
        n += 1
    return n


def _note(s, t: Transaction, layer: str, why: str, confidence: float, rule: Rule) -> None:
    from pfos.parakh.record import record_answer

    if t.id is not None:
        record_answer(s, t, layer, "auto", why, confidence, f"rule:{rule.id}")


def learn(s, t: Transaction, apply: bool = True, note_answer: bool = True) -> int:
    """Create/update the rule for this transaction's payee from its current type/category, and apply it to
    similar transactions. Returns how many other transactions were updated. The owner's own answer (tag_source
    owner/manual) is written to the decision record as L8, unless the caller records it (note_answer=False)."""
    if note_answer and t.tag_source in PROTECTED and t.id is not None:
        from pfos.parakh.record import record_answer

        record_answer(s, t, "L8", "owner", "Your answer", 1.0)
    fill_counterparty(t)
    if not t.counterparty_key or t.transfer_group_id or t.splits or t.txn_type == "unclassified":
        return 0
    r = s.scalar(
        select(Rule).where(
            Rule.counterparty_key == t.counterparty_key, Rule.direction == t.direction, Rule.account_kind == ""
        )
    )
    if r is None:
        r = Rule(
            counterparty_key=t.counterparty_key,
            counterparty_name=t.counterparty_name or t.counterparty_key,
            direction=t.direction,
            account_kind="",
            txn_type=t.txn_type,
            category_id=t.category_id,
        )
        s.add(r)
    else:
        r.txn_type, r.category_id, r.is_enabled = t.txn_type, t.category_id, True
    s.flush()
    return apply_rule(s, r, exclude_ids={t.id}) if apply else 0


def maintenance(s) -> dict:
    """One-time fixes after upgrades (D52, D53). Never touches what you tagged yourself."""
    from pfos.tagging.builtin_rules import is_owner_payee, owner_aliases

    done = {}
    if not settings_store.get("fix_person_income_ai"):
        n = 0
        for t in s.scalars(select(Transaction).where(Transaction.tag_source == "ai", Transaction.direction == "in")):
            fill_counterparty(t)
            if t.counterparty_kind == "person":
                t.ai_suggestion = f"{t.txn_type}|{t.category_id or ''}|{(t.tag_confidence or 0):.2f}"
                t.txn_type, t.category_id, t.tag_source, t.review_status = "unclassified", None, "none", "needs_review"
                t.note = "AI guess moved to Review (money from a person)"
                n += 1
        done["fix_person_income_ai"] = n
    if not settings_store.get("fix_owner_short_name"):
        aliases = owner_aliases(settings_store.get("owner_full_name", "") or settings_store.get("owner_name", ""))
        n = 0
        if aliases:
            for t in s.scalars(
                select(Transaction).where(
                    Transaction.transfer_group_id.is_(None), Transaction.tag_source.notin_(PROTECTED)
                )
            ):
                up = (t.raw_narration or "").upper()
                if not (up.startswith("UPI") or "/UPI" in up) or t.txn_type in ("transfer", "investment"):
                    continue
                if is_owner_payee(extract(t.raw_narration).name, aliases):
                    t.txn_type, t.category_id, t.tag_source = "transfer", None, "builtin_rule"
                    t.review_status, t.note = "auto_ok", "Rule: Own account (your name, shortened)"
                    n += 1
        done["fix_owner_short_name"] = n
    if not settings_store.get("fix_upi_default_v1"):
        done["fix_upi_default_v1"] = _fix_upi_default(s)
    if not settings_store.get("fix_merchants_v2"):
        done["fix_merchants_v2"] = _fix_merchants(s)
    if not settings_store.get("categories_v2"):
        n = add_missing_categories(s)
        if n >= 0:
            done["categories_v2"] = n
    if not settings_store.get("known_merchants_v1"):
        n = _known_merchants(s)
        if n >= 0:
            done["known_merchants_v1"] = done["merchant_db_v1"] = n
    elif not settings_store.get("merchant_db_v1"):  # the list grew from 68 merchants to the merchants/ files
        n = _known_merchants(s, "before-merchant-db")
        if n >= 0:
            done["merchant_db_v1"] = n
    return done


def add_missing_categories(s) -> int:
    """One-time: default categories added after an install (Parakh taxonomy: Family support, Household help,
    Insurance, Taxes) are created if no top-level category of that name exists. Nothing is moved into them."""
    from pfos.db.models import Category
    from pfos.domain.default_categories import DEFAULT_CATEGORIES
    from pfos.parakh.categories import DEFAULT_KEYS

    have = {c.name.lower() for c in s.scalars(select(Category).where(Category.parent_id.is_(None)))}
    missing = [(kind, name) for kind, name, children in DEFAULT_CATEGORIES if not children and name.lower() not in have]
    if not missing or not _backup_first(s, "before-new-categories"):
        return 0 if not missing else -1
    order = max((c.sort_order for c in s.scalars(select(Category))), default=0)
    n = 0
    for kind, name in missing:
        order += 1
        s.add(Category(name=name, kind=kind, is_default=True, sort_order=order, key=DEFAULT_KEYS[(kind, name)]))
        n += 1
    return n


def _backup_first(s, label: str) -> bool:
    """A backup before a one-time change to the owner's data; False (change nothing) if it could not be made."""
    from pfos import config
    from pfos.services.backup import make_backup

    if not config.DB_PATH.exists() or s.scalar(select(Transaction.id).limit(1)) is None:
        return True  # nothing of the owner's to lose yet
    try:
        make_backup(label)
    except Exception:  # noqa: BLE001 — no backup, no change; it tries again next start
        return False
    return True


def _known_merchants(s, label: str = "before-known-merchants") -> int:
    """One-time, after the common merchant list arrived: a backup, then shop-or-person is worked out again for
    every row (it is only a hint) and rows still on a default tag are checked against the list. Your own
    choices and rules are never touched. Returns -1, and changes nothing, if the backup could not be made."""
    from pfos import config
    from pfos.services.backup import make_backup

    if config.DB_PATH.exists() and s.scalar(select(Transaction.id).limit(1)) is not None:
        try:
            make_backup(label)
        except Exception:  # noqa: BLE001 — no backup, no change; it tries again next start
            return -1
    n = 0
    for t in s.scalars(select(Transaction).where(Transaction.counterparty_key != "")):
        kind = extract(t.raw_narration or "").kind
        if kind != t.counterparty_kind:
            t.counterparty_kind = kind
            n += 1
    return n + _fix_merchants(s)


def _fix_merchants(s) -> int:
    """D62 one-time: re-check rows tagged by default rules or the AI against the new merchant rules, and undo
    AI tags whose type can't happen in that direction. Never touches your own choices or learned rules."""
    from pfos.parakh.categories import ids_by_name
    from pfos.parakh.record import record
    from pfos.tagging.builtin_rules import classify, owner_aliases
    from pfos.tagging.engine import DEFAULT_NOTES, IN_OK, OUT_OK

    cats = ids_by_name(s)
    aliases = owner_aliases(settings_store.get("owner_full_name", "") or settings_store.get("owner_name", ""))
    rmap = rules_map(s)
    q = select(Transaction).where(
        Transaction.transfer_group_id.is_(None),
        Transaction.review_status != "reviewed",
        or_(Transaction.tag_source.is_(None), Transaction.tag_source.in_(("ai", "none", "builtin_rule"))),
    )
    n = 0
    for t in s.scalars(q):
        if t.splits:
            continue
        default = t.note in DEFAULT_NOTES or (t.note or "").startswith("AI (") or t.txn_type == "unclassified"
        if not default:
            continue
        fill_counterparty(t)
        rule = match(rmap, t.counterparty_key, t.direction, t.amount_paise, t.counterparty_kind)
        if rule:  # your rule for this payee comes first
            t.txn_type, t.category_id = rule.txn_type, rule.category_id
            t.tag_source, t.tag_confidence, t.review_status = "learned_rule", 1.0, "auto_ok"
            t.ai_suggestion, t.note = "", f"Your rule: {rule.counterparty_name}"
            n += 1
            continue
        acct = s.get(Account, t.account_id)
        c = classify(t.raw_narration, t.direction, t.amount_paise, aliases, acct.kind if acct else "bank")
        if (
            c.rule
            not in (
                "UPI payment (default)",
                "No rule matched",
                "Card purchase (default)",
                "Card refund (choose category)",
            )
            and c.txn_type != "unclassified"
        ):
            t.txn_type, t.category_id = c.txn_type, cats.get(c.category) if c.category else None
            t.tag_source, t.tag_confidence, t.review_status = "builtin_rule", c.confidence, c.review_status
            t.ai_suggestion, t.note = "", f"Rule: {c.rule}"
            record(s, t, c, t.category_id)
            n += 1
        elif t.tag_source == "ai" and t.txn_type not in (OUT_OK if t.direction == "out" else IN_OK):
            t.ai_suggestion = ""
            t.txn_type, t.category_id, t.tag_source, t.review_status = "unclassified", None, "none", "needs_review"
            t.note = "AI tag undone (not possible for money " + t.direction + ")"
            n += 1
    return n


def backfill(s) -> dict:
    """One-time on upgrade: payee keys for existing rows; rules from what you already tagged yourself (D44)."""
    filled = 0
    for t in s.scalars(select(Transaction).where(Transaction.counterparty_key.is_(None))):
        fill_counterparty(t)
        filled += bool(t.counterparty_key)
    s.flush()
    made = applied = 0
    if not settings_store.get("rules_backfilled"):
        owned = list(
            s.scalars(
                select(Transaction)
                .where(Transaction.tag_source == "owner", Transaction.counterparty_key.is_not(None))
                .order_by(Transaction.updated_at)
            )
        )
        latest = {}
        for t in owned:  # later choices win
            latest[(t.counterparty_key, t.direction)] = t
        for t in latest.values():
            before = s.scalar(
                select(Rule.id).where(Rule.counterparty_key == t.counterparty_key, Rule.direction == t.direction)
            )
            applied += learn(s, t)
            made += before is None
    return {"filled": filled, "rules": made, "applied": applied, "set_flag": not settings_store.get("rules_backfilled")}


def _fix_upi_default(s) -> int:
    """D73 one-time: 'UPI Payment' from the AI (often '100%') was the default bucket, not an answer. Those rows go
    back to the default rule so the AI asks again; UPI Payment suggestions are dropped."""
    from pfos.db.models import Category

    upi = s.scalar(select(Category.id).where(Category.name == "UPI Payment", Category.parent_id.is_(None)))
    if not upi:
        return 0
    n = 0
    for t in s.scalars(select(Transaction).where(Transaction.tag_source == "ai", Transaction.category_id == upi)):
        t.tag_source, t.tag_confidence, t.note = "builtin_rule", 0.5, "Rule: UPI payment (default)"
        n += 1
    for t in s.scalars(select(Transaction).where(Transaction.ai_suggestion.like(f"expense|{upi}|%"))):
        t.ai_suggestion = ""
        n += 1
    return n


def apply_small_spends(s) -> int:
    """D74: (re)apply the small-spends limit to rows nobody decided yet (default UPI rows, AI rows, earlier
    small-spends rows). Rows above a lowered limit go back to the default. Your choices and rules are untouched."""
    from pfos.db.models import Category
    from pfos.tagging.builtin_rules import SMALL, SMALL_RULE, small_limit
    from pfos.tagging.engine import DEFAULT_NOTES

    limit = small_limit()
    small = s.scalar(select(Category).where(Category.name == SMALL, Category.kind == "expense"))
    if not small:
        top = s.scalar(select(Category.sort_order).order_by(Category.sort_order.desc())) or 0
        small = Category(name=SMALL, kind="expense", sort_order=top + 1)
        s.add(small)
        s.flush()
    upi = s.scalar(select(Category.id).where(Category.name == "UPI Payment", Category.parent_id.is_(None)))
    kinds = {a.id: a.kind for a in s.scalars(select(Account))}
    n = 0
    q = select(Transaction).where(
        Transaction.direction == "out",
        Transaction.transfer_group_id.is_(None),
        Transaction.review_status != "reviewed",
        or_(Transaction.tag_source.is_(None), Transaction.tag_source.in_(("none", "ai", "builtin_rule"))),
    )
    for t in s.scalars(q):
        if t.splits or kinds.get(t.account_id) not in ("bank", "cash", "credit_card"):
            continue
        up = (t.raw_narration or "").upper()
        if not (up.startswith("UPI") or "/UPI" in up):
            continue
        mine = t.note == f"Rule: {SMALL_RULE}"
        undecided = (
            t.note in DEFAULT_NOTES
            or t.category_id == upi
            or t.txn_type == "unclassified"
            or (t.tag_source == "ai" and t.txn_type == "expense")
        )
        if limit and t.amount_paise < limit and (undecided or mine):
            if not mine or t.category_id != small.id:
                t.txn_type, t.category_id = "expense", small.id
                t.tag_source, t.tag_confidence, t.review_status = "builtin_rule", 0.9, "auto_ok"
                t.note, t.ai_suggestion = f"Rule: {SMALL_RULE}", ""
                n += 1
        elif mine:  # limit lowered / switched off → back to the default
            t.category_id, t.note = upi, "Rule: UPI payment (default)"
            t.review_status = "needs_review" if t.amount_paise >= PERSON_REVIEW_PAISE else "auto_ok"
            n += 1
    s.flush()
    return n
