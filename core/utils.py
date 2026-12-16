
"""Small helpers shared by all modules."""

import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation


def now():
    return datetime.now().isoformat(" ", "microseconds")


def new_id():
    return str(uuid.uuid4())


def field(f, key):
    return f.get(key, "").strip() or None


def number(text, raw, scale=1):
    """Whole number (scale=1) or rupees to paise (scale=100).
    With raw=True, bad values are passed through so the database is tested."""

    if text is None:
        return None

    try:
        value = Decimal(text) * scale

        if value == value.to_integral_value() and (raw or value >= 0):
            return int(value)

    except InvalidOperation:
        pass

    if raw:
        return text

    raise ValueError(
        f"'{text}' is not a valid non-negative amount or quantity"
    )


def require(f, raw, *keys):
    missing = [k for k in keys if not field(f, k)]

    if missing and not raw:
        raise ValueError("Required: " + ", ".join(missing))


FORMATS = {
    "phone": (
        r"\+?[0-9 -]{7,15}",
        "Phone must be 7 to 15 digits"
    ),
    "email": (
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        "Email address is not valid"
    ),
    "gstin": (
        r"[0-9]{2}[A-Z0-9]{13}",
        "GSTIN must be 15 characters starting with the state code"
    ),
    "state_code": (
        r"[0-9]{2}",
        "State code must be two digits"
    ),
}


def upsert(tx, table, key, row_id, values):
    if row_id:
        sets = ", ".join(f"{c}=?" for c in values)

        if tx.execute(
            f"UPDATE {table} SET {sets} WHERE {key}=?",
            [*values.values(), row_id]
        ).rowcount != 1:
            raise ValueError("Record not found")

    else:
        values[key] = new_id()

        tx.execute(
            f"INSERT INTO {table} "
            f"({', '.join(values)}) "
            f"VALUES ({', '.join('?' * len(values))})",
            list(values.values())
        )


# --------------------------------------------------
# Shared helpers for business modules
# --------------------------------------------------

def numeric(value, label):
    if value is None or isinstance(value, int):
        return value

    try:
        return float(value)

    except (ValueError, TypeError):
        raise ValueError(f"{label} must be a number")


def doc_no(prefix):
    return f"{prefix}-{datetime.now():%y%m%d%H%M%S%f}"


def num(f, key, label, raw, scale=1):
    value = numeric(
        number(field(f, key) or "0", raw, scale),
        label
    )

    return value


def insert(tx, table, *values):
    placeholders = ",".join("?" * len(values))

    tx.execute(
        f"INSERT INTO {table} VALUES ({placeholders})",
        values
    )
