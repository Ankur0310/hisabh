import pytest

from pfos.domain.money import format_inr, to_paise


@pytest.mark.parametrize(
    "text,paise",
    [
        ("1,90,645.90", 19064590),
        ("47.00", 4700),
        ("-", 0),
        ("", 0),
        ("12606.35", 1260635),
        ("0.005", 1),
        ("₹1,000", 100000),
        (25, 2500),
    ],
)
def test_to_paise(text, paise):
    assert to_paise(text) == paise


def test_to_paise_rejects_garbage():
    with pytest.raises(ValueError):
        to_paise("abc")


@pytest.mark.parametrize(
    "paise,text",
    [
        (19064590, "₹1,90,645.90"),
        (4700, "₹47.00"),
        (0, "₹0.00"),
        (10000000000, "₹10,00,00,000.00"),
        (-123456, "-₹1,234.56"),
        (99999, "₹999.99"),
    ],
)
def test_format_inr(paise, text):
    assert format_inr(paise) == text
