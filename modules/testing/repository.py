"""Read-only integrity checks for the testing module."""
from core import db

LEDGER = ("(SELECT COALESCE(SUM(qty_in-qty_out),0) FROM stock_movements m "
          "WHERE m.variant_id=b.variant_id AND m.stock_bucket='{}')")

# each query returns the rows that BREAK the rule
CHECKS = {
    "Stock balances match movements":
        f"SELECT variant_id, saleable_qty, damaged_qty FROM stock_balances b WHERE saleable_qty<>{LEDGER.format('SALEABLE')} "
        f"OR damaged_qty<>{LEDGER.format('DAMAGED')}",
    "No negative stock":
        "SELECT variant_id, saleable_qty FROM stock_balances WHERE saleable_qty<0",
    "Quantities are whole numbers":
        "SELECT movement_id, qty_in, qty_out FROM stock_movements WHERE typeof(qty_in)<>'integer' OR typeof(qty_out)<>'integer'",
    "Sale totals match their lines":
        "SELECT s.invoice_no, s.grand_total_paise, SUM(i.line_total_paise)+s.round_off_paise AS from_lines FROM sales s "
        "LEFT JOIN sale_items i USING(sale_id) GROUP BY s.sale_id HAVING from_lines IS NULL "
        "OR s.grand_total_paise<>from_lines OR s.tax_paise<>SUM(i.cgst_paise+i.sgst_paise+i.igst_paise) "
        "OR s.discount_paise<>SUM(i.discount_paise)",
    "Sale tax records match the sale":
        "SELECT invoice_no, status, tax_paise FROM sales s WHERE (SELECT COALESCE(SUM(cgst_paise+sgst_paise+igst_paise),0) "
        "FROM tax_transactions t WHERE t.doc_type='SALE' AND t.doc_id=s.sale_id) "
        "<> CASE WHEN status='CANCELLED' THEN 0 ELSE tax_paise END",
    "Returns do not exceed quantity sold":
        "SELECT i.sale_item_id, i.qty AS sold, SUM(r.qty) AS returned FROM sale_items i "
        "JOIN sale_return_items r ON r.original_sale_item_id=i.sale_item_id GROUP BY i.sale_item_id HAVING returned>sold",
    "Receipts do not exceed quantity ordered":
        "SELECT o.po_number, i.variant_id, i.ordered_qty, SUM(g.received_qty) AS received FROM purchase_order_items i "
        "JOIN purchase_orders o USING(po_id) JOIN goods_receipts r USING(po_id) "
        "JOIN goods_receipt_items g ON g.grn_id=r.grn_id AND g.variant_id=i.variant_id "
        "WHERE r.status='POSTED' GROUP BY i.po_item_id HAVING received>i.ordered_qty",
    "One invoice per goods receipt":
        "SELECT grn_id, COUNT(*) AS invoices FROM purchase_invoices WHERE status='POSTED' GROUP BY grn_id HAVING COUNT(*)>1",
    "Purchase invoice totals match their lines":
        "SELECT p.supplier_invoice_no, p.grand_total_paise, SUM(i.taxable_paise+i.cgst_paise+i.sgst_paise+i.igst_paise) AS from_lines "
        "FROM purchase_invoices p LEFT JOIN purchase_invoice_items i USING(purchase_invoice_id) "
        "GROUP BY p.purchase_invoice_id HAVING from_lines IS NULL OR p.grand_total_paise<>from_lines",
    "Allocations point to real documents":
        "SELECT allocation_id, target_type, target_id FROM payment_allocations WHERE "
        "(target_type='SALE' AND target_id NOT IN (SELECT sale_id FROM sales)) OR "
        "(target_type='PURCHASE_INVOICE' AND target_id NOT IN (SELECT purchase_invoice_id FROM purchase_invoices)) OR "
        "(target_type='SALE_RETURN' AND target_id NOT IN (SELECT sale_return_id FROM sale_returns))",
    # New schema: party_addresses has customer_id and supplier_id columns.
    # Exactly one must be set, and it must point at a real customer/supplier.
    "Addresses belong to a real party":
        "SELECT address_id, customer_id, supplier_id FROM party_addresses WHERE "
        "(customer_id IS NULL) = (supplier_id IS NULL) OR "
        "(customer_id IS NOT NULL AND customer_id NOT IN (SELECT customer_id FROM customers)) OR "
        "(supplier_id IS NOT NULL AND supplier_id NOT IN (SELECT supplier_id FROM suppliers))",
    "Selling price is not above MRP":
        "SELECT variant_id, mrp_paise, selling_price_paise FROM price_history WHERE selling_price_paise>mrp_paise",
    "One current price per variant":
        "SELECT variant_id, COUNT(*) FROM price_history WHERE effective_to IS NULL GROUP BY variant_id HAVING COUNT(*)>1",
}


def sql_checks():
    """Returns [(rule name, rows that break it)] for the database-level rules."""
    conn = db.get_db()
    results = [("Database file integrity",
                [tuple(r) for r in conn.execute("PRAGMA integrity_check") if r[0] != "ok"]),
               ("Foreign keys", [tuple(r) for r in conn.execute("PRAGMA foreign_key_check")])]
    for name, sql in CHECKS.items():
        results.append((name, [tuple(r) for r in conn.execute(sql)]))
    return results