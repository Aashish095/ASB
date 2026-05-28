import re
import unicodedata


def normalize_text(text: str) -> str:
    """ converts visually similar chars into standard forms -> NFKC
     this normally reduce the space and convert that into specific format
     example:
      Ａｐｐｌｉｃａｎｔ   must\n\nbe eligible\t
      "Applicant must be eligible"

     """
    cleaned = unicodedata.normalize("NFKC", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def contains_devanagari(text: str) -> bool:
    return bool(re.search(r"[\u0900-\u097F]", text))


def contains_english(text: str) -> bool:
    return bool(re.search(r"[A-Za-z]", text))


def guess_language(text: str) -> str:
    ## we use ASCII for finding hindi, english or mixed language
    text = normalize_text(text)
    if contains_devanagari(text) and not contains_english(text):
        return "hi"
    if contains_devanagari(text) and contains_english(text):
        return "mixed"
    return "en"
