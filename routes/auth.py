import re
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from services.supabase_client import supabase_admin, supabase_auth, log_audit

auth_bp = Blueprint("auth", __name__)

def slugify(text: str) -> str:
    text = re.sub(r"[^\w\s-]", "", text.lower())
    return re.sub(r"[-\s]+", "-", text).strip("-")

def load_user_session(user_id: str):
    user_data = supabase_admin.table("users").select("*").eq("id", user_id).single().execute().data
    session["user_id"] = user_id
    session["user_name"] = user_data["full_name"]
    session["is_super_admin"] = user_data.get("is_super_admin", False)

    if session["is_super_admin"]:
        session["role"] = "super_admin"
        return "/dashboard"

    member_res = supabase_admin.table("institute_members").select("*, institutes(*)").eq("user_id", user_id).eq("is_active", True).limit(1).execute()
    if not member_res.data:
        return url_for("auth.onboarding")

    member = member_res.data[0]
    inst = member["institutes"]
    session["institute_id"] = inst["id"]
    session["institute_name"] = inst["name"]
    session["institute_status"] = inst["status"]
    session["currency_symbol"] = inst["currency_symbol"]
    session["role"] = member["role"]
    return "/dashboard"

@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect("/dashboard")

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not all([full_name, email, password]):
            flash("All fields are required.", "error")
            return render_template("auth/register.html")

        try:
            auth_res = supabase_admin.auth.admin.create_user({
                "email": email,
                "password": password,
                "email_confirm": True
            })
            user_id = auth_res.user.id

            supabase_admin.table("users").upsert({
                "id": user_id,
                "full_name": full_name,
                "email": email
            }).execute()

            # Auto-login right after signup and go to Institute Setup
            supabase_auth.auth.sign_in_with_password({"email": email, "password": password})
            session["user_id"] = user_id
            session["user_name"] = full_name
            session["is_super_admin"] = False

            return redirect(url_for("auth.onboarding"))

        except Exception as e:
            flash(f"Signup failed: {str(e)}", "error")
            return render_template("auth/register.html")

    return render_template("auth/register.html")

@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect("/dashboard")

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        try:
            res = supabase_auth.auth.sign_in_with_password({"email": email, "password": password})
            next_url = load_user_session(res.user.id)
            return redirect(next_url)

        except Exception as e:
            flash(f"Login failed: {str(e)}", "error")

    return render_template("auth/login.html")

@auth_bp.route("/onboarding", methods=["GET", "POST"])
def onboarding():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    if "institute_id" in session:
        return redirect("/dashboard")

    if request.method == "POST":
        institute_name = request.form.get("institute_name", "").strip()
        phone = request.form.get("phone", "").strip()
        currency = request.form.get("currency", "INR")
        currency_map = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}
        currency_symbol = currency_map.get(currency, "₹")

        if not institute_name or not phone:
            flash("Institute name and phone are required.", "error")
            return render_template("auth/onboarding.html")

        try:
            user_id = session["user_id"]
            user_row = supabase_admin.table("users").select("email").eq("id", user_id).single().execute().data
            supabase_admin.table("users").update({"phone": phone}).eq("id", user_id).execute()

            base_slug = slugify(institute_name) or "institute"
            inst_res = supabase_admin.table("institutes").insert({
                "name": institute_name,
                "slug": f"{base_slug}-{user_id[:6]}",
                "email": user_row["email"],
                "phone": phone,
                "currency_code": currency,
                "currency_symbol": currency_symbol,
                "status": "trial"
            }).execute()
            institute = inst_res.data[0]

            supabase_admin.table("institute_members").insert({
                "institute_id": institute["id"],
                "user_id": user_id,
                "role": "owner"
            }).execute()

            plan_res = supabase_admin.table("subscription_plans").select("id").eq("name", "Growth").limit(1).execute()
            if plan_res.data:
                plan_id = plan_res.data[0]["id"]
            else:
                new_plan = supabase_admin.table("subscription_plans").insert({
                    "name": "Growth",
                    "price_inr": 999,
                    "price_usd": 19,
                    "max_students": 250,
                    "features": {"whatsapp_reminders": True, "pdf_receipts": True}
                }).execute()
                plan_id = new_plan.data[0]["id"]

            supabase_admin.table("subscriptions").insert({
                "institute_id": institute["id"],
                "plan_id": plan_id,
                "status": "trialing"
            }).execute()

            log_audit(institute["id"], user_id, "INSTITUTE_CREATED", "institute", institute["id"])
            load_user_session(user_id)
            flash("Welcome to Avenza! Your 14-day free trial is active.", "success")
            return redirect("/dashboard")

        except Exception as e:
            flash(f"Setup failed: {str(e)}", "error")

    return render_template("auth/onboarding.html")

@auth_bp.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully.", "success")
    return redirect(url_for("auth.login"))
