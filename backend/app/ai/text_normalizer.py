"""Arabic, Egyptian Arabic, and multilingual text normalization utilities."""

import re

ARABIC_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06FF]")
WHITESPACE_RE = re.compile(r"\s+")

ARABIC_CHAR_TRANSLATION = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ى": "ي",
        "ة": "ه",
        "ؤ": "و",
        "ئ": "ي",
        "٠": "0",
        "١": "1",
        "٢": "2",
        "٣": "3",
        "٤": "4",
        "٥": "5",
        "٦": "6",
        "٧": "7",
        "٨": "8",
        "٩": "9",
    }
)


class ArabicTextNormalizer:
    """Normalizes Arabic orthography and Arabic-Indic numerals for reliable NLP/RAG."""

    @classmethod
    def normalize(cls, text: str) -> str:
        """Strip diacritics, unify Alef/Yeh/Teh forms, and convert numerals."""
        without_diacritics = ARABIC_DIACRITICS_RE.sub("", text)
        translated = without_diacritics.translate(ARABIC_CHAR_TRANSLATION)
        collapsed = WHITESPACE_RE.sub(" ", translated).strip()
        return collapsed.lower()

    @classmethod
    def arabic_ratio(cls, text: str) -> float:
        """Return proportion of alphabetic characters written in Arabic script."""
        letters = [ch for ch in text if ch.isalpha()]
        if not letters:
            return 0.0
        arabic_count = sum(1 for ch in letters if ARABIC_CHAR_RE.match(ch))
        return arabic_count / len(letters)
