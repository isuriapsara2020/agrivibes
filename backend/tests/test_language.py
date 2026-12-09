"""Case 7 (Language Layer), must-have 2: the language is detected per message, English when unsure."""

import pytest
from langchain_core.messages import AIMessage

from agrivibe.core.language import detect_language
from tests.test_chat import chat, use_orchestrator


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Minneriya කුඹුරට පළමු මතුපිට පොහොර යොදන්නේ කවදාද?", "si"),  # the top-dressing question
        ("මගේ Minneriya field එකට rain වැටෙයිද?", "si"),            # spec: mixed with "Minneriya field" and "rain"
        ("Minneriya field එකේ rain?", "si"),                         # mostly English words, still Sinhala
        ("නෑ", "si"),                                                 # a short Sinhala word
        ("SL-PADDY-MINNERIYA rain ද?", "si"),                         # one Sinhala character is enough (5.18)
        ("When is the first top dressing due on the Minneriya field?", "en"),
        ("ok", "en"),                                                 # unsure: too short to tell -> English
        ("SL-PADDY-MINNERIYA 20", "en"),                              # unsure: only a field ID and a number
        ("", "en"),
        ("mage kumburata wahinawada?", "en"),                         # unsure: Singlish has no Sinhala letters
        ("SL-PADDY-MINNERIYA wahinawada?", "en"),                     # unsure: a field ID and Singlish
    ],
)
def test_language_is_detected_per_message(message, expected):
    assert detect_language(message) == expected


def test_chat_returns_the_detected_language(client, vector_store):
    use_orchestrator(vector_store, orchestrator=[AIMessage(content="Which field?"), AIMessage(content="Which field?")])

    sinhala = chat(client, "මගේ කුඹුරට පොහොර දාන්න ඕනද?")
    english = chat(client, "Should I fertilise my field?", thread_id=sinhala["thread_id"])

    # Per message, not per conversation: the same thread can switch language.
    assert sinhala["language"] == "si"
    assert english["language"] == "en"
