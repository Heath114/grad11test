# this is the entry point of the entire backend — when you run this file, the server starts
# flask is the framework that handles all incoming requests from the browser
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

# this hides the repetitive "GET /orders HTTP/1.1 200" lines in the terminal while running
logging.getLogger('werkzeug').setLevel(logging.ERROR)

app = Flask(__name__)

# this secret key is used to sign the session cookie — think of it as the lock on the user's login token
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-change-in-production')

# BASE_DIR is the folder where app.py lives — used to serve html files from the same location
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# CORS allows the frontend (running on port 5500 via VS Code Live Server) to talk to this backend (port 5001)
# without this, the browser would block all requests between the two
CORS(app, supports_credentials=True, origins=['http://localhost:5500', 'http://127.0.0.1:5500'])

# blueprints are how we split the backend into separate files — each one handles a different part of the system
# url_prefix means: any route inside auth.py starts with /auth, orders.py starts with /orders, and so on
app.register_blueprint(auth_bp,       url_prefix='/auth')
app.register_blueprint(cafeterias_bp, url_prefix='/cafeterias')
app.register_blueprint(orders_bp,     url_prefix='/orders')
app.register_blueprint(ratings_bp,    url_prefix='/ratings')
app.register_blueprint(complaints_bp, url_prefix='/complaints')

# close_db is called automatically after every request finishes — so we never leave open database connections
app.teardown_appcontext(close_db)

# this creates the database tables and fills them with the 8 cafeterias and demo accounts on first run
init_db()


# serves the main page when someone opens the root URL
@app.route('/')
def index():
    return send_from_directory(BASE_DIR, 'index.html')

# a simple health check — just confirms the server is alive
@app.route('/health')
def health():
    return {'status': 'healthy'}

# serves the food photos stored in the /photos folder
@app.route('/photos/<path:filename>')
def serve_photos(filename):
    return send_from_directory('photos', filename)

# serves any html, css, or js file the frontend asks for by name
@app.route('/<path:filename>')
def serve_frontend_files(filename):
    return send_from_directory(BASE_DIR, filename)


if __name__ == '__main__':
    # reads the port from the environment or defaults to 5001
    port = int(os.environ.get('PORT', 5001))
    app.run(debug=True, host='0.0.0.0', port=port)
