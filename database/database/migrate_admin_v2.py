"""Run once after deploying ROXX Admin v2: python -m database.migrate_admin_v2"""
from sqlalchemy import text
from app import app
from database.db import db

with app.app_context():
    with db.engine.begin() as conn:
        conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS country VARCHAR(100) NOT NULL DEFAULT 'Egypt'"))
        conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS latitude DOUBLE PRECISION"))
        conn.execute(text("ALTER TABLE orders ADD COLUMN IF NOT EXISTS longitude DOUBLE PRECISION"))
    db.create_all()
    print("ROXX Admin v2 database migration completed.")
