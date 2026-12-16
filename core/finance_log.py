"""Shared snapshot + runner for sales, payments and returns."""
from core import db
from core.tx_runner import DEFAULT_CATCH, run_transaction

CATCH = DEFAULT_CATCH + (ZeroDivisionError,)


def snapshot():
    conn = db.get_db()
    out = {f"{t} rows": conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
           for t in ("sales", "sale_items", "receipts", "payment_allocations", "stock_movements", "tax_transactions",
                     "sale_returns", "sale_return_items", "refunds")}
    for r in conn.execute("SELECT invoice_no, status, payment_status FROM sales"):
        out[f"{r[0]} status"] = f"{r[1]} / {r[2]}"
    for r in conn.execute("SELECT v.sku, b.saleable_qty FROM stock_balances b JOIN product_variants v USING(variant_id)"):
        out[f"{r[0]} stock"] = r[1]
    for table, number_col, column in [("receipts", "receipt_no", "status"),
                                      ("refunds", "refund_no", "status"),
                                      ("supplier_payments", "payment_no", "status"),
                                      ("purchase_invoices", "supplier_invoice_no", "payment_status")]:
        for r in conn.execute(f"SELECT {number_col}, {column} FROM {table}"):
            out[f"{r[0]} {column}"] = r[1]
    return out


def run(operation, work):
    return run_transaction(operation, work, snapshot, catch=CATCH)