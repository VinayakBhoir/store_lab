from core import db
import config


def get_database_status():
    tables = db.table_names()
    conn = db.get_db()

    return {
        "tables": len(tables),
        "expected": config.EXPECTED_TABLES,

        "indexes": conn.execute(
            """
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'index'
            AND name LIKE 'idx_%'
            """
        ).fetchone()[0],

        "foreign_keys": conn.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0],

        "integrity": [
            r[0] for r in conn.execute("PRAGMA integrity_check")
        ],

        "violations": [
            tuple(r)
            for r in conn.execute("PRAGMA foreign_key_check")
        ] if tables else [],
    }