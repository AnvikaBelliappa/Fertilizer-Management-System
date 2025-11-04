#!/usr/bin/env python3
import os
import sqlite3
from datetime import datetime, date
from flask import (
    Flask, render_template, request, redirect, url_for, flash, session
)
from werkzeug.security import generate_password_hash, check_password_hash
import re

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{4,20}$")   # 4–20 chars, letters/digits/underscore
PHONE_RE    = re.compile(r"^[0-9]{10}$")            # exactly 10 digits (India style)

def valid_username(x: str) -> bool:
    return bool(USERNAME_RE.fullmatch(x or ""))

def strong_password(x: str) -> bool:
    # ≥8 chars, at least 1 lower, 1 upper, 1 digit
    return (
        isinstance(x, str)
        and len(x) >= 8
        and any(c.islower() for c in x)
        and any(c.isupper() for c in x)
        and any(c.isdigit() for c in x)
    )

def valid_phone(x: str) -> bool:
    return bool(PHONE_RE.fullmatch((x or "").strip()))

def non_empty(*fields) -> bool:
    return all((f or "").strip() for f in fields)

# ---------------------- CONFIG ----------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "fertilizer.db")

app = Flask(__name__)
app.secret_key = "dev-secret-change-later"  # keep for sessions/flash

# ---------------------- DB UTILS ----------------------
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# ---------------------- AUTH HELPERS ----------------------
def current_user():
    """Return {'user': users row, 'farmer': farmer_profile row or None} or None if not logged in."""
    uid = session.get("user_id")
    if not uid:
        return None
    conn = get_db()
    try:
        u = conn.execute(
            "SELECT user_id, username, role FROM users WHERE user_id=?",
            (uid,),
        ).fetchone()
        if not u:
            return None
        farmer = None
        if u["role"] == "farmer":
            farmer = conn.execute(
                "SELECT * FROM farmer_profile WHERE user_id=?",
                (uid,),
            ).fetchone()
        return {"user": u, "farmer": farmer}
    finally:
        conn.close()

def require_login(role=None):
    info = current_user()
    if not info:
        flash("Please log in first.", "error")
        return False
    if role and info["user"]["role"] != role:
        flash("You are not allowed to view this page.", "error")
        return False
    return True

# ---------------------- ROOT / HOME ----------------------
@app.route("/")
def root():
    # send anonymous users to login; logged-in users to dashboard
    if session.get("user_id"):
        return redirect(url_for("index"))
    return redirect(url_for("login"))

