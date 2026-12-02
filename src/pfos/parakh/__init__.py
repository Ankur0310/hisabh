"""Parakh (परख): hisabh's classification engine. Read the files in this order:

    taxonomy.py        what a line can be: the fixed category keys every layer answers in
    categories.py      keys <-> the owner's categories (a renamed default category still maps)
    decision.py        the one shape every layer answers in
    rule_keys.py       the taxonomy key of every built-in rule
    l0_clean.py        raw narration -> channel, handle, payee, gateway, shop or person
    l1_my_rules.py     the owner's own rules: payee, person, series
    l2_facts.py        own transfers, failed payments, EMIs, bank fees, interest: certain from structure
    l3_merchants.py    kinds of shop by wording, then the merchant database
    merchant_db.py     the merchant database: merchants/ in the repo, read on the laptop
    l4_near_names.py   near-identical shop names (rapidfuzz)
    l5_recurring.py    series: rent, family support, salary, SIPs found by pattern; asked once in the Inbox
    l6_like_mine.py    like the owner's past answers (embeddings)
    l7_local_ai.py     the local model, shops only
    l8_inbox.py        what is left for the owner
    engine.py          runs the layers in order; the first sure layer wins
    record.py          the decision record: which layer sorted each line, why, how sure

Design: the "Parakh" design doc (Ankur0310/hisabh, docs).
"""
