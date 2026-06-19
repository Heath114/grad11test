# this file handles fetching cafeteria data — the list of all cafeterias, and a single cafeteria with its full menu
from flask import Blueprint, jsonify
from database import get_db

cafeterias_bp = Blueprint('cafeterias', __name__)


def build_cafeteria(row, db, include_menu=False):
    # builds the data object for a single cafeteria
    # when listing all cafeterias on the home grid, we skip the menu to keep the response small and fast
    # when the user opens a specific cafeteria, we include the full menu
    caf = {
        'id':          row['id'],
        'name':        row['name'],
        'description': row['description'],
        'location':    row['location'],
        'hours':       row['hours'],
        'notice':      row['notice'],
        'image':       row['image'],
    }

    # calculate the average star rating and total number of reviews for this cafeteria
    rating_row = db.execute(
        'SELECT ROUND(AVG(score), 1) as avg, COUNT(*) as total FROM ratings WHERE cafeteria_id = ?',
        (row['id'],)
    ).fetchone()
    caf['rating']       = rating_row['avg'] or 0
    caf['rating_count'] = rating_row['total']

    # stop here if we only need the basic info (used for the cafeteria grid on the home page)
    if not include_menu:
        return caf

    # fetch all menu items for this cafeteria, ordered by type and category
    items        = db.execute(
        'SELECT * FROM menu_items WHERE cafeteria_id = ? ORDER BY is_takeout, category, id',
        (row['id'],)
    ).fetchall()
    menu_dict    = {}
    takeout_list = []

    for item in items:
        # fetch any add-ons available for this menu item (e.g. extra cheese, add egg)
        addons = db.execute(
            'SELECT name, price FROM menu_item_addons WHERE menu_item_id = ?', (item['id'],)
        ).fetchall()
        item_obj = {
            'id':          item['id'],
            'name':        item['name'],
            'description': item['description'],
            'price':       item['price'],
            'image':       item['image'],
            'addOns':      [{'name': a['name'], 'price': a['price']} for a in addons],
        }
        # takeout items (sandwiches, wraps) go into their own section with a ready_in time
        # regular items are grouped under their category heading (Breakfast, Lunch, etc.)
        if item['is_takeout']:
            item_obj['readyIn'] = item['ready_in']
            takeout_list.append(item_obj)
        else:
            menu_dict.setdefault(item['category'], []).append(item_obj)

    caf['menu']    = [{'category': k, 'items': v} for k, v in menu_dict.items()]
    caf['takeout'] = takeout_list
    return caf


@cafeterias_bp.route('/', methods=['GET'])
def list_cafeterias():
    # returns all 8 cafeterias without their menus — used to build the cafeteria selection grid on the home page
    db = get_db()
    return jsonify([build_cafeteria(r, db) for r in db.execute('SELECT * FROM cafeterias ORDER BY id').fetchall()])


@cafeterias_bp.route('/<cafeteria_id>', methods=['GET'])
def get_cafeteria(cafeteria_id):
    # returns a single cafeteria with its full menu — called when the user taps into a cafeteria card
    db  = get_db()
    row = db.execute('SELECT * FROM cafeterias WHERE id = ?', (cafeteria_id,)).fetchone()
    if not row:
        return jsonify({'error': 'Cafeteria not found'}), 404
    return jsonify(build_cafeteria(row, db, include_menu=True))
