from flask import Flask, send_from_directory
from flask_cors import CORS
from database import init_db, close_db
from routes.auth import auth_bp
from routes.cafeterias import cafeterias_bp
from routes.orders import orders_bp
from routes.ratings import ratings_bp
from routes.complaints import complaints_bp
import os
import logging

# suppress request logs
logging.getLogger('werkzeug').setLevel(logging.ERROR)

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-change-in-production')
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# allow live server during local dev
CORS(app, supports_credentials=True, origins=['http://localhost:5500', 'http://127.0.0.1:5500'])

# register route blueprints
app.register_blueprint(auth_bp,       url_prefix='/auth')
app.register_blueprint(cafeterias_bp, url_prefix='/cafeterias')
app.register_blueprint(orders_bp,     url_prefix='/orders')
app.register_blueprint(ratings_bp,    url_prefix='/ratings')
app.register_blueprint(complaints_bp, url_prefix='/complaints')

# close db connection after each request
app.teardown_appcontext(close_db)
# init schema and seed data on startup
init_db()


@app.route('/')
def index():
    return send_from_directory(BASE_DIR, 'index.html')

@app.route('/health')
def health():
    return {'status': 'healthy'}

# serve photos from the /photos folder
@app.route('/photos/<path:filename>')
def serve_photos(filename):
    return send_from_directory('photos', filename)

# serve any frontend file by name
@app.route('/<path:filename>')
def serve_frontend_files(filename):
    return send_from_directory(BASE_DIR, filename)


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5001))
    app.run(debug=True, host='0.0.0.0', port=port)
