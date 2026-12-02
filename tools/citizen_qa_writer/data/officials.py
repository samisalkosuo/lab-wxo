"""Fictional city officials of Koivuranta and the topics each may edit. Static mock data.

There is no real login in this demo: the official tells the maintainer agent who they are.
The topic check is real code, the identity is not.
"""

OFFICIALS = [
    {"official_id": "O-101", "name": "Aino Virtanen", "unit": "Liikennepalvelut",
     "topics": ["PARK"]},
    {"official_id": "O-102", "name": "Mikko Laine", "unit": "Ympäristö- ja jätehuolto",
     "topics": ["WASTE"]},
    {"official_id": "O-103", "name": "Helena Koskinen", "unit": "Varhaiskasvatus",
     "topics": ["DAYCARE"]},
    {"official_id": "O-104", "name": "Jukka Heikkinen", "unit": "Rakennusvalvonta",
     "topics": ["BUILD"]},
    {"official_id": "O-105", "name": "Sari Niemi", "unit": "Vapaa-aikapalvelut",
     "topics": ["LEISURE"]},
    {"official_id": "O-106", "name": "Timo Lehtonen", "unit": "Asiakaspalvelu",
     "topics": ["LEISURE", "WASTE"]},
]


def official_ids() -> list[str]:
    return [o["official_id"] for o in OFFICIALS]


def find_official(id_or_name: str):
    """Return the official matching an id (O-101) or a full name, case-insensitively, or None."""
    key = (id_or_name or "").strip().casefold()
    if not key:
        return None
    for o in OFFICIALS:
        if o["official_id"].casefold() == key or o["name"].casefold() == key:
            return o
    return None


def can_edit(official: dict, topic_code: str) -> bool:
    return topic_code in official["topics"]
