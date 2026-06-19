# this file handles everything to do with orders — placing them, viewing them, updating their status, and clearing them
from flask import Blueprint, request, jsonify, session
from database import get_db

orders_bp = Blueprint('orders', __name__)

# these are the only statuses an order can have — the flow goes left to right
# pending → preparing → ready → out_for_delivery (only for delivery orders) → completed
# nothing moves automatically — the cafeteria staff clicks a button to advance each order
VALID_STATUSES = {'pending', 'preparing', 'ready', 'out_for_delivery', 'completed'}


def parse_price(value):
    # prices arrive from the frontend as strings like "1.5 JOD"
    # this strips the "JOD" part and converts it to a plain number so we can store it in the db
    return float(str(value).replace('JOD', '').strip())


def format_order(order, db):
    # takes a raw order row from the database and builds the full response the frontend expects
    # fetches all the items in the order, their add-ons, and calculates the total in one pass
    items      = db.execute('SELECT * FROM order_items WHERE order_id = ?', (order['id'],)).fetchall()
    items_list = []
    total      = 0
    for item in items:
        addons = db.execute(
            'SELECT addon_name, addon_price FROM order_item_addons WHERE order_item_id = ?', (item['id'],)
        ).fetchall()
        # add this item's price plus any add-on prices to the running total
        total += item['price'] + sum(a['addon_price'] for a in addons)
        items_list.append({
            'id':       item['id'],
            'name':     item['name'],
            'price':    item['price'],
            'category': item['category'],
            'addOns':   [{'name': a['addon_name'], 'price': a['addon_price']} for a in addons]
        })
    return {
        'id':               order['id'],
        'cafeteriaId':      order['cafeteria_id'],
        'orderType':        order['order_type'],
        'deliveryLocation': order['delivery_location'],
        'paymentMethod':    order['payment_method'],
        'status':           order['status'],
        'createdAt':        order['created_at'],
        'items':            items_list,
        'total':            round(total, 2)
    }


@orders_bp.route('/', methods=['POST'])
def place_order():
    # called when the user taps "confirm order" on the checkout page
    # only logged-in users can place orders — admins cannot
    if session.get('user_type') != 'user':
        return jsonify({'success': False, 'message': 'Login required'}), 401

    data              = request.get_json()
    cafeteria_id      = data.get('cafeteriaId')
    order_type        = data.get('orderType', 'Pickup')
    delivery_location = data.get('deliveryLocation')
    payment_method    = data.get('paymentMethod', 'Cash')
    items             = data.get('items', [])

    if not cafeteria_id or not items:
        return jsonify({'success': False, 'message': 'Missing order data'}), 400

    # delivery orders must include a location — pickup orders don't need one
    if order_type == 'Delivery' and not delivery_location:
        return jsonify({'success': False, 'message': 'Delivery location required'}), 400

    db = get_db()
    # insert the order shell first — this gives us an id to attach the items to
    order_id = db.execute(
        'INSERT INTO orders (user_id, cafeteria_id, order_type, delivery_location, payment_method) VALUES (?, ?, ?, ?, ?)',
        (session['user_id'], cafeteria_id, order_type, delivery_location, payment_method)
    ).lastrowid

    # now loop through each item in the cart and save it along with any add-ons the user picked
    for item in items:
        item_id = db.execute(
            'INSERT INTO order_items (order_id, menu_item_id, name, price, category) VALUES (?, ?, ?, ?, ?)',
            (order_id, item.get('menuItemId'), item['name'], parse_price(item['price']), item.get('category', ''))
        ).lastrowid
        for addon in item.get('addOns', []):
            db.execute(
                'INSERT INTO order_item_addons (order_item_id, addon_name, addon_price) VALUES (?, ?, ?)',
                (item_id, addon['name'], parse_price(addon['price']))
            )

    db.commit()
    order = db.execute('SELECT * FROM orders WHERE id = ?', (order_id,)).fetchone()
    return jsonify({'success': True, 'order': format_order(order, db)}), 201


@orders_bp.route('/user', methods=['GET'])
def get_user_orders():
    # returns all orders for the currently logged-in user, newest first
    # the user's dashboard polls this every few seconds to show live status updates
    if session.get('user_type') != 'user':
        return jsonify({'error': 'Login required'}), 401
    db     = get_db()
    orders = db.execute(
        'SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC', (session['user_id'],)
    ).fetchall()
    return jsonify([format_order(o, db) for o in orders])


