"""Write operations for categories and subcategories.

Each function receives an open transaction (`tx`) and the submitted form.
"""
# LEGACY: these helpers still live in products.py.
# When products is migrated, change this to: from store_lab.core.utils import ...
from products_old import field, new_id, now, require


def save(tx, f, kind, table, row_id, parent=None):
    """Create or update a category or subcategory. kind is also the column prefix."""
    raw = "raw" in f
    require(f, raw, "name", "code")
    values = {f"{kind}_name": field(f, "name"), f"{kind}_code": field(f, "code"),
              "description": field(f, "description"), "status": field(f, "status") or "ACTIVE",
              "updated_at": now()}
    if parent is not None:
        values["category_id"] = parent
    if not raw:
        # the database UNIQUE rules are case-sensitive; the app is stricter
        scope, extra = ("AND category_id=?", [parent]) if parent else ("", [])
        for col in (f"{kind}_name", f"{kind}_code"):
            if tx.execute(f"SELECT 1 FROM {table} WHERE lower({col})=lower(?) AND {kind}_id IS NOT ? {scope}",
                          [values[col], row_id] + extra).fetchone():
                raise ValueError(f"'{values[col]}' is already used (ignoring letter case)")
    if row_id:
        sets = ", ".join(f"{c}=?" for c in values)
        if tx.execute(f"UPDATE {table} SET {sets} WHERE {kind}_id=?", [*values.values(), row_id]).rowcount != 1:
            raise ValueError("Record not found")
    else:
        values.update({f"{kind}_id": new_id(), "created_at": now()})
        tx.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                   list(values.values()))


def assign_product(tx, f, cid):
    """Move a product into category `cid` (and optionally one of its subcategories)."""
    raw = "raw" in f
    require(f, raw, "product_id")
    sid = field(f, "sub_id")
    if not raw:
        if not tx.execute("SELECT 1 FROM categories WHERE category_id=? AND status='ACTIVE'", (cid,)).fetchone():
            raise ValueError("Products cannot be assigned to an inactive category")
        if sid and not tx.execute("SELECT 1 FROM subcategories WHERE subcategory_id=? AND category_id=? "
                                  "AND status='ACTIVE'", (sid, cid)).fetchone():
            raise ValueError("Choose an active subcategory of this category")
    done = tx.execute("UPDATE products SET category_id=?, subcategory_id=?, updated_at=? WHERE product_id=?",
                      (cid, sid, now(), field(f, "product_id")))
    if done.rowcount != 1:
        raise ValueError("Product not found")


def delete_record(tx, table, column, row_id):
    """`table` and `column` are chosen by the route, never taken from user input."""
    return tx.execute(f"DELETE FROM {table} WHERE {column}=?", (row_id,))