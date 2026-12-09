import re
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from services.supabase_client import supabase_admin, supabase_auth, log_audit

auth_bp = Blueprint("auth", __name__)

def slugify(text: str) -> str:
    text = re.sub(r"[^\w\s-]", "", text.lower())
    return re.sub(r"[-\s]+", "-", text).strip("-")

def sync_user_session(user_id: str) -> str:
    """Loads user profile & role into Flask session and returns the exact next URL."""
    user_res = supabase_admin.table("users").select("*").eq("id", user_id).limit(1).execute()
    if not user_res.data:
        return url_for("auth.select_role")

    user = user_res.data[0]
    session["user_id"] = user_id
    session["user_name"] = user.get("full_name", "User")
    session["user_email"] = user.get("email", "")
    session["role"] = user.get("role", "pending")
    session["is_verified"] = user.get("is_verified", False)
    session["is_super_admin"] = user.get("is_super_admin", False)

    if session["is_super_admin"]:
        session["role"] = "super_admin"
        return "/dashboard"

    if not session["is_verified"]:
        return url_for("auth.verify_otp")

    role = session["role"]
    if role == "pending":
        return url_for("auth.select_role")

    if role == "student":
        if not user.get("class_std") or not user.get("city"):
            return url_for("auth.student_onboarding")
        return "/student/home"

    if role == "teacher":
        member_res = supabase_admin.table("institute_members").select("*, institutes(*)").eq("user_id", user_id).eq("is_active", True).limit(1).execute()
        if not member_res.data:
            return url_for("auth.teacher_onboarding")
        inst = member_res.data[0]["institutes"]
        session["institute_id"] = inst["id"]
        session["institute_name"] = inst["name"]
        session["institute_slug"] = inst["slug"]
        session["institute_status"] = inst["status"]
        session["currency_symbol"] = inst["currency_symbol"]
        return "/dashboard"

    return url_for("auth.select_role")

@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(sync_user_session(session["user_id"]))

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
                "email_confirm": False
            })
            user_id = auth_res.user.id

            supabase_admin.table("users").upsert({
                "id": user_id,
                "full_name": full_name,
                "email": email,
                "role": "pending",
                "is_verified": False
            }).execute()

            supabase_auth.auth.sign_in_with_otp({"email": email})

            session["user_id"] = user_id
            session["user_name"] = full_name
            session["user_email"] = email
            session["role"] = "pending"
            session["is_verified"] = False

            flash(f"We sent a 6-digit verification code to {email}. Verify to continue.", "success")
            return redirect(url_for("auth.verify_otp"))

        except Exception as e:
            flash(f"Signup failed: {str(e)}", "error")
            return render_template("auth/register.html")

    return render_template("auth/register.html")

@auth_bp.route("/verify-otp", methods=["GET", "POST"])
def verify_otp():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    email = session.get("user_email", "")

    if request.method == "POST":
        action = request.form.get("action", "verify")
        if action == "resend":
            try:
                supabase_auth.auth.sign_in_with_otp({"email": email})
                flash(f"New OTP sent to {email}.", "success")
            except Exception as e:
                flash(f"Could not resend OTP: {str(e)}", "error")
            return render_template("auth/verify_otp.html", email=email)

        otp_code = request.form.get("otp", "").strip()
        if not otp_code:
            flash("Please enter the 6-digit OTP code.", "error")
            return render_template("auth/verify_otp.html", email=email)

        try:
            supabase_auth.auth.verify_otp({
                "email": email,
                "token": otp_code,
                "type": "email"
            })
            supabase_admin.table("users").update({"is_verified": True}).eq("id", session["user_id"]).execute()
            session["is_verified"] = True
            flash("Email verified! Now choose your role.", "success")
            return redirect(sync_user_session(session["user_id"]))
        except Exception as e:
            flash(f"Invalid or expired OTP: {str(e)}", "error")

    return render_template("auth/verify_otp.html", email=email)

@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(sync_user_session(session["user_id"]))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        try:
            res = supabase_auth.auth.sign_in_with_password({"email": email, "password": password})
            next_url = sync_user_session(res.user.id)
            return redirect(next_url)
        except Exception:
            flash("Invalid email or password.", "error")

    return render_template("auth/login.html")

