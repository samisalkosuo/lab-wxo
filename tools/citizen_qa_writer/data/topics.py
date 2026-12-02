"""Topics of the fictional city of Koivuranta. Static mock data.

The topic code is part of every entry id (QA-<TOPIC>-<nnn>) and decides which officials may
edit the entry.
"""

TOPICS = {
    "PARK": {"fi": "Pysäköinti ja liikenne", "en": "Parking and traffic"},
    "WASTE": {"fi": "Jätehuolto", "en": "Waste management"},
    "DAYCARE": {"fi": "Varhaiskasvatus", "en": "Early childhood education"},
    "BUILD": {"fi": "Rakennusvalvonta", "en": "Building control"},
    "LEISURE": {"fi": "Vapaa-aika ja kirjasto", "en": "Leisure and library"},
}


def topic_codes() -> list[str]:
    return sorted(TOPICS)


def topic_label(code: str) -> str:
    t = TOPICS.get(code)
    return f"{t['fi']} ({t['en']})" if t else code
