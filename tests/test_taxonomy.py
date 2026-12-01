"""Parakh taxonomy: one key per kind of line, every key files somewhere real, all of Plaid is covered."""

import re

from pfos.domain.default_categories import DEFAULT_CATEGORIES
from pfos.domain.types import TXN_TYPES
from pfos.parakh import taxonomy as tx

DEFAULTS = {n: kind for kind, top, subs in DEFAULT_CATEGORIES for n in [top, *subs]}


def test_keys_are_unique_and_well_formed():
    keys = [k.key for k in tx.KEYS]
    assert len(keys) == len(set(keys))
    for k in tx.KEYS:
        assert re.fullmatch(r"[a-z]+\.[a-z_]+", k.key), k.key
        assert k.group in tx.GROUPS, k.key
        assert k.label and k.about, k.key


def test_every_group_has_keys_and_an_other():
    for group in tx.GROUPS:
        assert tx.in_group(group), group
        assert f"{group}.other" in tx.BY_KEY, group


def test_every_key_files_into_a_real_category_of_the_right_kind():
    for k in tx.KEYS:
        assert k.txn_type in TXN_TYPES, k.key
        kind = TXN_TYPES[k.txn_type].category_kind
        if k.category is None:
            assert kind == "" or k.key == "people.split", k.key  # a shared bill takes what was shared
            continue
        have = DEFAULTS.get(k.category) or tx.NEW_CATEGORIES.get(k.category)
        assert have, (k.key, k.category)
        assert have == kind, (k.key, k.category, kind)


def test_all_of_plaid_maps_to_a_key():
    assert len(tx.PLAID_V2) == 127  # PFCv2 detailed categories, Dec 2025
    for plaid, key in tx.PLAID_V2.items():
        assert key in tx.BY_KEY, (plaid, key)
    for k in tx.KEYS:
        assert k.plaid in tx.PLAID_V2, (k.key, k.plaid)


def test_new_categories_are_few_and_used():
    used = {k.category for k in tx.KEYS}
    assert set(tx.NEW_CATEGORIES) <= used
    assert len(tx.NEW_CATEGORIES) <= 5
    assert set(tx.NEW_CATEGORIES) <= set(DEFAULTS)  # added to the defaults (M1)
