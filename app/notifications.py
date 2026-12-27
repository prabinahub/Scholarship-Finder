from datetime import timedelta

from flask import Blueprint, abort, redirect, render_template, url_for
from flask_login import current_user, login_required
from sqlalchemy import event, inspect, select

from .models import db, Notification, Scholarship, User, utc_now

notes_bp = Blueprint("notes", __name__)

NEPAL_OFFSET = timedelta(hours=5, minutes=45)    # times are stored in UTC; the page shows Nepal time


# ----------------------------------------------------------------------
# Pages
# ----------------------------------------------------------------------
@notes_bp.route("/notifications")
@login_required
def notifications():
    """All of this person's notifications, newest first. Students and admins share this page."""
    rows = (Notification.query.filter_by(user_id=current_user.id)
            .order_by(Notification.id.desc()).limit(100).all())
    base = "admin_base.html" if current_user.is_admin else "base.html"
    return render_template("notifications.html", rows=rows, base=base, offset=NEPAL_OFFSET)


@notes_bp.route("/notifications/<int:note_id>/open")
@login_required
def open_notification(note_id):
    """Marks one notification as read, then takes the person to its link."""
    note = db.get_or_404(Notification, note_id)
    if note.user_id != current_user.id:            # nobody can open somebody else's notification
        abort(404)
    note.is_read = True
    db.session.commit()
    if note.link and note.link.startswith("/"):    # only our own pages, never an outside address
        return redirect(note.link)
    return redirect(url_for("notes.notifications"))


@notes_bp.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_all_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    return redirect(url_for("notes.notifications"))


@notes_bp.app_context_processor
def inject_unread_count():
    """Gives every template the number for the red badge on the bell."""
    if current_user.is_authenticated:
        count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
        return {"unread_count": count}
    return {"unread_count": 0}


# ----------------------------------------------------------------------
# Events: the database calls these functions by itself when rows are saved.
# Inside them we must use the low-level `connection`, not the normal session.
# ----------------------------------------------------------------------
def ids_with_role(connection, role):
    users = User.__table__
    return [row[0] for row in connection.execute(select(users.c.id).where(users.c.role == role))]


def insert_notifications(connection, user_ids, message, link):
    """One notification row for each user id."""
    if not user_ids:
        return
    connection.execute(Notification.__table__.insert(), [
        {"user_id": uid, "message": message[:255], "link": link, "is_read": False, "created_at": utc_now()}
        for uid in user_ids])


@event.listens_for(User, "after_insert")
def student_registered(mapper, connection, user):
    """A new student account: welcome the student and tell the admins."""
    if user.role != "student":
        return
    insert_notifications(connection, [user.id],
                         "Welcome! Complete your profile to see the scholarships that match you.", "/profile")
    insert_notifications(connection, ids_with_role(connection, "admin"),
                         f"New student registered: {user.name}", "/admin/students")


@event.listens_for(Scholarship, "after_insert")
def scholarship_added(mapper, connection, s):
    """A scholarship saved straight as verified (added by the admin): tell every student."""
    if s.status == "verified":
        insert_notifications(connection, ids_with_role(connection, "student"),
                             f"New scholarship: {s.title}", "/dashboard")


@event.listens_for(Scholarship, "after_update")
def scholarship_changed(mapper, connection, s):
    """Tell students only when the status CHANGES to verified, not on every edit of a verified one."""
    if inspect(s).attrs.status.history.has_changes() and s.status == "verified":
        insert_notifications(connection, ids_with_role(connection, "student"),
                             f"New scholarship: {s.title}", "/dashboard")
        