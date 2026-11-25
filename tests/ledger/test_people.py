from pfos.ledger import Alias, AliasKind, Person, match_person
from pfos.ledger.people import AUTO_LINK, merge


def abhay():
    return Person(
        "abhay",
        "Abhay",
        [
            Alias(AliasKind.UPI, "abhay.g@okaxis"),
            Alias(AliasKind.PHONE, "+91 98765 43210"),
            Alias(AliasKind.NAME, "ABHAY G"),
        ],
    )


def test_same_upi_id_links_automatically():
    m = match_person(Alias(AliasKind.UPI, "ABHAY.G@okaxis"), [abhay()])
    assert m and m.person_key == "abhay" and m.score >= AUTO_LINK


def test_phone_upi_matches_on_last_ten_digits():
    m = match_person(Alias(AliasKind.PHONE, "9876543210"), [abhay()])
    assert m and m.score >= AUTO_LINK


def test_cut_short_name_is_asked_not_auto_linked():
    m = match_person(Alias(AliasKind.NAME, "ABHA"), [abhay()])
    assert m and m.person_key == "abhay" and m.score < AUTO_LINK


def test_unrelated_name_is_not_matched():
    assert match_person(Alias(AliasKind.NAME, "PRIYA SHARMA"), [abhay()]) is None


def test_merge_keeps_every_alias_once():
    a, b = abhay(), Person("abhay2", "Abhay", [Alias(AliasKind.NAME, "ABHA"), Alias(AliasKind.NAME, "abhay g")])
    merged = merge(a, b)
    assert sorted(x.key for x in merged.aliases if x.kind is AliasKind.NAME) == ["abha", "abhayg"]
