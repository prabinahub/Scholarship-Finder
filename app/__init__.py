from functools import wraps
from datetime import date
from flask import Flask, render_template, request, redirect, url_for, flash, abort
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import MetaData, event
from sqlalchemy.engine import Engine
import sqlite3
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from config import Config
from .eligibility import check
from .recommender import rank_eligible

# Fixed names for keys and constraints, so every key and check in the
# database has a predictable name.
naming_convention = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
db = SQLAlchemy(metadata=MetaData(naming_convention=naming_convention))
login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.login_message = "Please log in first."

LEVELS = ["+2", "Bachelor", "Master", "PhD"]
FIELDS = ["IT", "Engineering", "Science", "Medicine", "Management",
          "Education", "Humanities", "Law", "Agriculture", "Other"]

@event.listens_for(Engine, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    # Only matters if the app ever runs on SQLite: SQLite ignores foreign keys
    # unless this is switched on. MySQL enforces them by itself, so this does
    # nothing there.
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    db.init_app(app)
    login_manager.init_app(app)

    # Importing the models lets SQLAlchemy know which tables exist.
    from . import models  # noqa: F401

    # Create any table that is missing. Tables that already exist are left as they
    # are. MySQL (XAMPP) must be running, or the app stops here with a connection error.
    with app.app_context():
        db.create_all()

    # Imported here (not at the top) because models.py needs `db` from this file
    from .models import (User, Profile, Scholarship, DegreeLevel, FieldOfStudy,
                         District, Province, Provider, utc_now)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    def home_for(user):
        # Admins land on the admin panel, students on their dashboard
        return url_for("admin_home") if user.is_admin else url_for("dashboard")

    def pick(model, form_key):
        """The row chosen in a drop-down, or None if nothing valid was chosen.

        The form sends only the id of the chosen row. We look it up ourselves,
        so a made-up id coming from a edited web page is simply ignored.
        """
        chosen = request.form.get(form_key, type=int)
        return db.session.get(model, chosen) if chosen else None

    def looks_like_email(email):
        """True when the text looks like an email address: something@something.something"""
        return "@" in email and "." in email.rsplit("@", 1)[-1]

    def read_profile_form(form, require_studies=True):
        """Read and check the profile part of a submitted form.

        Used by BOTH the sign-up wizard and the My profile page, so the rules
        live in one place. Returns (data, error, step):
          data  - cleaned values; each key is a Profile attribute name
          error - a message, or None when everything is valid
          step  - the wizard step that error belongs to (0 when there is none)

        require_studies=True  : degree level and field must be chosen (My profile)
        require_studies=False : they may stay empty (sign-up, where steps can be skipped)
        """
        gender = form.get("gender", "")
        data = {
            "degree_level": pick(DegreeLevel, "degree_level_id"),
            "field": pick(FieldOfStudy, "field_id"),
            "district": pick(District, "district_id"),
            # type=float / type=int give None when the box is empty or not a number
            "gpa": form.get("gpa", type=float),
            "family_income": form.get("family_income", type=int),
            "gender": gender if gender in ("female", "male", "other") else None,
            "institution": form.get("institution", "").strip() or None,
            "course": form.get("course", "").strip() or None,
            "nationality": form.get("nationality", "").strip() or "Nepali",
            "interests": form.get("interests", "").strip() or None,
            "date_of_birth": None,
            "phone": None,
        }

        # ---- step 2: personal details (optional, but must be valid when given) ----
        raw = form.get("date_of_birth", "").strip()
        if raw:
            try:
                dob = date.fromisoformat(raw)
            except ValueError:
                dob = None
            if dob is None or not date(1900, 1, 1) <= dob <= date.today():
                return data, "Date of birth is not a valid date.", 2
            data["date_of_birth"] = dob

        # spaces and dashes are allowed when typing, but only digits are stored
        phone = form.get("phone", "").strip().replace(" ", "").replace("-", "")
        digits = phone[1:] if phone.startswith("+") else phone
        if phone and not (digits.isdigit() and 7 <= len(digits) <= 15):
            return data, "Phone number must be 7 to 15 digits, with an optional + at the start.", 2
        data["phone"] = phone or None

        # ---- step 3: studies (the eligibility check needs both) ----
        if require_studies and (data["degree_level"] is None or data["field"] is None):
            return data, "Please choose your degree level and field of study.", 3

        # ---- step 4: grades and background ----
        if data["gpa"] is not None and not 0 <= data["gpa"] <= 4:
            return data, "GPA must be between 0 and 4.", 4
        if data["family_income"] is not None and data["family_income"] < 0:
            return data, "Family income cannot be negative.", 4

        return data, None, 0

    @app.route("/")
    def home():
        if current_user.is_authenticated:
            return redirect(home_for(current_user))
        return render_template("index.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        # Someone who is already logged in has nothing to register
        if current_user.is_authenticated:
            return redirect(home_for(current_user))

        step = 1                      # the wizard step to open (changes when a check fails)
        errors = {}                   # box name -> message shown under that box
                                      # ("form" = a red banner at the top of the card)
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")

            # ---- step 1: the account itself (always required) ----
            if not name:
                errors["name"] = "Please enter your full name."
            if not email:
                errors["email"] = "Please enter your email address."
            elif not looks_like_email(email):
                errors["email"] = "Invalid email address."
            elif User.query.filter_by(email=email).first():
                errors["email"] = "This email is already registered."
            if len(password) < 8:
                errors["password"] = "Password must be at least 8 characters."

            # ---- steps 2 to 4: the profile. Every step can be skipped, so nothing
            # is required here, but whatever was typed must still be valid ----
            data = {}
            if not errors:
                data, error, step = read_profile_form(request.form, require_studies=False)
                if error:
                    errors["form"] = error

            if not errors:
                user = User(name=name, email=email, role="student")
                user.set_password(password)

                # Save a profile only if the student filled in something in steps 2 to 4.
                # "nationality" is left out of this test: it always has the default "Nepali".
                given = [v for k, v in data.items() if k != "nationality" and v is not None]
                if given:
                    profile = Profile()
                    for key, value in data.items():
                        setattr(profile, key, value)
                    user.profile = profile

                db.session.add(user)
                db.session.commit()          # account and profile are saved together, or not at all

                login_user(user)
                if given:
                    flash("Welcome! Your account is ready.", "success")
                else:
                    flash("Account created. You can complete your profile any time from My profile.", "success")
                return redirect(url_for("dashboard"))

        # form=request.form lets the page refill what was typed after an error
        return render_template(
            "register.html", form=request.form, step=step, errors=errors,
            today=date.today().isoformat(),
            levels=DegreeLevel.query.order_by(DegreeLevel.sort_order).all(),
            fields=FieldOfStudy.query.order_by(FieldOfStudy.name).all(),
            provinces=Province.query.order_by(Province.name).all())
    
    @app.route("/login", methods=["GET", "POST"])
    def login():
        # Someone who is already logged in goes straight to their own page
        if current_user.is_authenticated:
            return redirect(home_for(current_user))

        errors = {}          # box name -> the message to show under that box
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            # The check box sends "on" only when it is ticked
            remember = request.form.get("remember") == "on"

            # ---- 1. the email ----
            user = None
            if not email:
                errors["email"] = "Please enter your email address."
            elif not looks_like_email(email):
                errors["email"] = "Invalid email address."
            else:
                user = User.query.filter_by(email=email).first()
                if user is None:
                    errors["email"] = "Invalid email address."

            # ---- 2. the password, checked only when the email is fine ----
            if not errors:
                if not password:
                    errors["password"] = "Please enter your password."
                elif not user.check_password(password):
                    errors["password"] = "Wrong password."
                elif not user.is_active:
                    # an admin switched this account off
                    errors["form"] = "This account has been switched off. Please contact the administrator."

            # ---- 3. everything is fine: log in ----
            if not errors:
                user.last_login_at = utc_now()
                db.session.commit()
                # remember=True adds the long-lasting "remember me" cookie
                login_user(user, remember=remember)
                return redirect(home_for(user))

        return render_template("login.html", errors=errors)
    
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
            # All checks live in read_profile_form, shared with the sign-up wizard
            data, error, _ = read_profile_form(request.form)
            if error:
                flash(error, "danger")
            else:
                if p is None:
                    p = Profile(user_id=current_user.id)
                    db.session.add(p)
                for key, value in data.items():
                    setattr(p, key, value)
                db.session.commit()
                flash("Profile saved.", "success")
                return redirect(url_for("dashboard"))

        return render_template(
            "profile.html", p=p or Profile(),
            today=date.today().isoformat(),
            levels=DegreeLevel.query.order_by(DegreeLevel.sort_order).all(),
            fields=FieldOfStudy.query.order_by(FieldOfStudy.name).all(),
            provinces=Province.query.order_by(Province.name).all())

    # ---------------- Admin pages (admin only) ----------------

    @app.route("/admin")
    @login_required
    def admin_home():
        # Only admins may open this page
        from flask import abort
        from sqlalchemy import func
        from .models import Application
        if current_user.role != "admin":
            abort(403)

        # ---- students ----
        students = User.query.filter_by(role="student")
        total_students = students.count()
        active_students = students.filter_by(is_active=True).count()
        # "complete" = the student gave a degree level and a field (same rule as the student dashboard)
        complete_profiles = Profile.query.filter(
            Profile.degree_level_id.isnot(None), Profile.field_id.isnot(None)).count()

        # ---- scholarships: one count per status, so the page works for any status value ----
        status_counts = dict(db.session.query(Scholarship.status, func.count(Scholarship.id))
                             .group_by(Scholarship.status).all())
        total_scholarships = sum(status_counts.values())
        pending_count = status_counts.get("pending", 0)

        # ---- apply clicks ----
        students_clicked = db.session.query(func.count(func.distinct(Application.user_id))).scalar() or 0
        total_clicks = int(db.session.query(func.coalesce(func.sum(Application.click_count), 0)).scalar())

        # top 5 scholarships by number of different students who clicked Apply
        top_rows = (db.session.query(Scholarship, func.count(Application.id), func.sum(Application.click_count))
                    .join(Application, Application.scholarship_id == Scholarship.id)
                    .group_by(Scholarship.id)
                    .order_by(func.count(Application.id).desc())
                    .limit(5).all())

        # students per degree level, for the bars (levels with 0 students still show)
        level_rows = (db.session.query(DegreeLevel.name, func.count(Profile.id))
                      .outerjoin(Profile, Profile.degree_level_id == DegreeLevel.id)
                      .group_by(DegreeLevel.id, DegreeLevel.name)
                      .order_by(DegreeLevel.sort_order).all())
        level_max = max([count for _, count in level_rows], default=0) or 1   # avoids dividing by 0

        recent_students = students.order_by(User.id.desc()).limit(5).all()
        recent_clicks = Application.query.order_by(Application.last_clicked_at.desc()).limit(8).all()

        return render_template(
            "admin_dashboard.html",
            total_students=total_students, active_students=active_students,
            complete_profiles=complete_profiles,
            status_counts=status_counts, total_scholarships=total_scholarships, pending_count=pending_count,
            students_clicked=students_clicked, total_clicks=total_clicks,
            top_rows=top_rows, level_rows=level_rows, level_max=level_max,
            recent_students=recent_students, recent_clicks=recent_clicks)

    @app.route("/admin/students")
    @login_required
    def admin_students():
        # Only admins may open this page
        from flask import abort
        from sqlalchemy import func, or_
        from .models import Application
        if current_user.role != "admin":
            abort(403)

        # What the admin typed in the filter bar (all optional)
        q = request.args.get("q", "").strip()
        profile_filter = request.args.get("profile", "all")   # all | complete | incomplete
        state_filter = request.args.get("state", "all")       # all | active | inactive

        students = User.query.filter_by(role="student")

        # ---- numbers for the cards: always over ALL students, not the filtered list ----
        total_students = students.count()
        active_students = students.filter_by(is_active=True).count()   # is_active = the account's on/off switch
        # "complete" = a degree level and a field were given (same rule as the student dashboard)
        complete_profiles = (Profile.query.join(User, Profile.user_id == User.id)
                             .filter(User.role == "student",
                                     Profile.degree_level_id.isnot(None),
                                     Profile.field_id.isnot(None)).count())
        incomplete_profiles = total_students - complete_profiles
        percent_complete = round(complete_profiles / total_students * 100) if total_students else 0

        students_clicked = db.session.query(func.count(func.distinct(Application.user_id))).scalar() or 0
        total_clicks = int(db.session.query(func.coalesce(func.sum(Application.click_count), 0)).scalar())

        # How many different scholarships each student clicked Apply on (one row per scholarship)
        applied_by_user = {uid: n for uid, n in
                           db.session.query(Application.user_id, func.count(Application.id))
                           .group_by(Application.user_id).all()}

        # Top 5 scholarships by number of different students who clicked Apply
        top_rows = (db.session.query(Scholarship, func.count(Application.id), func.sum(Application.click_count))
                    .join(Application, Application.scholarship_id == Scholarship.id)
                    .group_by(Scholarship.id)
                    .order_by(func.count(Application.id).desc())
                    .limit(5).all())

        # Students per degree level (levels with 0 students still show)
        level_rows = (db.session.query(DegreeLevel.name, func.count(Profile.id))
                      .outerjoin(Profile, Profile.degree_level_id == DegreeLevel.id)
                      .group_by(DegreeLevel.id, DegreeLevel.name)
                      .order_by(DegreeLevel.sort_order).all())
        level_max = max([count for _, count in level_rows], default=0) or 1

        # ---- the list, with the filters applied ----
        # outer join: a student with no profile row is still listed
        query = students.outerjoin(Profile, Profile.user_id == User.id)
        if q:
            like = f"%{q}%"
            query = query.filter(or_(User.name.ilike(like), User.email.ilike(like)))
        if profile_filter == "complete":
            query = query.filter(Profile.degree_level_id.isnot(None), Profile.field_id.isnot(None))
        elif profile_filter == "incomplete":
            query = query.filter(or_(Profile.id.is_(None),
                                     Profile.degree_level_id.is_(None),
                                     Profile.field_id.is_(None)))
        if state_filter == "active":
            query = query.filter(User.is_active.is_(True))
        elif state_filter == "inactive":
            query = query.filter(User.is_active.is_(False))
        rows = query.order_by(User.id.desc()).all()

        return render_template(
            "admin_students.html",
            rows=rows, q=q, profile_filter=profile_filter, state_filter=state_filter,
            total_students=total_students, active_students=active_students,
            complete_profiles=complete_profiles, incomplete_profiles=incomplete_profiles,
            percent_complete=percent_complete,
            students_clicked=students_clicked, total_clicks=total_clicks,
            applied_by_user=applied_by_user, top_rows=top_rows,
            level_rows=level_rows, level_max=level_max)

    @app.route("/admin/students/<int:user_id>")
    @login_required
    def admin_student_detail(user_id):
        # One student's full record: account, profile and apply clicks
        from flask import abort
        from .models import Application
        if current_user.role != "admin":
            abort(403)
        student = User.query.filter_by(id=user_id, role="student").first_or_404()
        applied = (Application.query.filter_by(user_id=student.id)
                   .order_by(Application.last_clicked_at.desc()).all())
        return render_template("admin_student_detail.html", student=student, applied=applied)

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

    # ---------------- Admin: add a scholarship ----------------

    def form_choices():
        """The lists the scholarship form needs for its drop-downs and check boxes."""
        return dict(
            levels=DegreeLevel.query.order_by(DegreeLevel.sort_order).all(),
            fields=FieldOfStudy.query.order_by(FieldOfStudy.name).all(),
            provinces=Province.query.order_by(Province.name).all(),
            providers=Provider.query.order_by(Provider.name).all())

    def fill_scholarship(s, form):
        """Copy the submitted form into scholarship s.

        Returns an error message, or None when everything is valid.
        The Edit page will reuse this same function.
        """
        def text(name):
            # an empty box becomes None, which means "no rule / not given"
            return form.get(name, "").strip() or None

        def number(name, cast):
            """Read a number box. Returns (value, ok).
            An empty box gives (None, True); text that is not a number gives (None, False)."""
            raw = form.get(name, "").strip()
            if not raw:
                return None, True
            try:
                return cast(raw), True
            except ValueError:
                return None, False

        s.title = form.get("title", "").strip()
        s.description = text("description")
        s.benefit_note = text("benefit_note")
        s.official_url = text("official_url")
        s.nationality = text("nationality")

        # Drop-downs and check boxes send ids; we look the rows up ourselves.
        # getlist(..., type=int) quietly drops anything that is not a number.
        level_ids = form.getlist("degree_level_ids", type=int)
        field_ids = form.getlist("field_ids", type=int)
        s.degree_levels = DegreeLevel.query.filter(DegreeLevel.id.in_(level_ids)).all() if level_ids else []
        s.fields = FieldOfStudy.query.filter(FieldOfStudy.id.in_(field_ids)).all() if field_ids else []
        s.required_province = pick(Province, "required_province_id")

        # ---- validation: return a message for the first problem found ----
        provider_name = text("provider")
        if not s.title:
            return "Title is required."
        if not provider_name:
            return "Provider (college or organization) is required."

        if s.official_url and not s.official_url.startswith(("http://", "https://")):
            return "Official link must start with http:// or https://"

        raw = form.get("deadline", "").strip()
        try:
            s.deadline = date.fromisoformat(raw) if raw else None
        except ValueError:
            return "Deadline is not a valid date."

        s.amount_npr, ok = number("amount_npr", int)
        if not ok or (s.amount_npr is not None and s.amount_npr < 0):
            return "Amount must be a whole number of NPR, 0 or more."

        s.duration_months, ok = number("duration_months", int)
        if not ok or (s.duration_months is not None and s.duration_months <= 0):
            return "Duration must be a whole number of months, more than 0."

        s.min_gpa, ok = number("min_gpa", float)
        if not ok or (s.min_gpa is not None and not 0 <= s.min_gpa <= 4):
            return "Minimum GPA must be a number between 0 and 4."

        s.max_family_income, ok = number("max_family_income", int)
        if not ok or (s.max_family_income is not None and s.max_family_income < 0):
            return "Maximum family income must be a whole number, 0 or more."

        # ---- the provider is found or created LAST, once everything else is valid ----
        provider = Provider.query.filter(db.func.lower(Provider.name) == provider_name.lower()).first()
        if provider is None:
            kind = form.get("provider_type", "college")
            if kind not in ("college", "university", "organization", "government"):
                kind = "college"
            provider = Provider(name=provider_name, type=kind,
                                district=pick(District, "provider_district_id"))
        s.provider = provider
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
                               **form_choices())

    # ---------------- Student dashboard ----------------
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
            if q and q not in f"{s.title} {s.description or ''}".lower():
                continue
            # A scholarship with no level (or field) listed is open to any, so it stays
            if level and s.degree_level_names and level not in s.degree_level_names:
                continue
            if field and s.field_names and field not in s.field_names:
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

        # 3. the colleges that offer the scholarships shown (one entry per provider row)
        colleges = {}
        for s, r in results:
            prov = s.provider
            c = colleges.setdefault(prov.id, {
                "name": prov.name,
                "location": prov.district.name if prov.district else "",
                "count": 0})
            c["count"] += 1

        mode = "search" if searching else ("matched" if has_profile else "all")

        return render_template("dashboard.html", profile=p, items=results,
                               colleges=list(colleges.values()), mode=mode, tabs=tabs,
                               levels=LEVELS, fields=FIELDS)
    return app