"""Read queries for the categories module."""
from core import db


def snapshot():
    conn, out = db.get_db(), {}
    for label, key, sql in [
        ("category", "category_id", "SELECT category_id, category_name, category_code, description, status FROM categories"),
        ("subcategory", "subcategory_id", "SELECT subcategory_id, category_id, subcategory_name, subcategory_code, description, status FROM subcategories"),
        ("product", "product_id", "SELECT product_id, category_id, subcategory_id FROM products"),
    ]:
        for row in conn.execute(sql):
            for col in row.keys():
                if col != key:
                    out[f"{label} {row[key][:8]} {col}"] = row[col]
    return out


def search_categories(q, status=""):
    return db.get_db().execute(
        "SELECT c.*, (SELECT COUNT(*) FROM subcategories s WHERE s.category_id=c.category_id) AS subs, "
        "(SELECT COUNT(*) FROM products p WHERE p.category_id=c.category_id) AS products "
        "FROM categories c WHERE (COALESCE(c.category_name,'') LIKE ? OR COALESCE(c.category_code,'') LIKE ?) "
        "AND (?='' OR c.status=?) ORDER BY c.category_name",
        (f"%{q}%", f"%{q}%", status, status)).fetchall()


def get_category(cid):
    return db.get_db().execute(
        "SELECT * FROM categories WHERE category_id=?", (cid,)).fetchone()


def products_in_category(cid, sub):
    return db.get_db().execute(
        "SELECT p.product_id, p.product_name, p.status, s.subcategory_name FROM products p "
        "LEFT JOIN subcategories s ON s.subcategory_id=p.subcategory_id "
        "WHERE p.category_id=? AND (?='' OR p.subcategory_id=?) ORDER BY p.product_name",
        (cid, sub, sub)).fetchall()


def subcategories_of(cid):
    return db.get_db().execute(
        "SELECT * FROM subcategories WHERE category_id=? ORDER BY subcategory_name", (cid,)).fetchall()


def category_options():
    return db.get_db().execute(
        "SELECT category_id, category_name FROM categories ORDER BY 2").fetchall()


def product_options():
    return db.get_db().execute(
        "SELECT product_id, product_name FROM products ORDER BY 2").fetchall()