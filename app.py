import os

from flask import Flask, flash, jsonify, redirect, request, url_for

from config import Config
from extensions import db
from security import get_csrf_token


def create_app():
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)

    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)

    from routes_auth import auth_bp
    from routes_hoster import hoster_bp
    from routes_main import main_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(hoster_bp)

    @app.context_processor
    def inject_csrf():
        return {"csrf_token": get_csrf_token}

    @app.errorhandler(413)
    def too_large(_e):
        if request.path.startswith("/api/"):
            return jsonify({"error": "That file is too large. Max size is 15MB."}), 413
        flash("The file you tried to upload is too large (max 15MB).", "error")
        return redirect(url_for("main.dashboard"))

    with app.app_context():
        db.create_all()
        from migrations import migrate_legacy_chat_messages

        migrate_legacy_chat_messages()

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
