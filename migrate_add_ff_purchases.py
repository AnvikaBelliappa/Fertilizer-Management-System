#!/usr/bin/env python3
import os, sqlite3
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "fertilizer.db")

DDL = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS farm_fertilizer_purchases (
  purchase_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  ff_id         INTEGER NOT NULL,
  purchased_at  TEXT    NOT NULL,
  qty           REAL    NOT NULL CHECK (qty >= 0),
  price_per_kg  REAL    NOT NULL CHECK (price_per_kg >= 0),
  FOREIGN KEY (ff_id) REFERENCES farm_fertilizers(ff_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_ffp_ff ON farm_fertilizer_purchases(ff_id);
"""

with sqlite3.connect(DB_PATH) as conn:
    conn.executescript(DDL)
    conn.commit()
print("✅ purchases table ensured.")