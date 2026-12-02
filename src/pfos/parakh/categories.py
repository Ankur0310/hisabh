"""Taxonomy keys <-> the owner's categories.

Layers answer with a key and its default category name ("food.delivery" -> "Food Delivery"). Each default
category stores its key (column categories.key), so when the owner renames "Food Delivery" to "Swiggy and co",
answers still land there.
"""

from __future__ import annotations

from sqlalchemy import select

from pfos.domain.default_categories import DEFAULT_CATEGORIES
from pfos.parakh.taxonomy import KEYS


def _key_of(name: str) -> str:
    """The key a default category stands for: the group's ".other" among the keys filed there, else the first."""
    fits = [k.key for k in KEYS if k.category == name]
    return next((k for k in fits if k.endswith(".other")), fits[0])


# (kind, default name) -> key, for every default category and sub-category
DEFAULT_KEYS: dict[tuple[str, str], str] = {
    (kind, n): _key_of(n) for kind, top, subs in DEFAULT_CATEGORIES for n in (top, *subs)
}
DEFAULT_NAME: dict[str, str] = {k: n for (_kind, n), k in DEFAULT_KEYS.items()}


def ids_by_name(s) -> dict[str, int]:
    """Category name -> id, for the names layers answer in. A default category the owner renamed is still
    found under its default name, through its key; a category the owner made with that name comes first."""
    from pfos.db.models import Category

    rows = s.scalars(select(Category).order_by(Category.id)).all()
    by_name: dict[str, int] = {}
    for c in rows:
        by_name.setdefault(c.name, c.id)
    for c in rows:
        if c.key and c.key in DEFAULT_NAME:
            by_name.setdefault(DEFAULT_NAME[c.key], c.id)
    return by_name