# ---------------------- AUTH ----------------------
@app.route("/signup", methods=["GET", "POST"])
def signup():
    # already logged-in users cannot signup again
    if session.get("user_id"):
        flash("You already have an account.", "error")
        return redirect(url_for("index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        name     = request.form.get("name", "").strip()
        phone    = request.form.get("phone", "").strip()
        village  = request.form.get("village", "").strip()
        district = request.form.get("district", "").strip()
        state    = request.form.get("state", "").strip()

        # validations
        if not valid_username(username):
            flash("Username must be 4–20 chars (letters/digits/_).", "error")
            return redirect(url_for("signup"))
        if not strong_password(password):
            flash("Password needs 8+ chars with upper, lower, and a digit.", "error")
            return redirect(url_for("signup"))
        if not valid_phone(phone):
            flash("Phone must be exactly 10 digits.", "error")
            return redirect(url_for("signup"))
        if not non_empty(name, village, district, state):
            flash("Name, village, district, and state are required.", "error")
            return redirect(url_for("signup"))

        conn = get_db()
        try:
            # block duplicate username
            if conn.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
                flash("Username already exists.", "error")
                return redirect(url_for("signup"))
            # block duplicate phone (1 account per phone)
            if conn.execute("SELECT 1 FROM farmer_profile WHERE phone=?", (phone,)).fetchone():
                flash("This phone number is already registered.", "error")
                return redirect(url_for("signup"))

            pw = generate_password_hash(password)
            cur = conn.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (?,?,?)",
                (username, pw, "farmer"),
            )
            user_id = cur.lastrowid
            conn.execute(
                """
                INSERT INTO farmer_profile (user_id, name, phone, village, district, state)
                VALUES (?,?,?,?,?,?)
                """,
                (user_id, name, phone, village, district, state),
            )
            # optional daily reminder rule starting tomorrow
            conn.execute(
                'INSERT OR IGNORE INTO reminder_rules (farmer_id, frequency_days, next_run_at) '
                'SELECT farmer_id, 1, date("now","+1 day") FROM farmer_profile WHERE user_id=?',
                (user_id,),
            )
            conn.commit()
            flash("Account created. Please log in with your username.", "success")
            return redirect(url_for("farms"))
        finally:
            conn.close()

    return render_template("signup.html", info=current_user())

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("login_id", "").strip()  # now only username
        password = request.form.get("password", "").strip()

        conn = get_db()
        try:
            row = conn.execute(
                "SELECT user_id, username, password_hash, role FROM users WHERE username=?",
                (username,),
            ).fetchone()
        finally:
            conn.close()

        if not row or not check_password_hash(row["password_hash"], password):
            flash("Invalid credentials.", "error")
            return redirect(url_for("login"))

        session["user_id"] = row["user_id"]
        flash("Logged in.", "success")
        return redirect(url_for("index"))

    return render_template("login.html", info=current_user())

@app.route("/logout")
def logout():
    session.pop("user_id", None)
    flash("Logged out.", "success")
    return redirect(url_for("login"))

# ---------------------- DASHBOARD ----------------------
@app.route("/home")
@app.route("/index")
def index():
    info = current_user()
    if not info:
        return redirect(url_for("login"))

    conn = get_db()
    try:
        cards = {}
        farms = []
        if info["user"]["role"] == "farmer":
            farmer_id = info["farmer"]["farmer_id"]
            total_items = conn.execute(
                "SELECT COALESCE(SUM(qty),0) AS t FROM farmer_inventory WHERE farmer_id=?",
                (farmer_id,),
            ).fetchone()["t"]
            farms_count = conn.execute(
                "SELECT COUNT(*) AS c FROM farms WHERE farmer_id=?",
                (farmer_id,),
            ).fetchone()["c"]
            notif_count = conn.execute(
                "SELECT COUNT(*) AS c FROM notifications WHERE farmer_id=? AND seen=0",
                (farmer_id,),
            ).fetchone()["c"]
            farms = conn.execute(
                "SELECT farm_id, name, crop_type, fertilizer_req, area FROM farms WHERE farmer_id=? ORDER BY name",
                (farmer_id,),
            ).fetchall()
            cards = {"total_qty": total_items, "farms": farms_count, "alerts": notif_count}
        else:
            total_shop_qty = conn.execute(
                "SELECT COALESCE(SUM(stock_qty),0) AS t FROM shop_fertilizers"
            ).fetchone()["t"]
            cards = {"shop_qty": total_shop_qty}

        return render_template("index.html", info=info, cards=cards, farms=farms)
    finally:
        conn.close()

# ---------------------- PROFILE (farmer) ----------------------
@app.route("/profile", methods=["GET", "POST"])
def profile():
    info = current_user()
    if not info:
        return redirect(url_for("login"))
    if info["user"]["role"] != "farmer":
        flash("Only farmers have profile fields here.", "error")
        return redirect(url_for("index"))

    if request.method == "POST":
        full_name = request.form.get("name", "").strip()
        farm_type = request.form.get("farm_type", "").strip()
        phone = request.form.get("phone", "").strip()
        village = request.form.get("village", "").strip()
        district = request.form.get("district", "").strip()
        state = request.form.get("state", "").strip()
        farm_area = request.form.get("farm_area", "0").strip()
        try:
            area = float(farm_area) if farm_area else 0.0
        except ValueError:
            flash("Farm area must be a number.", "error")
            return redirect(url_for("profile"))

        conn = get_db()
        try:
            conn.execute(
                """
                UPDATE farmer_profile
                   SET name=?, farm_type=?, phone=?, village=?, district=?, state=?, farm_area=?
                 WHERE farmer_id=?
                """,
                (
                    full_name,
                    farm_type,
                    phone,
                    village,
                    district,
                    state,
                    area,
                    info["farmer"]["farmer_id"],
                ),
            )
            conn.commit()
            flash("Profile updated.", "success")
        finally:
            conn.close()
        return redirect(url_for("profile"))

    return render_template("profile.html", info=info)

@app.route("/index/add_farm", methods=["POST"])
def index_add_farm():
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    farmer_id = info["farmer"]["farmer_id"]

    name = request.form.get("name","").strip()
    crop_type = request.form.get("crop_type","").strip()
    fertilizer_req = request.form.get("fertilizer_req","").strip()
    try:
        area = float(request.form.get("area","0") or 0)
    except ValueError:
        area = 0.0

    if not name:
        flash("Farm name required.", "error")
        return redirect(url_for("index"))

    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO farms (farmer_id, name, crop_type, fertilizer_req, area) VALUES (?,?,?,?,?)",
            (farmer_id, name, crop_type, fertilizer_req, area),
        )
        conn.commit()
        flash("Farm added.", "success")
    finally:
        conn.close()

    return redirect(url_for("index"))

# ---------------------- FARMS (farmer) ----------------------
@app.route("/farms", methods=["GET", "POST"])
def farms():
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    farmer_id = info["farmer"]["farmer_id"]

    conn = get_db()
    try:
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            crop_type = request.form.get("crop_type", "").strip()
            fertilizer_req = request.form.get("fertilizer_req", "").strip()
            area = float(request.form.get("area", "0") or 0)
            if not name:
                flash("Farm name required.", "error")
            else:
                conn.execute(
                    "INSERT INTO farms (farmer_id, name, crop_type, fertilizer_req, area) VALUES (?,?,?,?,?)",
                    (farmer_id, name, crop_type, fertilizer_req, area),
                )
                conn.commit()
                flash("Farm added.", "success")

        items = conn.execute(
            "SELECT * FROM farms WHERE farmer_id=? ORDER BY name", (farmer_id,)
        ).fetchall()
        return render_template("farms.html", info=info, items=items)
    finally:
        conn.close()

@app.route("/farms/<int:farm_id>/delete")
def farm_delete(farm_id):
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    farmer_id = info["farmer"]["farmer_id"]

    conn = get_db()
    try:
        conn.execute("DELETE FROM farms WHERE farm_id=? AND farmer_id=?", (farm_id, farmer_id))
        conn.commit()
        flash("Farm deleted.", "success")
    finally:
        conn.close()
    return redirect(url_for("farms"))

