import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCHEMA_PATH = os.path.join(BASE_DIR, "database", "schema.sql")
# Test data only. Never point this at a production database.
DB_PATH = os.path.join(BASE_DIR, "instance", "store_lab.db")
BACKUP_DIR = os.path.join(BASE_DIR, "backups")
EXPECTED_TABLES = 73
