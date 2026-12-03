"""Loads the fixed lists: provinces, districts, degree levels and fields of study.

Run once from the project folder:   python database/seed_lookups.py
It is safe to run again: it only adds what is missing.
"""
import os
import sys

# let this script find the "app" package in the project folder above it
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app, db, LEVELS, FIELDS
from app.models import Province, District, DegreeLevel, FieldOfStudy

# Nepal: 7 provinces and 77 districts (English names only)
PROVINCES = {
    "Koshi": ["Bhojpur", "Dhankuta", "Ilam", "Jhapa", "Khotang", "Morang", "Okhaldhunga",
              "Panchthar", "Sankhuwasabha", "Solukhumbu", "Sunsari", "Taplejung",
              "Terhathum", "Udayapur"],
    "Madhesh": ["Parsa", "Bara", "Rautahat", "Sarlahi", "Dhanusha", "Siraha",
                "Mahottari", "Saptari"],
    "Bagmati": ["Sindhuli", "Ramechhap", "Dolakha", "Bhaktapur", "Dhading", "Kathmandu",
                "Kavrepalanchok", "Lalitpur", "Nuwakot", "Rasuwa", "Sindhupalchok",
                "Chitwan", "Makwanpur"],
    "Gandaki": ["Baglung", "Gorkha", "Kaski", "Lamjung", "Manang", "Mustang", "Myagdi",
                "Nawalpur", "Parbat", "Syangja", "Tanahun"],
    "Lumbini": ["Kapilvastu", "Parasi", "Rupandehi", "Arghakhanchi", "Gulmi", "Palpa",
                "Dang", "Pyuthan", "Rolpa", "Eastern Rukum", "Banke", "Bardiya"],
    "Karnali": ["Western Rukum", "Salyan", "Dolpa", "Humla", "Jumla", "Kalikot", "Mugu",
                "Surkhet", "Dailekh", "Jajarkot"],
    "Sudurpashchim": ["Kailali", "Achham", "Doti", "Bajhang", "Bajura", "Kanchanpur",
                      "Dadeldhura", "Baitadi", "Darchula"],
}


def main():
    app = create_app()
    with app.app_context():
        # Degree levels: the position in LEVELS becomes the sort order
        for order, name in enumerate(LEVELS):
            if not DegreeLevel.query.filter_by(name=name).first():
                db.session.add(DegreeLevel(name=name, sort_order=order))

        # Fields of study
        for name in FIELDS:
            if not FieldOfStudy.query.filter_by(name=name).first():
                db.session.add(FieldOfStudy(name=name))

        # Provinces and their districts
        for province_name, district_names in PROVINCES.items():
            province = Province.query.filter_by(name=province_name).first()
            if province is None:
                province = Province(name=province_name)
                db.session.add(province)
                db.session.flush()          # gives the new province its id
            for district_name in district_names:
                if not District.query.filter_by(name=district_name).first():
                    db.session.add(District(name=district_name, province_id=province.id))

        db.session.commit()
        print(f"Provinces: {Province.query.count()}, Districts: {District.query.count()}, "
              f"Degree levels: {DegreeLevel.query.count()}, Fields: {FieldOfStudy.query.count()}")


if __name__ == "__main__":
    main()
    