# ============ FARM DETAIL: per-farm inventory ============
@app.route("/farm/<int:farm_id>")
def farm_detail(farm_id):
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    farmer_id = info["farmer"]["farmer_id"]

    conn = get_db()
    try:
        farm = conn.execute(
            "SELECT * FROM farms WHERE farm_id=? AND farmer_id=?",
            (farm_id, farmer_id),
        ).fetchone()
        if not farm:
            flash("Farm not found.", "error")
            return redirect(url_for("index"))

        items = conn.execute(
            """
            SELECT ff_id, name, price_per_kg, qty_available, qty_used
            FROM farm_fertilizers
            WHERE farm_id=? AND farmer_id=?
            ORDER BY name
            """,
            (farm_id, farmer_id),
        ).fetchall()

        # purchases grouped by ff_id
        purchases = conn.execute(
            """
            SELECT ff_id, purchased_at, qty, price_per_kg, (qty*price_per_kg) AS line_total
            FROM farm_fertilizer_purchases
            WHERE ff_id IN (SELECT ff_id FROM farm_fertilizers WHERE farm_id=? AND farmer_id=?)
            ORDER BY purchased_at DESC, purchase_id DESC
            """,
            (farm_id, farmer_id),
        ).fetchall()

        # map purchases per fertilizer
        purch_map = {}
        spent_map = {}
        for p in purchases:
            purch_map.setdefault(p["ff_id"], []).append(p)
            spent_map[p["ff_id"]] = spent_map.get(p["ff_id"], 0.0) + (p["line_total"] or 0.0)

        total_spent = sum(spent_map.values())

        return render_template(
            "farm_detail.html",
            info=info,
            farm=farm,
            items=items,
            purch_map=purch_map,
            spent_map=spent_map,
            total_spent=total_spent,
        )
    finally:
        conn.close()

@app.route("/farm/<int:farm_id>/add_fert", methods=["POST"])
def farm_add_fert(farm_id):
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    farmer_id = info["farmer"]["farmer_id"]

    name  = (request.form.get("name") or "").strip()
    price = float(request.form.get("price_per_kg") or 0)
    qty   = float(request.form.get("qty_available") or 0)

    if not name:
        flash("Fertilizer name is required.", "error")
        return redirect(url_for("farm_detail", farm_id=farm_id))
    if price < 0 or qty < 0:
        flash("Price and quantity must be ≥ 0.", "error")
        return redirect(url_for("farm_detail", farm_id=farm_id))

    conn = get_db()
    try:
        # confirm farm belongs to user
        ok = conn.execute(
            "SELECT 1 FROM farms WHERE farm_id=? AND farmer_id=?",
            (farm_id, farmer_id),
        ).fetchone()
        if not ok:
            flash("Unauthorized.", "error")
            return redirect(url_for("index"))

        # does this fertilizer already exist for this farm?
        cur = conn.execute(
            "SELECT ff_id FROM farm_fertilizers WHERE farm_id=? AND farmer_id=? AND name=?",
            (farm_id, farmer_id, name),
        ).fetchone()

        if cur:
            ff_id = cur["ff_id"]
            conn.execute(
                "UPDATE farm_fertilizers "
                "SET price_per_kg=?, qty_available=qty_available+? "
                "WHERE ff_id=?",
                (price, qty, ff_id),
            )
        else:
            ins = conn.execute(
                "INSERT INTO farm_fertilizers "
                "(farmer_id, farm_id, name, price_per_kg, qty_available, qty_used) "
                "VALUES (?,?,?,?,?,0)",
                (farmer_id, farm_id, name, price, qty),
            )
            ff_id = ins.lastrowid

        # ALSO record this add as a dated purchase so it appears under 'Date'
        if qty > 0:
            conn.execute(
                "INSERT INTO farm_fertilizer_purchases "
                "(ff_id, purchased_at, qty, price_per_kg) "
                "VALUES (?,?,?,?)",
                (ff_id, date.today().isoformat(), qty, price),
            )

        conn.commit()
        flash("Fertilizer saved.", "success")
    finally:
        conn.close()

    return redirect(url_for("farm_detail", farm_id=farm_id))

@app.route("/farm/<int:farm_id>/add_purchase", methods=["POST"])
def farm_add_purchase(farm_id):
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    farmer_id = info["farmer"]["farmer_id"]

    ff_id = int(request.form.get("ff_id"))
    purchased_at = request.form.get("purchased_at") or date.today().isoformat()
    try:
        datetime.fromisoformat(purchased_at)
    except Exception:
        flash("Invalid date.", "error")
        return redirect(url_for("farm_detail", farm_id=farm_id))

    try:
        qty = float(request.form.get("qty") or 0)
        price = float(request.form.get("price_per_kg") or 0)
    except ValueError:
        flash("Qty/price must be numbers.", "error")
        return redirect(url_for("farm_detail", farm_id=farm_id))
    if qty < 0 or price < 0:
        flash("Qty/price cannot be negative.", "error")
        return redirect(url_for("farm_detail", farm_id=farm_id))

    conn = get_db()
    try:
        ok = conn.execute(
            "SELECT 1 FROM farm_fertilizers WHERE ff_id=? AND farm_id=? AND farmer_id=?",
            (ff_id, farm_id, farmer_id),
        ).fetchone()
        if not ok:
            flash("Item not found.", "error")
            return redirect(url_for("farm_detail", farm_id=farm_id))

        conn.execute(
            "INSERT INTO farm_fertilizer_purchases (ff_id, purchased_at, qty, price_per_kg) VALUES (?,?,?,?)",
            (ff_id, purchased_at, qty, price),
        )
        conn.execute(
            "UPDATE farm_fertilizers SET qty_available = qty_available + ? WHERE ff_id=?",
            (qty, ff_id),
        )
        conn.commit()
        flash("Purchase added.", "success")
    finally:
        conn.close()
    return redirect(url_for("farm_detail", farm_id=farm_id))

