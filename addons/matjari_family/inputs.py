import re
from datetime import date
from decimal import Decimal


DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")


def phone_key(value):
    """Compare international numbers only. No guess about the country."""
    if not isinstance(value, str) or len(value) > 50:
        return ""
    number = re.sub(r"[ ()-]", "", value.strip().translate(DIGITS))
    if number.startswith("00"):
        number = "+" + number[2:]
    if not re.fullmatch(r"\+[1-9][0-9]{7,14}", number):
        return ""
    return number


def terms(start, end, limit, mode, products, catalog, precision, today):
    if mode not in ("allow", "block") or not catalog:
        raise ValueError
    limit = limit.translate(DIGITS)
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?", limit):
        raise ValueError
    amount = Decimal(limit)
    if amount <= 0 or -amount.normalize().as_tuple().exponent > precision:
        raise ValueError
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first > last or last < today:
        raise ValueError
    selected = set(products)
    if not selected.issubset(catalog) or (mode == "allow" and not selected):
        raise ValueError
    return dict(date_from=first, date_to=last, spending_limit=float(amount), mode=mode,
                product_ids=[(6, 0, sorted(selected))])
