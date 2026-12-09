import os
from flask import Flask, redirect, url_for, session
from config import Config
from routes.auth import auth_bp
from routes.student import student_bp
from routes.teacher import teacher_bp

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    if not app.config.get("SECRET_KEY"):
        app.secret_key = os.environ.get("SECRET_KEY", "avenza-dev-secret-key")

    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(student_bp, url_prefix="/student")
    app.register_blueprint(teacher_bp)

    @app.route("/")
    def index():
        if "user_id" in session:
            role = session.get("role")
            if role == "student":
                return redirect(url_for("student.home"))
            if role == "teacher":
                return redirect(url_for("teacher.dashboard"))
            return redirect(url_for("auth.select_role"))
        return redirect(url_for("auth.login"))

    return app

app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