@auth_bp.route("/google")
def google_login():
    redirect_url = request.host_url.rstrip("/") + "/auth/callback"
    res = supabase_auth.auth.sign_in_with_oauth({
        "provider": "google",
        "options": {"redirect_to": redirect_url}
    })
    return redirect(res.url)

@auth_bp.route("/callback")
def google_callback():
    code = request.args.get("code")
    if not code:
        flash("Google sign-in cancelled or failed.", "error")
        return redirect(url_for("auth.login"))

    try:
        res = supabase_auth.auth.exchange_code_for_session({"auth_code": code})
        user = res.user
        user_id = user.id
        email = (user.email or "").lower()
        full_name = (user.user_metadata or {}).get("full_name") or email.split("@")[0]

        existing = supabase_admin.table("users").select("id").eq("id", user_id).limit(1).execute()
        if not existing.data:
            supabase_admin.table("users").insert({
                "id": user_id,
                "full_name": full_name,
                "email": email,
                "role": "pending",
                "is_verified": True
            }).execute()

        next_url = sync_user_session(user_id)
        return redirect(next_url)
    except Exception as e:
        flash(f"Google login error: {str(e)}", "error")
        return redirect(url_for("auth.login"))

@auth_bp.route("/select-role", methods=["GET", "POST"])
def select_role():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    if not session.get("is_verified"):
        return redirect(url_for("auth.verify_otp"))

    if request.method == "POST":
        chosen_role = request.form.get("role")
        if chosen_role not in ("student", "teacher"):
            flash("Please select a valid role.", "error")
            return render_template("auth/select_role.html")

        user_id = session["user_id"]
        supabase_admin.table("users").update({"role": chosen_role}).eq("id", user_id).execute()
        session["role"] = chosen_role

        if chosen_role == "student":
            return redirect(url_for("auth.student_onboarding"))
        return redirect(url_for("auth.teacher_onboarding"))

    return render_template("auth/select_role.html")

@auth_bp.route("/student/onboarding", methods=["GET", "POST"])
def student_onboarding():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    if not session.get("is_verified"):
        return redirect(url_for("auth.verify_otp"))

    if request.method == "POST":
        age_or_dob = request.form.get("age_or_dob", "").strip()
        class_std = request.form.get("class_std", "").strip()
        city = request.form.get("city", "").strip()
        phone = request.form.get("phone", "").strip()

        if not all([age_or_dob, class_std, city, phone]):
            flash("Please fill in all details to personalize your batches.", "error")
            return render_template("auth/student_onboarding.html")

        supabase_admin.table("users").update({
            "role": "student",
            "age_or_dob": age_or_dob,
            "class_std": class_std,
            "city": city,
            "phone": phone
        }).eq("id", session["user_id"]).execute()

        flash("Profile complete! Welcome to Avenza.", "success")
        return redirect("/student/home")

    return render_template("auth/student_onboarding.html")

@auth_bp.route("/teacher/onboarding", methods=["GET", "POST"])
def teacher_onboarding():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    if not session.get("is_verified"):
        return redirect(url_for("auth.verify_otp"))

    if request.method == "POST":
        institute_name = request.form.get("institute_name", "").strip()
        city = request.form.get("city", "").strip()
        phone = request.form.get("phone", "").strip()
        currency = request.form.get("currency", "INR")
        description = request.form.get("description", "").strip()

        currency_map = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}
        currency_symbol = currency_map.get(currency, "₹")

        if not all([institute_name, city, phone]):
            flash("Institute name, city, and phone are required.", "error")
            return render_template("auth/teacher_onboarding.html")

        try:
            user_id = session["user_id"]
            email = session.get("user_email", "")

            supabase_admin.table("users").update({
                "role": "teacher",
                "phone": phone,
                "city": city
            }).eq("id", user_id).execute()

            base_slug = slugify(institute_name) or "institute"
            inst_res = supabase_admin.table("institutes").insert({
                "name": institute_name,
                "slug": f"{base_slug}-{user_id[:6]}",
                "email": email,
                "phone": phone,
                "city": city,
                "description": description,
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
            sync_user_session(user_id)
            flash("Your Coaching Workspace is live!", "success")
            return redirect("/dashboard")

        except Exception as e:
            flash(f"Setup failed: {str(e)}", "error")

    return render_template("auth/teacher_onboarding.html")

@auth_bp.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully.", "success")
    return redirect(url_for("auth.login"))
