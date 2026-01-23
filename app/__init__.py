from flask import Flask
from config.config import Config
from services.firebase_service import FirebaseService

firebase_service = None

def create_app(config_class=Config):
    app = Flask(__name__, template_folder='../templates', static_folder='../static')
    app.config.from_object(config_class)

    global firebase_service
    firebase_service = FirebaseService(app.config['FIREBASE_CREDENTIALS'])

    from app import routes
    app.register_blueprint(routes.bp)

    return app
