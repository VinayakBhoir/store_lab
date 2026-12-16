from flask import Blueprint, render_template

from core import db
from core import oplog

bp = Blueprint("dashboard", __name__)

REQUIRED = {"products", "product_variants", "categories", "suppliers", "customers",
            "stock_balances", "purchase_orders", "purchase_order_items", "sales"}

# available = saleable - reserved; low stock = available <= reorder level
LOW_STOCK = """
FROM product_variants v
JOIN products p ON p.product_id = v.product_id
LEFT JOIN stock_balances b ON b.variant_id = v.variant_id
WHERE v.status = 'ACTIVE' AND p.status = 'ACTIVE'
  AND COALESCE(b.saleable_qty, 0) - COALESCE(b.reserved_qty, 0) <= v.reorder_level
"""


@bp.app_template_filter("rupees")
def rupees(paise):
    paise = int(paise or 0)
    whole, part = divmod(abs(paise), 100)
    return f"{'-' if paise < 0 else ''}₹{whole:,}.{part:02d}"


@bp.route("/module/dashboard")
def show():
    if not REQUIRED <= set(db.table_names()):
        return render_template("dashboard.html", ready=False, log=oplog.recent())
    conn = db.get_db()

    def one(sql):
        return conn.execute(sql).fetchone()

    counts = {
        label: one(f"SELECT COUNT(*) FROM {table}")[0]
        for label, table in [("Products", "products"), ("Variants", "product_variants"),
                             ("Categories", "categories"), ("Suppliers", "suppliers"),
                             ("Customers", "customers")]
    }
    stock = one(
        "SELECT COALESCE(SUM(saleable_qty),0) AS saleable, "
        "COALESCE(SUM(damaged_qty),0) AS damaged, "
        "COALESCE(SUM(reserved_qty),0) AS reserved, "
        "COALESCE(SUM(total_value_paise),0) AS value, "
        "COALESCE(SUM(saleable_qty < 0),0) AS negative FROM stock_balances"
    )
    low_count = one("SELECT COUNT(*) " + LOW_STOCK)[0]
    low = conn.execute(
        "SELECT v.sku, p.product_name, v.variant_name, v.reorder_level, "
        "COALESCE(b.saleable_qty,0) - COALESCE(b.reserved_qty,0) AS available "
        + LOW_STOCK + " ORDER BY available, v.sku LIMIT 20"
    ).fetchall()
    purchases = conn.execute(
        "SELECT o.po_number, o.order_date, s.supplier_name, o.status, "
        "(SELECT COALESCE(SUM(ordered_qty * expected_unit_cost_paise),0) "
        " FROM purchase_order_items i WHERE i.po_id = o.po_id) AS total "
        "FROM purchase_orders o JOIN suppliers s ON s.supplier_id = o.supplier_id "
        "ORDER BY o.order_date DESC, o.created_at DESC LIMIT 5"
    ).fetchall()
    sales = conn.execute(
        "SELECT invoice_no, sale_date, customer_name_snapshot, grand_total_paise, "
        "payment_status, status FROM sales "
        "ORDER BY sale_date DESC, created_at DESC LIMIT 5"
    ).fetchall()
    return render_template("dashboard.html", ready=True, counts=counts, stock=stock,
                           low=low, low_count=low_count, purchases=purchases,
                           sales=sales, log=oplog.recent())
