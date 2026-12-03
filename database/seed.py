"""Adds SAMPLE scholarships to the database so the dashboard has data.

Run from the project folder, AFTER seed_lookups.py:   python database/seed.py
These are made-up examples for testing. Real data will come from the admin
panel and the scrapers.
"""
import os
import sys
from datetime import date

# let this script find the "app" package in the project folder above it
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app, db
from app.models import (Scholarship, Provider, District, Province,
                        DegreeLevel, FieldOfStudy)

# provider = (name, type, district). levels / fields are names from the fixed lists.
SAMPLES = [
    dict(provider=("Sample College of Management", "college", "Lalitpur"),
         title="Merit Scholarship (sample)",
         description="Awarded to students with outstanding results in their previous level.",
         benefit_note="50% tuition waiver", duration_months=48, deadline=date(2027, 1, 31),
         levels=["Bachelor"], fields=["Management", "IT"],
         min_gpa=3.4, nationality="Nepali"),

    dict(provider=("Sample Education Trust", "organization", "Kathmandu"),
         title="Need-Based Support (sample)",
         description="Fee support for capable students from low-income families.",
         amount_npr=40000, benefit_note="per year", duration_months=12,
         deadline=date(2026, 12, 20),
         levels=["+2", "Bachelor"], fields=[],
         max_family_income=300000, nationality="Nepali"),

    dict(provider=("Sample University", "university", "Bhaktapur"),
         title="Research Fellowship (sample)",
         description="Fellowship for research in artificial intelligence and data science.",
         amount_npr=20000, benefit_note="monthly", duration_months=24,
         levels=["Master", "PhD"], fields=["IT", "Science"],
         min_gpa=3.6),

    dict(provider=("Sample Technical College", "college", "Kathmandu"),
         title="IT Excellence Award (sample)",
         description="For students of information technology and software engineering.",
         amount_npr=60000, duration_months=12, deadline=date(2027, 2, 15),
         levels=["Bachelor"], fields=["IT"],
         min_gpa=3.0),

    dict(provider=("Sample University", "university", "Bhaktapur"),
         title="Science and Technology Scholarship (sample)",
         description="Encourages students in science, technology and engineering.",
         amount_npr=100000, duration_months=24, deadline=date(2027, 3, 1),
         levels=["Bachelor", "Master"], fields=["Science", "Engineering", "IT"],
         min_gpa=3.0, nationality="Nepali"),

    dict(provider=("Sample Health Sciences Institute", "college", "Kaski"),
         title="Health Sciences Merit Award (sample)",
         description="Supports talented students in medicine and nursing.",
         benefit_note="Full tuition", duration_months=48, deadline=date(2027, 1, 10),
         levels=["Bachelor"], fields=["Medicine"],
         min_gpa=3.5, max_family_income=500000),

    dict(provider=("Sample Provincial Fund", "government", "Surkhet"),
         title="Karnali Regional Scholarship (sample)",
         description="Open to students from the Karnali region continuing higher education.",
         amount_npr=60000, duration_months=12, deadline=date(2027, 2, 28),
         levels=["+2", "Bachelor"], fields=[],
         province="Karnali", nationality="Nepali"),
]


def pick(model, names):
    """Fetch rows of a fixed list by name; stop with a clear message if they are missing."""
    rows = model.query.filter(model.name.in_(names)).all() if names else []
    if len(rows) != len(names):
        sys.exit("Fixed lists are missing. Run first:  python database/seed_lookups.py")
    return rows


def get_provider(name, kind, district_name):
    """Find the provider by name, or create it. One row per provider, however many scholarships."""
    provider = Provider.query.filter_by(name=name).first()
    if provider is None:
        district = District.query.filter_by(name=district_name).first() if district_name else None
        provider = Provider(name=name, type=kind, district=district)
        db.session.add(provider)
    return provider


def main():
    app = create_app()
    with app.app_context():
        if Scholarship.query.count() > 0:
            print("The scholarship table already has data. Nothing added.")
            return

        for item in SAMPLES:
            data = dict(item)                     # a copy, so SAMPLES stays unchanged
            name, kind, district = data.pop("provider")
            levels = data.pop("levels")
            fields = data.pop("fields")
            province = data.pop("province", None)

            s = Scholarship(status="verified", official_url="https://example.com",
                            provider=get_provider(name, kind, district), **data)
            s.degree_levels = pick(DegreeLevel, levels)      # fills the join tables
            s.fields = pick(FieldOfStudy, fields)
            if province:
                s.required_province = Province.query.filter_by(name=province).first()
            db.session.add(s)

        # one pending record, so you can test the admin approval screen
        db.session.add(Scholarship(title="Scraped Example (needs review)",
                                   provider=get_provider("Sample Source", "organization", None),
                                   status="pending",
                                   source_url="https://example.com/source"))
        db.session.commit()
        print(f"{len(SAMPLES)} verified scholarships and 1 pending scholarship added.")


if __name__ == "__main__":
    main()
    