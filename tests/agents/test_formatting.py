import pytest

from finsight.agents.formatting import display_value, extract_numbers, token_matches


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (0.1204, "ratio", "12.0%"),
        (-0.00001, "ratio", "0.0%"),  # never "-0.0%"
        (0.31, "x", "0.3x"),
        (391_035_000_000, "USD", "$391.04B"),
        (-1_545_600_000, "USD", "-$1.55B"),
        (12_300_000, "USD", "$12.3M"),
        (6.42, "USD/shares", "$6.42"),
        (None, "ratio", "n/a"),
    ],
)
def test_display_value(value: float | None, unit: str, expected: str) -> None:
    assert display_value(value, unit) == expected


def test_extract_numbers_only_keeps_percent_usd_and_multiples() -> None:
    tokens = extract_numbers("In FY2025 revenue rose 12.0% to $1.55 billion, 3 segments, 0.3x.")
    assert [(t.kind, t.value) for t in tokens] == [
        ("percent", 12.0),
        ("usd", 1.55e9),
        ("multiple", 0.3),
    ]


def test_token_matching_respects_displayed_precision() -> None:
    [pct] = extract_numbers("12.0%")
    assert token_matches(pct, [(0.1204, "ratio")], [])
    assert not token_matches(pct, [(0.1260, "ratio")], [])
    [usd] = extract_numbers("$1.55B")
    assert token_matches(usd, [(1_545_600_000, "USD")], [])
    assert not token_matches(usd, [(1_400_000_000, "USD")], [])
    # a number quoted in the source text also counts
    assert token_matches(pct, [], extract_numbers("growth of 12.0% year over year"))
