# this file does two things: manages the database connection, and defines all the tables
import sqlite3
import os
from flask import g
from werkzeug.security import generate_password_hash

# this is where the sqlite database file lives on disk — inside an /instance folder next to app.py
DATABASE = os.path.join(os.path.dirname(__file__), 'instance', 'cafeteria.db')


def get_db():
    # flask's 'g' object lives for exactly one request — we store the db connection there
    # so we open it once per request and reuse it instead of opening a new connection every time
    if 'db' not in g:
        conn = sqlite3.connect(DATABASE)
        # row_factory lets us access columns by name (row['name']) instead of index (row[0])
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


def close_db(e=None):
    # this is registered in app.py to run after every request automatically
    # it pulls the connection off g and closes it cleanly
    db = g.pop('db', None)
    if db is not None:
        db.close()


def init_db():
    # this runs once when the server starts — it creates all the tables if they don't exist yet
    # we use a separate connection here because init_db() runs before any request comes in,
    # so flask's 'g' object isn't available yet
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    c = conn.cursor()

    # the users table stores everyone who registers through the app (students, faculty)
    # phone is used as the login username, so it must be unique
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT    NOT NULL,
            last_name   TEXT    NOT NULL,
            phone       TEXT    NOT NULL UNIQUE,
            password    TEXT    NOT NULL,
            created_at  TEXT    DEFAULT (datetime('now'))
        )
    ''')

    # admins are the cafeteria staff — each admin is linked to exactly one cafeteria
    c.execute('''
        CREATE TABLE IF NOT EXISTS admins (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            username      TEXT    NOT NULL UNIQUE,
            password      TEXT    NOT NULL,
            cafeteria_id  TEXT    NOT NULL
        )
    ''')

    # the 8 university cafeterias — seeded below in _seed_cafeterias()
    c.execute('''
        CREATE TABLE IF NOT EXISTS cafeterias (
            id          TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            description TEXT,
            location    TEXT,
            hours       TEXT,
            notice      TEXT,
            image       TEXT
        )
    ''')

    # every item on a cafeteria's menu lives here
    # is_takeout separates regular menu items from sandwich/wrap items that have a ready_in time
    c.execute('''
        CREATE TABLE IF NOT EXISTS menu_items (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            cafeteria_id  TEXT    NOT NULL,
            category      TEXT    NOT NULL,
            name          TEXT    NOT NULL,
            description   TEXT,
            price         REAL    NOT NULL,
            image         TEXT,
            is_takeout    INTEGER DEFAULT 0,
            ready_in      TEXT,
            FOREIGN KEY (cafeteria_id) REFERENCES cafeterias(id)
        )
    ''')

    # optional extras that can be added to a menu item (e.g. extra cheese, add egg)
    c.execute('''
        CREATE TABLE IF NOT EXISTS menu_item_addons (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            menu_item_id  INTEGER NOT NULL,
            name          TEXT    NOT NULL,
            price         REAL    NOT NULL,
            FOREIGN KEY (menu_item_id) REFERENCES menu_items(id)
        )
    ''')

    # each row here is one order placed by a user
    # order_type is either 'Pickup' or 'Delivery'
    # status starts as 'pending' and the cafeteria admin advances it through the flow
    c.execute('''
        CREATE TABLE IF NOT EXISTS orders (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id           INTEGER NOT NULL,
            cafeteria_id      TEXT    NOT NULL,
            order_type        TEXT    NOT NULL DEFAULT 'Pickup',
            delivery_location TEXT,
            payment_method    TEXT    NOT NULL DEFAULT 'Cash',
            status            TEXT    NOT NULL DEFAULT 'pending',
            created_at        TEXT    DEFAULT (datetime('now')),
            FOREIGN KEY (user_id)      REFERENCES users(id),
            FOREIGN KEY (cafeteria_id) REFERENCES cafeterias(id)
        )
    ''')

    # each item within an order — one row per item the user added to their cart
    c.execute('''
        CREATE TABLE IF NOT EXISTS order_items (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id      INTEGER NOT NULL,
            menu_item_id  INTEGER,
            name          TEXT    NOT NULL,
            price         REAL    NOT NULL,
            category      TEXT,
            FOREIGN KEY (order_id) REFERENCES orders(id)
        )
    ''')

    # add-ons that were selected for a specific item in an order
    # e.g. if someone added "extra cheese" to a burger in their order, it goes here
    c.execute('''
        CREATE TABLE IF NOT EXISTS order_item_addons (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            order_item_id INTEGER NOT NULL,
            addon_name    TEXT    NOT NULL,
            addon_price   REAL    NOT NULL,
            FOREIGN KEY (order_item_id) REFERENCES order_items(id)
        )
    ''')

    # users can rate a cafeteria from 1 to 5 stars with an optional comment
    # the UNIQUE constraint means one user can only have one rating per cafeteria (updating replaces it)
    c.execute('''
        CREATE TABLE IF NOT EXISTS ratings (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id       INTEGER NOT NULL,
            cafeteria_id  TEXT    NOT NULL,
            score         INTEGER NOT NULL CHECK(score BETWEEN 1 AND 5),
            comment       TEXT,
            created_at    TEXT    DEFAULT (datetime('now')),
            UNIQUE(user_id, cafeteria_id),
            FOREIGN KEY (user_id)      REFERENCES users(id),
            FOREIGN KEY (cafeteria_id) REFERENCES cafeterias(id)
        )
    ''')

    # complaints and recommendations submitted through the feedback form
    # user_id can be null because even unauthenticated visitors can submit feedback
    c.execute('''
        CREATE TABLE IF NOT EXISTS complaints (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id       INTEGER,
            cafeteria_id  TEXT,
            subject       TEXT NOT NULL,
            message       TEXT NOT NULL,
            email         TEXT NOT NULL,
            type          TEXT NOT NULL DEFAULT 'complaint',
            created_at    TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (user_id)      REFERENCES users(id),
            FOREIGN KEY (cafeteria_id) REFERENCES cafeterias(id)
        )
    ''')

    conn.commit()
    # fill in the default data — admins, demo user, and the 8 cafeterias
    _seed_admins(c)
    _seed_demo_user(c)
    _seed_cafeterias(c)
    conn.commit()
    conn.close()
    print("Database initialised.")


def _seed_admins(c):
    # creates admin1 through admin8 — one for each cafeteria
    # each admin's password is the same as their username for simplicity
    # they only get created if they don't already exist, so this is safe to run on every startup
    for i in range(1, 9):
        username = f'admin{i}'
        if not c.execute('SELECT id FROM admins WHERE username = ?', (username,)).fetchone():
            c.execute(
                'INSERT INTO admins (username, password, cafeteria_id) VALUES (?, ?, ?)',
                (username, generate_password_hash(username), str(i))
            )


def _seed_demo_user(c):
    # a demo student account for quick testing — login with phone: user1 and password: user1
    if not c.execute('SELECT id FROM users WHERE phone = ?', ('user1',)).fetchone():
        c.execute(
            'INSERT INTO users (name, last_name, phone, password) VALUES (?, ?, ?, ?)',
            ('Demo', 'User', 'user1', generate_password_hash('user1'))
        )


def _seed_cafeterias(c):
    # the 8 cafeterias across campus — each has a name, description, location, hours, a notice, and a cover photo
    cafeterias = [
        ('1', 'Engineering Cafeteria 1', 'Authentic Jordanian meals perfect for long study sessions.', 'Engineering Building Level 2', '7:30 AM - 5:00 PM', 'Peak hours 11:30 AM – 1:30 PM • Expect short queues during capstone rush.', '/photos/engineering1/cover.jpg'),
        ('2', 'Engineering Cafeteria 2', 'Fresh mezze and grilled specialties for engineers on the go.', 'Engineering Annex Ground Floor', '8:00 AM - 7:00 PM', 'Mobile pickup shelf resets every 20 minutes—collect orders promptly.', '/photos/engineering2/cover.jpg'),
        ('3', 'Medicine Cafeteria', 'Nutritious Jordanian meals planned for medical students.', 'Medical Sciences Pavilion', '6:30 AM - 4:30 PM', 'Wellness drinks counter closes at 3:00 PM.', '/photos/medicine/cover.jpg'),
        ('4', 'Business Cafeteria', 'Premium Jordanian cuisine for business students.', 'Business School Atrium', '8:00 AM - 6:00 PM', 'Group orders available with 30 minutes notice.', '/photos/business/cover.jpg'),
        ('5', 'Science Cafeteria', 'Traditional flavors to fuel your discoveries.', 'Science Complex Lower Level', '7:45 AM - 6:15 PM', 'Daily fresh juice specials - ask at counter.', '/photos/science/cover.jpg'),
        ('6', 'Arts Cafeteria', 'Creative mezze and traditional comfort food.', 'Fine Arts Center Courtyard', '9:00 AM - 8:00 PM', 'Daily featured pastry from the student baking collective after 3 PM.', '/photos/arts/cover.jpg'),
        ('7', 'Law Cafeteria', 'Hearty meals for long study sessions.', 'Law School Commons', '7:30 AM - 9:00 PM', 'Case study combo upgrades available after 6 PM.', '/photos/law/cover.jpg'),
        ('8', 'Central Library Cafe', 'Quiet-friendly snacks and traditional beverages.', 'Central Library Ground Floor', '7:00 AM - 11:00 PM', 'Fresh mint tea available all day.', '/photos/library/cover.jpg'),
    ]
    for caf in cafeterias:
        # only insert if the cafeteria doesn't already exist — safe to re-run
        if not c.execute('SELECT id FROM cafeterias WHERE id = ?', (caf[0],)).fetchone():
            c.execute(
                'INSERT INTO cafeterias (id, name, description, location, hours, notice, image) VALUES (?, ?, ?, ?, ?, ?, ?)',
                caf
            )


if __name__ == '__main__':
    init_db()
