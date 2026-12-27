"""Database tables (SQLAlchemy models).

Lookup tables : Province, District, DegreeLevel, FieldOfStudy
People        : User, Profile
Scholarships  : Provider, Source, Scholarship (+ two join tables)
"""
from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from . import db


def utc_now():
    """Current time in UTC (SQLite stores plain date-times, so no timezone label)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------- lookup tables
# Small fixed lists. Other tables point to them by id instead of repeating text,
# so "Bagmati" is stored once and can never be spelled two ways.

class Province(db.Model):
    __tablename__ = "provinces"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    districts = db.relationship("District", backref="province", order_by="District.name")


class District(db.Model):
    __tablename__ = "districts"
    id = db.Column(db.Integer, primary_key=True)
    province_id = db.Column(db.Integer, db.ForeignKey("provinces.id"), nullable=False)
    name = db.Column(db.String(60), unique=True, nullable=False)


class DegreeLevel(db.Model):
    __tablename__ = "degree_levels"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(30), unique=True, nullable=False)   # +2, Bachelor, Master, PhD
    sort_order = db.Column(db.Integer, nullable=False, default=0)  # to show them in a sensible order


class FieldOfStudy(db.Model):
    __tablename__ = "fields_of_study"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), unique=True, nullable=False)


# ---------------------------------------------------------------- people

class User(UserMixin, db.Model):
    __tablename__ = "users"
    __table_args__ = (
        # the database itself refuses any other role
        db.CheckConstraint("role IN ('student', 'admin')", name="role_valid"),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="student")
    # False = account switched off by an admin: the person cannot log in,
    # but their record is kept. (Flask-Login reads this attribute.)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    last_login_at = db.Column(db.DateTime)

    # one user has at most one profile; deleting the user deletes the profile
    profile = db.relationship("Profile", backref="user", uselist=False,
                              cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_admin(self):
        return self.role == "admin"


class Profile(db.Model):
    __tablename__ = "profiles"
    __table_args__ = (
        db.CheckConstraint("gpa IS NULL OR (gpa >= 0 AND gpa <= 4)", name="gpa_range"),
        db.CheckConstraint("family_income IS NULL OR family_income >= 0", name="income_not_negative"),
        # the database itself refuses any other value
        db.CheckConstraint("gender IS NULL OR gender IN ('female', 'male', 'other')", name="gender_valid"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
                        unique=True, nullable=False)          # unique = one profile per user

    # Personal details, all optional (NULL = the student did not say)
    date_of_birth = db.Column(db.Date)
    gender = db.Column(db.String(20))          # female / male / other; NULL = prefer not to say
    phone = db.Column(db.String(20))           # text, because it can start with + or 0

    district_id = db.Column(db.Integer, db.ForeignKey("districts.id"))
    degree_level_id = db.Column(db.Integer, db.ForeignKey("degree_levels.id"))
    field_id = db.Column(db.Integer, db.ForeignKey("fields_of_study.id"))

    # Flat, read-only helpers so the eligibility engine and the recommender can
    # work with plain text and never need to know about the related tables.
    @property
    def degree_level_name(self):
        return self.degree_level.name if self.degree_level else None

    @property
    def field_name(self):
        return self.field.name if self.field else None

    @property
    def province_name(self):
        return self.district.province.name if self.district else None

    gpa = db.Column(db.Float)                  # out of 4.0 (Float, so it compares easily with min_gpa)
    family_income = db.Column(db.Integer)      # NPR per year
    nationality = db.Column(db.String(50), nullable=False, default="Nepali")
    institution = db.Column(db.String(150))    # where the student studies now
    course = db.Column(db.String(150))
    # Free text on purpose: TF-IDF reads it as a document, not as a list of choices
    interests = db.Column(db.Text)
    updated_at = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    district = db.relationship("District")
    degree_level = db.relationship("DegreeLevel")
    field = db.relationship("FieldOfStudy")

# ---------------------------------------------------------------- scholarships

class Provider(db.Model):
    """The college, university or organization that offers scholarships."""
    __tablename__ = "providers"
    __table_args__ = (
        db.CheckConstraint("type IN ('college', 'university', 'organization', 'government')",
                           name="type_valid"),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)
    type = db.Column(db.String(20), nullable=False, default="college")
    district_id = db.Column(db.Integer, db.ForeignKey("districts.id"))

    district = db.relationship("District")
    scholarships = db.relationship("Scholarship", backref="provider")


# Join tables: one scholarship can allow several levels / fields, and each
# level / field can belong to many scholarships (many-to-many).
scholarship_degree_levels = db.Table(
    "scholarship_degree_levels",
    db.Column("scholarship_id", db.Integer,
              db.ForeignKey("scholarships.id", ondelete="CASCADE"), primary_key=True),
    db.Column("degree_level_id", db.Integer,
              db.ForeignKey("degree_levels.id"), primary_key=True),
)

scholarship_fields = db.Table(
    "scholarship_fields",
    db.Column("scholarship_id", db.Integer,
              db.ForeignKey("scholarships.id", ondelete="CASCADE"), primary_key=True),
    db.Column("field_id", db.Integer,
              db.ForeignKey("fields_of_study.id"), primary_key=True),
)


class Scholarship(db.Model):
    __tablename__ = "scholarships"
    __table_args__ = (
        db.CheckConstraint("status IN ('pending', 'verified', 'rejected')", name="status_valid"),
        db.CheckConstraint("amount_npr IS NULL OR amount_npr >= 0", name="amount_not_negative"),
        db.CheckConstraint("duration_months IS NULL OR duration_months > 0", name="duration_positive"),
        db.CheckConstraint("min_gpa IS NULL OR (min_gpa >= 0 AND min_gpa <= 4)", name="gpa_range"),
        db.CheckConstraint("max_family_income IS NULL OR max_family_income >= 0", name="income_not_negative"),
        db.Index("ix_scholarships_status", "status"),   # every student page filters by status
    )

    id = db.Column(db.Integer, primary_key=True)
    provider_id = db.Column(db.Integer, db.ForeignKey("providers.id"), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)

    # What the student receives
    amount_npr = db.Column(db.Integer)            # a number, so it can be sorted and compared
    benefit_note = db.Column(db.String(200))      # e.g. "Full tuition + hostel"
    duration_months = db.Column(db.Integer)       # e.g. 48
    deadline = db.Column(db.Date)
    official_url = db.Column(db.String(300))      # where students apply

    # Eligibility rules (empty = no rule). Degree levels and fields are in the join tables.
    min_gpa = db.Column(db.Float)
    max_family_income = db.Column(db.Integer)     # NPR per year
    nationality = db.Column(db.String(50))
    required_province_id = db.Column(db.Integer, db.ForeignKey("provinces.id"))

    # Review and origin
    status = db.Column(db.String(20), nullable=False, default="pending")
    source_url = db.Column(db.String(300))  
    duplicate_of_id = db.Column(db.Integer, db.ForeignKey("scholarships.id", ondelete="SET NULL"))
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    degree_levels = db.relationship("DegreeLevel", secondary=scholarship_degree_levels,
                                    order_by="DegreeLevel.sort_order")
    fields = db.relationship("FieldOfStudy", secondary=scholarship_fields,
                             order_by="FieldOfStudy.name")
    required_province = db.relationship("Province")
    reviewed_by = db.relationship("User", foreign_keys=[reviewed_by_id])
    duplicate_of = db.relationship("Scholarship", remote_side=[id])

        # Same idea: plain lists and text for the eligibility engine
    @property
    def degree_level_names(self):
        return [level.name for level in self.degree_levels]

    @property
    def field_names(self):
        return [field.name for field in self.fields]

    @property
    def required_province_name(self):
        return self.required_province.name if self.required_province else None
    

class Application(db.Model):
    """One row = one student who clicked 'Apply' on one scholarship.
    The system never sees the real application (it happens on the provider's
    website), so this records the click, not a confirmed application."""
    __tablename__ = "applications"

    id = db.Column(db.Integer, primary_key=True)

    # Which student and which scholarship. If either is deleted, its rows go too.
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    scholarship_id = db.Column(db.Integer, db.ForeignKey("scholarships.id", ondelete="CASCADE"), nullable=False, index=True)

    click_count = db.Column(db.Integer, nullable=False, default=1)      # how many times they clicked Apply
    first_clicked_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    last_clicked_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    # A student gets only ONE row per scholarship; a second click raises click_count instead
    __table_args__ = (
    db.UniqueConstraint("user_id", "scholarship_id", name="uq_application_user_scholarship"),
    )

    # These let us write user.applications and scholarship.applications later
    user = db.relationship("User", backref=db.backref("applications", passive_deletes=True))
    scholarship = db.relationship("Scholarship", backref=db.backref("applications", passive_deletes=True))



class Notification(db.Model):
    """One message for one person (a student or an admin), shown behind the bell icon."""
    __tablename__ = "notifications"
    __table_args__ = (
        db.Index("ix_notifications_user_read", "user_id", "is_read"),   # the bell counts unread rows on every page
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    message = db.Column(db.String(255), nullable=False)
    link = db.Column(db.String(255))                       # where a click takes the person, e.g. /dashboard
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    