@app.route("/farm/<int:farm_id>/use_stock", methods=["POST"])
def farm_use_stock(farm_id):
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    farmer_id = info["farmer"]["farmer_id"]

    ff_id = int(request.form.get("ff_id"))
    qty   = float(request.form.get("qty_used","0") or 0)
    if qty <= 0:
        flash("Quantity must be > 0.", "error")
        return redirect(url_for("farm_detail", farm_id=farm_id))

    conn = get_db()
    try:
        row = conn.execute(
            "SELECT qty_available FROM farm_fertilizers WHERE ff_id=? AND farm_id=? AND farmer_id=?",
            (ff_id, farm_id, farmer_id),
        ).fetchone()
        if not row:
            flash("Item not found.", "error")
            return redirect(url_for("farm_detail", farm_id=farm_id))
        if row["qty_available"] < qty:
            flash("Not enough available stock.", "error")
            return redirect(url_for("farm_detail", farm_id=farm_id))

        conn.execute(
            "UPDATE farm_fertilizers SET qty_available=qty_available-?, qty_used=qty_used+? WHERE ff_id=?",
            (qty, qty, ff_id),
        )
        conn.commit()
        flash("Usage recorded.", "success")
    finally:
        conn.close()
    return redirect(url_for("farm_detail", farm_id=farm_id))

@app.route("/farm/<int:farm_id>/add_stock", methods=["POST"])
def farm_add_stock(farm_id):
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    farmer_id = info["farmer"]["farmer_id"]

    ff_id = int(request.form.get("ff_id"))
    qty   = float(request.form.get("qty_add","0") or 0)
    price = request.form.get("price_per_kg")  # optional price update
    price_val = None
    if price not in (None, ""):
        try:
            price_val = float(price)
            if price_val < 0: price_val = None
        except ValueError:
            price_val = None

    if qty < 0:
        flash("Quantity must be ≥ 0.", "error")
        return redirect(url_for("farm_detail", farm_id=farm_id))

    conn = get_db()
    try:
        ok = conn.execute(
            "SELECT 1 FROM farm_fertilizers WHERE ff_id=? AND farm_id=? AND farmer_id=?",
            (ff_id, farm_id, farmer_id),
        ).fetchone()
        if not ok:
            flash("Item not found.", "error")
            return redirect(url_for("farm_detail", farm_id=farm_id))

        if price_val is None:
            conn.execute(
                "UPDATE farm_fertilizers SET qty_available=qty_available+? WHERE ff_id=?",
                (qty, ff_id),
            )
        else:
            conn.execute(
                "UPDATE farm_fertilizers SET qty_available=qty_available+?, price_per_kg=? WHERE ff_id=?",
                (qty, price_val, ff_id),
            )
        conn.commit()
        flash("Stock updated.", "success")
    finally:
        conn.close()
    return redirect(url_for("farm_detail", farm_id=farm_id))

@app.route("/farm/<int:farm_id>/delete_item/<int:ff_id>")
def farm_delete_item(farm_id, ff_id):
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    farmer_id = info["farmer"]["farmer_id"]

    conn = get_db()
    try:
        conn.execute(
            "DELETE FROM farm_fertilizers WHERE ff_id=? AND farm_id=? AND farmer_id=?",
            (ff_id, farm_id, farmer_id),
        )
        conn.commit()
        flash("Item deleted.", "success")
    finally:
        conn.close()
    return redirect(url_for("farm_detail", farm_id=farm_id))

# ---------------------- SHOP & CART (farmer) ----------------------
@app.route("/shop")
def shop():
    info = current_user()
    if not info:
        return redirect(url_for("login"))
    conn = get_db()
    try:
        ferts = conn.execute("SELECT * FROM shop_fertilizers ORDER BY name").fetchall()
        return render_template("shop.html", info=info, ferts=ferts)
    finally:
        conn.close()

