"""Case 7 (Language Layer): which language a farmer wrote in, Sinhala or English.

Every Sinhala character sits in one Unicode block, U+0D80 to U+0DFF, so counting them is enough. No model call:
it is free, instant and gives the same answer every time.
"""

import re
from typing import Literal

Language = Literal["si", "en"]  # ISO 639-1 codes: si = Sinhala, en = English

SINHALA = re.compile(r"[඀-෿]")
# Count, not share: a farmer's mixed message is often mostly English words ("Minneriya field එකේ rain?" is only
# 14% Sinhala letters) and is still meant in Sinhala. Any Sinhala character counts: with a threshold of 2, the
# message "SL-PADDY-MINNERIYA rain ද?" went to the English agents untranslated and they answered in Tamil (finding
# 5.18). So a message with no Sinhala letters at all ("ok", a field ID, Singlish) is "unsure", and the spec says to
# treat that as English.
MIN_SINHALA_CHARACTERS = 1


def detect_language(text: str) -> Language:
    """Returns "si" when the message contains Sinhala writing, otherwise "en" (also when unsure).

    Sinhala typed in Latin letters ("Singlish", e.g. "mage kumburata wahinawada") has no Sinhala characters,
    so it is detected as English. That is a known limitation (docs/extension.md).
    """
    return "si" if len(SINHALA.findall(text)) >= MIN_SINHALA_CHARACTERS else "en"
