import uuid
from datetime import date
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from services.supabase_client import supabase_admin

teacher_bp = Blueprint("teacher", __name__)

def require_teacher():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    if not session.get("is_verified"):
        return redirect(url_for("auth.verify_otp"))
    if session.get("role") == "pending":
        return redirect(url_for("auth.select_role"))
    if session.get("role") == "student":
        return redirect("/student/home")
    if "institute_id" not in session:
        return redirect(url_for("auth.teacher_onboarding"))
    return None

@teacher_bp.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    guard = require_teacher()
    if guard:
        return guard

    inst_id = session["institute_id"]

    if request.method == "POST":
        action = request.form.get("action")

        if action == "create_batch":
            title = request.form.get("title", "").strip()
            class_std = request.form.get("class_std", "").strip()
            subject = request.form.get("subject", "").strip()
            teacher_name = request.form.get("teacher_name", "").strip() or session.get("user_name", "Faculty")
            mode = request.form.get("mode", "offline")
            total_seats = max(int(request.form.get("total_seats") or 40), 1)
            total_fee = max(float(request.form.get("total_fee") or 0), 0)
            admission_fee = 0.0 if mode == "online" else max(float(request.form.get("admission_fee") or 0), 0)
            allow_installments = (mode == "offline")

            if title and class_std and subject:
                supabase_admin.table("batches").insert({
                    "institute_id": inst_id,
                    "title": title,
                    "class_std": class_std,
                    "subject": subject,
                    "teacher_name": teacher_name,
                    "mode": mode,
                    "total_seats": total_seats,
                    "available_seats": total_seats,
                    "admission_fee": admission_fee,
                    "total_fee": total_fee,
                    "allow_installments": allow_installments,
                    "is_open": True
                }).execute()
                flash(f"Batch '{title}' created ({mode.upper()})!", "success")
            return redirect(url_for("teacher.dashboard"))

        if action == "toggle_batch":
            batch_id = request.form.get("batch_id")
            curr = supabase_admin.table("batches").select("is_open").eq("id", batch_id).eq("institute_id", inst_id).limit(1).execute().data
            if curr:
                new_state = not bool(curr[0]["is_open"])
                supabase_admin.table("batches").update({"is_open": new_state}).eq("id", batch_id).execute()
                flash(f"Batch status updated to {'OPEN' if new_state else 'CLOSED'}.", "success")
            return redirect(url_for("teacher.dashboard"))

        if action == "duplicate_batch":
            batch_id = request.form.get("batch_id")
            src = supabase_admin.table("batches").select("*").eq("id", batch_id).eq("institute_id", inst_id).limit(1).execute().data
            if src:
                b = src[0]
                supabase_admin.table("batches").insert({
                    "institute_id": inst_id,
                    "title": f"{b['title']} (Copy)",
                    "class_std": b["class_std"],
                    "subject": b["subject"],
                    "teacher_name": b["teacher_name"],
                    "mode": b["mode"],
                    "total_seats": b["total_seats"],
                    "available_seats": b["total_seats"],
                    "admission_fee": b["admission_fee"],
                    "total_fee": b["total_fee"],
                    "allow_installments": b["allow_installments"],
                    "is_open": True
                }).execute()
                flash("Batch duplicated with fresh seats!", "success")
            return redirect(url_for("teacher.dashboard"))

    inst = supabase_admin.table("institutes").select("*").eq("id", inst_id).limit(1).execute().data[0]
    batches = supabase_admin.table("batches").select("*").eq("institute_id", inst_id).order("created_at", desc=True).execute().data or []
    enrollments = supabase_admin.table("batch_enrollments").select("paid_amount, total_due").eq("institute_id", inst_id).execute().data or []

    total_collected = sum(float(e.get("paid_amount") or 0) for e in enrollments)
    total_pending = sum(float(e.get("total_due") or 0) for e in enrollments)

    return render_template(
        "teacher/dashboard.html",
        institute=inst,
        batches=batches,
        total_students=len(enrollments),
        total_collected=total_collected,
        total_pending=total_pending
    )