@app.route("/cart/add", methods=["POST"])
def cart_add():
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    user_id = info["user"]["user_id"]

    fertilizer_id = int(request.form.get("fertilizer_id"))
    qty = float(request.form.get("qty", "0") or 0)
    if qty <= 0:
        flash("Quantity must be > 0.", "error")
        return redirect(url_for("shop"))

    conn = get_db()
    try:
        cur = conn.execute(
            "SELECT qty FROM cart_items WHERE user_id=? AND fertilizer_id=?",
            (user_id, fertilizer_id),
        ).fetchone()
        if cur:
            conn.execute(
                "UPDATE cart_items SET qty = qty + ?, created_at=? WHERE user_id=? AND fertilizer_id=?",
                (qty, datetime.now().isoformat(timespec="seconds"), user_id, fertilizer_id),
            )
        else:
            conn.execute(
                "INSERT INTO cart_items (user_id, fertilizer_id, qty, created_at) VALUES (?,?,?,?)",
                (user_id, fertilizer_id, qty, datetime.now().isoformat(timespec="seconds")),
            )
        conn.commit()
        flash("Added to cart.", "success")
    finally:
        conn.close()
    return redirect(url_for("shop"))

@app.route("/cart")
def cart_view():
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    user_id = info["user"]["user_id"]

    conn = get_db()
    try:
        rows = conn.execute(
            """
            SELECT ci.cart_item_id, ci.qty, f.name, f.price_per_kg, f.stock_qty, f.fertilizer_id
            FROM cart_items ci
            JOIN shop_fertilizers f ON ci.fertilizer_id = f.fertilizer_id
            WHERE ci.user_id=?
            """,
            (user_id,),
        ).fetchall()
        total = sum(r["qty"] * r["price_per_kg"] for r in rows)
        return render_template("cart.html", info=info, items=rows, total=total)
    finally:
        conn.close()

@app.route("/cart/remove/<int:cart_item_id>")
def cart_remove(cart_item_id):
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    user_id = info["user"]["user_id"]

    conn = get_db()
    try:
        conn.execute("DELETE FROM cart_items WHERE cart_item_id=? AND user_id=?", (cart_item_id, user_id))
        conn.commit()
        flash("Removed from cart.", "success")
    finally:
        conn.close()
    return redirect(url_for("cart_view"))

@app.route("/cart/checkout", methods=["POST"])
def cart_checkout():
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))

    user_id = info["user"]["user_id"]
    farmer_id = info["farmer"]["farmer_id"]

    conn = get_db()
    try:
        rows = conn.execute(
            """
            SELECT ci.fertilizer_id, ci.qty, f.price_per_kg, f.stock_qty
            FROM cart_items ci
            JOIN shop_fertilizers f ON ci.fertilizer_id = f.fertilizer_id
            WHERE ci.user_id=?
            """,
            (user_id,),
        ).fetchall()
        if not rows:
            flash("Cart is empty.", "error")
            return redirect(url_for("cart_view"))

        for r in rows:
            if r["stock_qty"] < r["qty"]:
                flash("Not enough shop stock for some items.", "error")
                return redirect(url_for("cart_view"))

        total = sum(r["qty"] * r["price_per_kg"] for r in rows)
        cur = conn.execute(
            "INSERT INTO purchases (user_id, farmer_id, total_cost, created_at) VALUES (?,?,?,?)",
            (user_id, farmer_id, total, datetime.now().isoformat(timespec="seconds")),
        )
        purchase_id = cur.lastrowid

        for r in rows:
            line_total = r["qty"] * r["price_per_kg"]
            conn.execute(
                "INSERT INTO purchase_items (purchase_id, fertilizer_id, qty, price_per_kg, line_total) "
                "VALUES (?,?,?,?,?)",
                (purchase_id, r["fertilizer_id"], r["qty"], r["price_per_kg"], line_total),
            )
            conn.execute(
                "UPDATE shop_fertilizers SET stock_qty = stock_qty - ? WHERE fertilizer_id=?",
                (r["qty"], r["fertilizer_id"]),
            )
            # add to farmer inventory (unassigned bucket)
            existing = conn.execute(
                """
                SELECT qty FROM farmer_inventory
                 WHERE farmer_id=? AND farm_id IS NULL AND fertilizer_id=?
                """,
                (farmer_id, r["fertilizer_id"]),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE farmer_inventory
                       SET qty = qty + ?
                     WHERE farmer_id=? AND farm_id IS NULL AND fertilizer_id=?
                    """,
                    (r["qty"], farmer_id, r["fertilizer_id"]),
                )
            else:
                conn.execute(
                    "INSERT INTO farmer_inventory (farmer_id, farm_id, fertilizer_id, qty) VALUES (?,?,?,?)",
                    (farmer_id, None, r["fertilizer_id"], r["qty"]),
                )

        conn.execute("DELETE FROM cart_items WHERE user_id=?", (user_id,))
        conn.commit()
        flash("Purchase successful. Items added to your inventory.", "success")
    finally:
        conn.close()

    return redirect(url_for("inventory"))

# ---------------------- INVENTORY & USAGE (farmer) ----------------------
@app.route("/inventory", methods=["GET", "POST"])
def inventory():
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    farmer_id = info["farmer"]["farmer_id"]

    conn = get_db()
    try:
        inv = conn.execute(
            """
            SELECT fi.inv_id, fi.farm_id, COALESCE(fa.name, 'Unassigned') AS farm_name,
                   sf.name AS fertilizer, fi.fertilizer_id, fi.qty
              FROM farmer_inventory fi
              JOIN shop_fertilizers sf ON fi.fertilizer_id = sf.fertilizer_id
              LEFT JOIN farms fa ON fi.farm_id = fa.farm_id
             WHERE fi.farmer_id=?
             ORDER BY farm_name, fertilizer
            """,
            (farmer_id,),
        ).fetchall()
        farms = conn.execute(
            "SELECT * FROM farms WHERE farmer_id=? ORDER BY name", (farmer_id,)
        ).fetchall()
        ferts = conn.execute(
            "SELECT fertilizer_id, name FROM shop_fertilizers ORDER BY name"
        ).fetchall()
        return render_template("inventory.html", info=info, inv=inv, farms=farms, ferts=ferts)
    finally:
        conn.close()

@app.route("/inventory/assign", methods=["POST"])
def inventory_assign():
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    farmer_id = info["farmer"]["farmer_id"]

    fertilizer_id = int(request.form.get("fertilizer_id"))
    farm_id = int(request.form.get("farm_id"))
    qty = float(request.form.get("qty", "0") or 0)
    if qty <= 0:
        flash("Qty must be > 0", "error")
        return redirect(url_for("inventory"))

    conn = get_db()
    try:
        unassigned = conn.execute(
            """
            SELECT qty FROM farmer_inventory
             WHERE farmer_id=? AND farm_id IS NULL AND fertilizer_id=?
            """,
            (farmer_id, fertilizer_id),
        ).fetchone()
        if not unassigned or unassigned["qty"] < qty:
            flash("Not enough unassigned stock.", "error")
            return redirect(url_for("inventory"))

        conn.execute(
            """
            UPDATE farmer_inventory
               SET qty = qty - ?
             WHERE farmer_id=? AND farm_id IS NULL AND fertilizer_id=?
            """,
            (qty, farmer_id, fertilizer_id),
        )
        existing = conn.execute(
            """
            SELECT qty FROM farmer_inventory
             WHERE farmer_id=? AND farm_id=? AND fertilizer_id=?
            """,
            (farmer_id, farm_id, fertilizer_id),
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE farmer_inventory
                   SET qty = qty + ?
                 WHERE farmer_id=? AND farm_id=? AND fertilizer_id=?
                """,
                (qty, farmer_id, farm_id, fertilizer_id),
            )
        else:
            conn.execute(
                "INSERT INTO farmer_inventory (farmer_id, farm_id, fertilizer_id, qty) VALUES (?,?,?,?)",
                (farmer_id, farm_id, fertilizer_id, qty),
            )
        conn.commit()
        flash("Assigned to farm.", "success")
    finally:
        conn.close()

    return redirect(url_for("inventory"))

