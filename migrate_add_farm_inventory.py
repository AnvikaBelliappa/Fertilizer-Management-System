#!/usr/bin/env python3
import os, sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "fertilizer.db")

DDL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS farm_fertilizers (
  ff_id         INTEGER PRIMARY KEY AUTOINCREMENT,
  farmer_id     INTEGER NOT NULL,
  farm_id       INTEGER NOT NULL,
  name          TEXT    NOT NULL,
  price_per_kg  REAL    NOT NULL CHECK (price_per_kg >= 0),
  qty_available REAL    NOT NULL DEFAULT 0 CHECK (qty_available >= 0),
  qty_used      REAL    NOT NULL DEFAULT 0 CHECK (qty_used >= 0),
  UNIQUE(farm_id, name),
  FOREIGN KEY (farmer_id) REFERENCES farmer_profile(farmer_id) ON DELETE CASCADE,
  FOREIGN KEY (farm_id)   REFERENCES farms(farm_id)           ON DELETE CASCADE
);
"""

def main():
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.executescript(DDL)
        conn.commit()
        print("✅ farm_fertilizers table ensured.")
    finally:
        conn.close()

if __name__ == "__main__":
    main()