"""Write operations for products. Each function receives an open transaction (`tx`)."""
from core.utils import field, new_id, now, number, require


def save_price(tx, vid, f, raw):
    mrp, price = number(field(f, "mrp"), raw, 100), number(field(f, "price"), raw, 100)
    old = tx.execute("SELECT mrp_paise, selling_price_paise FROM price_history "
                     "WHERE variant_id=? AND effective_to IS NULL", (vid,)).fetchone()
    if old and tuple(old) == (mrp, price):
        return
    if not raw:
        if mrp is None or price is None:
            raise ValueError("MRP and selling price are both required")
        if price > mrp:
            raise ValueError("Selling price cannot be higher than MRP")
    stamp = now()
    tx.execute("UPDATE price_history SET effective_to=? WHERE variant_id=? AND effective_to IS NULL", (stamp, vid))
    tx.execute("INSERT INTO price_history VALUES (?,?,?,?,?,NULL,?,?,?)",
               (new_id(), vid, mrp, price, stamp, "lab", "Product screen", stamp))


def save_variant(tx, pid, vid, f, raw):
    require(f, raw, "sku", "unit_id")
    values = [field(f, "sku"), field(f, "variant_name"), field(f, "unit_id"),
              number(field(f, "reorder_level") or "0", raw), field(f, "variant_status") or "ACTIVE", now()]
    if vid:
        done = tx.execute("UPDATE product_variants SET sku=?, variant_name=?, unit_id=?, reorder_level=?, "
                          "status=?, updated_at=? WHERE variant_id=? AND product_id=?", values + [vid, pid])
        if done.rowcount != 1:
            raise ValueError("Variant not found")
    else:
        vid = new_id()
        first = not tx.execute("SELECT 1 FROM product_variants WHERE product_id=?", (pid,)).fetchone()
        tx.execute("INSERT INTO product_variants (sku, variant_name, unit_id, reorder_level, status, updated_at, "
                   "variant_id, product_id, is_default_variant, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                   values + [vid, pid, int(first), now()])
    save_price(tx, vid, f, raw)
    if field(f, "barcode"):
        primary = not tx.execute("SELECT 1 FROM barcodes WHERE variant_id=?", (vid,)).fetchone()
        tx.execute("INSERT INTO barcodes VALUES (?,?,?,'INTERNAL','CODE128',?,'ACTIVE',?,?)",
                   (new_id(), vid, field(f, "barcode"), int(primary), now(), now()))


def product_values(tx, f, raw):
    require(f, raw, "product_name", "category_id")
    sub, cat = field(f, "subcategory_id"), field(f, "category_id")
    if sub and not raw and not tx.execute(
            "SELECT 1 FROM subcategories WHERE subcategory_id=? AND category_id=?", (sub, cat)).fetchone():
        raise ValueError("That subcategory does not belong to the selected category")
    return [field(f, "product_name"), field(f, "product_code"), field(f, "description"), cat, sub,
            field(f, "brand_id"), field(f, "status") or "ACTIVE", now()]


def create_product(tx, f, raw, pid):
    tx.execute("INSERT INTO products (product_name, product_code, description, category_id, subcategory_id, "
               "brand_id, status, updated_at, product_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
               product_values(tx, f, raw) + [pid, now()])
    save_variant(tx, pid, None, f, raw)


def update_product(tx, f, raw, pid):
    tx.execute("UPDATE products SET product_name=?, product_code=?, description=?, category_id=?, "
               "subcategory_id=?, brand_id=?, status=?, updated_at=? WHERE product_id=?",
               product_values(tx, f, raw) + [pid])


def delete_product(tx, pid):
    for table in ("barcodes", "price_history"):
        tx.execute(f"DELETE FROM {table} WHERE variant_id IN "
                   "(SELECT variant_id FROM product_variants WHERE product_id=?)", (pid,))
    tx.execute("DELETE FROM product_variants WHERE product_id=?", (pid,))
    tx.execute("DELETE FROM products WHERE product_id=?", (pid,))


def seed_test_data(tx):
    """Insert any missing seed rows. Returns how many rows were added."""
    stamp = now()
    start = tx.total_changes
    for i, name, code, dec in [("u-pcs", "Piece", "PCS", 0), ("u-kg", "Kilogram", "KG", 1)]:
        tx.execute("INSERT OR IGNORE INTO units_of_measurement VALUES (?,?,?,?,'ACTIVE',?,?)", (i, name, code, dec, stamp, stamp))
    for i, name, code in [("c-gen", "General", "GEN"), ("c-ele", "Electronics", "ELEC")]:
        tx.execute("INSERT OR IGNORE INTO categories VALUES (?,?,?,NULL,'ACTIVE',?,?)", (i, name, code, stamp, stamp))
        tx.execute("INSERT OR IGNORE INTO subcategories VALUES (?,?,?,?,NULL,'ACTIVE',?,?)",
                   ("s-" + i, i, name + " items", code + "-1", stamp, stamp))
    tx.execute("INSERT OR IGNORE INTO brands VALUES ('b-test','Test Brand',NULL,NULL,NULL,'ACTIVE',?,?)", (stamp, stamp))
    return tx.total_changes - start