@teacher_bp.route("/batch/<batch_id>", methods=["GET", "POST"])
def manage_batch(batch_id):
    guard = require_teacher()
    if guard:
        return guard

    inst_id = session["institute_id"]
    b_res = supabase_admin.table("batches").select("*").eq("id", batch_id).eq("institute_id", inst_id).limit(1).execute()
    if not b_res.data:
        flash("Batch not found.", "error")
        return redirect(url_for("teacher.dashboard"))

    batch = b_res.data[0]
    today_str = str(date.today())

    if request.method == "POST":
        action = request.form.get("action")

        # 1. Generate / Refresh Daily Attendance QR Token
        if action == "rotate_qr":
            new_token = str(uuid.uuid4())[:8].upper()
            supabase_admin.table("attendance_sessions").update({"is_active": False}).eq("batch_id", batch_id).eq("session_date", today_str).execute()
            supabase_admin.table("attendance_sessions").insert({
                "institute_id": inst_id,
                "batch_id": batch_id,
                "qr_token": new_token,
                "session_date": today_str,
                "is_active": True
            }).execute()
            flash(f"New Attendance QR token generated for today: {new_token}", "success")
            return redirect(url_for("teacher.manage_batch", batch_id=batch_id))

        # 2. Manual Present / Absent toggle for students without phone
        if action == "mark_manual":
            student_id = request.form.get("student_id")
            status = request.form.get("status", "present")
            existing_log = supabase_admin.table("attendance_logs").select("id").eq("batch_id", batch_id).eq("student_id", student_id).eq("marked_date", today_str).limit(1).execute()
            if status == "present" and not existing_log.data:
                sess = supabase_admin.table("attendance_sessions").select("id").eq("batch_id", batch_id).eq("session_date", today_str).limit(1).execute().data
                sess_id = sess[0]["id"] if sess else None
                supabase_admin.table("attendance_logs").insert({
                    "session_id": sess_id,
                    "batch_id": batch_id,
                    "student_id": student_id,
                    "method": "manual",
                    "marked_date": today_str
                }).execute()
            elif status == "absent" and existing_log.data:
                supabase_admin.table("attendance_logs").delete().eq("id", existing_log.data[0]["id"]).execute()
            flash("Attendance updated.", "success")
            return redirect(url_for("teacher.manage_batch", batch_id=batch_id))

        # 3. Add Note / Lecture / Board Screenshot
        if action == "add_material":
            kind = request.form.get("kind", "note")
            title = request.form.get("title", "").strip()
            url_or_content = request.form.get("url_or_content", "").strip()
            if title and url_or_content:
                supabase_admin.table("batch_materials").insert({
                    "batch_id": batch_id,
                    "institute_id": inst_id,
                    "kind": kind,
                    "title": title,
                    "url_or_content": url_or_content
                }).execute()
                flash("Study material added to batch.", "success")
            return redirect(url_for("teacher.manage_batch", batch_id=batch_id))

        if action == "delete_material":
            mat_id = request.form.get("material_id")
            supabase_admin.table("batch_materials").delete().eq("id", mat_id).eq("batch_id", batch_id).execute()
            flash("Material removed.", "success")
            return redirect(url_for("teacher.manage_batch", batch_id=batch_id))

        # 4. Create MCQ Test
        if action == "create_test":
            test_title = request.form.get("test_title", "").strip()
            subject = request.form.get("subject", "").strip() or batch["subject"]
            chapter = request.form.get("chapter", "").strip()
            q_text = request.form.get("q_text", "").strip()
            opt_a = request.form.get("opt_a", "").strip()
            opt_b = request.form.get("opt_b", "").strip()
            opt_c = request.form.get("opt_c", "").strip()
            opt_d = request.form.get("opt_d", "").strip()
            correct = (request.form.get("correct", "A") or "A").upper()

            questions = []
            if q_text and opt_a and opt_b:
                questions.append({
                    "question": q_text,
                    "options": {"A": opt_a, "B": opt_b, "C": opt_c, "D": opt_d},
                    "correct": correct
                })

            if test_title and chapter and questions:
                supabase_admin.table("batch_tests").insert({
                    "batch_id": batch_id,
                    "institute_id": inst_id,
                    "title": test_title,
                    "subject": subject,
                    "chapter": chapter,
                    "mode": batch["mode"],
                    "questions": questions,
                    "results_published": False
                }).execute()
                flash("Weekly MCQ test created!", "success")
            else:
                flash("Please provide test title, chapter, and at least one MCQ with options.", "error")
            return redirect(url_for("teacher.manage_batch", batch_id=batch_id))

        if action == "publish_results":
            test_id = request.form.get("test_id")
            supabase_admin.table("batch_tests").update({"results_published": True}).eq("id", test_id).eq("batch_id", batch_id).execute()
            flash("Results & rankings published to students!", "success")
            return redirect(url_for("teacher.manage_batch", batch_id=batch_id))

    active_qr = supabase_admin.table("attendance_sessions").select("*").eq("batch_id", batch_id).eq("session_date", today_str).eq("is_active", True).limit(1).execute().data
    current_token = active_qr[0]["qr_token"] if active_qr else None

    enrolled_students = supabase_admin.table("batch_enrollments").select("student_id, paid_amount, total_due, users(full_name, phone, class_std)").eq("batch_id", batch_id).execute().data or []
    today_logs = supabase_admin.table("attendance_logs").select("student_id, method").eq("batch_id", batch_id).eq("marked_date", today_str).execute().data or []
    present_map = {r["student_id"]: r["method"] for r in today_logs}

    materials = supabase_admin.table("batch_materials").select("*").eq("batch_id", batch_id).order("created_at", desc=True).execute().data or []
    tests = supabase_admin.table("batch_tests").select("*").eq("batch_id", batch_id).order("created_at", desc=True).execute().data or []

    return render_template(
        "teacher/manage_batch.html",
        batch=batch,
        current_token=current_token,
        enrolled_students=enrolled_students,
        present_map=present_map,
        materials=materials,
        tests=tests,
        today_str=today_str
    )
