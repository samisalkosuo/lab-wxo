"""Knowledge base question-answer pairs for the Citizen QA scenario (fictional city of Koivuranta).

Contains all baseline/seed entries (QA-001 through QA-018) plus known demo entries (QA-019 through QA-022).
"""

from typing import Optional

ENTRIES = [
    {
        "entry_id": "QA-001",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Aino Virtanen (O-101), Liikennepalvelut",
        "question": "Paljonko asukaspysäköintilupa maksaa?",
        "paraphrases": [
            "Mitä asukaspysäköintitunnus maksaa",
            "Asukaspysäköinnin hinta",
            "Paljonko maksaa pysäköintilupa asukkaalle",
        ],
        "answer": "Asukaspysäköintilupa maksaa 30 euroa kuukaudessa tai 300 euroa vuodessa. Lupa koskee yhtä ajoneuvoa ja sitä asukaspysäköintialuetta, jolla luvan haltija asuu.",
        "source": "Koivurannan kaupungin pysäköintitaksa 2025, 3 §",
    },
    {
        "entry_id": "QA-002",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Aino Virtanen (O-101), Liikennepalvelut",
        "question": "Paljonko yrityksen pysäköintilupa maksaa?",
        "paraphrases": [
            "Mitä yrityspysäköintitunnus maksaa",
            "Yritysten pysäköintiluvan hinta",
            "Toiminimen pysäköintilupa",
        ],
        "answer": "Yrityspysäköintilupa maksaa 60 euroa kuukaudessa. Lupa myönnetään yrityksen toimipaikan lähellä olevalle yrityspysäköintialueelle, ja hakemukseen tarvitaan yrityksen Y-tunnus.",
        "source": "Koivurannan kaupungin pysäköintitaksa 2025, 4 §",
    },
    {
        "entry_id": "QA-003",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Aino Virtanen (O-101), Liikennepalvelut",
        "question": "Saako vieraani pysäköidä asukaspysäköintipaikalle?",
        "paraphrases": [
            "Vierailijan pysäköinti",
            "Vieraan auto asukaspaikalla",
            "Vierailijatunnus",
        ],
        "answer": "Vieras saa pysäköidä asukaspysäköintialueelle enintään 24 tuntia kerrallaan pysäköintikiekolla tai kaupungin vierailijatunnuksella. Asukas voi hakea vierailijatunnuksen maksutta, enintään 20 päiväksi vuodessa.",
        "source": "Koivurannan kaupungin pysäköintitaksa 2025, 6 §",
    },
    {
        "entry_id": "QA-004",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Aino Virtanen (O-101), Liikennepalvelut",
        "question": "Miten haen vammaisen pysäköintilupaa?",
        "paraphrases": [
            "Invapysäköintilupa",
            "Invapaikan lupa",
            "Vammaisen pysäköintitunnus",
        ],
        "answer": "Vammaisen pysäköintilupaa haetaan Koivurannan kaupungin liikennepalveluista lomakkeella, johon liitetään lääkärinlausunto. Lupa on maksuton ja se myönnetään enintään viideksi vuodeksi.",
        "source": "Koivurannan kaupungin pysäköintitaksa 2025, 8 §",
    },
    {
        "entry_id": "QA-005",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Aino Virtanen (O-101), Liikennepalvelut",
        "question": "Voiko asukaspysäköintilupaa siirtää uuteen autoon?",
        "paraphrases": [
            "Auton vaihto ja pysäköintilupa",
            "Rekisterinumeron muutos pysäköintilupaan",
        ],
        "answer": "Kyllä. Lupa on sidottu rekisterinumeroon, ja rekisterinumeron muutoksen voi ilmoittaa liikennepalveluille maksutta. Muutos on voimassa ilmoitusta seuraavasta arkipäivästä.",
        "source": "Koivurannan kaupungin pysäköintitaksa 2025, 5 §",
    },
    {
        "entry_id": "QA-006",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Mikko Laine (O-102), Ympäristö- ja jätehuolto",
        "question": "Kuinka usein sekajäteastia tyhjennetään?",
        "paraphrases": [
            "Milloin roskis tyhjennetään",
            "Jäteastian tyhjennysväli",
            "Kuinka usein roskat haetaan",
        ],
        "answer": "Omakotitalojen sekajäteastia tyhjennetään kerran neljässä viikossa.",
        "source": "Koivurannan jätehuoltomääräykset, 12 §",
    },
    {
        "entry_id": "QA-006",
        "version": 2,
        "replaces": "QA-006 v1",
        "status": "voimassa",
        "effective_date": "2026-03-01",
        "owner": "Mikko Laine (O-102), Ympäristö- ja jätehuolto",
        "question": "Kuinka usein sekajäteastia tyhjennetään?",
        "paraphrases": [
            "Milloin roskis tyhjennetään",
            "Jäteastian tyhjennysväli",
            "Kuinka usein roskat haetaan",
        ],
        "answer": "Omakotitalojen sekajäteastia tyhjennetään 1.3.2026 alkaen kerran kahdessa viikossa.",
        "source": "Koivurannan jätehuoltomääräykset, muutos 2026, 12 §",
    },
    {
        "entry_id": "QA-007",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Mikko Laine (O-102), Ympäristö- ja jätehuolto",
        "question": "Miten saan isot jätteet pois kotoa?",
        "paraphrases": [
            "Huonekalujen hävittäminen",
            "Isojen jätteiden nouto",
            "Sohvan vienti jäteasemalle",
        ],
        "answer": "Isoja jätteitä, kuten huonekaluja, voi tuoda maksutta Koivurannan jäteasemalle tai tilata noudon. Nouto maksaa 40 euroa ja se tilataan jätehuollon asiakaspalvelusta. Jäte noudetaan sovittuna arkipäivänä.",
        "source": "Koivurannan jätehuoltomääräykset, 15 §",
    },
    {
        "entry_id": "QA-008",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Mikko Laine (O-102), Ympäristö- ja jätehuolto",
        "question": "Mihin lasipakkaukset kuuluvat?",
        "paraphrases": [
            "Lasipurkkien kierrätys",
            "Mihin laitan lasipullot",
            "Lasinkeräys",
        ],
        "answer": "Lasipakkaukset, kuten purkit ja pullot, kuuluvat lasinkeräysastiaan kierrätyspisteellä. Pakkaukset tyhjennetään, mutta niitä ei tarvitse pestä. Ikkunalasi ja juomalasit kuuluvat sekajätteeseen.",
        "source": "Koivurannan jätehuoltomääräykset, 9 §",
    },
    {
        "entry_id": "QA-009",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Helena Koskinen (O-103), Varhaiskasvatus",
        "question": "Miten haen lapselleni päiväkotipaikkaa?",
        "paraphrases": [
            "Päiväkotihakemus",
            "Varhaiskasvatuspaikan hakeminen",
            "Hoitopaikan hakeminen",
        ],
        "answer": "Päiväkotipaikkaa haetaan sähköisellä hakulomakkeella Koivurannan varhaiskasvatuksen asiointipalvelussa. Hakemus tehdään viimeistään neljä kuukautta ennen hoidon tarvetta. Jos hoidon tarve alkaa äkillisesti, hakemus tehdään kaksi viikkoa ennen hoidon alkamista.",
        "source": "Koivurannan varhaiskasvatuksen hakuohje 2025, 2 §",
    },
    {
        "entry_id": "QA-010",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Helena Koskinen (O-103), Varhaiskasvatus",
        "question": "Paljonko varhaiskasvatus maksaa?",
        "paraphrases": [
            "Päiväkotimaksu",
            "Päivähoidon hinta",
            "Kuukausimaksu päiväkodista",
        ],
        "answer": "Varhaiskasvatuksen kuukausimaksu perustuu perheen kokoon, tuloihin ja lapsen hoitoaikaan. Ylin kuukausimaksu on 300 euroa ensimmäisestä lapsesta. Maksu päätetään hakemuksen ja tulotietojen perusteella.",
        "source": "Koivurannan varhaiskasvatuksen asiakasmaksut 2025, 1 §",
    },
    {
        "entry_id": "QA-011",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Helena Koskinen (O-103), Varhaiskasvatus",
        "question": "Mihin aikaan päiväkodit ovat auki?",
        "paraphrases": [
            "Päiväkodin aukioloaika",
            "Milloin päiväkoti sulkeutuu",
            "Päivähoidon aukioloajat",
        ],
        "answer": "Koivurannan päiväkodit ovat auki arkisin kello 6.30–17.00. Iltahoitoa ei ole.",
        "source": "Koivurannan varhaiskasvatuksen hakuohje 2025, 5 §",
    },
    {
        "entry_id": "QA-012",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Helena Koskinen (O-103), Varhaiskasvatus",
        "question": "Voiko lapsen siirtää toiseen päiväkotiin?",
        "paraphrases": [
            "Päiväkodin vaihto",
            "Siirto toiseen päiväkotiin",
            "Hoitopaikan vaihtaminen",
        ],
        "answer": "Siirtoa toiseen päiväkotiin haetaan samalla sähköisellä lomakkeella kuin hoitopaikkaa. Siirto toteutetaan, kun toisessa päiväkodissa on vapaa paikka. Siirrolle ei ole takuuaikaa.",
        "source": "Koivurannan varhaiskasvatuksen hakuohje 2025, 6 §",
    },
    {
        "entry_id": "QA-013",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Sari Niemi (O-105), Vapaa-aikapalvelut",
        "question": "Paljonko kirjastokortti maksaa?",
        "paraphrases": [
            "Kirjastokortin hinta",
            "Miten saan kirjastokortin",
            "Onko kirjastokortti ilmainen",
        ],
        "answer": "Kirjastokortti on maksuton Koivurannan asukkaille. Kortin saa kirjastosta henkilöllisyystodistusta vastaan.",
        "source": "Koivurannan kirjaston käyttösäännöt 2025, 2 §",
    },
    {
        "entry_id": "QA-014",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-05-01",
        "owner": "Sari Niemi (O-105), Vapaa-aikapalvelut",
        "question": "Mistä saan lapselle kesäuintikortin?",
        "paraphrases": [
            "Lasten kesäuinti",
            "Ilmainen uimakortti lapselle",
            "Kesäuintikortti",
        ],
        "answer": "Alle 16-vuotiaille on tarjolla maksuton kesäuintikortti, jonka saa uimahallin kassalta kesäkuun alusta elokuun loppuun.",
        "source": "Koivurannan vapaa-aikalautakunnan päätös 2025-05",
    },
    {
        "entry_id": "QA-014",
        "version": 2,
        "replaces": "QA-014 v1",
        "status": "kumottu",
        "effective_date": "2026-01-01",
        "owner": "Sari Niemi (O-105), Vapaa-aikapalvelut",
        "question": "Mistä saan lapselle kesäuintikortin?",
        "paraphrases": [
            "Lasten kesäuinti",
            "Ilmainen uimakortti lapselle",
            "Kesäuintikortti",
        ],
        "answer": "Kesäuintikortti on poistettu käytöstä 1.1.2026 alkaen. Kysymykseen ei ole voimassa olevaa vastausta.",
        "source": "Koivurannan vapaa-aikalautakunnan päätös 2025-11, kumoaa päätöksen 2025-05",
    },
    {
        "entry_id": "QA-015",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Sari Niemi (O-105), Vapaa-aikapalvelut",
        "question": "Voiko kirjaston kokoustilan varata?",
        "paraphrases": [
            "Kirjaston kokoustila",
            "Kokoustilan vuokraus",
            "Tilan varaaminen kirjastosta",
        ],
        "answer": "Kirjaston kokoustilan voi varata kirjaston asiakaspalvelusta tai verkkovarauksella. Tila on maksuton yhdistyksille ja maksaa muille 20 euroa tunnilta.",
        "source": "Koivurannan kirjaston käyttösäännöt 2025, 9 §",
    },
    {
        "entry_id": "QA-016",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Sari Niemi (O-105), Vapaa-aikapalvelut",
        "question": "Milloin uimahalli on auki?",
        "paraphrases": [
            "Uimahallin aukioloajat",
            "Uimahalli aukioloaika",
            "Milloin pääsen uimaan",
        ],
        "answer": "Uimahalli on auki maanantaista perjantaihin kello 6–20 ja lauantaisin ja sunnuntaisin kello 9–17.",
        "source": "Koivurannan vapaa-aikapalveluiden aukioloajat 2025",
    },
    {
        "entry_id": "QA-017",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Jukka Heikkinen (O-104), Rakennusvalvonta",
        "question": "Miten saan kiinteistöni rakennuspiirustukset arkistosta?",
        "paraphrases": [
            "Vanhat rakennuspiirustukset",
            "Piirustusten tilaaminen",
            "Rakennusvalvonnan arkisto",
        ],
        "answer": "Rakennuspiirustuksia voi pyytää rakennusvalvonnan arkistosta sähköpostitse. Pyynnössä ilmoitetaan kiinteistötunnus. Jäljennökset toimitetaan sähköisesti, ja maksu on 25 euroa.",
        "source": "Koivurannan rakennusvalvonnan taksa 2025, 7 §",
    },
    {
        "entry_id": "QA-018",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Jukka Heikkinen (O-104), Rakennusvalvonta",
        "question": "Miten haen uudelle rakennukselle osoitenumeron?",
        "paraphrases": [
            "Osoitenumeron saaminen",
            "Talon numero",
            "Rakennuksen osoite",
        ],
        "answer": "Osoitenumeron antaa rakennusvalvonta rakennusluvan myöntämisen jälkeen. Erillistä hakemusta ei tarvita, ja osoite ilmoitetaan lupapäätöksen mukana.",
        "source": "Koivurannan rakennusvalvonnan ohje, osoitteenanto 2025, 3 §",
    },
    {
        "entry_id": "QA-019",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Koivurannan kaupunki",
        "question": "Saako kadulla pitää asuntovaunua yli yön?",
        "paraphrases": [
            "Asuntovaunun pysäköinti kadulla",
            "Matkailuvaunu kadulla",
            "Voiko asuntovaunua säilyttää kadulla",
        ],
        "answer": "Asuntovaunua saa pitää kadulla enintään 48 tuntia.",
        "source": "Koivurannan pysäköintitaksa 2025, 11 §",
    },
    {
        "entry_id": "QA-020",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Koivurannan kaupunki",
        "question": "Voiko kirjastosta lainata e-kirjoja?",
        "paraphrases": [
            "Voinko lainata e-kirjoja?",
            "Onko e-kirjoja lainattavissa?",
            "Saanko e-kirjoja kirjastosta?",
        ],
        "answer": "Kyllä, kirjastokortilla.",
        "source": "Koivurannan kirjaston käyttösäännöt 2025, 4 §",
    },
    {
        "entry_id": "QA-020",
        "version": 2,
        "replaces": "QA-020 v1",
        "status": "voimassa",
        "effective_date": "2026-12-04",
        "owner": "Koivurannan kaupunki",
        "question": "Voiko kirjastosta lainata e-kirjoja?",
        "paraphrases": [
            "Voinko lainata e-kirjoja?",
            "Onko e-kirjoja lainattavissa?",
            "Saanko e-kirjoja kirjastosta?",
        ],
        "answer": "Kyllä, kirjastokortilla ja henkilökortilla.",
        "source": "Koivurannan kirjaston käyttösäännöt 2026, 4 §",
    },
    {
        "entry_id": "QA-021",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2026-12-01",
        "owner": "Koivurannan kaupunki",
        "question": "Tarvitseeko kaupungin järvellä kalastaminen lupaa?",
        "paraphrases": [
            "Kalastuslupa järvelle",
            "Saako järvellä onkia",
            "Pilkkiminen kaupungin järvellä",
        ],
        "answer": "Onkiminen ja pilkkiminen ovat sallittuja ilman lupaa.",
        "source": "Koivurannan kalastussääntö 2026, 2 §",
    },
    {
        "entry_id": "QA-021",
        "version": 2,
        "replaces": "QA-021 v1",
        "status": "voimassa",
        "effective_date": "2026-12-04",
        "owner": "Koivurannan kaupunki",
        "question": "Tarvitseeko kaupungin järvellä kalastaminen lupaa?",
        "paraphrases": [
            "Kalastuslupa järvelle",
            "Saako järvellä onkia",
            "Pilkkiminen kaupungin järvellä",
        ],
        "answer": "Onkiminen ja pilkkiminen ovat sallittuja ilman lupaa. Viehekalastukseen tarvitaan kalastonhoitomaksu ja kaupungin vesialueen kalastuslupa.",
        "source": "Koivurannan kalastussääntö 2026, 2 §",
    },
    {
        "entry_id": "QA-022",
        "version": 1,
        "replaces": "",
        "status": "voimassa",
        "effective_date": "2025-01-01",
        "owner": "Koivurannan kaupunki",
        "question": "Miten ilmoitan rikkoutuneesta katuvalosta?",
        "paraphrases": [
            "Pimentynyt katuvalo",
            "Katuvalon korjaus",
            "Vikailmoitus katuvalo",
        ],
        "answer": "Rikkoutuneesta katuvalosta voi ilmoittaa kaupungin sähköisen vikailmoituspalvelun kautta tai puhelimitse asiakaspalveluun.",
        "source": "Koivurannan katu- ja puisto-osasto 2025",
    },
]


