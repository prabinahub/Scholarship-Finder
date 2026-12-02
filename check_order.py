from app import create_app
from app.models import User, Scholarship
from app.eligibility import check
from app.recommender import rank_eligible

app = create_app()
with app.app_context():
    student = User.query.filter_by(role="student").first()
    profile = student.profile
    print("Student:", student.name, "| interests:", profile.interests)
    print("Profile:", profile.degree_level, "|", profile.field_of_study, "| GPA", profile.gpa,
          "| income", profile.income, "|", profile.nationality, "|", profile.location)

    rows = Scholarship.query.filter_by(status="verified").all()
    print("Verified scholarships in the database:", len(rows))

    # Show the result for every scholarship, with the reasons
    items = [(s, check(profile, s)) for s in rows]
    for s, result in items:
        print("-", s.title, "->", result["status"], result["missing"])

    # Then the eligible ones in dashboard order
    eligible = [item for item in items if item[1]["status"] == "eligible"]
    print("Eligible order:")
    for s, result in rank_eligible(profile, eligible):
        print("  ", s.title, "| deadline:", s.deadline)