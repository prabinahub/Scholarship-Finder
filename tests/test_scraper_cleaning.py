from datetime import date

from scraper.scholarship_scraper.cleaning import (
    to_english, has_english, is_scholarship_call, parse_date,
    remove_trailing_date, shorten, tidy_summary)

def test_nepali_words_become_english_and_the_rest_is_dropped():
    raw = "UGC छात्रवृत्ति सम्वन्धी सूचना (M.Sc. in Computational Mathematics Batch 2026)"
    assert to_english(raw) == "UGC Scholarship Notice (M.Sc. in Computational Mathematics Batch 2026)"


def test_english_title_is_left_alone():
    assert to_english("Scholarship Notice for Children of UGC Staff") == "Scholarship Notice for Children of UGC Staff"


def test_has_english():
    assert has_english("UGC छात्रवृत्ति सूचना (M.Sc. in Computational Mathematics)")
    assert not has_english("आ व २०८२।८३ को छात्रवृत्ति नविकरण नतिजा सम्बन्धी सूचना")


def test_real_scholarship_calls_are_accepted():
    assert is_scholarship_call("Scholarship Notice for Children of UGC Staff")
    assert is_scholarship_call("UGC छात्रवृत्ति सम्वन्धी सूचना (M.Sc. in Computational Mathematics Batch 2026)")


def test_results_interviews_and_renewals_are_rejected():
    assert not is_scholarship_call("Interview Notice for KU Need Based UNG Scholarship - 2024")
    assert not is_scholarship_call("List of Students of KU-Semester Merit Scholarships in Undergraduate Programs (SoS) Revised Notice")
    assert not is_scholarship_call("आ व २०८२।८३ को छात्रवृत्ति नविकरण नतिजा उपर परेका निवेदनहरुको कारवाही सम्बन्धी सूचना")


def test_notice_without_scholarship_word_is_rejected():
    assert not is_scholarship_call("Internship Notice")


def test_parse_date_formats():
    assert parse_date("Published Date: 2026-07-15, Wednesday") == date(2026, 7, 15)
    assert parse_date("07/15/2026") == date(2026, 7, 15)


def test_parse_date_ignores_nepali_calendar_and_missing_dates():
    assert parse_date("2082/11/26") is None
    assert parse_date("2082-11-26") is None
    assert parse_date("no date here") is None
    assert parse_date(None) is None

def test_remove_trailing_date():
    assert remove_trailing_date("UGC Scholarship Notice (Batch 2026)  07/15/2026") == "UGC Scholarship Notice (Batch 2026)"
    assert remove_trailing_date("Formula Funding Scheme Scholarship Notice 2023") == "Formula Funding Scheme Scholarship Notice 2023"

def test_shorten_cuts_at_a_word_and_adds_dots():
    assert shorten("one two three four", 9) == "one two..."
    assert shorten("short", 50) == "short"

def test_news_and_awards_are_not_calls():
    assert not is_scholarship_call("Scholarship award Notification- Tuition fee support")
    assert not is_scholarship_call("Nabil Gyan Jyoti Scholarship Endowment Fund established at Kathmandu University")
    assert not is_scholarship_call("Kathmandu University and NMB Bank Partner Up for NMB NextGen Banking Leaders Scholarship")
    assert is_scholarship_call("Scholarship Form for B.E. in Geomatics (2026 Batch)")


def test_tidy_summary_removes_address_junk():
    assert tidy_summary("Notice for form application-form-scholarship-at-SoS-and-SoE # Application Form") == "Notice for form Application Form"
    