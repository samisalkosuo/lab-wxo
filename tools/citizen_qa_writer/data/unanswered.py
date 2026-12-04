"""Questions citizens asked that the knowledge base could not answer. Static mock data.

The list is fixed: tools are stateless, so a new gap logged during a live run is not stored.
Counts and dates are fictional.

`category` is `city` (a valid question about city services) or `not_city` (not about city
services). A maintainer can promote a not_city gap to city or dismiss any gap; those actions are
records in cqa_store, never changes to this file.
"""

UNANSWERED = [
    {"gap_id": "U-001", "language": "fi", "category": "city", "times_asked": 9,
     "last_asked": "2026-11-20",
     "question": "Saako kadulla pitää asuntovaunua yli yön?"},
    {"gap_id": "U-002", "language": "en", "category": "city", "times_asked": 4,
     "last_asked": "2026-11-18",
     "question": "Can I get a fishing permit for the lake in town?"},
    {"gap_id": "U-003", "language": "sv", "category": "city", "times_asked": 3,
     "last_asked": "2026-11-12",
     "question": "Hur ansöker jag om stöd för hemvård av barn?"},
    {"gap_id": "U-004", "language": "fi", "category": "city", "times_asked": 6,
     "last_asked": "2026-11-25",
     "question": "Milloin katujen auraus aloitetaan lumisateen jälkeen?"},
    {"gap_id": "U-005", "language": "ru", "category": "city", "times_asked": 2,
     "last_asked": "2026-11-09",
     "question": "Как получить разрешение на строительство бани на своём участке?"},
    {"gap_id": "U-006", "language": "en", "category": "not_city", "times_asked": 3,
     "last_asked": "2026-11-22",
     "question": "Which football team will win the league this year?"},
    {"gap_id": "U-007", "language": "fi", "category": "not_city", "times_asked": 2,
     "last_asked": "2026-11-15",
     "question": "Mikä on hyvä resepti karjalanpiirakoille?"},
]


def list_gaps(category: str = "city") -> list[dict]:
    """Baseline gaps, most asked first.

    `category` is 'city' (default, also empty), 'not_city' or 'all'.
    """
    wanted = (category or "city").strip().lower().replace("-", "_")
    items = [g for g in UNANSWERED if wanted == "all" or g["category"] == wanted]
    return sorted(items, key=lambda g: (-g["times_asked"], g["gap_id"]))