def get_entry(entry_id: str, version: Optional[int] = None) -> Optional[dict]:
    """Find entry data by entry_id and optional version (defaults to highest version)."""
    eid = (entry_id or "").strip().upper()
    matching = [e for e in ENTRIES if e["entry_id"] == eid]
    if not matching:
        return None
    if version is not None:
        for e in matching:
            if e["version"] == int(version):
                return e
        return None
    return max(matching, key=lambda e: e["version"])


def get_all_versions(entry_id: str) -> list[dict]:
    """All versions for an entry id, sorted by version ascending."""
    eid = (entry_id or "").strip().upper()
    return sorted([e for e in ENTRIES if e["entry_id"] == eid], key=lambda e: e["version"])


def list_known_entries() -> list[dict]:
    """Return all known baseline and demo entries."""
    return list(ENTRIES)


def register_entry(entry: dict) -> dict:
    """Register or update an entry in the in-memory repository."""
    eid = (entry.get("entry_id") or "").strip().upper()
    ver = int(entry.get("version", 1))
    record = {
        "entry_id": eid,
        "version": ver,
        "replaces": (entry.get("replaces") or "").strip(),
        "status": (entry.get("status") or "voimassa").strip(),
        "effective_date": (entry.get("effective_date") or "").strip(),
        "owner": (entry.get("owner") or "Koivurannan kaupunki").strip(),
        "question": (entry.get("question") or "").strip(),
        "paraphrases": list(entry.get("paraphrases") or []),
        "answer": (entry.get("answer") or "").strip(),
        "source": (entry.get("source") or "").strip(),
    }
    for idx, e in enumerate(ENTRIES):
        if e["entry_id"] == eid and e["version"] == ver:
            ENTRIES[idx] = record
            return record
    ENTRIES.append(record)
    return record
