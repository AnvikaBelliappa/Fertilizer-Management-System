import os
import sqlite3
import csv
from datetime import datetime
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'fertilizer.db')
MODELS_SQL = os.path.join(BASE_DIR, 'models.sql')
DATA_DIR = os.path.join(BASE_DIR, 'data')


def run_sql_file(conn, path):
    with open(path, 'r', encoding='utf-8') as f:
        conn.executescript(f.read())


def import_shop_csv(conn, csv_path):
    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows = [(r['name'], r['composition'], float(r['price_per_kg']), float(r['stock_qty'])) for r in reader]
    conn.executemany(
        'INSERT INTO shop_fertilizers (name, composition, price_per_kg, stock_qty) VALUES (?,?,?,?)',
        rows
    )


def ensure_admin(conn, username: str, password: str):
    row = conn.execute('SELECT user_id FROM users WHERE username=?', (username,)).fetchone()
    if row:
        return
    pw = generate_password_hash(password)
    conn.execute('INSERT INTO users (username, password_hash, role) VALUES (?,?,?)', (username, pw, 'admin'))


def main():
    first_time = not os.path.exists(DB_PATH)
    conn = sqlite3.connect(DB_PATH)
    try:
        run_sql_file(conn, MODELS_SQL)
        conn.commit()

        if first_time:
            # Seed admin
            admins_csv = os.path.join(DATA_DIR, 'admins.csv')
            if os.path.exists(admins_csv):
                with open(admins_csv, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    for r in reader:
                        ensure_admin(conn, r['username'], r['password'])
            else:
                ensure_admin(conn, 'admin', 'admin123')

            # Seed shop fertilizers
            fert_csv = os.path.join(DATA_DIR, 'fertilizers.csv')
            if os.path.exists(fert_csv):
                import_shop_csv(conn, fert_csv)

            conn.commit()
            print('Database created and seeded successfully.')
        else:
            print('Database schema ensured. (Existing data kept)')

    finally:
        conn.close()


if __name__ == '__main__':
    main()
