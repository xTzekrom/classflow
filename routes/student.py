import re
from datetime import date
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from services.supabase_client import supabase_admin

student_bp = Blueprint("student", __name__)

def require_student():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    if not session.get("is_verified"):
        return redirect(url_for("auth.verify_otp"))
    if session.get("role") == "pending":
        return redirect(url_for("auth.select_role"))
    if session.get("role") == "teacher":
        return redirect("/dashboard")
    return None

def extract_slug_from_input(raw_input: str) -> str:
    val = (raw_input or "").strip()
    if not val:
        return ""
    match = re.search(r"/join/([a-zA-Z0-9-]+)", val)
    if match:
        return match.group(1).strip()
    return val.strip("/").split("/")[-1]

def get_enrolled_batch_ids(user_id: str):
    res = supabase_admin.table("batch_enrollments").select("batch_id").eq("student_id", user_id).execute()
    return {r["batch_id"] for r in (res.data or [])}

@student_bp.route("/home")
def home():
    guard = require_student()
    if guard:
        return guard

    user_id = session["user_id"]
    user_res = supabase_admin.table("users").select("*").eq("id", user_id).limit(1).execute()
    user = user_res.data[0] if user_res.data else {}

    search_q = request.args.get("q", "").strip().lower()
    student_class = (user.get("class_std") or "").strip()
    student_city = (user.get("city") or "").strip()

    batches_res = supabase_admin.table("batches").select("*, institutes(name, slug, city, currency_symbol)").eq("is_open", True).execute()
    all_batches = batches_res.data or []
    enrolled_ids = get_enrolled_batch_ids(user_id)

    recommended, others = [], []
    for b in all_batches:
        inst = b.get("institutes") or {}
        b["institute_name"] = inst.get("name", "Coaching Institute")
        b["institute_slug"] = inst.get("slug", "")
        b["institute_city"] = inst.get("city", "")
        b["currency_symbol"] = inst.get("currency_symbol", "₹")
        b["is_enrolled"] = b["id"] in enrolled_ids

        if search_q:
            haystack = f"{b.get('title', '')} {b.get('subject', '')} {b.get('class_std', '')} {b.get('teacher_name', '')} {b['institute_name']} {b['institute_city']}".lower()
            if search_q not in haystack:
                continue

        class_match = student_class and student_class.lower() in (b.get("class_std") or "").lower()
        city_match = student_city and student_city.lower() in (b["institute_city"] or "").lower()
        if class_match or city_match:
            recommended.append(b)
        else:
            others.append(b)

    return render_template(
        "student/home.html",
        active_tab="home",
        user=user,
        recommended_batches=recommended,
        other_batches=others,
        search_q=request.args.get("q", "").strip()
    )

@student_bp.route("/join-by-link", methods=["POST"])
def join_by_link():
    guard = require_student()
    if guard:
        return guard

    slug = extract_slug_from_input(request.form.get("institute_link", ""))
    if not slug:
        flash("Please paste a valid institute link or slug.", "error")
        return redirect(url_for("student.home"))

    inst_res = supabase_admin.table("institutes").select("*").eq("slug", slug).limit(1).execute()
    if not inst_res.data:
        flash("No coaching institute found for that link.", "error")
        return redirect(url_for("student.home"))

    inst = inst_res.data[0]
    batches_res = supabase_admin.table("batches").select("*").eq("institute_id", inst["id"]).eq("is_open", True).execute()
    enrolled_ids = get_enrolled_batch_ids(session["user_id"])

    return render_template(
        "student/institute_batches.html",
        active_tab="home",
        institute=inst,
        batches=batches_res.data or [],
        enrolled_ids=enrolled_ids
    )

