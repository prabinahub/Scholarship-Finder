from datetime import date

from flask import Blueprint, abort, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import desc, func, or_

from .models import db, Application, Profile, Provider, Scholarship, utc_now

# One blueprint, no common prefix: each route below carries its full address.
apps_bp = Blueprint("apps", __name__)


def admin_only():
    if not current_user.is_admin:
        abort(403)


# ----------------------------------------------------------------------
# Student side: the Apply link
# ----------------------------------------------------------------------
@apps_bp.route("/scholarships/<int:scholarship_id>/apply")
@login_required
def apply(scholarship_id):
    """Records that this student clicked Apply, then sends them to the official site.

    One row per (student, scholarship) in the applications table; every later click only adds 1 to click_count.
    """
    s = db.get_or_404(Scholarship, scholarship_id)
    # Only verified scholarships with a real web link can be applied to.
    if s.status != "verified" or not s.official_url or not s.official_url.startswith(("http://", "https://")):
        abort(404)

    if current_user.is_admin:                  # an admin previewing the link must not count as a student
        return redirect(s.official_url)

    now = utc_now()
    row = Application.query.filter_by(user_id=current_user.id, scholarship_id=s.id).first()
    if row:
        row.click_count += 1
        row.last_clicked_at = now
    else:
        db.session.add(Application(user_id=current_user.id, scholarship_id=s.id,
                                   click_count=1, first_clicked_at=now, last_clicked_at=now))
    db.session.commit()
    return redirect(s.official_url)


# ----------------------------------------------------------------------
# Admin side: which scholarships were applied to
# ----------------------------------------------------------------------
@apps_bp.route("/admin/applied")
@login_required
def admin_applied():
    admin_only()
    q = (request.args.get("q") or "").strip()

    # One line per scholarship that has at least one click.
    # Each (student, scholarship) pair is ONE row in applications, so count(rows) = number of students.
    query = (db.session.query(
                 Scholarship,
                 func.count(Application.id).label("students"),
                 func.sum(Application.click_count).label("clicks"),
                 func.max(Application.last_clicked_at).label("last_click"))
             .join(Application, Application.scholarship_id == Scholarship.id)
             .join(Provider, Provider.id == Scholarship.provider_id))
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Scholarship.title.ilike(like), Provider.name.ilike(like)))
    rows = (query.group_by(Scholarship.id)
                 .order_by(desc("clicks"), desc("last_click"))      # most clicked first
                 .limit(100).all())

    # Numbers for the three cards.
    scholarships_clicked = db.session.query(func.count(func.distinct(Application.scholarship_id))).scalar() or 0
    students_clicked = db.session.query(func.count(func.distinct(Application.user_id))).scalar() or 0
    total_clicks = db.session.query(func.coalesce(func.sum(Application.click_count), 0)).scalar()

    return render_template("admin_applied.html", rows=rows, q=q, today=date.today(),
                           scholarships_clicked=scholarships_clicked,
                           students_clicked=students_clicked, total_clicks=total_clicks)


@apps_bp.route("/admin/applied/<int:scholarship_id>")
@login_required
def admin_applied_detail(scholarship_id):
    """The students who clicked Apply on one scholarship."""
    admin_only()
    s = db.get_or_404(Scholarship, scholarship_id)
    applications = (Application.query.filter_by(scholarship_id=s.id)
                    .order_by(Application.last_clicked_at.desc()).all())
    ids = [a.user_id for a in applications]
    profiles = {p.user_id: p for p in Profile.query.filter(Profile.user_id.in_(ids)).all()} if ids else {}
    return render_template("admin_applied_detail.html", s=s, applications=applications, profiles=profiles)

@apps_bp.app_context_processor
def inject_today():
    """Makes `today` available in every template, so pages can compare a deadline with today's date."""
    return {"today": date.today()}