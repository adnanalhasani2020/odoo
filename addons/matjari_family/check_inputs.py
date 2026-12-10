"""Run with python3 check_inputs.py."""
from datetime import date
from inputs import phone_key, terms

for good in ("+967712345678", "00967 712 345 678", "+967(712)-345-678"):
    assert phone_key(good) == "+967712345678"
for bad in ("", False, None, "712345678", "+000012345678", "00967abc", "++967712345678",
            "+1234567890123456", "+967712345678x"):
    assert not phone_key(bad)
base = dict(start="2026-12-01", end="2026-12-31", limit="120.50", mode="allow",
            products=[5], catalog=[5, 6], precision=2, today=date(2026, 12, 11))
assert terms(**base)["spending_limit"] == 120.5
assert terms(**(base | dict(mode="block", products=[])))["product_ids"] == [(6, 0, [])]
bad_cases = [
    dict(mode="other"), dict(catalog=[]), dict(products=[6, 7]), dict(products=[]),
    dict(end="2026-12-10"), dict(start="2027-01-01"), dict(end="2026-02-30"),
    dict(limit="0"), dict(limit="-1"), dict(limit="NaN"), dict(limit="1e5"),
    dict(limit="120.501"), dict(limit="1.1", precision=0), dict(limit="999999999999999"),
]
for changes in bad_cases:
    try:
        terms(**(base | changes))
    except ValueError:
        continue
    raise AssertionError(changes)
assert phone_key("+٩٦٧٧١٢٣٤٥٦٧٨") == "+967712345678"
assert phone_key("۰۰۹۶۷۷۱۲۳۴۵۶۷۸") == "+967712345678"
assert terms(**(base | dict(limit="١٢٠٫٥٠")))["spending_limit"] == 120.5
print("31 input checks passed")
