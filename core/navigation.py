"""Navigation metadata shared by every page."""

# --------------------------------------------------
# APPLICATION MODULES
# slug: (title, development stage)
# --------------------------------------------------

MODULES = {
    "dashboard": ("Dashboard", 2),
    "products": ("Products", 3),
    "categories": ("Categories", 4),
    "suppliers": ("Suppliers", 5),
    "inventory": ("Inventory", 6),
    "purchases": ("Purchases", 7),
    "customers": ("Customers", 8),
    "sales": ("Sales", 9),
    "payments": ("Payments", 10),
    "returns": ("Returns and refunds", 11),
    "testing": ("Workflow tests", 12),
}


def inject_nav():
    """Make `modules` available in every template."""
    return {"modules": MODULES}