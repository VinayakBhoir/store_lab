from core import db


def inspect_table(name):
    """Return (columns, foreign_keys, rows) for one table.

    `name` goes straight into the SQL text, so the caller must already have
    checked it against db.table_names().
    """
    conn = db.get_db()

    columns = conn.execute(
        f'PRAGMA table_info("{name}")'
    ).fetchall()

    foreign_keys = conn.execute(
        f'PRAGMA foreign_key_list("{name}")'
    ).fetchall()

    rows = conn.execute(
        f'SELECT * FROM "{name}" LIMIT 100'
    ).fetchall()

    return columns, foreign_keys, rows