@student_bp.route("/enroll/<batch_id>", methods=["POST"])
def enroll_batch(batch_id):
    guard = require_student()
    if guard:
        return guard

    user_id = session["user_id"]
    batch_res = supabase_admin.table("batches").select("*").eq("id", batch_id).limit(1).execute()
    if not batch_res.data:
        flash("Batch not found.", "error")
        return redirect(url_for("student.home"))

    batch = batch_res.data[0]
    if not batch.get("is_open"):
        flash("This batch is currently closed for admissions.", "error")
        return redirect(url_for("student.home"))

    seats = int(batch.get("available_seats") or 0)
    if seats <= 0:
        flash("No seats available in this batch.", "error")
        return redirect(url_for("student.home"))

    existing = supabase_admin.table("batch_enrollments").select("id").eq("batch_id", batch_id).eq("student_id", user_id).limit(1).execute()
    if existing.data:
        flash("You are already enrolled in this batch!", "success")
        return redirect(url_for("student.batch_detail", batch_id=batch_id))

    mode = batch.get("mode", "offline")
    total_fee = float(batch.get("total_fee") or 0)
    admission_fee = float(batch.get("admission_fee") or 0)

    if mode == "online":
        paid_now = total_fee
        due_left = 0
    else:
        paid_now = admission_fee
        due_left = max(total_fee - admission_fee, 0)

    supabase_admin.table("batch_enrollments").insert({
        "batch_id": batch_id,
        "student_id": user_id,
        "institute_id": batch["institute_id"],
        "paid_amount": paid_now,
        "total_due": due_left,
        "status": "active"
    }).execute()

    supabase_admin.table("batches").update({"available_seats": seats - 1}).eq("id", batch_id).execute()

    flash(f"Joined {batch['title']}! Seats remaining: {seats - 1}.", "success")
    return redirect(url_for("student.batch_detail", batch_id=batch_id))

@student_bp.route("/my-batches")
def my_batches():
    guard = require_student()
    if guard:
        return guard

    enroll_res = supabase_admin.table("batch_enrollments").select("*, batches(*, institutes(name, currency_symbol))").eq("student_id", session["user_id"]).execute()
    return render_template("student/my_batches.html", active_tab="batches", enrollments=enroll_res.data or [])

@student_bp.route("/batch/<batch_id>", methods=["GET", "POST"])
def batch_detail(batch_id):
    guard = require_student()
    if guard:
        return guard

    user_id = session["user_id"]
    enr_res = supabase_admin.table("batch_enrollments").select("*, batches(*, institutes(name, currency_symbol))").eq("batch_id", batch_id).eq("student_id", user_id).limit(1).execute()
    if not enr_res.data:
        flash("Enroll in this batch first to access notes, lectures, and attendance.", "error")
        return redirect(url_for("student.home"))

    enrollment = enr_res.data[0]
    batch = enrollment["batches"]
    today_str = str(date.today())

    if request.method == "POST" and request.form.get("action") == "mark_qr":
        qr_code_input = request.form.get("qr_token", "").strip()
        sess_res = supabase_admin.table("attendance_sessions").select("*").eq("batch_id", batch_id).eq("session_date", today_str).eq("is_active", True).limit(1).execute()

        if not sess_res.data or sess_res.data[0]["qr_token"] != qr_code_input:
            flash("Invalid or expired attendance QR token for today.", "error")
        else:
            already = supabase_admin.table("attendance_logs").select("id").eq("batch_id", batch_id).eq("student_id", user_id).eq("marked_date", today_str).limit(1).execute()
            if already.data:
                flash("Attendance already marked for today (1 per 24h limit).", "error")
            else:
                supabase_admin.table("attendance_logs").insert({
                    "session_id": sess_res.data[0]["id"],
                    "batch_id": batch_id,
                    "student_id": user_id,
                    "method": "qr",
                    "marked_date": today_str
                }).execute()
                flash("Present! Your attendance is recorded for today.", "success")
        return redirect(url_for("student.batch_detail", batch_id=batch_id))

    materials_res = supabase_admin.table("batch_materials").select("*").eq("batch_id", batch_id).order("created_at", desc=True).execute()
    tests_res = supabase_admin.table("batch_tests").select("*").eq("batch_id", batch_id).order("created_at", desc=True).execute()
    att_today = supabase_admin.table("attendance_logs").select("id").eq("batch_id", batch_id).eq("student_id", user_id).eq("marked_date", today_str).limit(1).execute()

    return render_template(
        "student/batch_detail.html",
        active_tab="batches",
        enrollment=enrollment,
        batch=batch,
        materials=materials_res.data or [],
        tests=tests_res.data or [],
        marked_today=bool(att_today.data)
    )