@app.route("/inventory/use", methods=["POST"])
def inventory_use():
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    farmer_id = info["farmer"]["farmer_id"]

    farm_id = int(request.form.get("farm_id"))
    fertilizer_id = int(request.form.get("fertilizer_id"))
    qty_used = float(request.form.get("qty_used", "0") or 0)
    if qty_used <= 0:
        flash("Qty must be > 0.", "error")
        return redirect(url_for("inventory"))

    conn = get_db()
    try:
        row = conn.execute(
            """
            SELECT qty FROM farmer_inventory
             WHERE farmer_id=? AND farm_id=? AND fertilizer_id=?
            """,
            (farmer_id, farm_id, fertilizer_id),
        ).fetchone()
        if not row or row["qty"] < qty_used:
            flash("Not enough stock on that farm.", "error")
            return redirect(url_for("inventory"))

        conn.execute(
            """
            UPDATE farmer_inventory
               SET qty = qty - ?
             WHERE farmer_id=? AND farm_id=? AND fertilizer_id=?
            """,
            (qty_used, farmer_id, farm_id, fertilizer_id),
        )
        conn.execute(
            """
            INSERT INTO usage_logs (farmer_id, farm_id, fertilizer_id, qty_used, used_at)
            VALUES (?,?,?,?,?)
            """,
            (farmer_id, farm_id, fertilizer_id, qty_used, datetime.now().isoformat(timespec="seconds")),
        )

        # low-stock auto notify
        cur_qty = conn.execute(
            """
            SELECT qty FROM farmer_inventory
             WHERE farmer_id=? AND farm_id=? AND fertilizer_id=?
            """,
            (farmer_id, farm_id, fertilizer_id),
        ).fetchone()
        rule = conn.execute(
            """
            SELECT threshold FROM low_stock_rules
             WHERE farmer_id=? AND farm_id=? AND fertilizer_id=?
            """,
            (farmer_id, farm_id, fertilizer_id),
        ).fetchone()
        if rule and cur_qty and cur_qty["qty"] <= rule["threshold"]:
            msg = f"Low stock alert for farm {farm_id}: fertilizer {fertilizer_id} at {cur_qty['qty']} kg"
            conn.execute(
                """
                INSERT INTO notifications (farmer_id, farm_id, fertilizer_id, message, created_at)
                VALUES (?,?,?,?,?)
                """,
                (farmer_id, farm_id, fertilizer_id, msg, datetime.now().isoformat(timespec="seconds")),
            )

        conn.commit()
        flash("Usage recorded.", "success")
    finally:
        conn.close()

    return redirect(url_for("inventory"))

