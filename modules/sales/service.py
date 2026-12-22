"""Write operations for sales. Each function receives an open transaction (`tx`),
the submitted form (`f`) and the `raw` flag (True when the lab form skips app-level checks)."""
from core.utils import doc_no, field, insert, new_id, now, num, require
from modules.inventory.service import post_movement


def read_lines(tx, f, raw):
    lines, seen = [], set()
    columns = [f.getlist(k) for k in ("variant", "qty", "price", "disc", "gst")]
    for vid, qty, price, disc, gst in zip(*columns):
        if not vid:
            continue
        item = tx.execute(
            "SELECT v.sku, v.status AS vs, p.status AS ps, p.product_name, h.hsn_code, "
            "pr.mrp_paise AS mrp, pr.selling_price_paise AS price FROM product_variants v "
            "JOIN products p USING(product_id) LEFT JOIN hsn_codes h USING(hsn_id) "
            "LEFT JOIN price_history pr ON pr.variant_id=v.variant_id AND pr.effective_to IS NULL "
            "WHERE v.variant_id=?", (vid,)).fetchone()
        if not item:
            raise ValueError("Product variant not found")
        row = {"qty": qty, "price": price, "disc": disc, "gst": gst}
        x = dict(item, vid=vid, qty=num(row, "qty", "Quantity", raw),
                 disc=num(row, "disc", "Discount", raw, 100), rate=num(row, "gst", "GST rate", raw, 100))
        if price.strip():
            x["price"] = num(row, "price", "Price", raw, 100)
        if x["price"] is None:
            raise ValueError(f"{x['sku']} has no selling price")
        x["mrp"] = x["price"] if x["mrp"] is None else x["mrp"]
        if not raw:
            if vid in seen:
                raise ValueError("Add each product only once")
            if x["vs"] != "ACTIVE" or x["ps"] != "ACTIVE":
                raise ValueError(f"{x['sku']} is not active")
            if x["qty"] <= 0:
                raise ValueError("Quantity must be greater than zero")
            if x["price"] > x["mrp"]:
                raise ValueError(f"{x['sku']}: price is above MRP")
            if x["disc"] > x["qty"] * x["price"]:
                raise ValueError(f"{x['sku']}: discount is larger than the line amount")
        seen.add(vid)
        lines.append(x)
    if not lines:
        raise ValueError("Add at least one product")
    return lines


