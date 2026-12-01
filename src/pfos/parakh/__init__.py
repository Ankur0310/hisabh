"""Parakh (परख): hisabh's classification engine. Read the files in this order:

    taxonomy.py        what a line can be: the fixed category keys every layer answers in
    l0_clean.py        (M1) raw narration -> channel, handle, payee, gateway, shop or person
    l1_facts.py        (M1) own transfers, failed payments, EMIs, bank fees: certain from structure
    l2_my_rules.py     (M1) the owner's own rules: payee, person, series
    l3_merchants.py    (M2) the public merchant database, by UPI handle then name
    l4_near_names.py   (M1) near-identical shop names (rapidfuzz)
    l5_recurring.py    (M3) rent, EMI, subscriptions, family support found by pattern
    l6_like_mine.py    (M1) like the owner's past answers (embeddings)
    l7_local_ai.py     (M1) the local model, shops only
    l8_inbox.py        (M3) what the owner is asked
    engine.py          (M1) runs L0..L8 in order; the first sure layer wins

Files marked (M1)..(M3) arrive with that milestone; until then the code lives in pfos.tagging.
Design: the "Parakh" design doc (Ankur0310/hisabh, docs).
"""
