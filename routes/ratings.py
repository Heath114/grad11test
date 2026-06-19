# this file handles star ratings — fetching them for a cafeteria page, and submitting a new one
from flask import Blueprint, request, jsonify, session
from database import get_db

ratings_bp = Blueprint('ratings', __name__)


@ratings_bp.route('/<cafeteria_id>', methods=['GET'])
def get_ratings(cafeteria_id):
    # returns the average score, total review count, and the 20 most recent reviews for a cafeteria
    # this is displayed at the bottom of every cafeteria page
    db      = get_db()
    rows    = db.execute('''
        SELECT r.score, r.comment, r.created_at, u.name, u.last_name
        FROM ratings r JOIN users u ON r.user_id = u.id
        WHERE r.cafeteria_id = ?
        ORDER BY r.created_at DESC LIMIT 20
    ''', (cafeteria_id,)).fetchall()
    summary = db.execute(
        'SELECT ROUND(AVG(score), 1) as avg, COUNT(*) as total FROM ratings WHERE cafeteria_id = ?',
        (cafeteria_id,)
    ).fetchone()
    return jsonify({
        'average': summary['avg'] or 0,
        'total':   summary['total'],
        'reviews': [{'score': r['score'], 'comment': r['comment'], 'createdAt': r['created_at'], 'userName': f"{r['name']} {r['last_name']}"} for r in rows]
    })


@ratings_bp.route('/', methods=['POST'])
def submit_rating():
    # logged-in users can rate a cafeteria from 1 to 5 stars with an optional written comment
    # if they've already rated this cafeteria before, this updates their existing rating instead of adding a new one
    if session.get('user_type') != 'user':
        return jsonify({'success': False, 'message': 'Login required'}), 401

    data         = request.get_json()
    cafeteria_id = data.get('cafeteriaId')
    score        = data.get('score')
    comment      = (data.get('comment') or '').strip()

    if not cafeteria_id or score is None:
        return jsonify({'success': False, 'message': 'Missing fields'}), 400
    # score must be a whole number between 1 and 5
    if not isinstance(score, int) or not (1 <= score <= 5):
        return jsonify({'success': False, 'message': 'Score must be between 1 and 5'}), 400

    db       = get_db()
    existing = db.execute(
        'SELECT id FROM ratings WHERE user_id = ? AND cafeteria_id = ?',
        (session['user_id'], cafeteria_id)
    ).fetchone()

    if existing:
        # user already rated this cafeteria — update their score and reset the timestamp
        db.execute(
            'UPDATE ratings SET score = ?, comment = ?, created_at = datetime("now") WHERE id = ?',
            (score, comment, existing['id'])
        )
    else:
        # first time rating this cafeteria — insert a new row
        db.execute(
            'INSERT INTO ratings (user_id, cafeteria_id, score, comment) VALUES (?, ?, ?, ?)',
            (session['user_id'], cafeteria_id, score, comment)
        )
    db.commit()
    return jsonify({'success': True, 'message': 'Rating submitted'})
