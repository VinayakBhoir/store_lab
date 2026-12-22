-- NOTE: PRAGMA foreign_keys is per-connection in SQLite. Run it on EVERY connection your app opens,
-- not just when this file is applied.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS categories (
 category_id TEXT NOT NULL PRIMARY KEY,
 category_name TEXT NOT NULL UNIQUE,
 category_code TEXT NOT NULL UNIQUE,
 description TEXT,
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subcategories (
 subcategory_id TEXT NOT NULL PRIMARY KEY,
 category_id TEXT NOT NULL,
 subcategory_name TEXT NOT NULL, subcategory_code TEXT NOT NULL,
 description TEXT,
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(category_id) REFERENCES categories(category_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 UNIQUE(category_id,subcategory_code), UNIQUE(category_id,subcategory_name),
 UNIQUE(subcategory_id,category_id)
);

CREATE TABLE IF NOT EXISTS brands (
 brand_id TEXT NOT NULL PRIMARY KEY, brand_name TEXT NOT NULL UNIQUE,
 description TEXT, website TEXT, logo_reference TEXT,
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS manufacturers (
 manufacturer_id TEXT NOT NULL PRIMARY KEY, manufacturer_name TEXT NOT NULL UNIQUE,
 contact_details TEXT, address TEXT, website TEXT,
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS units_of_measurement (
 unit_id TEXT NOT NULL PRIMARY KEY, unit_name TEXT NOT NULL UNIQUE, unit_code TEXT NOT NULL UNIQUE,
 decimal_allowed INTEGER NOT NULL DEFAULT 0 CHECK(decimal_allowed IN (0,1)),
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
 product_id TEXT NOT NULL PRIMARY KEY, product_code TEXT UNIQUE, product_name TEXT NOT NULL,
 description TEXT, category_id TEXT NOT NULL, subcategory_id TEXT, brand_id TEXT,
 manufacturer_id TEXT, hsn_id TEXT,
 product_type TEXT NOT NULL DEFAULT 'STANDARD' CHECK(product_type IN ('STANDARD','COMPOSITE')),
 image_reference TEXT,
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','DISCONTINUED','ARCHIVED')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(category_id) REFERENCES categories(category_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(subcategory_id,category_id) REFERENCES subcategories(subcategory_id,category_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(brand_id) REFERENCES brands(brand_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(manufacturer_id) REFERENCES manufacturers(manufacturer_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(hsn_id) REFERENCES hsn_codes(hsn_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS product_variants (
 variant_id TEXT NOT NULL PRIMARY KEY, product_id TEXT NOT NULL, sku TEXT NOT NULL UNIQUE,
 variant_name TEXT, variant_description TEXT, unit_id TEXT NOT NULL,
 is_default_variant INTEGER NOT NULL DEFAULT 0 CHECK(is_default_variant IN (0,1)),
 reorder_level INTEGER NOT NULL DEFAULT 0 CHECK(reorder_level >= 0),
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(product_id) REFERENCES products(product_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(unit_id) REFERENCES units_of_measurement(unit_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

-- NEW: bill of materials for products with product_type = 'COMPOSITE' (the original had no place to store components)
CREATE TABLE IF NOT EXISTS product_components (
 component_id TEXT NOT NULL PRIMARY KEY, product_id TEXT NOT NULL, component_variant_id TEXT NOT NULL,
 qty INTEGER NOT NULL CHECK(qty > 0), created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(product_id) REFERENCES products(product_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(component_variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 UNIQUE(product_id,component_variant_id)
);

CREATE TABLE IF NOT EXISTS barcodes (
 barcode_id TEXT NOT NULL PRIMARY KEY, variant_id TEXT NOT NULL, barcode_value TEXT NOT NULL UNIQUE,
 barcode_type TEXT NOT NULL CHECK(barcode_type IN ('MANUFACTURER','SUPPLIER','INTERNAL')),
 symbology TEXT NOT NULL CHECK(symbology IN ('CODE128','EAN13','EAN8','UPC_A','UPC_E','QR','OTHER')),
 is_primary INTEGER NOT NULL DEFAULT 0 CHECK(is_primary IN (0,1)),
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS product_attributes (
 attribute_id TEXT NOT NULL PRIMARY KEY, attribute_name TEXT NOT NULL UNIQUE, attribute_code TEXT NOT NULL UNIQUE,
 data_type TEXT NOT NULL DEFAULT 'TEXT' CHECK(data_type IN ('TEXT','NUMBER','PREDEFINED')),
 is_required INTEGER NOT NULL DEFAULT 0 CHECK(is_required IN (0,1)),
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS product_attribute_options (
 option_id TEXT NOT NULL PRIMARY KEY, attribute_id TEXT NOT NULL, option_value TEXT NOT NULL,
 sort_order INTEGER NOT NULL DEFAULT 0,
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(attribute_id) REFERENCES product_attributes(attribute_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 UNIQUE(attribute_id,option_value)
);

CREATE TABLE IF NOT EXISTS variant_attribute_values (
 attribute_value_id TEXT NOT NULL PRIMARY KEY, variant_id TEXT NOT NULL, attribute_id TEXT NOT NULL,
 attribute_value TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(attribute_id) REFERENCES product_attributes(attribute_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 UNIQUE(variant_id,attribute_id)
);

CREATE TABLE IF NOT EXISTS stock_balances (
 variant_id TEXT NOT NULL PRIMARY KEY,
 saleable_qty INTEGER NOT NULL DEFAULT 0 CHECK(saleable_qty >= 0),            -- FIX: was unchecked, allowed negative stock
 damaged_qty INTEGER NOT NULL DEFAULT 0 CHECK(damaged_qty >= 0),
 reserved_qty INTEGER NOT NULL DEFAULT 0 CHECK(reserved_qty >= 0),
 avg_unit_cost_paise INTEGER NOT NULL DEFAULT 0 CHECK(avg_unit_cost_paise >= 0),
 total_value_paise INTEGER NOT NULL DEFAULT 0 CHECK(total_value_paise >= 0),  -- FIX: was unchecked
 last_movement_at TEXT, updated_at TEXT NOT NULL,
 CHECK(reserved_qty <= saleable_qty),                                         -- FIX: cannot reserve more than is saleable
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS stock_movements (
 movement_id TEXT NOT NULL PRIMARY KEY, variant_id TEXT NOT NULL,
 movement_type TEXT NOT NULL CHECK(movement_type IN ('OPENING_STOCK','PURCHASE_RECEIPT','SALE','CUSTOMER_RETURN','PURCHASE_RETURN','DAMAGE','LOSS','FOUND_STOCK','STOCK_ADJUSTMENT','INTERNAL_USE')),
 stock_bucket TEXT NOT NULL DEFAULT 'SALEABLE' CHECK(stock_bucket IN ('SALEABLE','DAMAGED')),
 qty_in INTEGER NOT NULL DEFAULT 0 CHECK(qty_in >= 0), qty_out INTEGER NOT NULL DEFAULT 0 CHECK(qty_out >= 0),
 unit_cost_paise INTEGER NOT NULL DEFAULT 0 CHECK(unit_cost_paise >= 0),
 reference_type TEXT, reference_id TEXT, reason TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 CHECK(NOT (qty_in > 0 AND qty_out > 0)),
 CHECK(qty_in > 0 OR qty_out > 0)                                             -- FIX: a movement of zero units is meaningless
);

CREATE TABLE IF NOT EXISTS stock_adjustments (
 adjustment_id TEXT NOT NULL PRIMARY KEY, adjustment_no TEXT NOT NULL UNIQUE, adjustment_date TEXT NOT NULL,
 reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','POSTED','CANCELLED')),
 approved_by TEXT, notes TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(approved_by) REFERENCES users(user_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS stock_adjustment_items (
 adjustment_item_id TEXT NOT NULL PRIMARY KEY, adjustment_id TEXT NOT NULL, variant_id TEXT NOT NULL,
 stock_bucket TEXT NOT NULL DEFAULT 'SALEABLE' CHECK(stock_bucket IN ('SALEABLE','DAMAGED')),
 qty_change INTEGER NOT NULL CHECK(qty_change <> 0), unit_cost_paise INTEGER NOT NULL DEFAULT 0 CHECK(unit_cost_paise >= 0),
 FOREIGN KEY(adjustment_id) REFERENCES stock_adjustments(adjustment_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS stock_counts (
 count_id TEXT NOT NULL PRIMARY KEY, count_no TEXT NOT NULL UNIQUE, count_date TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','IN_PROGRESS','COMPLETED','CANCELLED')),
 notes TEXT, completed_by TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stock_count_items (
 count_item_id TEXT NOT NULL PRIMARY KEY, count_id TEXT NOT NULL, variant_id TEXT NOT NULL,
 system_qty INTEGER NOT NULL, counted_qty INTEGER NOT NULL CHECK(counted_qty >= 0), variance_qty INTEGER NOT NULL,
 CHECK(variance_qty = counted_qty - system_qty),                              -- FIX: keep derived column consistent
 FOREIGN KEY(count_id) REFERENCES stock_counts(count_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 UNIQUE(count_id,variant_id)
);

CREATE TABLE IF NOT EXISTS purchase_orders (
 po_id TEXT NOT NULL PRIMARY KEY, po_number TEXT NOT NULL UNIQUE, supplier_id TEXT NOT NULL,
 order_date TEXT NOT NULL, expected_date TEXT,
 status TEXT NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','ORDERED','PARTIALLY_RECEIVED','RECEIVED','CANCELLED')),
 notes TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(supplier_id) REFERENCES suppliers(supplier_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS purchase_order_items (
 po_item_id TEXT NOT NULL PRIMARY KEY, po_id TEXT NOT NULL, variant_id TEXT NOT NULL,
 ordered_qty INTEGER NOT NULL CHECK(ordered_qty > 0), expected_unit_cost_paise INTEGER NOT NULL CHECK(expected_unit_cost_paise >= 0),
 FOREIGN KEY(po_id) REFERENCES purchase_orders(po_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 UNIQUE(po_id,variant_id)
);

CREATE TABLE IF NOT EXISTS goods_receipts (
 grn_id TEXT NOT NULL PRIMARY KEY, grn_number TEXT NOT NULL UNIQUE, po_id TEXT, supplier_id TEXT NOT NULL,
 received_date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','POSTED','CANCELLED')),
 notes TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(po_id) REFERENCES purchase_orders(po_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(supplier_id) REFERENCES suppliers(supplier_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS goods_receipt_items (
 grn_item_id TEXT NOT NULL PRIMARY KEY, grn_id TEXT NOT NULL, variant_id TEXT NOT NULL,
 received_qty INTEGER NOT NULL CHECK(received_qty >= 0), rejected_qty INTEGER NOT NULL DEFAULT 0 CHECK(rejected_qty >= 0),
 rejection_reason TEXT,
 CHECK(rejected_qty <= received_qty),                                         -- FIX: cannot reject more than received
 FOREIGN KEY(grn_id) REFERENCES goods_receipts(grn_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS purchase_invoices (
 purchase_invoice_id TEXT NOT NULL PRIMARY KEY, supplier_invoice_no TEXT NOT NULL, supplier_id TEXT NOT NULL,
 grn_id TEXT, invoice_date TEXT NOT NULL, subtotal_paise INTEGER NOT NULL CHECK(subtotal_paise >= 0),
 discount_paise INTEGER NOT NULL DEFAULT 0 CHECK(discount_paise >= 0), tax_paise INTEGER NOT NULL DEFAULT 0 CHECK(tax_paise >= 0),
 landed_cost_paise INTEGER NOT NULL DEFAULT 0 CHECK(landed_cost_paise >= 0), grand_total_paise INTEGER NOT NULL CHECK(grand_total_paise >= 0),
 payment_status TEXT NOT NULL DEFAULT 'UNPAID' CHECK(payment_status IN ('UNPAID','PARTIALLY_PAID','PAID')),
 status TEXT NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','POSTED','CANCELLED')),
 created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(grn_id) REFERENCES goods_receipts(grn_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(supplier_id) REFERENCES suppliers(supplier_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 UNIQUE(supplier_id,supplier_invoice_no)
);

CREATE TABLE IF NOT EXISTS purchase_invoice_items (
 purchase_item_id TEXT NOT NULL PRIMARY KEY, purchase_invoice_id TEXT NOT NULL, variant_id TEXT NOT NULL,
 product_name_snapshot TEXT NOT NULL, hsn_code_snapshot TEXT, qty INTEGER NOT NULL CHECK(qty > 0),
 unit_cost_paise INTEGER NOT NULL CHECK(unit_cost_paise >= 0), discount_paise INTEGER NOT NULL DEFAULT 0 CHECK(discount_paise >= 0),
 taxable_paise INTEGER NOT NULL CHECK(taxable_paise >= 0), gst_rate_bps INTEGER NOT NULL DEFAULT 0 CHECK(gst_rate_bps >= 0),
 cgst_paise INTEGER NOT NULL DEFAULT 0 CHECK(cgst_paise >= 0), sgst_paise INTEGER NOT NULL DEFAULT 0 CHECK(sgst_paise >= 0),
 igst_paise INTEGER NOT NULL DEFAULT 0 CHECK(igst_paise >= 0), itc_eligible INTEGER NOT NULL DEFAULT 1 CHECK(itc_eligible IN (0,1)),
 CHECK(NOT (igst_paise > 0 AND (cgst_paise > 0 OR sgst_paise > 0))),          -- FIX: GST is either intra-state (CGST+SGST) or inter-state (IGST)
 FOREIGN KEY(purchase_invoice_id) REFERENCES purchase_invoices(purchase_invoice_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS purchase_returns (
 purchase_return_id TEXT NOT NULL PRIMARY KEY, debit_note_no TEXT NOT NULL UNIQUE, purchase_invoice_id TEXT,
 supplier_id TEXT NOT NULL, return_date TEXT NOT NULL, total_paise INTEGER NOT NULL CHECK(total_paise >= 0),
 reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'POSTED' CHECK(status IN ('DRAFT','POSTED','CANCELLED')),
 created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 FOREIGN KEY(purchase_invoice_id) REFERENCES purchase_invoices(purchase_invoice_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(supplier_id) REFERENCES suppliers(supplier_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS purchase_return_items (
 purchase_return_item_id TEXT NOT NULL PRIMARY KEY, purchase_return_id TEXT NOT NULL, variant_id TEXT NOT NULL,
 qty INTEGER NOT NULL CHECK(qty > 0), unit_cost_paise INTEGER NOT NULL CHECK(unit_cost_paise >= 0),
 tax_paise INTEGER NOT NULL DEFAULT 0 CHECK(tax_paise >= 0),
 FOREIGN KEY(purchase_return_id) REFERENCES purchase_returns(purchase_return_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS draft_carts (
 cart_id TEXT NOT NULL PRIMARY KEY, user_id TEXT NOT NULL, customer_id TEXT,
 pricing_mode TEXT NOT NULL DEFAULT 'GST_INCLUSIVE' CHECK(pricing_mode IN ('GST_INCLUSIVE','GST_EXCLUSIVE')),
 notes TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(user_id) REFERENCES users(user_id) ON UPDATE NO ACTION ON DELETE RESTRICT,           -- FIX: missing FK
 FOREIGN KEY(customer_id) REFERENCES customers(customer_id) ON UPDATE NO ACTION ON DELETE RESTRICT -- FIX: missing FK
);

CREATE TABLE IF NOT EXISTS draft_cart_items (
 cart_item_id TEXT NOT NULL PRIMARY KEY, cart_id TEXT NOT NULL, variant_id TEXT NOT NULL,
 qty INTEGER NOT NULL CHECK(qty > 0), unit_price_paise INTEGER NOT NULL CHECK(unit_price_paise >= 0),
 discount_paise INTEGER NOT NULL DEFAULT 0 CHECK(discount_paise >= 0),
 FOREIGN KEY(cart_id) REFERENCES draft_carts(cart_id) ON UPDATE NO ACTION ON DELETE CASCADE,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 UNIQUE(cart_id,variant_id)
);

CREATE TABLE IF NOT EXISTS sales (
 sale_id TEXT NOT NULL PRIMARY KEY, invoice_no TEXT NOT NULL UNIQUE, sale_date TEXT NOT NULL, customer_id TEXT,
 customer_name_snapshot TEXT NOT NULL, customer_gstin_snapshot TEXT, place_of_supply TEXT NOT NULL,
 pricing_mode TEXT NOT NULL DEFAULT 'GST_INCLUSIVE' CHECK(pricing_mode IN ('GST_INCLUSIVE','GST_EXCLUSIVE')),
 subtotal_paise INTEGER NOT NULL CHECK(subtotal_paise >= 0), discount_paise INTEGER NOT NULL DEFAULT 0 CHECK(discount_paise >= 0),
 tax_paise INTEGER NOT NULL DEFAULT 0 CHECK(tax_paise >= 0), round_off_paise INTEGER NOT NULL DEFAULT 0,
 grand_total_paise INTEGER NOT NULL CHECK(grand_total_paise >= 0),
 payment_status TEXT NOT NULL DEFAULT 'PAID' CHECK(payment_status IN ('UNPAID','PARTIALLY_PAID','PAID')),
 status TEXT NOT NULL DEFAULT 'COMPLETED' CHECK(status IN ('DRAFT','COMPLETED','PARTIALLY_RETURNED','RETURNED','CANCELLED')),
 idempotency_key TEXT NOT NULL UNIQUE, created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(customer_id) REFERENCES customers(customer_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS sale_items (
 sale_item_id TEXT NOT NULL PRIMARY KEY, sale_id TEXT NOT NULL, variant_id TEXT NOT NULL,
 sku_snapshot TEXT NOT NULL, product_name_snapshot TEXT NOT NULL, hsn_code_snapshot TEXT, qty INTEGER NOT NULL CHECK(qty > 0),
 mrp_paise INTEGER NOT NULL CHECK(mrp_paise >= 0), unit_price_paise INTEGER NOT NULL CHECK(unit_price_paise >= 0),
 unit_cost_paise INTEGER NOT NULL CHECK(unit_cost_paise >= 0), discount_paise INTEGER NOT NULL DEFAULT 0 CHECK(discount_paise >= 0),
 taxable_paise INTEGER NOT NULL CHECK(taxable_paise >= 0), gst_rate_bps INTEGER NOT NULL DEFAULT 0 CHECK(gst_rate_bps >= 0),
 cgst_paise INTEGER NOT NULL DEFAULT 0 CHECK(cgst_paise >= 0), sgst_paise INTEGER NOT NULL DEFAULT 0 CHECK(sgst_paise >= 0),
 igst_paise INTEGER NOT NULL DEFAULT 0 CHECK(igst_paise >= 0), line_total_paise INTEGER NOT NULL CHECK(line_total_paise >= 0),
 CHECK(NOT (igst_paise > 0 AND (cgst_paise > 0 OR sgst_paise > 0))),          -- FIX: CGST/SGST and IGST are mutually exclusive
 FOREIGN KEY(sale_id) REFERENCES sales(sale_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS sale_returns (
 sale_return_id TEXT NOT NULL PRIMARY KEY, credit_note_no TEXT NOT NULL UNIQUE, original_sale_id TEXT NOT NULL,
 customer_id TEXT, return_date TEXT NOT NULL, total_refund_paise INTEGER NOT NULL CHECK(total_refund_paise >= 0),
 reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'COMPLETED' CHECK(status IN ('DRAFT','COMPLETED','CANCELLED')),
 created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 FOREIGN KEY(original_sale_id) REFERENCES sales(sale_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(customer_id) REFERENCES customers(customer_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS sale_return_items (
 sale_return_item_id TEXT NOT NULL PRIMARY KEY, sale_return_id TEXT NOT NULL, original_sale_item_id TEXT NOT NULL,
 variant_id TEXT NOT NULL, qty INTEGER NOT NULL CHECK(qty > 0),
 item_condition TEXT NOT NULL CHECK(item_condition IN ('SALEABLE','DAMAGED')),
 refund_paise INTEGER NOT NULL CHECK(refund_paise >= 0), tax_paise INTEGER NOT NULL DEFAULT 0 CHECK(tax_paise >= 0),
 FOREIGN KEY(sale_return_id) REFERENCES sale_returns(sale_return_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(original_sale_item_id) REFERENCES sale_items(sale_item_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS sale_exchanges (
 exchange_id TEXT NOT NULL PRIMARY KEY, original_sale_id TEXT NOT NULL, sale_return_id TEXT NOT NULL,
 new_sale_id TEXT NOT NULL, net_difference_paise INTEGER NOT NULL, exchange_date TEXT NOT NULL,
 created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 FOREIGN KEY(original_sale_id) REFERENCES sales(sale_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(sale_return_id) REFERENCES sale_returns(sale_return_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(new_sale_id) REFERENCES sales(sale_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS price_history (
 price_history_id TEXT NOT NULL PRIMARY KEY, variant_id TEXT NOT NULL, mrp_paise INTEGER NOT NULL CHECK(mrp_paise >= 0),
 selling_price_paise INTEGER NOT NULL CHECK(selling_price_paise >= 0), effective_from TEXT NOT NULL, effective_to TEXT,
 changed_by TEXT, change_reason TEXT, created_at TEXT NOT NULL,
 CHECK(effective_to IS NULL OR effective_to >= effective_from),
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS price_lists (
 price_list_id TEXT NOT NULL PRIMARY KEY, name TEXT NOT NULL UNIQUE,
 list_type TEXT NOT NULL CHECK(list_type IN ('RETAIL','BULK','B2B','TEAM')),
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS price_list_items (
 price_list_item_id TEXT NOT NULL PRIMARY KEY, price_list_id TEXT NOT NULL, variant_id TEXT NOT NULL,
 price_paise INTEGER NOT NULL CHECK(price_paise >= 0), updated_at TEXT NOT NULL,
 FOREIGN KEY(price_list_id) REFERENCES price_lists(price_list_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 UNIQUE(price_list_id,variant_id)
);

CREATE TABLE IF NOT EXISTS discount_rules (
 discount_rule_id TEXT NOT NULL PRIMARY KEY, name TEXT NOT NULL,
 scope TEXT NOT NULL CHECK(scope IN ('LINE','BILL')),
 discount_type TEXT NOT NULL CHECK(discount_type IN ('PERCENT_BPS','FLAT_PAISE')),
 discount_value INTEGER NOT NULL CHECK(discount_value > 0), max_discount_paise INTEGER CHECK(max_discount_paise >= 0),
 min_bill_paise INTEGER NOT NULL DEFAULT 0 CHECK(min_bill_paise >= 0),
 valid_from TEXT NOT NULL, valid_to TEXT, status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 CHECK(discount_type <> 'PERCENT_BPS' OR discount_value <= 10000),            -- FIX: a percentage discount cannot exceed 100%
 CHECK(valid_to IS NULL OR valid_to >= valid_from)
);

CREATE TABLE IF NOT EXISTS customers (
 customer_id TEXT NOT NULL PRIMARY KEY, customer_code TEXT NOT NULL UNIQUE, customer_name TEXT NOT NULL,
 customer_type TEXT NOT NULL DEFAULT 'INDIVIDUAL' CHECK(customer_type IN ('INDIVIDUAL','BUSINESS')),
 phone TEXT, email TEXT, gstin TEXT CHECK(gstin IS NULL OR length(gstin) = 15), state_code TEXT NOT NULL DEFAULT '27',
 credit_enabled INTEGER NOT NULL DEFAULT 0 CHECK(credit_enabled IN (0,1)),
 credit_limit_paise INTEGER NOT NULL DEFAULT 0 CHECK(credit_limit_paise >= 0),
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS suppliers (
 supplier_id TEXT NOT NULL PRIMARY KEY, supplier_code TEXT NOT NULL UNIQUE, supplier_name TEXT NOT NULL,
 contact_person TEXT, phone TEXT, email TEXT, gstin TEXT CHECK(gstin IS NULL OR length(gstin) = 15), state_code TEXT NOT NULL DEFAULT '27',
 payment_terms_days INTEGER NOT NULL DEFAULT 0 CHECK(payment_terms_days >= 0),
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

-- FIX: the original used party_type + party_id with no way to enforce a foreign key.
-- Now there is one real FK column per party type, and exactly one must be set.
CREATE TABLE IF NOT EXISTS party_addresses (
 address_id TEXT NOT NULL PRIMARY KEY,
 customer_id TEXT, supplier_id TEXT,
 address_type TEXT NOT NULL DEFAULT 'BILLING' CHECK(address_type IN ('BILLING','SHIPPING','BOTH')),
 line1 TEXT NOT NULL, line2 TEXT, city TEXT NOT NULL, state TEXT NOT NULL, state_code TEXT NOT NULL,
 postal_code TEXT, is_default INTEGER NOT NULL DEFAULT 0 CHECK(is_default IN (0,1)),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 CHECK((customer_id IS NOT NULL AND supplier_id IS NULL) OR (customer_id IS NULL AND supplier_id IS NOT NULL)),
 FOREIGN KEY(customer_id) REFERENCES customers(customer_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(supplier_id) REFERENCES suppliers(supplier_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS supplier_variant_mappings (
 mapping_id TEXT NOT NULL PRIMARY KEY, supplier_id TEXT NOT NULL, variant_id TEXT NOT NULL,
 supplier_sku TEXT, last_purchase_cost_paise INTEGER NOT NULL DEFAULT 0 CHECK(last_purchase_cost_paise >= 0),
 lead_time_days INTEGER NOT NULL DEFAULT 0 CHECK(lead_time_days >= 0), updated_at TEXT NOT NULL,
 FOREIGN KEY(supplier_id) REFERENCES suppliers(supplier_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(variant_id) REFERENCES product_variants(variant_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 UNIQUE(supplier_id,variant_id)
);

CREATE TABLE IF NOT EXISTS payment_methods (
 payment_method_id TEXT NOT NULL PRIMARY KEY, method_code TEXT NOT NULL UNIQUE, method_name TEXT NOT NULL,
 financial_account_id TEXT NOT NULL, is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),
 created_at TEXT NOT NULL,
 FOREIGN KEY(financial_account_id) REFERENCES financial_accounts(financial_account_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS receipts (
 receipt_id TEXT NOT NULL PRIMARY KEY, receipt_no TEXT NOT NULL UNIQUE, customer_id TEXT, receipt_date TEXT NOT NULL,
 payment_method_id TEXT NOT NULL, amount_paise INTEGER NOT NULL CHECK(amount_paise > 0), reference_no TEXT,
 status TEXT NOT NULL DEFAULT 'POSTED' CHECK(status IN ('POSTED','REVERSED')),
 created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 FOREIGN KEY(customer_id) REFERENCES customers(customer_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(payment_method_id) REFERENCES payment_methods(payment_method_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS supplier_payments (
 payment_id TEXT NOT NULL PRIMARY KEY, payment_no TEXT NOT NULL UNIQUE, supplier_id TEXT NOT NULL,
 payment_date TEXT NOT NULL, payment_method_id TEXT NOT NULL, amount_paise INTEGER NOT NULL CHECK(amount_paise > 0),
 reference_no TEXT, status TEXT NOT NULL DEFAULT 'POSTED' CHECK(status IN ('POSTED','REVERSED')),
 created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 FOREIGN KEY(supplier_id) REFERENCES suppliers(supplier_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(payment_method_id) REFERENCES payment_methods(payment_method_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS refunds (
 refund_id TEXT NOT NULL PRIMARY KEY, refund_no TEXT NOT NULL UNIQUE, sale_return_id TEXT NOT NULL,
 customer_id TEXT, refund_date TEXT NOT NULL, payment_method_id TEXT NOT NULL,
 amount_paise INTEGER NOT NULL CHECK(amount_paise > 0), reference_no TEXT,
 status TEXT NOT NULL DEFAULT 'POSTED' CHECK(status IN ('POSTED','REVERSED')),
 created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 FOREIGN KEY(sale_return_id) REFERENCES sale_returns(sale_return_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(customer_id) REFERENCES customers(customer_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(payment_method_id) REFERENCES payment_methods(payment_method_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

-- Polymorphic by design (source/target can be several tables), so SQLite cannot enforce FKs here.
-- Validate in the application layer or add triggers.
CREATE TABLE IF NOT EXISTS payment_allocations (
 allocation_id TEXT NOT NULL PRIMARY KEY,
 source_type TEXT NOT NULL CHECK(source_type IN ('RECEIPT','SUPPLIER_PAYMENT','REFUND')),
 source_id TEXT NOT NULL,
 target_type TEXT NOT NULL CHECK(target_type IN ('SALE','PURCHASE_INVOICE','SALE_RETURN')),
 target_id TEXT NOT NULL, allocated_paise INTEGER NOT NULL CHECK(allocated_paise > 0), created_at TEXT NOT NULL,
 UNIQUE(source_type,source_id,target_type,target_id)                           -- FIX: prevents double allocation of the same pair
);

CREATE TABLE IF NOT EXISTS financial_accounts (
 financial_account_id TEXT NOT NULL PRIMARY KEY, account_name TEXT NOT NULL UNIQUE,
 account_type TEXT NOT NULL CHECK(account_type IN ('CASH','BANK','UPI','CARD_SETTLEMENT')),
 bank_name TEXT, account_no_masked TEXT, ifsc_code TEXT, gl_account_id TEXT NOT NULL,
 opening_balance_paise INTEGER NOT NULL DEFAULT 0,
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 FOREIGN KEY(gl_account_id) REFERENCES chart_of_accounts(gl_account_id) ON UPDATE NO ACTION ON DELETE RESTRICT -- FIX: missing FK
);

CREATE TABLE IF NOT EXISTS expense_categories (
 expense_category_id TEXT NOT NULL PRIMARY KEY, category_name TEXT NOT NULL UNIQUE, gl_account_id TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')), created_at TEXT NOT NULL,
 FOREIGN KEY(gl_account_id) REFERENCES chart_of_accounts(gl_account_id) ON UPDATE NO ACTION ON DELETE RESTRICT -- FIX: missing FK
);

CREATE TABLE IF NOT EXISTS expenses (
 expense_id TEXT NOT NULL PRIMARY KEY, expense_no TEXT NOT NULL UNIQUE, expense_category_id TEXT NOT NULL,
 expense_date TEXT NOT NULL, amount_paise INTEGER NOT NULL CHECK(amount_paise > 0), financial_account_id TEXT NOT NULL,
 paid_to TEXT, description TEXT, attachment_ref TEXT, status TEXT NOT NULL DEFAULT 'POSTED' CHECK(status IN ('POSTED','REVERSED')),
 created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 FOREIGN KEY(expense_category_id) REFERENCES expense_categories(expense_category_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(financial_account_id) REFERENCES financial_accounts(financial_account_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS owner_drawings (
 drawing_id TEXT NOT NULL PRIMARY KEY, drawing_date TEXT NOT NULL, amount_paise INTEGER NOT NULL CHECK(amount_paise > 0),
 financial_account_id TEXT NOT NULL, notes TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 FOREIGN KEY(financial_account_id) REFERENCES financial_accounts(financial_account_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS day_closings (
 closing_id TEXT NOT NULL PRIMARY KEY, business_date TEXT NOT NULL UNIQUE, opening_cash_paise INTEGER NOT NULL,
 cash_sales_paise INTEGER NOT NULL DEFAULT 0, cash_refunds_paise INTEGER NOT NULL DEFAULT 0,
 cash_expenses_paise INTEGER NOT NULL DEFAULT 0, cash_drawings_paise INTEGER NOT NULL DEFAULT 0,
 expected_cash_paise INTEGER NOT NULL, actual_cash_paise INTEGER NOT NULL, variance_paise INTEGER NOT NULL,
 upi_total_paise INTEGER NOT NULL DEFAULT 0, card_total_paise INTEGER NOT NULL DEFAULT 0,
 status TEXT NOT NULL DEFAULT 'CLOSED' CHECK(status IN ('OPEN','CLOSED','ADJUSTED')),
 closed_by TEXT NOT NULL, created_at TEXT NOT NULL,
 CHECK(variance_paise = actual_cash_paise - expected_cash_paise)               -- FIX: keep derived column consistent
);

CREATE TABLE IF NOT EXISTS bank_reconciliations (
 reconciliation_id TEXT NOT NULL PRIMARY KEY, financial_account_id TEXT NOT NULL, statement_date TEXT NOT NULL,
 statement_balance_paise INTEGER NOT NULL, book_balance_paise INTEGER NOT NULL,
 status TEXT NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','RECONCILED')),
 created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 FOREIGN KEY(financial_account_id) REFERENCES financial_accounts(financial_account_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS chart_of_accounts (
 gl_account_id TEXT NOT NULL PRIMARY KEY, account_code TEXT NOT NULL UNIQUE, account_name TEXT NOT NULL UNIQUE,
 account_group TEXT NOT NULL CHECK(account_group IN ('ASSET','LIABILITY','EQUITY','INCOME','EXPENSE')),
 normal_balance TEXT NOT NULL CHECK(normal_balance IN ('DEBIT','CREDIT')), parent_gl_account_id TEXT,
 is_system INTEGER NOT NULL DEFAULT 0 CHECK(is_system IN (0,1)),
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')), created_at TEXT NOT NULL,
 FOREIGN KEY(parent_gl_account_id) REFERENCES chart_of_accounts(gl_account_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS accounting_periods (
 period_id TEXT NOT NULL PRIMARY KEY, fy_id TEXT NOT NULL, period_name TEXT NOT NULL,
 start_date TEXT NOT NULL, end_date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','LOCKED','CLOSED')),
 CHECK(end_date >= start_date),
 FOREIGN KEY(fy_id) REFERENCES financial_years(fy_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 UNIQUE(fy_id,period_name)
);

CREATE TABLE IF NOT EXISTS journal_entries (
 journal_id TEXT NOT NULL PRIMARY KEY, journal_no TEXT NOT NULL UNIQUE, entry_date TEXT NOT NULL,
 reference_type TEXT NOT NULL, reference_id TEXT NOT NULL, narration TEXT,
 status TEXT NOT NULL DEFAULT 'POSTED' CHECK(status IN ('DRAFT','POSTED','REVERSED')),
 reversed_by_journal_id TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 FOREIGN KEY(reversed_by_journal_id) REFERENCES journal_entries(journal_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

-- Polymorphic party_id (customer or supplier) cannot carry a real FK; validate in the app.
CREATE TABLE IF NOT EXISTS journal_lines (
 journal_line_id TEXT NOT NULL PRIMARY KEY, journal_id TEXT NOT NULL, gl_account_id TEXT NOT NULL,
 debit_paise INTEGER NOT NULL DEFAULT 0 CHECK(debit_paise >= 0),
 credit_paise INTEGER NOT NULL DEFAULT 0 CHECK(credit_paise >= 0),
 party_type TEXT CHECK(party_type IS NULL OR party_type IN ('CUSTOMER','SUPPLIER')), party_id TEXT,
 FOREIGN KEY(journal_id) REFERENCES journal_entries(journal_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(gl_account_id) REFERENCES chart_of_accounts(gl_account_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 CHECK(NOT (debit_paise > 0 AND credit_paise > 0)),
 CHECK(debit_paise > 0 OR credit_paise > 0),                                   -- FIX: a line must carry an amount
 CHECK((party_type IS NULL) = (party_id IS NULL))                              -- FIX: type and id go together
);

CREATE TABLE IF NOT EXISTS tax_categories (
 tax_category_id TEXT NOT NULL PRIMARY KEY, category_name TEXT NOT NULL UNIQUE,
 tax_type TEXT NOT NULL DEFAULT 'GST' CHECK(tax_type IN ('GST','EXEMPT','NIL_RATED','NON_GST')),
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')), created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tax_rates (
 tax_rate_id TEXT NOT NULL PRIMARY KEY, tax_category_id TEXT NOT NULL,
 total_rate_bps INTEGER NOT NULL CHECK(total_rate_bps >= 0), cgst_rate_bps INTEGER NOT NULL CHECK(cgst_rate_bps >= 0),
 sgst_rate_bps INTEGER NOT NULL CHECK(sgst_rate_bps >= 0), igst_rate_bps INTEGER NOT NULL CHECK(igst_rate_bps >= 0),
 effective_from TEXT NOT NULL, effective_to TEXT, created_at TEXT NOT NULL,
 CHECK(cgst_rate_bps + sgst_rate_bps = total_rate_bps),                        -- FIX: rate components must add up
 CHECK(igst_rate_bps = total_rate_bps),
 CHECK(effective_to IS NULL OR effective_to >= effective_from),
 FOREIGN KEY(tax_category_id) REFERENCES tax_categories(tax_category_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS hsn_codes (
 hsn_id TEXT NOT NULL PRIMARY KEY, hsn_code TEXT NOT NULL UNIQUE, description TEXT NOT NULL,
 default_tax_category_id TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
 created_at TEXT NOT NULL,
 FOREIGN KEY(default_tax_category_id) REFERENCES tax_categories(tax_category_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS tax_transactions (
 tax_txn_id TEXT NOT NULL PRIMARY KEY, direction TEXT NOT NULL CHECK(direction IN ('OUTPUT','INPUT')),
 doc_type TEXT NOT NULL CHECK(doc_type IN ('SALE','SALE_RETURN','PURCHASE_INVOICE','PURCHASE_RETURN')),
 doc_id TEXT NOT NULL, doc_date TEXT NOT NULL, party_gstin TEXT, place_of_supply TEXT NOT NULL, hsn_code TEXT,
 taxable_paise INTEGER NOT NULL, cgst_paise INTEGER NOT NULL DEFAULT 0, sgst_paise INTEGER NOT NULL DEFAULT 0,
 igst_paise INTEGER NOT NULL DEFAULT 0, itc_eligible INTEGER NOT NULL DEFAULT 0 CHECK(itc_eligible IN (0,1)),
 created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS store_profiles (
 store_id TEXT NOT NULL PRIMARY KEY, store_name TEXT NOT NULL, legal_name TEXT NOT NULL,
 gstin TEXT CHECK(gstin IS NULL OR length(gstin) = 15),
 state_code TEXT NOT NULL, address TEXT NOT NULL, phone TEXT, email TEXT, logo_ref TEXT, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS financial_years (
 fy_id TEXT NOT NULL PRIMARY KEY, fy_code TEXT NOT NULL UNIQUE, start_date TEXT NOT NULL, end_date TEXT NOT NULL,
 is_current INTEGER NOT NULL DEFAULT 0 CHECK(is_current IN (0,1)),
 status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','CLOSED')),
 CHECK(end_date > start_date)
);

CREATE TABLE IF NOT EXISTS document_sequences (
 sequence_id TEXT NOT NULL PRIMARY KEY, sequence_type TEXT NOT NULL, prefix TEXT NOT NULL, fy_id TEXT,
 next_number INTEGER NOT NULL DEFAULT 1 CHECK(next_number > 0), number_width INTEGER NOT NULL DEFAULT 6 CHECK(number_width > 0),
 updated_at TEXT NOT NULL,
 FOREIGN KEY(fy_id) REFERENCES financial_years(fy_id) ON UPDATE NO ACTION ON DELETE RESTRICT
 -- FIX: UNIQUE(sequence_type,fy_id) removed; it did not protect rows where fy_id IS NULL
 -- (NULLs are distinct in SQLite). Replaced by a unique index below.
);

CREATE TABLE IF NOT EXISTS app_settings (
 setting_key TEXT NOT NULL PRIMARY KEY, setting_value TEXT NOT NULL,
 value_type TEXT NOT NULL CHECK(value_type IN ('STRING','INTEGER','BOOLEAN','JSON')),
 category TEXT NOT NULL, updated_by TEXT, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
 audit_id TEXT NOT NULL PRIMARY KEY, actor_user_id TEXT, action TEXT NOT NULL, entity_type TEXT NOT NULL,
 entity_id TEXT, summary TEXT NOT NULL, reason TEXT, timestamp TEXT NOT NULL,
 FOREIGN KEY(actor_user_id) REFERENCES users(user_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS users (
 user_id TEXT NOT NULL PRIMARY KEY, username TEXT NOT NULL UNIQUE, full_name TEXT NOT NULL, password_hash TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','LOCKED','INACTIVE')),
 failed_login_attempts INTEGER NOT NULL DEFAULT 0 CHECK(failed_login_attempts >= 0),
 last_login_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS roles (
 role_id TEXT NOT NULL PRIMARY KEY, role_code TEXT NOT NULL UNIQUE, role_name TEXT NOT NULL,
 max_discount_bps INTEGER NOT NULL DEFAULT 0 CHECK(max_discount_bps BETWEEN 0 AND 10000),
 is_system INTEGER NOT NULL DEFAULT 0 CHECK(is_system IN (0,1)), created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS permissions (
 permission_id TEXT NOT NULL PRIMARY KEY, permission_code TEXT NOT NULL UNIQUE, module_name TEXT NOT NULL, description TEXT
);

CREATE TABLE IF NOT EXISTS user_roles (
 user_id TEXT NOT NULL, role_id TEXT NOT NULL, PRIMARY KEY(user_id,role_id),
 FOREIGN KEY(user_id) REFERENCES users(user_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(role_id) REFERENCES roles(role_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS role_permissions (
 role_id TEXT NOT NULL, permission_id TEXT NOT NULL, PRIMARY KEY(role_id,permission_id),
 FOREIGN KEY(role_id) REFERENCES roles(role_id) ON UPDATE NO ACTION ON DELETE RESTRICT,
 FOREIGN KEY(permission_id) REFERENCES permissions(permission_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS user_sessions (
 session_id TEXT NOT NULL PRIMARY KEY, user_id TEXT NOT NULL, terminal_name TEXT NOT NULL,
 started_at TEXT NOT NULL, ended_at TEXT, status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','CLOSED','EXPIRED')),
 FOREIGN KEY(user_id) REFERENCES users(user_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS daily_metric_snapshots (
 snapshot_date TEXT NOT NULL PRIMARY KEY, gross_sales_paise INTEGER NOT NULL DEFAULT 0, net_sales_paise INTEGER NOT NULL DEFAULT 0,
 returns_paise INTEGER NOT NULL DEFAULT 0, cogs_paise INTEGER NOT NULL DEFAULT 0, gross_profit_paise INTEGER NOT NULL DEFAULT 0,
 expenses_paise INTEGER NOT NULL DEFAULT 0, cash_paise INTEGER NOT NULL DEFAULT 0, upi_paise INTEGER NOT NULL DEFAULT 0,
 card_paise INTEGER NOT NULL DEFAULT 0, invoice_count INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS saved_report_configs (
 report_config_id TEXT NOT NULL PRIMARY KEY, report_type TEXT NOT NULL, config_name TEXT NOT NULL,
 filter_json TEXT NOT NULL CHECK(json_valid(filter_json)),                    -- FIX: reject malformed JSON
 created_by TEXT NOT NULL, created_at TEXT NOT NULL,
 FOREIGN KEY(created_by) REFERENCES users(user_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS report_export_logs (
 export_id TEXT NOT NULL PRIMARY KEY, report_type TEXT NOT NULL,
 export_format TEXT NOT NULL CHECK(export_format IN ('PDF','CSV','XLSX')),
 exported_by TEXT NOT NULL, exported_at TEXT NOT NULL,
 FOREIGN KEY(exported_by) REFERENCES users(user_id) ON UPDATE NO ACTION ON DELETE RESTRICT
);

-- ---------- Indexes ----------
CREATE INDEX IF NOT EXISTS idx_products_category ON products(category_id);
CREATE INDEX IF NOT EXISTS idx_products_subcategory ON products(subcategory_id);
CREATE INDEX IF NOT EXISTS idx_variants_product ON product_variants(product_id);
CREATE INDEX IF NOT EXISTS idx_barcodes_variant ON barcodes(variant_id);
CREATE INDEX IF NOT EXISTS idx_stock_movements_variant_date ON stock_movements(variant_id,created_at);
CREATE INDEX IF NOT EXISTS idx_stock_movements_reference ON stock_movements(reference_type,reference_id);
CREATE INDEX IF NOT EXISTS idx_purchase_orders_supplier_date ON purchase_orders(supplier_id,order_date);
CREATE INDEX IF NOT EXISTS idx_sales_date ON sales(sale_date);
CREATE INDEX IF NOT EXISTS idx_sales_customer_date ON sales(customer_id,sale_date);
CREATE INDEX IF NOT EXISTS idx_sale_items_sale ON sale_items(sale_id);
CREATE INDEX IF NOT EXISTS idx_sale_items_variant ON sale_items(variant_id);
CREATE INDEX IF NOT EXISTS idx_purchase_invoice_items_invoice ON purchase_invoice_items(purchase_invoice_id);
CREATE INDEX IF NOT EXISTS idx_tax_transactions_date ON tax_transactions(doc_date,direction);
CREATE INDEX IF NOT EXISTS idx_journal_entries_date ON journal_entries(entry_date);
CREATE INDEX IF NOT EXISTS idx_journal_lines_account ON journal_lines(gl_account_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_entity ON audit_logs(entity_type,entity_id);

-- NEW: indexes on foreign keys that were unindexed (speeds joins, and parent deletes/updates)
CREATE INDEX IF NOT EXISTS idx_journal_lines_journal ON journal_lines(journal_id);
CREATE INDEX IF NOT EXISTS idx_journal_entries_reference ON journal_entries(reference_type,reference_id);
CREATE INDEX IF NOT EXISTS idx_po_items_po ON purchase_order_items(po_id);
CREATE INDEX IF NOT EXISTS idx_grn_items_grn ON goods_receipt_items(grn_id);
CREATE INDEX IF NOT EXISTS idx_grn_po ON goods_receipts(po_id);
CREATE INDEX IF NOT EXISTS idx_purchase_invoices_supplier_date ON purchase_invoices(supplier_id,invoice_date);
CREATE INDEX IF NOT EXISTS idx_purchase_return_items_return ON purchase_return_items(purchase_return_id);
CREATE INDEX IF NOT EXISTS idx_sale_returns_sale ON sale_returns(original_sale_id);
CREATE INDEX IF NOT EXISTS idx_sale_return_items_return ON sale_return_items(sale_return_id);
CREATE INDEX IF NOT EXISTS idx_sale_return_items_orig ON sale_return_items(original_sale_item_id);
CREATE INDEX IF NOT EXISTS idx_receipts_customer_date ON receipts(customer_id,receipt_date);
CREATE INDEX IF NOT EXISTS idx_supplier_payments_supplier_date ON supplier_payments(supplier_id,payment_date);
CREATE INDEX IF NOT EXISTS idx_refunds_return ON refunds(sale_return_id);
CREATE INDEX IF NOT EXISTS idx_payment_alloc_source ON payment_allocations(source_type,source_id);
CREATE INDEX IF NOT EXISTS idx_payment_alloc_target ON payment_allocations(target_type,target_id);
CREATE INDEX IF NOT EXISTS idx_price_history_variant ON price_history(variant_id,effective_from);
CREATE INDEX IF NOT EXISTS idx_stock_adj_items_adj ON stock_adjustment_items(adjustment_id);
CREATE INDEX IF NOT EXISTS idx_party_addresses_customer ON party_addresses(customer_id);
CREATE INDEX IF NOT EXISTS idx_party_addresses_supplier ON party_addresses(supplier_id);
CREATE INDEX IF NOT EXISTS idx_hsn_tax_category ON hsn_codes(default_tax_category_id);
CREATE INDEX IF NOT EXISTS idx_tax_rates_category ON tax_rates(tax_category_id,effective_from);
CREATE INDEX IF NOT EXISTS idx_products_hsn ON products(hsn_id);
CREATE INDEX IF NOT EXISTS idx_user_sessions_user ON user_sessions(user_id);

-- NEW: business-rule uniqueness that plain UNIQUE constraints cannot express
CREATE UNIQUE INDEX IF NOT EXISTS uq_variant_one_default ON product_variants(product_id) WHERE is_default_variant = 1;
CREATE UNIQUE INDEX IF NOT EXISTS uq_barcode_one_primary ON barcodes(variant_id) WHERE is_primary = 1;
CREATE UNIQUE INDEX IF NOT EXISTS uq_one_current_fy ON financial_years(is_current) WHERE is_current = 1;
CREATE UNIQUE INDEX IF NOT EXISTS uq_price_one_open ON price_history(variant_id) WHERE effective_to IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_doc_sequence ON document_sequences(sequence_type, COALESCE(fy_id,''));
CREATE UNIQUE INDEX IF NOT EXISTS uq_one_default_address_customer ON party_addresses(customer_id,address_type) WHERE is_default = 1 AND customer_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_one_default_address_supplier ON party_addresses(supplier_id,address_type) WHERE is_default = 1 AND supplier_id IS NOT NULL;
