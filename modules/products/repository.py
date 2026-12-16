"""Read queries for the products module."""
from core import db

VARIANTS = """
SELECT v.*, h.mrp_paise AS mrp, h.selling_price_paise AS price,
 (SELECT group_concat(barcode_value, ', ') FROM barcodes b WHERE b.variant_id=v.variant_id) AS barcodes,
 COALESCE(s.saleable_qty,0) AS stock, COALESCE(s.avg_unit_cost_paise,0) AS cost
FROM product_variants v
LEFT JOIN price_history h ON h.variant_id=v.variant_id AND h.effective_to IS NULL
LEFT JOIN stock_balances s ON s.variant_id=v.variant_id
WHERE v.product_id=? ORDER BY v.created_at
"""


def snapshot(conn, pid):
    out = {}
    p = conn.execute("SELECT * FROM products WHERE product_id=?", (pid,)).fetchone()
    if p:
        for k in ("product_name", "product_code", "category_id", "subcategory_id", "brand_id", "status", "description"):
            out[k] = p[k]
    for v in conn.execute(VARIANTS, (pid,)):
        for k in ("sku", "variant_name", "unit_id", "reorder_level", "status", "mrp", "price", "barcodes"):
            out[f"{v['sku']} {k}"] = v[k]
    return out


def options():
    conn = db.get_db()
    q = lambda sql: [tuple(r) for r in conn.execute(sql)]
    return {
        "categories": q("SELECT category_id, category_name FROM categories ORDER BY 2"),
        "subcategories": q("SELECT s.subcategory_id, c.category_name || ' / ' || s.subcategory_name FROM subcategories s "
                           "JOIN categories c USING(category_id) ORDER BY 2"),
        "brands": q("SELECT brand_id, brand_name FROM brands ORDER BY 2"),
        "units": q("SELECT unit_id, unit_name FROM units_of_measurement ORDER BY 2"),
    }


def search_products(a):
    """`a` is the request's query-string arguments."""
    sorts = {"name": "p.product_name COLLATE NOCASE", "newest": "p.created_at DESC", "price": "price"}
    where, params = ["1=1"], []
    if a.get("q"):
        where.append("(p.product_name LIKE ? OR p.product_code LIKE ? OR EXISTS (SELECT 1 FROM product_variants v "
                     "LEFT JOIN barcodes b USING(variant_id) WHERE v.product_id=p.product_id "
                     "AND (v.sku LIKE ? OR b.barcode_value LIKE ?)))")
        params += [f"%{a['q']}%"] * 4
    for key in ("category_id", "status"):
        if a.get(key):
            where.append(f"p.{key}=?")
            params.append(a[key])
    return db.get_db().execute(
        "SELECT p.product_id, p.product_name, p.product_code, p.status, c.category_name, "
        "(SELECT COUNT(*) FROM product_variants v WHERE v.product_id=p.product_id) AS variants, "
        "(SELECT MIN(h.selling_price_paise) FROM price_history h JOIN product_variants v USING(variant_id) "
        " WHERE v.product_id=p.product_id AND h.effective_to IS NULL) AS price "
        "FROM products p JOIN categories c USING(category_id) WHERE " + " AND ".join(where)
        + " ORDER BY " + sorts.get(a.get("sort"), sorts["name"]), params).fetchall()


def get_product(pid):
    return db.get_db().execute("SELECT * FROM products WHERE product_id=?", (pid,)).fetchone()


def price_history(pid):
    return db.get_db().execute(
        "SELECT v.sku, h.* FROM price_history h JOIN product_variants v USING(variant_id) "
        "WHERE v.product_id=? ORDER BY h.effective_from DESC", (pid,)).fetchall()


def variants_of(pid):
    return db.get_db().execute(VARIANTS, (pid,)).fetchall()