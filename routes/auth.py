# this file handles everything related to accounts — registering, logging in, logging out, and checking who's logged in
from flask import Blueprint, request, jsonify, session
from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db
import re

auth_bp = Blueprint('auth', __name__)


def validate_password(password):
    # makes sure a password is strong enough before we save it
    # rules: 8-20 characters, must have uppercase, lowercase, a number, and a special character
    if not password or len(password) < 8:
        return False, "Password must be at least 8 characters"
    if len(password) > 20:
        return False, "Password must not exceed 20 characters"
    if not re.search(r'[A-Z]', password):
        return False, "Password must contain at least one uppercase letter"
    if not re.search(r'[a-z]', password):
        return False, "Password must contain at least one lowercase letter"
    if not re.search(r'\d', password):
        return False, "Password must contain at least one number"
    if not re.search(r'[!@#$%^&*()_+\-=\[\]{};\':"\\|,.<>\/?]', password):
        return False, "Password must contain at least one special character"
    return True, "Valid"


@auth_bp.route('/register', methods=['POST'])
def register():
    # called when a new student or faculty member fills in the signup form
    # phone number is used as their username — so it must be unique across all accounts
    data      = request.get_json()
    name      = (data.get('name') or '').strip()
    last_name = (data.get('lastName') or '').strip()
    phone     = (data.get('phone') or '').strip()
    password  = (data.get('password') or '').strip()

    # make sure all fields are filled in
    if not all([name, last_name, phone, password]):
        return jsonify({'success': False, 'message': 'All fields are required'}), 400

    # phone must be exactly 10 digits — no spaces or dashes
    if not re.match(r'^\d{10}$', phone):
        return jsonify({'success': False, 'message': 'Phone number must be exactly 10 digits'}), 400

    valid, msg = validate_password(password)
    if not valid:
        return jsonify({'success': False, 'message': msg}), 400

    db = get_db()
    # check if this phone number is already registered
    if db.execute('SELECT id FROM users WHERE phone = ?', (phone,)).fetchone():
        return jsonify({'success': False, 'message': 'Phone number already registered'}), 409

    # we never store the plain-text password — werkzeug hashes it before saving
    db.execute(
        'INSERT INTO users (name, last_name, phone, password) VALUES (?, ?, ?, ?)',
        (name, last_name, phone, generate_password_hash(password))
    )
    db.commit()
    return jsonify({'success': True, 'message': 'Registration successful'}), 201


@auth_bp.route('/register-admin', methods=['POST'])
def register_admin():
    # creates a new cafeteria staff account — each admin must be tied to one specific cafeteria
    data         = request.get_json()
    username     = (data.get('username') or '').strip()
    password     = (data.get('password') or '').strip()
    cafeteria_id = (data.get('cafeteriaId') or '').strip()

    if not all([username, password, cafeteria_id]):
        return jsonify({'success': False, 'message': 'All fields are required'}), 400

    valid, msg = validate_password(password)
    if not valid:
        return jsonify({'success': False, 'message': msg}), 400

    db = get_db()
    if db.execute('SELECT id FROM admins WHERE username = ?', (username,)).fetchone():
        return jsonify({'success': False, 'message': 'Admin username already registered'}), 409

    # make sure the cafeteria id they typed actually exists before creating the account
    if not db.execute('SELECT id FROM cafeterias WHERE id = ?', (cafeteria_id,)).fetchone():
        return jsonify({'success': False, 'message': 'Cafeteria id not found'}), 404

    db.execute(
        'INSERT INTO admins (username, password, cafeteria_id) VALUES (?, ?, ?)',
        (username, generate_password_hash(password), cafeteria_id)
    )
    db.commit()
    return jsonify({'success': True, 'message': 'Admin registration successful'}), 201


@auth_bp.route('/login', methods=['POST'])
def login():
    # one endpoint handles both students and admins — we try admin credentials first, then user
    # this way a single login form works for everyone without needing separate pages
    data     = request.get_json()
    username = (data.get('username') or '').strip()
    password = (data.get('password') or '').strip()

    if not username or not password:
        return jsonify({'success': False, 'message': 'All fields are required'}), 400

    db = get_db()

    # first: check if it's an admin logging in (they use a username)
    admin = db.execute('SELECT * FROM admins WHERE username = ?', (username,)).fetchone()
    if admin and check_password_hash(admin['password'], password):
        # store the admin's cafeteria_id in the session — this is how the dashboard knows which orders to show
        session.update({
            'user_id': None, 'admin_id': admin['id'],
            'username': admin['username'], 'cafeteria_id': admin['cafeteria_id'],
            'user_type': 'admin'
        })
        caf = db.execute('SELECT name FROM cafeterias WHERE id = ?', (admin['cafeteria_id'],)).fetchone()
        return jsonify({
            'success':       True,
            'userType':      'admin',
            'cafeteriaId':   admin['cafeteria_id'],
            'cafeteriaName': caf['name'] if caf else '',
            'username':      admin['username']
        })

    # second: check if it's a regular user logging in (they use their phone number)
    user = db.execute('SELECT * FROM users WHERE phone = ?', (username,)).fetchone()
    if user and check_password_hash(user['password'], password):
        session.update({
            'user_id': user['id'], 'admin_id': None,
            'username': user['phone'], 'user_type': 'user'
        })
        return jsonify({
            'success':  True,
            'userType': 'user',
            'userId':   user['id'],
            'name':     user['name'],
            'lastName': user['last_name'],
            'phone':    user['phone']
        })

    # if neither matched, credentials are wrong
    return jsonify({'success': False, 'message': 'Invalid credentials'}), 401


@auth_bp.route('/logout', methods=['POST'])
def logout():
    # clearing the session is all it takes — after this the backend treats them as a stranger
    session.clear()
    return jsonify({'success': True, 'message': 'Logged out'})


@auth_bp.route('/me', methods=['GET'])
def me():
    # the frontend calls this on every page load to check if the user is still logged in
    # it returns who they are and what type they are (user or admin) so the page knows what to show
    if 'user_type' not in session:
        return jsonify({'authenticated': False}), 401

    payload = {
        'authenticated': True,
        'userType':      session.get('user_type'),
        'userId':        session.get('user_id'),
        'username':      session.get('username'),
        'cafeteriaId':   session.get('cafeteria_id')
    }

    # for regular users, we also fetch their name and phone to display on the dashboard
    if session.get('user_type') == 'user' and session.get('user_id'):
        user = get_db().execute(
            'SELECT name, last_name, phone FROM users WHERE id = ?', (session['user_id'],)
        ).fetchone()
        if user:
            payload.update({'name': user['name'], 'lastName': user['last_name'], 'phone': user['phone']})

    return jsonify(payload)