@app.route("/notifications")
def notifications():
    info = current_user()
    if not info or info["user"]["role"] != "farmer":
        return redirect(url_for("login"))
    farmer_id = info["farmer"]["farmer_id"]

    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT * FROM notifications WHERE farmer_id=? ORDER BY created_at DESC",
            (farmer_id,),
        ).fetchall()
        conn.execute("UPDATE notifications SET seen=1 WHERE farmer_id=?", (farmer_id,))
        conn.commit()
        return render_template("reports.html", info=info, notifications=rows)
    finally:
        conn.close()

# ---------------------- ADMIN PAGES ----------------------
@app.route("/admin/inventory", methods=["GET", "POST"])
def admin_inventory():
    if not require_login(role="admin"):
        return redirect(url_for("login"))
    conn = get_db()
    try:
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            composition = request.form.get("composition", "").strip()
            price = float(request.form.get("price_per_kg", "0") or 0)
            stock = float(request.form.get("stock_qty", "0") or 0)
            if not name:
                flash("Name required.", "error")
            else:
                conn.execute(
                    "INSERT INTO shop_fertilizers (name, composition, price_per_kg, stock_qty) VALUES (?,?,?,?)",
                    (name, composition, price, stock),
                )
                conn.commit()
                flash("Item added to shop.", "success")
        items = conn.execute("SELECT * FROM shop_fertilizers ORDER BY name").fetchall()
        return render_template("admin_inventory.html", info=current_user(), items=items)
    finally:
        conn.close()

@app.route("/admin/farmers")
def admin_farmers():
    if not require_login(role="admin"):
        return redirect(url_for("login"))
    conn = get_db()
    try:
        rows = conn.execute(
            """
            SELECT fp.farmer_id, u.username, fp.name, fp.phone, fp.village, fp.district, fp.state, fp.farm_area
            FROM farmer_profile fp
            JOIN users u ON fp.user_id = u.user_id
            ORDER BY fp.farmer_id DESC
            """
        ).fetchall()
        return render_template("admin_farmers.html", info=current_user(), rows=rows)
    finally:
        conn.close()

@app.route("/admin/farmers/<int:farmer_id>/edit", methods=["GET", "POST"])
def admin_farmer_edit(farmer_id):
    if not require_login(role="admin"):
        return redirect(url_for("login"))
    conn = get_db()
    try:
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            farm_type = request.form.get("farm_type", "").strip()
            phone = request.form.get("phone", "").strip()
            village = request.form.get("village", "").strip()
            district = request.form.get("district", "").strip()
            state = request.form.get("state", "").strip()
            farm_area = float(request.form.get("farm_area", "0") or 0)
            conn.execute(
                """
                UPDATE farmer_profile
                   SET name=?, farm_type=?, phone=?, village=?, district=?, state=?, farm_area=?
                 WHERE farmer_id=?
                """,
                (name, farm_type, phone, village, district, state, farm_area, farmer_id),
            )
            conn.execute(
                "INSERT INTO audit_log (actor_user_id, action, target, created_at) VALUES (?,?,?,?)",
                (current_user()["user"]["user_id"], "edit_profile", f"farmer:{farmer_id}",
                 datetime.now().isoformat(timespec="seconds")),
            )
            conn.commit()
            flash("Farmer profile updated.", "success")
            return redirect(url_for("admin_farmers"))

        row = conn.execute(
            "SELECT * FROM farmer_profile WHERE farmer_id=?", (farmer_id,)
        ).fetchone()
        if not row:
            flash("Farmer not found.", "error")
            return redirect(url_for("admin_farmers"))
        return render_template("admin_farmer_edit.html", info=current_user(), r=row)
    finally:
        conn.close()

@app.route("/admin/farmers/<int:farmer_id>/farms", methods=["GET", "POST"])
def admin_farmer_farms(farmer_id):
    if not require_login(role="admin"):
        return redirect(url_for("login"))
    conn = get_db()
    try:
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            crop_type = request.form.get("crop_type", "").strip()
            fertilizer_req = request.form.get("fertilizer_req", "").strip()
            area = float(request.form.get("area", "0") or 0)
            if name:
                conn.execute(
                    "INSERT INTO farms (farmer_id, name, crop_type, fertilizer_req, area) VALUES (?,?,?,?,?)",
                    (farmer_id, name, crop_type, fertilizer_req, area),
                )
                conn.execute(
                    "INSERT INTO audit_log (actor_user_id, action, target, created_at) VALUES (?,?,?,?)",
                    (current_user()["user"]["user_id"], "add_farm", f"farmer:{farmer_id}",
                     datetime.now().isoformat(timespec="seconds")),
                )
                conn.commit()
                flash("Farm added.", "success")

        items = conn.execute(
            "SELECT * FROM farms WHERE farmer_id=? ORDER BY name", (farmer_id,)
        ).fetchall()
        return render_template(
            "admin_farmer_farms.html", info=current_user(), farmer_id=farmer_id, items=items
        )
    finally:
        conn.close()

