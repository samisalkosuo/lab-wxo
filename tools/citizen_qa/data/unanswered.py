"""Questions citizens asked that the knowledge base could not answer. Static mock data.

The list is fixed: tools are stateless, so a new gap logged during a live run is not stored.
Counts and dates are fictional.
"""

UNANSWERED = [
    {"gap_id": "U-001", "language": "fi", "topic_hint": "PARK", "times_asked": 9,
     "last_asked": "2026-11-20",
     "question": "Saako kadulla pitää asuntovaunua yli yön?"},
    {"gap_id": "U-002", "language": "en", "topic_hint": "LEISURE", "times_asked": 4,
     "last_asked": "2026-11-18",
     "question": "Can I get a fishing permit for the lake in town?"},
    {"gap_id": "U-003", "language": "sv", "topic_hint": "DAYCARE", "times_asked": 3,
     "last_asked": "2026-11-12",
     "question": "Hur ansöker jag om stöd för hemvård av barn?"},
    {"gap_id": "U-004", "language": "fi", "topic_hint": "PARK", "times_asked": 6,
     "last_asked": "2026-11-25",
     "question": "Milloin katujen auraus aloitetaan lumisateen jälkeen?"},
    {"gap_id": "U-005", "language": "ru", "topic_hint": "BUILD", "times_asked": 2,
     "last_asked": "2026-11-09",
     "question": "Как получить разрешение на строительство бани на своём участке?"},
]


def list_gaps(topic_code: str = "") -> list[dict]:
    code = (topic_code or "").strip().upper()
    items = [g for g in UNANSWERED if not code or g["topic_hint"] == code]
    return sorted(items, key=lambda g: (-g["times_asked"], g["gap_id"]))
