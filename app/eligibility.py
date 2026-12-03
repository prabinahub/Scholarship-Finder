"""Rule-based eligibility engine.

check(profile, scholarship) compares a student's profile with ONE scholarship's
requirements and returns:

    {"status": "eligible" | "close" | "not",
     "met":     ["requirements the student satisfies"],
     "missing": ["requirements the student does not satisfy"]}

It only reads plain values (see the helper properties in models.py), so it
never touches the database and is easy to test.

A requirement left empty on the scholarship is simply not checked.
  eligible = nothing missing
  close    = 1 or 2 requirements missing
  not      = 3 or more requirements missing
"""


def _lower_list(names):
    """['  Bachelor ', 'MASTER'] -> ['bachelor', 'master'] (lower case, no spaces)."""
    return [n.strip().lower() for n in (names or []) if n and n.strip()]


def _same(a, b):
    """Case-insensitive comparison of two pieces of text."""
    return (a or "").strip().lower() == (b or "").strip().lower()


def check(profile, s):
    met = []
    missing = []

    def rule(passed, met_text, missing_text):
        """Record one requirement as met or missing."""
        if passed:
            met.append(met_text)
        else:
            missing.append(missing_text)

    # 1. Degree level (a scholarship may allow several)
    levels = _lower_list(s.degree_level_names)
    if levels:
        mine = profile.degree_level_name
        rule((mine or "").strip().lower() in levels,
             f"Degree level: {mine}",
             f"Degree level must be {' or '.join(n.strip() for n in s.degree_level_names)}")

    # 2. Field of study (a scholarship may allow several)
    fields = _lower_list(s.field_names)
    if fields:
        mine = profile.field_name
        rule((mine or "").strip().lower() in fields,
             f"Field of study: {mine}",
             f"Field of study must be {' or '.join(n.strip() for n in s.field_names)}")

    # 3. Minimum GPA
    if s.min_gpa is not None:
        gpa = profile.gpa
        if gpa is None:
            rule(False, "", f"Minimum GPA {s.min_gpa} required (add your GPA to your profile)")
        else:
            rule(gpa >= s.min_gpa,
                 f"GPA {gpa} meets the minimum {s.min_gpa}",
                 f"Minimum GPA {s.min_gpa} required (yours is {gpa})")

    # 4. Maximum family income
    if s.max_family_income is not None:
        income = profile.family_income
        if income is None:
            rule(False, "", f"Family income must be NPR {s.max_family_income:,} or less (add your income to your profile)")
        else:
            rule(income <= s.max_family_income,
                 "Family income is within the limit",
                 f"Family income must be NPR {s.max_family_income:,} or less")

    # 5. Nationality
    if s.nationality:
        rule(_same(profile.nationality, s.nationality),
             f"Nationality: {profile.nationality}",
             f"Open to {s.nationality} students only")

    # 6. Province the student must be from (taken from the student's district)
    if s.required_province_name:
        mine = profile.province_name
        if mine is None:
            rule(False, "", f"Open to students from {s.required_province_name} (add your district to your profile)")
        else:
            rule(_same(mine, s.required_province_name),
                 f"Location: {mine}",
                 f"Open to students from {s.required_province_name}")

    if not missing:
        status = "eligible"
    elif len(missing) <= 2:
        status = "close"
    else:
        status = "not"

    return {"status": status, "met": met, "missing": missing}