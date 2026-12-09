from flask import Flask, redirect, url_for
from config import Config
from routes.auth import auth_bp

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    app.register_blueprint(auth_bp, url_prefix="/auth")

    @app.route("/")
    def index():
        return redirect(url_for("auth.login"))

    @app.route("/dashboard")
    def temp_dashboard():
        from flask import session, render_template_string
        if "user_id" not in session:
            return redirect(url_for("auth.login"))
        return render_template_string("""
            {% extends "base.html" %}
            {% block content %}
            <div class="max-w-3xl mx-auto bg-white border border-slate-200 rounded-xl p-6 shadow-xs">
                <h1 class="text-xl font-semibold text-slate-900">Welcome, {{ session.user_name }}</h1>
                <p class="text-sm text-slate-500 mt-1">Institute: <span class="font-medium text-slate-800">{{ session.institute_name }}</span> ({{ session.role|upper }})</p>
                <div class="mt-4 inline-flex items-center px-2.5 py-1 rounded-md text-xs font-medium bg-emerald-50 text-emerald-700 border border-emerald-200">
                    Phase 1 Auth & Multi-Tenant Session Active
                </div>
            </div>
            {% endblock %}
        """)

    return app

app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
          