@app.route("/admin/farms/<int:farm_id>/delete")
def admin_farm_delete(farm_id):
    if not require_login(role="admin"):
        return redirect(url_for("login"))
    conn = get_db()
    try:
        conn.execute("DELETE FROM farms WHERE farm_id=?", (farm_id,))
        conn.execute(
            "INSERT INTO audit_log (actor_user_id, action, target, created_at) VALUES (?,?,?,?)",
            (current_user()["user"]["user_id"], "delete_farm", f"farm:{farm_id}",
             datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()
        flash("Farm deleted.", "success")
    finally:
        conn.close()
    return redirect(request.referrer or url_for("admin_farmers"))

@app.route("/admin/farmers/<int:farmer_id>/inventory", methods=["GET", "POST"])
def admin_farmer_inventory(farmer_id):
    if not require_login(role="admin"):
        return redirect(url_for("login"))
    conn = get_db()
    try:
        if request.method == "POST":
            fertilizer_id = int(request.form.get("fertilizer_id"))
            farm_id_val = request.form.get("farm_id")
            farm_id = int(farm_id_val) if farm_id_val and farm_id_val != "None" else None
            qty = float(request.form.get("qty", "0") or 0)
            if qty < 0:
                flash("Qty cannot be negative.", "error")
            else:
                cur = conn.execute(
                    """
                    SELECT inv_id FROM farmer_inventory
                     WHERE farmer_id=? AND (farm_id IS ? OR farm_id = ?) AND fertilizer_id=?
                    """,
                    (farmer_id, None if farm_id is None else sqlite3.InterfaceError, farm_id, fertilizer_id),
                ).fetchone()
                if cur:
                    conn.execute("UPDATE farmer_inventory SET qty=? WHERE inv_id=?", (qty, cur["inv_id"]))
                else:
                    conn.execute(
                        "INSERT INTO farmer_inventory (farmer_id, farm_id, fertilizer_id, qty) VALUES (?,?,?,?)",
                        (farmer_id, farm_id, fertilizer_id, qty),
                    )
                conn.execute(
                    "INSERT INTO audit_log (actor_user_id, action, target, created_at) VALUES (?,?,?,?)",
                    (current_user()["user"]["user_id"], "set_inventory", f"farmer:{farmer_id}",
                     datetime.now().isoformat(timespec="seconds")),
                )
                conn.commit()
                flash("Inventory updated.", "success")

        inv = conn.execute(
            """
            SELECT fi.inv_id, fi.farm_id, COALESCE(fa.name, 'Unassigned') AS farm_name,
                   sf.name AS fertilizer, fi.fertilizer_id, fi.qty
              FROM farmer_inventory fi
              JOIN shop_fertilizers sf ON fi.fertilizer_id = sf.fertilizer_id
              LEFT JOIN farms fa ON fi.farm_id = fa.farm_id
             WHERE fi.farmer_id=?
             ORDER BY farm_name, fertilizer
            """,
            (farmer_id,),
        ).fetchall()
        farms = conn.execute("SELECT * FROM farms WHERE farmer_id=? ORDER BY name", (farmer_id,)).fetchall()
        ferts = conn.execute("SELECT fertilizer_id, name FROM shop_fertilizers ORDER BY name").fetchall()
        return render_template(
            "admin_farmer_inventory.html",
            info=current_user(),
            inv=inv,
            farms=farms,
            ferts=ferts,
            farmer_id=farmer_id,
        )
    finally:
        conn.close()

# ---------------------- CRON (reminders + low-stock sweep) ----------------------
@app.route("/cron/daily")
def cron_daily():
    # In production, protect this endpoint with a secret token
    conn = get_db()
    try:
        today = date.today().isoformat()

        # 1) usage update reminders
        rules = conn.execute("SELECT farmer_id, frequency_days, next_run_at FROM reminder_rules").fetchall()
        for r in rules:
            if r["next_run_at"] <= today:
                msg = "Reminder: Update today's fertilizer usage for your farms."
                conn.execute(
                    "INSERT INTO reminders_outbox (farmer_id, message, created_at) VALUES (?,?,?)",
                    (r["farmer_id"], msg, datetime.now().isoformat(timespec="seconds")),
                )
                conn.execute(
                    'UPDATE reminder_rules SET next_run_at = date(?, printf("+%d day", frequency_days)) WHERE farmer_id=?',
                    (today, r["farmer_id"]),
                )

        # 2) low-stock sweep
        rows = conn.execute(
            """
            SELECT l.farmer_id, l.farm_id, l.fertilizer_id, l.threshold, COALESCE(fi.qty,0) AS qty
              FROM low_stock_rules l
              LEFT JOIN farmer_inventory fi
                     ON fi.farmer_id = l.farmer_id
                    AND fi.farm_id   = l.farm_id
                    AND fi.fertilizer_id = l.fertilizer_id
            """
        ).fetchall()
        for x in rows:
            if x["qty"] <= x["threshold"]:
                msg = f"Low stock alert: farm {x['farm_id']} fertilizer {x['fertilizer_id']} at {x['qty']} kg"
                conn.execute(
                    """
                    INSERT INTO notifications (farmer_id, farm_id, fertilizer_id, message, created_at)
                    VALUES (?,?,?,?,?)
                    """,
                    (x["farmer_id"], x["farm_id"], x["fertilizer_id"], msg, datetime.now().isoformat(timespec="seconds")),
                )

        conn.commit()
        return "OK", 200
    finally:
        conn.close()

# ---------------------- MAIN ----------------------
if __name__ == "__main__":
    # print(app.url_map)  # uncomment to inspect registered routes
    app.run(debug=True)