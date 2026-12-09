"""Case 7 (Language Layer), must-have 4: the number check. Every number and field ID in the English answer must
appear in the Sinhala translation; otherwise the farmer gets the English answer with a short note."""

import pytest
from langchain_core.messages import AIMessage

from agrivibe.core.translation import missing_numbers
from agrivibe.service.chatting import NUMBER_CHECK_NOTE
from tests.test_chat import MINNERIYA, chat, use_orchestrator
from tests.test_translation import FakeTranslator

QUESTION_SI = "මගේ Minneriya කුඹුරට වැස්ස කොච්චර වැටුණද?"
QUESTION_EN = "How much rain fell on my Minneriya field?"
ANSWER_EN = f"{MINNERIYA} got 20 mm of rain in the last 48 hours. Wait 2 days before you apply urea."


@pytest.mark.parametrize(
    ("translated", "missing"),
    [
        (f"{MINNERIYA} හි පසුගිය පැය 48 තුළ වර්ෂාපතනය 20 mm කි. යූරියා යෙදීමට පෙර දින 2 ක් රැඳී සිටින්න.", []),
        (f"{MINNERIYA} හි පසුගිය පැය 48 තුළ වර්ෂාපතනය 25 mm කි. දින 2 ක් රැඳී සිටින්න.", ["20"]),    # spec: "20 mm" changed
        ("SL-වී-MINNERIYA හි පැය 48 තුළ 20 mm කි. දින 2 ක් රැඳී සිටින්න.", [MINNERIYA]),         # field ID translated
        (f"{MINNERIYA} හි 20 mm කි. දින 2 ක් රැඳී සිටින්න.", ["48"]),                             # a number dropped
        (f"{MINNERIYA} හි පැය 48 තුළ 20 mm කි. දින දෙකක් රැඳී සිටින්න.", ["2"]),               # a number written as a word
    ],
)
def test_missing_numbers_finds_what_the_translation_lost(translated, missing):
    assert missing_numbers(ANSWER_EN, translated) == missing


def test_whole_numbers_are_compared_not_pieces_of_text():
    # "2" is in "2026" as text, but it is not the same number.
    assert missing_numbers("Wait 2 days. Season 2026.", "2026 කන්නය.") == ["2"]


def test_thousands_commas_and_decimals_are_the_same_number():
    assert missing_numbers("1,500 kg and NDVI 0.56", "කිලෝ 1500 සහ NDVI 0.56") == []


def test_a_number_touching_sinhala_letters_still_counts():
    assert missing_numbers("Apply 60 kg/ha.", "හෙක්ටයාරයට කිලෝ60ක් යොදන්න.") == []


def test_a_changed_citation_id_is_caught():
    # Seen live (finding 5.16): the numbers 377 and 2 survived, but the cited document ID did not.
    english = "Top dress two weeks after sowing. [paddy-cultivation-guide-a377ad-2, minneriya-field-records-2026-4f4555-0]"
    translated = "සති දෙකකට පසු යොදන්න. [paddy-cultivation-guide-a377adad-2, minneriya-field-records-2026-4f4555-0]"

    assert missing_numbers(english, translated) == ["paddy-cultivation-guide-a377ad-2"]


def test_citations_may_be_grouped_differently():
    # One bracket with two IDs, or two brackets with one each: the same citations.
    assert missing_numbers("Text [doc-a-0, doc-b-1].", "පෙළ [doc-a-0] [doc-b-1].") == []
    # Seen in the Case 7 evals: the agents separated citations with semicolons (5.19).
    assert missing_numbers("Text [doc-a-0; doc-b-1].", "පෙළ [doc-a-0, doc-b-1].") == []


def test_a_translator_that_changes_20_mm_gives_the_english_answer_with_a_note(client, vector_store):
    # Spec acceptance: "A fake translator that changes '20 mm'" -> number check fails, English answer with a note.
    changed = f"{MINNERIYA} හි පසුගිය පැය 48 තුළ වර්ෂාපතනය 25 mm කි. යූරියා යෙදීමට පෙර දින 2 ක් රැඳී සිටින්න."
    translator = FakeTranslator({QUESTION_SI: QUESTION_EN}, {ANSWER_EN: changed})
    use_orchestrator(vector_store, translator=translator, orchestrator=[AIMessage(content=ANSWER_EN)])

    body = chat(client, QUESTION_SI)

    assert body["answer"] == NUMBER_CHECK_NOTE + ANSWER_EN
    assert "25 mm" not in body["answer"]
    assert body["translation"] == "english_fallback"
    assert body["guardrails"] == ["translation_number_mismatch"]


def test_a_correct_translation_passes_the_number_check(client, vector_store):
    correct = f"{MINNERIYA} හි පසුගිය පැය 48 තුළ වර්ෂාපතනය 20 mm කි. යූරියා යෙදීමට පෙර දින 2 ක් රැඳී සිටින්න."
    translator = FakeTranslator({QUESTION_SI: QUESTION_EN}, {ANSWER_EN: correct})
    use_orchestrator(vector_store, translator=translator, orchestrator=[AIMessage(content=ANSWER_EN)])

    body = chat(client, QUESTION_SI)

    assert body["answer"] == correct
    assert (body["translation"], body["guardrails"]) == ("translated", [])