@orders_bp.route('/cafeteria/<cafeteria_id>', methods=['GET'])
def get_cafeteria_orders(cafeteria_id):
    # returns all orders for a specific cafeteria — only the admin of that cafeteria can call this
    # the admin dashboard polls this to stay up to date without needing a page refresh
    if session.get('user_type') != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    # extra check: make sure this admin actually belongs to this cafeteria
    if session.get('cafeteria_id') != cafeteria_id:
        return jsonify({'error': 'Access denied'}), 403
    db     = get_db()
    orders = db.execute('''
        SELECT o.*, u.name, u.last_name, u.phone
        FROM orders o LEFT JOIN users u ON o.user_id = u.id
        WHERE o.cafeteria_id = ? ORDER BY o.created_at DESC
    ''', (cafeteria_id,)).fetchall()
    result = []
    for o in orders:
        formatted              = format_order(o, db)
        # the admin dashboard shows the customer's name and phone next to each order
        formatted['userName']  = f"{o['name']} {o['last_name']}" if o['name'] else 'Unknown'
        formatted['userPhone'] = o['phone'] or ''
        result.append(formatted)
    return jsonify(result)


@orders_bp.route('/<int:order_id>/status', methods=['POST'])
def update_order_status(order_id):
    # this is the main action on the admin dashboard — staff clicks a button to move an order forward
    # every status change is a deliberate manual action — nothing advances automatically
    if session.get('user_type') != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    next_status = (request.get_json() or {}).get('status')
    if next_status not in VALID_STATUSES:
        return jsonify({'error': 'Invalid status'}), 400
    db    = get_db()
    order = db.execute('SELECT * FROM orders WHERE id = ?', (order_id,)).fetchone()
    if not order:
        return jsonify({'error': 'Order not found'}), 404
    # admins can only update orders from their own cafeteria
    if session.get('cafeteria_id') != order['cafeteria_id']:
        return jsonify({'error': 'Access denied'}), 403
    db.execute('UPDATE orders SET status = ? WHERE id = ?', (next_status, order_id))
    db.commit()
    return jsonify({'success': True, 'order': format_order(db.execute('SELECT * FROM orders WHERE id = ?', (order_id,)).fetchone(), db)})


@orders_bp.route('/<int:order_id>/complete', methods=['POST'])
def complete_order(order_id):
    # called when the user taps "i collected it" or "i received it" on their order tracker
    # this is the user's confirmation that the order is done on their end
    if session.get('user_type') != 'user':
        return jsonify({'error': 'Login required'}), 401
    db = get_db()
    if not db.execute('SELECT id FROM orders WHERE id = ? AND user_id = ?', (order_id, session['user_id'])).fetchone():
        return jsonify({'error': 'Order not found'}), 404
    db.execute("UPDATE orders SET status = 'completed' WHERE id = ?", (order_id,))
    db.commit()
    return jsonify({'success': True})


@orders_bp.route('/cafeteria/<cafeteria_id>/clear', methods=['DELETE'])
def clear_cafeteria_orders(cafeteria_id):
    # wipes all orders for a cafeteria — used by staff to reset the board at the end of a shift
    if session.get('user_type') != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    if session.get('cafeteria_id') != cafeteria_id:
        return jsonify({'error': 'Access denied'}), 403
    db        = get_db()
    order_ids = [r['id'] for r in db.execute(
        'SELECT id FROM orders WHERE cafeteria_id = ?', (cafeteria_id,)
    ).fetchall()]
    if order_ids:
        # sqlite doesn't cascade deletes automatically, so we delete related rows manually
        # the order matters: add-ons first, then items, then the orders themselves
        ph       = ','.join('?' * len(order_ids))
        item_ids = [r['id'] for r in db.execute(
            f'SELECT id FROM order_items WHERE order_id IN ({ph})', order_ids
        ).fetchall()]
        if item_ids:
            iph = ','.join('?' * len(item_ids))
            db.execute(f'DELETE FROM order_item_addons WHERE order_item_id IN ({iph})', item_ids)
        db.execute(f'DELETE FROM order_items WHERE order_id IN ({ph})', order_ids)
    db.execute('DELETE FROM orders WHERE cafeteria_id = ?', (cafeteria_id,))
    db.commit()
    return jsonify({'success': True})