@student_bp.route("/tests")
def tests():
    guard = require_student()
    if guard:
        return guard

    user_id = session["user_id"]
    enrolled_ids = list(get_enrolled_batch_ids(user_id))
    tests_list = []
    if enrolled_ids:
        t_res = supabase_admin.table("batch_tests").select("*, batches(title, subject)").in_("batch_id", enrolled_ids).order("created_at", desc=True).execute()
        tests_list = t_res.data or []

    sub_res = supabase_admin.table("test_submissions").select("*").eq("student_id", user_id).execute()
    submissions_by_test = {s["test_id"]: s for s in (sub_res.data or [])}

    return render_template(
        "student/tests.html",
        active_tab="tests",
        tests=tests_list,
        submissions_by_test=submissions_by_test
    )

@student_bp.route("/test/<test_id>", methods=["GET", "POST"])
def take_test(test_id):
    guard = require_student()
    if guard:
        return guard

    user_id = session["user_id"]
    t_res = supabase_admin.table("batch_tests").select("*, batches(title)").eq("id", test_id).limit(1).execute()
    if not t_res.data:
        flash("Test not found.", "error")
        return redirect(url_for("student.tests"))

    test = t_res.data[0]
    questions = test.get("questions") or []

    existing_sub = supabase_admin.table("test_submissions").select("*").eq("test_id", test_id).eq("student_id", user_id).limit(1).execute()
    if existing_sub.data:
        leaderboard = []
        rank = None
        if test.get("results_published"):
            all_subs = supabase_admin.table("test_submissions").select("student_id, score, total_marks, users(full_name)").eq("test_id", test_id).order("score", desc=True).execute().data or []
            for idx, row in enumerate(all_subs, start=1):
                leaderboard.append({
                    "rank": idx,
                    "name": (row.get("users") or {}).get("full_name", "Student"),
                    "score": row["score"],
                    "total": row["total_marks"]
                })
                if row["student_id"] == user_id:
                    rank = idx
        return render_template(
            "student/test_result.html",
            active_tab="tests",
            test=test,
            submission=existing_sub.data[0],
            rank=rank,
            leaderboard=leaderboard
        )

    if request.method == "POST":
        answers = {}
        score = 0
        for idx, q in enumerate(questions):
            qid = str(idx)
            chosen = (request.form.get(f"q_{idx}") or "").upper()
            answers[qid] = chosen
            if chosen and chosen == (q.get("correct") or "").upper():
                score += 1

        total_marks = len(questions)
        supabase_admin.table("test_submissions").insert({
            "test_id": test_id,
            "student_id": user_id,
            "answers": answers,
            "score": score,
            "total_marks": total_marks
        }).execute()

        flash(f"Test submitted! Auto-scored {score}/{total_marks}.", "success")
        return redirect(url_for("student.take_test", test_id=test_id))

    return render_template("student/take_test.html", active_tab="tests", test=test, questions=questions)

@student_bp.route("/progress")
def progress():
    guard = require_student()
    if guard:
        return guard

    user_res = supabase_admin.table("users").select("*").eq("id", session["user_id"]).limit(1).execute()
    user = user_res.data[0] if user_res.data else {}
    att_res = supabase_admin.table("attendance_logs").select("id").eq("student_id", session["user_id"]).execute()
    subs_res = supabase_admin.table("test_submissions").select("score, total_marks").eq("student_id", session["user_id"]).execute()

    return render_template(
        "student/progress.html",
        active_tab="progress",
        user=user,
        present_days=len(att_res.data or []),
        tests_taken=len(subs_res.data or [])
    )
