"""Conservative automatic screening. Ambiguous cases stay in the review queue."""
import re
import unicodedata


def screen_comment(body):
    text = unicodedata.normalize('NFKC', body).casefold()
    links = re.findall(r'https?://|www\.', text)
    solicitation = re.search(r'\b(guaranteed returns|double your money|free crypto|earn cash fast|claim your prize)\b', text)
    contact = re.search(r'whatsapp|telegram|(?:\d[\s-]?){9}', text)
    if len(links) >= 5 or (solicitation and (links or contact)):
        return 'discard'
    if links or contact or solicitation or re.search(
        r'\b(kill|shoot|rape|die|idiot|moron|stupid|fuck\w*|bitch|scam|threat\w*|hate|abuse)\b'
        r'|[\w.+-]+@[\w.-]+\.\w+|(\w)\1{9}', text,
    ):
        return 'review'
    return 'approve'
