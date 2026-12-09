from functools import wraps
from flask import session, redirect, url_for, flash, abort
from services.supabase_client import supabase_admin

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("auth.login"))
        return f(*args, **kwargs)
    return decorated_function

def role_required(*allowed_roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("auth.login"))

            user_role = session.get("role")
            is_super_admin = session.get("is_super_admin", False)

            if is_super_admin and "super_admin" in allowed_roles:
                return f(*args, **kwargs)

            if user_role not in allowed_roles:
                flash("You do not have permission to access this page.", "error")
                return abort(403)

            if session.get("institute_status") in ["suspended", "expired"] and user_role != "super_admin":
                flash("Your institute subscription has expired or is suspended. Please renew to continue.", "error")
                return redirect(url_for("billing.subscription_page"))

            return f(*args, **kwargs)
        return decorated_function
    return decorator

def check_student_limit(institute_id: str) -> bool:
    sub = supabase_admin.table("subscriptions").select("*, subscription_plans(max_students)").eq("institute_id", institute_id).order("created_at", desc=True).limit(1).execute()
    if not sub.data:
        return False
    max_students = sub.data[0]["subscription_plans"]["max_students"]

    current_count = supabase_admin.table("students").select("id", count="exact").eq("institute_id", institute_id).neq("status", "inactive").execute()
    return (current_count.count or 0) < max_students
