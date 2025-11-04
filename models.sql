PRAGMA foreign_keys = ON;

-- 1) USERS
CREATE TABLE IF NOT EXISTS users (
  user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  username      TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  role          TEXT NOT NULL CHECK (role IN ('admin','farmer'))
);

-- 2) FARMER PROFILE (1:1 with users)
CREATE TABLE IF NOT EXISTS farmer_profile (
  farmer_id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id   INTEGER NOT NULL UNIQUE,
  name      TEXT NOT NULL,
  farm_type TEXT,
  phone     TEXT,
  village   TEXT,
  district  TEXT,
  state     TEXT,
  farm_area REAL,
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

-- 3) FARMS (many per farmer)
CREATE TABLE IF NOT EXISTS farms (
  farm_id        INTEGER PRIMARY KEY AUTOINCREMENT,
  farmer_id      INTEGER NOT NULL,
  name           TEXT NOT NULL,
  crop_type      TEXT,
  fertilizer_req TEXT,
  area           REAL,
  FOREIGN KEY (farmer_id) REFERENCES farmer_profile(farmer_id) ON DELETE CASCADE
);

-- 4) SHOP INVENTORY (admin)
CREATE TABLE IF NOT EXISTS shop_fertilizers (
  fertilizer_id INTEGER PRIMARY KEY AUTOINCREMENT,
  name          TEXT NOT NULL,
  composition   TEXT,
  price_per_kg  REAL NOT NULL CHECK (price_per_kg >= 0),
  stock_qty     REAL NOT NULL DEFAULT 0 CHECK (stock_qty >= 0)
);

-- 5) CART (per user)
CREATE TABLE IF NOT EXISTS cart_items (
  cart_item_id  INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id       INTEGER NOT NULL,
  fertilizer_id INTEGER NOT NULL,
  qty           REAL NOT NULL CHECK (qty > 0),
  created_at    TEXT NOT NULL,
  UNIQUE (user_id, fertilizer_id),
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
  FOREIGN KEY (fertilizer_id) REFERENCES shop_fertilizers(fertilizer_id)
);

-- 6) PURCHASES (orders)
CREATE TABLE IF NOT EXISTS purchases (
  purchase_id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id     INTEGER NOT NULL,
  farmer_id   INTEGER NOT NULL,
  total_cost  REAL NOT NULL,
  created_at  TEXT NOT NULL,
  FOREIGN KEY (user_id)   REFERENCES users(user_id),
  FOREIGN KEY (farmer_id) REFERENCES farmer_profile(farmer_id)
);

CREATE TABLE IF NOT EXISTS purchase_items (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  purchase_id   INTEGER NOT NULL,
  fertilizer_id INTEGER NOT NULL,
  qty           REAL NOT NULL,
  price_per_kg  REAL NOT NULL,
  line_total    REAL NOT NULL,
  FOREIGN KEY (purchase_id)   REFERENCES purchases(purchase_id) ON DELETE CASCADE,
  FOREIGN KEY (fertilizer_id) REFERENCES shop_fertilizers(fertilizer_id)
);

-- 7) FARMER INVENTORY
CREATE TABLE IF NOT EXISTS farmer_inventory (
  inv_id        INTEGER PRIMARY KEY AUTOINCREMENT,
  farmer_id     INTEGER NOT NULL,
  farm_id       INTEGER, -- nullable (unassigned bucket)
  fertilizer_id INTEGER NOT NULL,
  qty           REAL NOT NULL,
  UNIQUE (farmer_id, farm_id, fertilizer_id),
  FOREIGN KEY (farmer_id)     REFERENCES farmer_profile(farmer_id) ON DELETE CASCADE,
  FOREIGN KEY (farm_id)       REFERENCES farms(farm_id) ON DELETE CASCADE,
  FOREIGN KEY (fertilizer_id) REFERENCES shop_fertilizers(fertilizer_id)
);

-- 8) USAGE LOGS
CREATE TABLE IF NOT EXISTS usage_logs (
  usage_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  farmer_id     INTEGER NOT NULL,
  farm_id       INTEGER NOT NULL,
  fertilizer_id INTEGER NOT NULL,
  qty_used      REAL NOT NULL CHECK (qty_used > 0),
  used_at       TEXT NOT NULL,
  FOREIGN KEY (farmer_id)     REFERENCES farmer_profile(farmer_id),
  FOREIGN KEY (farm_id)       REFERENCES farms(farm_id),
  FOREIGN KEY (fertilizer_id) REFERENCES shop_fertilizers(fertilizer_id)
);

-- 9) LOW-STOCK RULES + NOTIFICATIONS
CREATE TABLE IF NOT EXISTS low_stock_rules (
  rule_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  farmer_id     INTEGER NOT NULL,
  farm_id       INTEGER NOT NULL,
  fertilizer_id INTEGER NOT NULL,
  threshold     REAL NOT NULL,
  UNIQUE (farmer_id, farm_id, fertilizer_id),
  FOREIGN KEY (farmer_id)     REFERENCES farmer_profile(farmer_id),
  FOREIGN KEY (farm_id)       REFERENCES farms(farm_id),
  FOREIGN KEY (fertilizer_id) REFERENCES shop_fertilizers(fertilizer_id)
);

CREATE TABLE IF NOT EXISTS notifications (
  notif_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  farmer_id     INTEGER NOT NULL,
  farm_id       INTEGER NOT NULL,
  fertilizer_id INTEGER NOT NULL,
  message       TEXT NOT NULL,
  created_at    TEXT NOT NULL,
  seen          INTEGER NOT NULL DEFAULT 0,
  FOREIGN KEY (farmer_id)     REFERENCES farmer_profile(farmer_id)
);

-- 10) ADMIN AUDIT (optional)
CREATE TABLE IF NOT EXISTS audit_log (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  actor_user_id INTEGER NOT NULL,
  action        TEXT NOT NULL,
  target        TEXT,
  created_at    TEXT NOT NULL,
  FOREIGN KEY (actor_user_id) REFERENCES users(user_id)
);

-- 11) REMINDERS
CREATE TABLE IF NOT EXISTS reminder_rules (
  rule_id        INTEGER PRIMARY KEY AUTOINCREMENT,
  farmer_id      INTEGER NOT NULL,
  frequency_days INTEGER NOT NULL DEFAULT 1,
  next_run_at    TEXT NOT NULL,
  UNIQUE (farmer_id),
  FOREIGN KEY (farmer_id) REFERENCES farmer_profile(farmer_id)
);

CREATE TABLE IF NOT EXISTS reminders_outbox (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  farmer_id  INTEGER NOT NULL,
  message    TEXT NOT NULL,
  created_at TEXT NOT NULL,
  delivered  INTEGER NOT NULL DEFAULT 0,
  FOREIGN KEY (farmer_id) REFERENCES farmer_profile(farmer_id)
);

-- Per-farm fertilizer tracking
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

-- Per-farm fertilizer tracking (inventory per farm)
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