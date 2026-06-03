from flask import Blueprint, request, jsonify, session
from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db
import re

auth_bp = Blueprint('auth', __name__)


def validate_password(password):
    # 8–20 chars, must include upper, lower, digit, and special character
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
    # register a new user account
    data      = request.get_json()
    name      = (data.get('name') or '').strip()
    last_name = (data.get('lastName') or '').strip()
    phone     = (data.get('phone') or '').strip()
    password  = (data.get('password') or '').strip()

    if not all([name, last_name, phone, password]):
        return jsonify({'success': False, 'message': 'All fields are required'}), 400
    if not re.match(r'^\d{10}$', phone):
        return jsonify({'success': False, 'message': 'Phone number must be exactly 10 digits'}), 400
    valid, msg = validate_password(password)
    if not valid:
        return jsonify({'success': False, 'message': msg}), 400

    db = get_db()
    # phone is the unique identifier — reject duplicates
    if db.execute('SELECT id FROM users WHERE phone = ?', (phone,)).fetchone():
        return jsonify({'success': False, 'message': 'Phone number already registered'}), 409
    db.execute(
        'INSERT INTO users (name, last_name, phone, password) VALUES (?, ?, ?, ?)',
        (name, last_name, phone, generate_password_hash(password))
    )
    db.commit()
    return jsonify({'success': True, 'message': 'Registration successful'}), 201


@auth_bp.route('/register-admin', methods=['POST'])
def register_admin():
    # register a new admin tied to a specific cafeteria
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
    # verify the cafeteria id exists before creating the admin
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
    # single login endpoint — checks admin credentials first, then user
    data     = request.get_json()
    username = (data.get('username') or '').strip()
    password = (data.get('password') or '').strip()

    if not username or not password:
        return jsonify({'success': False, 'message': 'All fields are required'}), 400

    db = get_db()

    # try admin login
    admin = db.execute('SELECT * FROM admins WHERE username = ?', (username,)).fetchone()
    if admin and check_password_hash(admin['password'], password):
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

    # try user login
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

    return jsonify({'success': False, 'message': 'Invalid credentials'}), 401


@auth_bp.route('/logout', methods=['POST'])
def logout():
    # clear session on logout
    session.clear()
    return jsonify({'success': True, 'message': 'Logged out'})


@auth_bp.route('/me', methods=['GET'])
def me():
    # return current session info — used by frontend to verify login state
    if 'user_type' not in session:
        return jsonify({'authenticated': False}), 401

    payload = {
        'authenticated': True,
        'userType':      session.get('user_type'),
        'userId':        session.get('user_id'),
        'username':      session.get('username'),
        'cafeteriaId':   session.get('cafeteria_id')
    }

    # attach name and phone for user accounts
    if session.get('user_type') == 'user' and session.get('user_id'):
        user = get_db().execute(
            'SELECT name, last_name, phone FROM users WHERE id = ?', (session['user_id'],)
        ).fetchone()
        if user:
            payload.update({'name': user['name'], 'lastName': user['last_name'], 'phone': user['phone']})

    return jsonify(payload)
