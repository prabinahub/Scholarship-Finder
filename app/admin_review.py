from datetime import date, timedelta

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import and_, or_
from werkzeug.datastructures import MultiDict

from .models import db, Scholarship, Provider, DegreeLevel, FieldOfStudy, Province, utc_now

# A Blueprint is a group of routes kept in their own file. All of these start with /admin.
review_bp = Blueprint("review", __name__, url_prefix="/admin")

# Maximum lengths of the text columns in the scholarships table.
TEXT_LIMITS = {"title": 200, "official_url": 300, "benefit_note": 200, "nationality": 50}

CLOSING_DAYS = 14      # "closing soon" = deadline within this many days

# Values your providers table accepts (it has a CHECK constraint), with a label for the form.
PROVIDER_TYPES = [("college", "College"), ("university", "University"),
                  ("organization", "Organization / foundation"), ("government", "Government")]


def admin_only():
    """Students must never reach these pages."""
    if not current_user.is_admin:
        abort(403)


def form_choices():
    """The lists that fill the check boxes and the province drop-down."""
    return dict(
        levels=DegreeLevel.query.order_by(DegreeLevel.sort_order).all(),
        fields=FieldOfStudy.query.order_by(FieldOfStudy.name).all(),
        provinces=Province.query.order_by(Province.id).all(),
    )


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

    # Extra requirements when the scholarship will be (or stay) visible to students.
    if verifying:
        if not values["official_url"]:
            errors.append("Official link is required.")
        if not values["deadline"]:
            errors.append("Deadline is required.")
        if not level_ids:
            errors.append("Choose at least one degree level.")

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
    """Whatever the admin typed, so a failed check does not throw their work away."""
    keys = ["title", "description", "official_url", "deadline", "amount_npr", "benefit_note",
            "duration_months", "min_gpa", "max_family_income", "nationality", "required_province_id",
            "provider_id", "new_provider_name", "new_provider_type"]
    data = {key: form.get(key, "") for key in keys}
    data["level_ids"] = [int(x) for x in form.getlist("level_ids") if x.isdigit()]
    data["field_ids"] = [int(x) for x in form.getlist("field_ids") if x.isdigit()]
    return data


# ----------------------------------------------------------------------
# 1. Review queue: scraped scholarships waiting for the admin
# ----------------------------------------------------------------------
@review_bp.route("/review")
@login_required
def review_queue():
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


# ----------------------------------------------------------------------
# 2. Review (pending / rejected) or Edit (verified) one scholarship
# ----------------------------------------------------------------------
@review_bp.route("/review/<int:scholarship_id>", methods=["GET", "POST"])
@login_required
def review_scholarship(scholarship_id):
    admin_only()
    s = db.get_or_404(Scholarship, scholarship_id)
    mode = "edit" if s.status == "verified" else "review"
    done_url = url_for("review.manage_list") if mode == "edit" else url_for("review.review_queue")

    if request.method == "POST":
        action = request.form.get("action")

        if action in ("reject", "unpublish"):
            # Reject = never show it. Unpublish = take it back to Pending so it can be fixed.
            s.status = "rejected" if action == "reject" else "pending"
            s.reviewed_by_id = current_user.id
            s.reviewed_at = utc_now()
            db.session.commit()
            flash("Scholarship rejected." if action == "reject"
                  else "Scholarship unpublished. It is hidden from students and back in the review list.", "success")
            return redirect(done_url)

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
            if mode == "edit":
                flash("Changes saved.", "success")
            else:
                flash("Scholarship verified. Students can now see it." if action == "verify" else "Draft saved.", "success")
            return redirect(done_url)

        for message in errors:
            flash(message, "danger")
        form = echo_form(request.form)
    else:
        form = form_from_scholarship(s)

    return render_template("admin_scholarship_form.html", mode=mode, s=s, form=form, **form_choices())


# ----------------------------------------------------------------------
# 3. All scholarships: cards, filters, search
# ----------------------------------------------------------------------
@review_bp.route("/manage")
@login_required
def manage_list():
    admin_only()
    today = date.today()
    soon = today + timedelta(days=CLOSING_DAYS)
    S = Scholarship
    verified = S.status == "verified"

    # Each filter is a ready-made database condition.
    filters = {
        "live": and_(verified, or_(S.deadline.is_(None), S.deadline >= today)),
        "closing": and_(verified, S.deadline >= today, S.deadline <= soon),
        "expired": and_(verified, S.deadline < today),
        "nodeadline": and_(verified, S.deadline.is_(None)),
        "pending": S.status == "pending",
        "rejected": S.status == "rejected",
    }
    counts = {name: S.query.filter(condition).count() for name, condition in filters.items()}
    counts["all"] = S.query.count()

    view = request.args.get("view", "all")
    if view not in filters:
        view = "all"
    q = (request.args.get("q") or "").strip()
    page = request.args.get("page", 1, type=int)

    query = S.query.join(Provider)
    if view in filters:
        query = query.filter(filters[view])
    if q:
        like = f"%{q}%"
        query = query.filter(or_(S.title.ilike(like), Provider.name.ilike(like)))

    order = S.deadline.asc() if view == "closing" else S.id.desc()      # closing soon: earliest deadline first
    pager = query.order_by(order).paginate(page=page, per_page=15, error_out=False)

    return render_template("admin_scholarship_list.html", rows=pager.items, pager=pager, view=view, q=q,
                           counts=counts, today=today, soon=soon, closing_days=CLOSING_DAYS)


# ----------------------------------------------------------------------
# 4. Add a scholarship by hand (saved as verified: the admin is the source)
# ----------------------------------------------------------------------
@review_bp.route("/manage/add", methods=["GET", "POST"])
@login_required
def manage_add():
    admin_only()

    if request.method == "POST":
        values, level_ids, field_ids, errors = read_form(request.form, verifying=True)

        # Provider: pick one from the list, or type a new one.
        new_name = (request.form.get("new_provider_name") or "").strip()
        new_type = request.form.get("new_provider_type")
        provider = None
        if new_name:
            if len(new_name) > 150:
                errors.append("Provider name is too long (maximum 150 characters).")
            if new_type not in dict(PROVIDER_TYPES):
                errors.append("Choose the provider type.")
        else:
            chosen = request.form.get("provider_id", "")
            provider = db.session.get(Provider, int(chosen)) if chosen.isdigit() else None
            if provider is None:
                errors.append("Choose a provider, or type a new one.")

        if not errors:
            if new_name:
                provider = Provider.query.filter_by(name=new_name).first()    # reuse it if it already exists
                if provider is None:
                    provider = Provider(name=new_name, type=new_type)
                    db.session.add(provider)
                    db.session.flush()                                        # gives the new provider an id
            s = Scholarship(provider_id=provider.id, status="verified",
                            reviewed_by_id=current_user.id, reviewed_at=utc_now(), **values)
            s.degree_levels = DegreeLevel.query.filter(DegreeLevel.id.in_(level_ids)).all()
            s.fields = FieldOfStudy.query.filter(FieldOfStudy.id.in_(field_ids)).all() if field_ids else []
            db.session.add(s)
            db.session.commit()
            flash("Scholarship added and published to students.", "success")
            return redirect(url_for("review.manage_list"))

        for message in errors:
            flash(message, "danger")
        form = echo_form(request.form)
    else:
        form = echo_form(MultiDict())            # an empty form
        form["new_provider_type"] = "college"

    return render_template("admin_scholarship_form.html", mode="add", s=None, form=form,
                           providers=Provider.query.order_by(Provider.name).all(),
                           provider_types=PROVIDER_TYPES, **form_choices())
                           