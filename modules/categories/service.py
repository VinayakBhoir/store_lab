"""Write operations for categories and subcategories.

Each function receives an open transaction (`tx`) and the submitted form.
With "Skip app validation" ticked, the database constraints are tested instead.
"""
from core.utils import field, new_id, now, require


def _count(tx, table, column, row_id):
    """`table` and `column` are fixed by the caller, never taken from user input."""
    return tx.execute(f"SELECT COUNT(*) FROM {table} WHERE {column}=?", (row_id,)).fetchone()[0]


def _check_parent(tx, parent, sid):
    """Rules for creating a subcategory, or moving it to another category."""
    old = None
    if sid:
        old = tx.execute("SELECT category_id FROM subcategories WHERE subcategory_id=?", (sid,)).fetchone()
        if not old:
            raise ValueError("Subcategory not found")
        if old["category_id"] == parent:
            return  # not moving
    target = tx.execute("SELECT status FROM categories WHERE category_id=?", (parent,)).fetchone()
    if not target:
        raise ValueError("Parent category not found")
    if target["status"] != "ACTIVE":
        raise ValueError("Cannot add or move a subcategory into an inactive category")
    if sid:
        used = _count(tx, "products", "subcategory_id", sid)
        if used:
            raise ValueError(f"Cannot move this subcategory: {used} product(s) use it. Reassign them first")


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
        if parent is not None:
            _check_parent(tx, parent, row_id)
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
    products = _count(tx, "products", column, row_id)
    subs = _count(tx, "subcategories", column, row_id) if table == "categories" else 0
    if products or subs:
        used = f"{products} product(s)" + (f" and {subs} subcategory(ies)" if subs else "")
        raise ValueError(f"Cannot delete: still used by {used}. Remove those first, or set the status to Inactive")
    if tx.execute(f"DELETE FROM {table} WHERE {column}=?", (row_id,)).rowcount != 1:
        raise ValueError("Record not found")