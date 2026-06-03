from flask import Blueprint, request, jsonify, session
from database import get_db

orders_bp = Blueprint('orders', __name__)

# all valid order statuses — flow: pending → preparing → ready → (out_for_delivery) → completed
VALID_STATUSES = {'pending', 'preparing', 'ready', 'out_for_delivery', 'completed'}


def parse_price(value):
    # strip "JOD" label and convert to float
    return float(str(value).replace('JOD', '').strip())


def format_order(order, db):
    # build the full order response including items, add-ons, and total
    items      = db.execute('SELECT * FROM order_items WHERE order_id = ?', (order['id'],)).fetchall()
    items_list = []
    total      = 0
    for item in items:
        addons = db.execute(
            'SELECT addon_name, addon_price FROM order_item_addons WHERE order_item_id = ?', (item['id'],)
        ).fetchall()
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
    # place a new order — logged-in users only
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
    if order_type == 'Delivery' and not delivery_location:
        return jsonify({'success': False, 'message': 'Delivery location required'}), 400

    db       = get_db()
    # insert the order, then each item and its add-ons
    order_id = db.execute(
        'INSERT INTO orders (user_id, cafeteria_id, order_type, delivery_location, payment_method) VALUES (?, ?, ?, ?, ?)',
        (session['user_id'], cafeteria_id, order_type, delivery_location, payment_method)
    ).lastrowid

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
    # return all orders for the logged-in user
    if session.get('user_type') != 'user':
        return jsonify({'error': 'Login required'}), 401
    db     = get_db()
    orders = db.execute(
        'SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC', (session['user_id'],)
    ).fetchall()
    return jsonify([format_order(o, db) for o in orders])


@orders_bp.route('/cafeteria/<cafeteria_id>', methods=['GET'])
def get_cafeteria_orders(cafeteria_id):
    # return all orders for a cafeteria — admin only
    if session.get('user_type') != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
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
        # attach customer info for the admin dashboard
        formatted['userName']  = f"{o['name']} {o['last_name']}" if o['name'] else 'Unknown'
        formatted['userPhone'] = o['phone'] or ''
        result.append(formatted)
    return jsonify(result)


@orders_bp.route('/<int:order_id>/status', methods=['POST'])
def update_order_status(order_id):
    # admin manually advances the order status
    if session.get('user_type') != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    next_status = (request.get_json() or {}).get('status')
    if next_status not in VALID_STATUSES:
        return jsonify({'error': 'Invalid status'}), 400
    db    = get_db()
    order = db.execute('SELECT * FROM orders WHERE id = ?', (order_id,)).fetchone()
    if not order:
        return jsonify({'error': 'Order not found'}), 404
    if session.get('cafeteria_id') != order['cafeteria_id']:
        return jsonify({'error': 'Access denied'}), 403
    db.execute('UPDATE orders SET status = ? WHERE id = ?', (next_status, order_id))
    db.commit()
    return jsonify({'success': True, 'order': format_order(db.execute('SELECT * FROM orders WHERE id = ?', (order_id,)).fetchone(), db)})


@orders_bp.route('/<int:order_id>/complete', methods=['POST'])
def complete_order(order_id):
    # user marks their own order as collected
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
    # delete all orders for a cafeteria — admin only
    if session.get('user_type') != 'admin':
        return jsonify({'error': 'Admin access required'}), 403
    if session.get('cafeteria_id') != cafeteria_id:
        return jsonify({'error': 'Access denied'}), 403
    db        = get_db()
    order_ids = [r['id'] for r in db.execute(
        'SELECT id FROM orders WHERE cafeteria_id = ?', (cafeteria_id,)
    ).fetchall()]
    if order_ids:
        # manually cascade: delete add-ons → items → orders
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
