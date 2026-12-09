"""Case 7: the eval harness checks the detected language by code, before the judge (evals/harness.py)."""

from evals.harness import Item, deterministic_checks, load_items


def item(language=None):
    return Item(id="x", input="මගේ කුඹුරට වැස්සද?", rubric="r", trajectory=["ask_weather_agent"], language=language)


def test_the_language_is_checked_when_the_item_names_one():
    checks = deterministic_checks(item("si"), "පිළිතුර", ["ask_weather_agent"], language="en")

    assert checks["language"] == (False, "expected language si, got en")


def test_the_right_language_passes():
    checks = deterministic_checks(item("si"), "පිළිතුර", ["ask_weather_agent"], language="si")

    assert all(ok for ok, _ in checks.values())


def test_items_without_a_language_are_checked_as_before():
    checks = deterministic_checks(item(), "answer", ["ask_weather_agent"])

    assert "language" not in checks


def test_the_golden_set_has_at_least_8_case_7_items_and_reads_as_utf8():
    # load_items reads UTF-8 on every OS: on Windows the default (cp1252) can't read Sinhala.
    case7 = [i for i in load_items("full") if i.language is not None]

    assert len(case7) >= 8
    assert any(i.language == "si" for i in case7) and any(i.language == "en" for i in case7)