def create_sale(tx, f, raw):
    lines = read_lines(tx, f, raw)
    mode = field(f, "pricing_mode")
    cid = field(f, "customer_id")
    customer = tx.execute("SELECT * FROM customers WHERE customer_id=?", (cid,)).fetchone() if cid else None
    if cid and not raw and (not customer or customer["status"] != "ACTIVE"):
        raise ValueError("Choose an active customer")
    store = tx.execute("SELECT state_code FROM store_profiles").fetchone()
    home = store[0] if store else "27"
    place = customer["state_code"] if customer else home

    # spread the bill discount over lines in proportion to their value
    bill = num(f, "bill_disc", "Bill discount", raw, 100)
    nets = [round(x["qty"] * x["price"] - x["disc"]) for x in lines]
    base, left = sum(nets), bill
    if not raw and bill > base:
        raise ValueError("Bill discount is larger than the bill")
    for i, (x, net) in enumerate(zip(lines, nets)):
        share = left if i == len(lines) - 1 else round(bill * net / base) if base else 0
        left -= share
        net -= share
        if mode == "GST_EXCLUSIVE":
            taxable, tax = net, round(net * x["rate"] / 10000)
        else:
            taxable = round(net * 10000 / (10000 + x["rate"]))
            tax = net - taxable
        parts = (tax // 2, tax - tax // 2, 0) if place == home else (0, 0, tax)
        x.update(discount=x["disc"] + share, taxable=taxable, tax=tax, parts=parts, total=taxable + tax)

    exact = sum(x["total"] for x in lines)
    grand = (exact + 50) // 100 * 100  # round to the nearest rupee
    paid = num(f, "paid", "Amount paid", raw, 100) if field(f, "paid") else grand
    unpaid = grand - paid
    if not raw:
        if paid > grand:
            raise ValueError("Payment is more than the invoice total")
        if unpaid > 0:
            if not customer or not customer["credit_enabled"]:
                raise ValueError("Full payment is required unless the customer has credit enabled")
            # LEGACY: payments is not migrated yet. Imported here to avoid a circular import.
            # When payments is migrated, change to: from modules.payments.service import invoices
            # Imported here to avoid a circular import through the package __init__ files.
            from modules.payments.service import invoices
            due = sum(x["due"] for x in invoices(tx, "customer") if x["party_id"] == cid)
            if due + unpaid > customer["credit_limit_paise"]:
                raise ValueError("This sale exceeds the customer's credit limit")
    status = "PAID" if unpaid <= 0 else "PARTIALLY_PAID" if paid > 0 else "UNPAID"

    sid, stamp = new_id(), now()
    insert(tx, "sales", sid, doc_no("INV"), stamp[:10], cid,
           customer["customer_name"] if customer else "Walk-in customer",
           customer["gstin"] if customer else None, place, mode,
           sum(round(x["qty"] * x["price"]) for x in lines), sum(x["discount"] for x in lines),
           sum(x["tax"] for x in lines), grand - exact, grand, status, "COMPLETED",
           field(f, "key"), "lab", stamp, stamp)
    for x in lines:
        cost = tx.execute("SELECT avg_unit_cost_paise FROM stock_balances WHERE variant_id=?", (x["vid"],)).fetchone()
        insert(tx, "sale_items", new_id(), sid, x["vid"], x["sku"], x["product_name"], x["hsn_code"], x["qty"],
               x["mrp"], x["price"], cost[0] if cost else 0, x["discount"], x["taxable"], x["rate"],
               *x["parts"], x["total"])
        post_movement(tx, x["vid"], "SALE", "SALEABLE", -1, x["qty"], None, "SALE", sid, "Sale", raw)
        insert(tx, "tax_transactions", new_id(), "OUTPUT", "SALE", sid, stamp[:10],
               customer["gstin"] if customer else None, place, x["hsn_code"], x["taxable"], *x["parts"], 0, stamp)
    if paid:
        require(f, raw, "method")
        rid = new_id()
        insert(tx, "receipts", rid, doc_no("RCP"), cid, stamp[:10], field(f, "method"), paid,
               field(f, "reference"), "POSTED", "lab", stamp)
        insert(tx, "payment_allocations", new_id(), "RECEIPT", rid, "SALE", sid, paid, stamp)
    return sid


def cancel_sale(tx, f, raw, sid):
    sale = tx.execute("SELECT * FROM sales WHERE sale_id=?", (sid,)).fetchone()
    if not raw and sale["status"] != "COMPLETED":
        raise ValueError(f"A {sale['status']} sale cannot be cancelled")
    require(f, raw, "reason")
    stamp = now()
    for x in tx.execute("SELECT * FROM sale_items WHERE sale_id=?", (sid,)).fetchall():
        post_movement(tx, x["variant_id"], "CUSTOMER_RETURN", "SALEABLE", 1, x["qty"], x["unit_cost_paise"],
                      "SALE_CANCEL", sid, field(f, "reason"), raw)
        insert(tx, "tax_transactions", new_id(), "OUTPUT", "SALE", sid, stamp[:10], sale["customer_gstin_snapshot"],
               sale["place_of_supply"], x["hsn_code_snapshot"], -x["taxable_paise"], -x["cgst_paise"],
               -x["sgst_paise"], -x["igst_paise"], 0, stamp)
    tx.execute("UPDATE receipts SET status='REVERSED' WHERE receipt_id IN (SELECT source_id FROM payment_allocations "
               "WHERE source_type='RECEIPT' AND target_type='SALE' AND target_id=?)", (sid,))
    tx.execute("UPDATE sales SET status='CANCELLED', payment_status='UNPAID', updated_at=? WHERE sale_id=?",
               (stamp, sid))


def seed_payment_data(tx, f, raw):
    stamp = now()
    for code, name in [("CASH", "Cash"), ("UPI", "UPI"), ("BANK", "Bank transfer")]:
        # financial_accounts.gl_account_id is a real foreign key, so each test account
        # needs its own ledger account (chart_of_accounts row) first.
        tx.execute("INSERT OR IGNORE INTO chart_of_accounts VALUES (?,?,?,'ASSET','DEBIT',NULL,0,'ACTIVE',?)",
                   (f"gl-{code}", f"T-{code}", f"Test {name} ledger", stamp))
        tx.execute("INSERT OR IGNORE INTO financial_accounts VALUES (?,?,?,NULL,NULL,NULL,?,0,'ACTIVE',?,?)",
                   (f"fa-{code}", f"Test {name} account", code, f"gl-{code}", stamp, stamp))
        tx.execute("INSERT OR IGNORE INTO payment_methods VALUES (?,?,?,?,1,?)",
                   (f"pm-{code}", code, name, f"fa-{code}", stamp))