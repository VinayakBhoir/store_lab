"""Registers every feature module with the Flask app."""

from modules import database_tools, home


def _blueprints():
    # LEGACY: these modules are still at the project root.
    # When a module is migrated, replace its import line with:
    #     from modules.<name> import bp as <name>_bp
    
    from modules.products import bp as products_bp        # MIGRATED
    from modules.categories import bp as categories_bp    # MIGRATED
    from modules.suppliers import bp as suppliers_bp      # MIGRATED
    from modules.customers import bp as customers_bp      # MIGRATED
    from modules.inventory import bp as inventory_bp      # MIGRATED
    from modules.purchases import bp as purchases_bp      # MIGRATED
    from modules.sales import bp as sales_bp              # MIGRATED
    from modules.payments import bp as payments_bp        # MIGRATED
    from modules.returns import bp as returns_bp          # MIGRATED
    from modules.dashboard import bp as dashboard_bp      # MIGRATED
    from modules.testing import bp as testing_bp
    # from dashboard_old import bp as dashboard_bp
    # from suppliers_old import bp as suppliers_bp
    # from inventory_old import bp as inventory_bp
    # from purchases_old import bp as purchases_bp
    # from customers_old import bp as customers_bp
    # from sales_old import bp as sales_bp
    # from payments_old import bp as payments_bp
    # from returns_old import bp as returns_bp

    return [
        dashboard_bp,
        products_bp,
        categories_bp,
        suppliers_bp,
        inventory_bp,
        purchases_bp,
        customers_bp,
        sales_bp,
        payments_bp,
        returns_bp,
        testing_bp,
    ]


def register_modules(app):
    for bp in _blueprints():
        app.register_blueprint(bp)

    home.register_routes(app)
    database_tools.register_routes(app)