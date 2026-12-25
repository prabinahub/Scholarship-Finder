from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from .models import db, Scholarship, DegreeLevel, FieldOfStudy, Province, utc_now

# A Blueprint is a group of routes kept in their own file. All of these start with /admin.
review_bp = Blueprint("review", __name__, url_prefix="/admin")

# Maximum lengths of the text columns in the scholarships table.
TEXT_LIMITS = {"title": 200, "official_url": 300, "benefit_note": 200, "nationality": 50}


def admin_only():
    """Students must never reach these pages."""
    if not current_user.is_admin:
        abort(403)


def read_form(form, verifying):
    """Read and check the submitted form. Returns (values, level_ids, field_ids, errors)."""
    errors = []

    def text(name):
        return (form.get(name) or "").strip()

    def number(name, label, kind=int):
        raw = text(name).replace(",", "")
        if not raw:
            return None
        try:
            return kind(raw)
        except ValueError:
            errors.append(f"{label} must be a number.")
            return None

    values = {
        "title": text("title"),
        "description": text("description"),
        "official_url": text("official_url"),
        "benefit_note": text("benefit_note"),
        "nationality": text("nationality"),
        "amount_npr": number("amount_npr", "Amount"),
        "duration_months": number("duration_months", "Duration"),
        "max_family_income": number("max_family_income", "Maximum family income"),
        "min_gpa": number("min_gpa", "Minimum GPA", float),
        "required_province_id": number("required_province_id", "Province"),
        "deadline": None,
    }

    deadline = text("deadline")
    if deadline:
        try:
            values["deadline"] = date.fromisoformat(deadline)     # the date box sends YYYY-MM-DD
        except ValueError:
            errors.append("Deadline must be a valid date.")

    # Same rules as the database CHECK constraints, shown as friendly messages.
    if values["amount_npr"] is not None and values["amount_npr"] < 0:
        errors.append("Amount cannot be negative.")
    if values["duration_months"] is not None and values["duration_months"] <= 0:
        errors.append("Duration must be more than 0 months.")
    if values["max_family_income"] is not None and values["max_family_income"] < 0:
        errors.append("Maximum family income cannot be negative.")
    if values["min_gpa"] is not None and not 0 <= values["min_gpa"] <= 4:
        errors.append("Minimum GPA must be between 0 and 4.")

    for name, limit in TEXT_LIMITS.items():
        if len(values[name]) > limit:
            errors.append(f"{name.replace('_', ' ').capitalize()} is too long (maximum {limit} characters).")
    if not values["title"]:
        errors.append("Title is required.")
    if values["official_url"] and not values["official_url"].startswith(("http://", "https://")):
        errors.append("Official link must start with http:// or https://.")

    level_ids = [int(x) for x in form.getlist("level_ids") if x.isdigit()]
    field_ids = [int(x) for x in form.getlist("field_ids") if x.isdigit()]

    # Extra requirements only when the admin clicks "Verify".
    if verifying:
        if not values["official_url"]:
            errors.append("Official link is required to verify.")
        if not values["deadline"]:
            errors.append("Deadline is required to verify.")
        if not level_ids:
            errors.append("Choose at least one degree level to verify.")

    # Empty optional text is stored as NULL (empty) in the database.
    for name in ("description", "official_url", "benefit_note", "nationality"):
        values[name] = values[name] or None

    return values, level_ids, field_ids, errors


def form_from_scholarship(s):
    """Starting values for the form: whatever is saved now."""
    def show(value):
        return "" if value is None else value
    return {
        "title": s.title or "", "description": s.description or "", "official_url": s.official_url or "",
        "deadline": s.deadline.isoformat() if s.deadline else "",
        "amount_npr": show(s.amount_npr), "benefit_note": s.benefit_note or "",
        "duration_months": show(s.duration_months), "min_gpa": show(s.min_gpa),
        "max_family_income": show(s.max_family_income), "nationality": s.nationality or "",
        "required_province_id": show(s.required_province_id),
        "level_ids": [level.id for level in s.degree_levels],
        "field_ids": [field.id for field in s.fields],
    }


def echo_form(form):
    """If checking fails, show exactly what the admin typed instead of throwing it away."""
    keys = ["title", "description", "official_url", "deadline", "amount_npr", "benefit_note",
            "duration_months", "min_gpa", "max_family_income", "nationality", "required_province_id"]
    data = {key: form.get(key, "") for key in keys}
    data["level_ids"] = [int(x) for x in form.getlist("level_ids") if x.isdigit()]
    data["field_ids"] = [int(x) for x in form.getlist("field_ids") if x.isdigit()]
    return data


@review_bp.route("/review")
@login_required
def review_queue():
    """The list of scraped scholarships waiting for the admin (or the rejected ones)."""
    admin_only()
    show = request.args.get("show", "pending")
    if show not in ("pending", "rejected"):
        show = "pending"
    rows = Scholarship.query.filter_by(status=show).order_by(Scholarship.id.desc()).all()
    counts = {
        "pending": Scholarship.query.filter_by(status="pending").count(),
        "rejected": Scholarship.query.filter_by(status="rejected").count(),
    }
    return render_template("admin_review_queue.html", rows=rows, show=show, counts=counts)


@review_bp.route("/review/<int:scholarship_id>", methods=["GET", "POST"])
@login_required
def review_scholarship(scholarship_id):
    """One scholarship: read the notice, fill in the details, then Verify, Save draft or Reject."""
    admin_only()
    s = db.get_or_404(Scholarship, scholarship_id)

    if request.method == "POST":
        action = request.form.get("action")

        if action == "reject":
            s.status = "rejected"
            s.reviewed_by_id = current_user.id
            s.reviewed_at = utc_now()
            db.session.commit()
            flash("Scholarship rejected. It will not be shown to students.", "success")
            return redirect(url_for("review.review_queue"))

        if action not in ("verify", "save"):
            abort(400)

        values, level_ids, field_ids, errors = read_form(request.form, verifying=(action == "verify"))
        if not errors:
            for key, value in values.items():              # copy every checked value onto the scholarship
                setattr(s, key, value)
            s.degree_levels = DegreeLevel.query.filter(DegreeLevel.id.in_(level_ids)).all() if level_ids else []
            s.fields = FieldOfStudy.query.filter(FieldOfStudy.id.in_(field_ids)).all() if field_ids else []
            if request.form.get("not_duplicate"):
                s.duplicate_of_id = None
            if action == "verify":
                s.status = "verified"
                s.reviewed_by_id = current_user.id
                s.reviewed_at = utc_now()
            db.session.commit()
            flash("Scholarship verified. Students can now see it." if action == "verify" else "Draft saved.", "success")
            return redirect(url_for("review.review_queue"))

        for message in errors:
            flash(message, "danger")
        form = echo_form(request.form)
    else:
        form = form_from_scholarship(s)

    return render_template(
        "admin_review.html", s=s, form=form,
        levels=DegreeLevel.query.order_by(DegreeLevel.sort_order).all(),
        fields=FieldOfStudy.query.order_by(FieldOfStudy.name).all(),
        provinces=Province.query.order_by(Province.id).all(),
    )
