from functools import wraps
from datetime import date
from flask import Flask, render_template, request, redirect, url_for, flash, abort
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from sqlalchemy import event
from sqlalchemy.engine import Engine
import sqlite3
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from config import Config
from .eligibility import check
from .recommender import rank_eligible

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.login_message = "Please log in first."

LEVELS = ["+2", "Bachelor", "Master", "PhD"]
FIELDS = ["IT", "Engineering", "Science", "Medicine", "Management",
          "Education", "Humanities", "Law", "Agriculture", "Other"]

@event.listens_for(Engine, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    # SQLite ignores foreign keys unless this is switched on for every new
    # connection. With it on, the database refuses a scholarship that points
    # to a provider that does not exist.
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    migrate.init_app(app, db, render_as_batch=True)   # batch mode: SQLite cannot ALTER tables directly
    db.init_app(app)
    login_manager.init_app(app)

    with app.app_context():
        from . import models  # noqa: F401
        db.create_all()

    # Imported here (not at the top) because models.py needs `db` from this file
    from .models import User, Profile, Scholarship

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    def home_for(user):
        # Admins land on the admin panel, students on their dashboard
        return url_for("admin_home") if user.is_admin else url_for("dashboard")

    @app.route("/")
    def home():
        if current_user.is_authenticated:
            return redirect(home_for(current_user))
        return render_template("index.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name = request.form["name"].strip()
            email = request.form["email"].strip().lower()
            password = request.form["password"]

            if User.query.filter_by(email=email).first():
                flash("That email is already registered.", "danger")
            else:
                user = User(name=name, email=email, role="student")
                user.set_password(password)
                db.session.add(user)
                db.session.commit()
                flash("Account created. You can now log in.", "success")
                return redirect(url_for("login"))
        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if current_user.is_authenticated:
            return redirect(home_for(current_user))
        if request.method == "POST":
            email = request.form["email"].strip().lower()
            user = User.query.filter_by(email=email).first()
            if user and user.check_password(request.form["password"]):
                login_user(user)
                return redirect(home_for(user))
            flash("Wrong email or password.", "danger")
        return render_template("login.html")

    @app.route("/logout")
    @login_required
    def logout():
        logout_user()
        return redirect(url_for("home"))

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile():
        if current_user.is_admin:
            return redirect(url_for("admin_home"))
        p = current_user.profile
        if request.method == "POST":
            if p is None:
                p = Profile(user_id=current_user.id)
                db.session.add(p)
            p.degree_level = request.form.get("degree_level", "")
            p.field_of_study = request.form.get("field_of_study", "")
            p.institution = request.form.get("institution", "").strip()
            p.course = request.form.get("course", "").strip()
            gpa = request.form.get("gpa", "").strip()
            p.gpa = float(gpa) if gpa else None
            p.location = request.form.get("location", "").strip()
            p.nationality = request.form.get("nationality", "").strip() or "Nepali"
            income = request.form.get("income", "").strip()
            p.income = int(income) if income else None
            p.interests = request.form.get("interests", "").strip()
            db.session.commit()
            flash("Profile saved.", "success")
            return redirect(url_for("dashboard"))
        return render_template("profile.html", p=p or Profile(), levels=LEVELS, fields=FIELDS)

    # ---------------- Admin pages (admin only) ----------------

    @app.route("/admin")
    @login_required
    def admin_home():
        # Admin only
        if not current_user.is_admin:
            abort(403)

        # How many scholarships are in each status (shown on the cards)
        counts = {name: Scholarship.query.filter_by(status=name).count()
                  for name in ("pending", "verified", "rejected")}

        # Number of student accounts
        students = User.query.filter_by(role="student").count()

        # The 5 newest scholarships still waiting for the admin's decision
        waiting = (Scholarship.query.filter_by(status="pending")
                   .order_by(Scholarship.id.desc()).limit(5).all())

        return render_template("admin_home.html",
                               counts=counts, students=students, waiting=waiting)

    @app.route("/admin/scholarships")
    @login_required
    def admin_scholarships():
        # Admin only: students get a 403 error
        if not current_user.is_admin:
            abort(403)

        # ?status=pending / verified / rejected filters the list; anything else shows all
        status = request.args.get("status", "")
        query = Scholarship.query
        if status in ("pending", "verified", "rejected"):
            query = query.filter_by(status=status)
        items = query.order_by(Scholarship.id.desc()).all()

        # numbers shown on the filter buttons
        counts = {name: Scholarship.query.filter_by(status=name).count()
                  for name in ("pending", "verified", "rejected")}

        return render_template("admin_scholarships.html",
                               items=items, status=status, counts=counts)

    @app.route("/admin/scholarships/<int:scholarship_id>/status", methods=["POST"])
    @login_required
    def admin_set_status(scholarship_id):
        # Admin only
        if not current_user.is_admin:
            abort(403)

        # Only these three values are allowed; anything else is a bad request (400)
        new_status = request.form.get("status", "")
        if new_status not in ("pending", "verified", "rejected"):
            abort(400)

        # Find the scholarship, or show a 404 page if the id does not exist
        s = db.session.get(Scholarship, scholarship_id)
        if s is None:
            abort(404)

        s.status = new_status
        db.session.commit()
        flash(f'"{s.title}" is now {new_status}.', "success")

        # Go back to the same filter the admin was looking at
        return redirect(url_for("admin_scholarships", status=request.form.get("back", "")))

    # ---------------- Student dashboard ----------------
    def fill_scholarship(s, form):
        """Copy the submitted form into scholarship s.

        Returns an error message, or None when everything is valid.
        The Edit page will reuse this same function.
        """
        def text(name):
            # an empty box becomes None, which means "no rule / not given"
            return form.get(name, "").strip() or None

        s.title = form.get("title", "").strip()
        s.provider = text("provider")
        s.location = text("location")
        s.description = text("description")
        s.amount = text("amount")
        s.duration = text("duration")
        s.official_url = text("official_url")
        s.nationality = text("nationality")
        s.required_location = text("required_location")

        # Check boxes arrive as a list; store them as "Bachelor, Master".
        # Only values we know are kept, so nobody can type a wrong level.
        s.degree_level = ", ".join(x for x in form.getlist("degree_level") if x in LEVELS) or None
        s.field_of_study = ", ".join(x for x in form.getlist("field_of_study") if x in FIELDS) or None

        # ---- validation: return a message for the first problem found ----
        if not s.title:
            return "Title is required."

        if s.official_url and not s.official_url.startswith(("http://", "https://")):
            return "Official link must start with http:// or https://"

        raw = form.get("deadline", "").strip()
        try:
            s.deadline = date.fromisoformat(raw) if raw else None
        except ValueError:
            return "Deadline is not a valid date."

        raw = form.get("min_gpa", "").strip()
        try:
            s.min_gpa = float(raw) if raw else None
        except ValueError:
            return "Minimum GPA must be a number."
        if s.min_gpa is not None and not 0 <= s.min_gpa <= 4:
            return "Minimum GPA must be between 0 and 4."

        raw = form.get("max_income", "").strip()
        try:
            s.max_income = int(raw) if raw else None
        except ValueError:
            return "Maximum income must be a whole number."
        if s.max_income is not None and s.max_income < 0:
            return "Maximum income cannot be negative."

        return None

    @app.route("/admin/scholarships/new", methods=["GET", "POST"])
    @login_required
    def admin_scholarship_new():
        # Admin only
        if not current_user.is_admin:
            abort(403)

        s = Scholarship(status="verified")   # a hand-entered record starts as verified
        if request.method == "POST":
            error = fill_scholarship(s, request.form)
            if error:
                # show the form again with what the admin already typed
                flash(error, "danger")
            else:
                db.session.add(s)
                db.session.commit()
                flash(f'"{s.title}" was added.', "success")
                return redirect(url_for("admin_scholarships"))

        return render_template("admin_scholarship_form.html", s=s, heading="Add scholarship",
                               levels=LEVELS, fields=FIELDS)
    
    @app.route("/dashboard")
    @login_required
    def dashboard():
        if current_user.is_admin:
            return redirect(url_for("admin_home"))

        p = current_user.profile
        has_profile = bool(p and p.degree_level)
        q = request.args.get("q", "").strip().lower()
        level = request.args.get("level", "")
        field = request.args.get("field", "")
        show = request.args.get("show", "matches")
        searching = bool(q or level or field)

        # only verified scholarships are visible to students
        rows = Scholarship.query.filter_by(status="verified").order_by(Scholarship.id).all()

        # 1. search text and filters (+ the eligibility check when there is a profile)
        found = []
        for s in rows:
            degrees = s.degree_level or ""
            fields_ = s.field_of_study or ""
            if q and q not in f"{s.title} {s.description or ''}".lower():
                continue
            if level and level not in degrees:
                continue
            if field and field not in fields_:
                continue
            r = check(p, s) if has_profile else None
            found.append((s, r))

        # 2. with a profile: count each result type, then keep the ones chosen in the tabs
        tabs = []
        results = found
        if has_profile:
            count = {"eligible": 0, "close": 0, "not": 0}
            for s, r in found:
                count[r["status"]] += 1

            wanted = {"matches": ("eligible", "close"), "eligible": ("eligible",),
                      "close": ("close",), "not": ("not",),
                      "all": ("eligible", "close", "not")}.get(show, ("eligible", "close"))
            results = [(s, r) for s, r in found if r["status"] in wanted]

            order = {"eligible": 0, "close": 1, "not": 2}      # best first
            results.sort(key=lambda item: order[item[1]["status"]])

            # Only scholarships the student is eligible for are ranked, using
            # TOPSIS (interest match + days left). Close matches and not-eligible
            # ones keep their order, so ranking can never change a group.
            eligible_part = [item for item in results if item[1]["status"] == "eligible"]
            other_part = [item for item in results if item[1]["status"] != "eligible"]
            results = rank_eligible(p, eligible_part) + other_part

            base = request.args.to_dict()
            for key, label in [("matches", f"Best matches ({count['eligible'] + count['close']})"),
                               ("eligible", f"Eligible ({count['eligible']})"),
                               ("close", f"Close match ({count['close']})"),
                               ("not", f"Not eligible ({count['not']})"),
                               ("all", "Everything")]:
                tabs.append({"label": label, "active": key == show,
                             "url": url_for("dashboard", **{**base, "show": key})})

        # 3. the colleges that offer the scholarships shown
        colleges = {}
        for s, r in results:
            name = s.provider or "Other providers"
            c = colleges.setdefault(name, {"name": name, "location": s.location or "", "count": 0})
            c["count"] += 1

        mode = "search" if searching else ("matched" if has_profile else "all")

        return render_template("dashboard.html", profile=p, items=results,
                               colleges=list(colleges.values()), mode=mode, tabs=tabs,
                               levels=LEVELS, fields=FIELDS)

    return app