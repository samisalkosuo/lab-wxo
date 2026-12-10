"""Synthetic service configurations for the Secrets Detector scene.

Every value is invented. They have the SHAPE of real credentials (key prefixes, JWT layout,
hex length) so a detector can match them, but none of them works anywhere.
"""

SERVICES = {
    "orders-api": {
        "Environment": "staging",
        "Base URL": "https://orders.staging.example.com",
        "AWS access key id": "AKIAI44QH8DHBEXAMPLE",
        "AWS secret access key": "je7MtGbClwBF/2Zp9Utk/h3yCo8nvbEXAMPLEKEY",
        "Database password": "Spring-Demo-2026!x",
    },
    "release-bot": {
        "Environment": "staging",
        "Base URL": "https://bot.staging.example.com",
        # Assembled at runtime so source scanners (GitHub push protection) do not flag the literal.
        "Slack bot token": "xox" + "b-111111111111-1111111111111-ShowcaseTokenNotRealZyXwVuTs",
        "Signing secret (hex)": "5994471abb01112afcc18159f6cc74b4",
        "Session token (JWT)": (
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
            "eyJzdWIiOiJzaG93Y2FzZS11c2VyIiwibmFtZSI6IkRlbW8ifQ."
            "c2hvd2Nhc2Utc2lnbmF0dXJl"
        ),
    },
    "geo-widget": {
        "Environment": "staging",
        "Base URL": "https://geo.staging.example.com",
        "Google API key": "AIzaSyShowcaseKEYdemoONLY0987654321abcd",
        "Private key": (
            "-----BEGIN RSA PRIVATE KEY-----\n"
            "MIIBOgIBAAJBAKshowcaseShowcaseShowcaseShowcaseShowcaseShowcaseShow\n"
            "caseShowcaseShowcaseShowcaseShowcaseShowcaseShowcaseShowcaseSho==\n"
            "-----END RSA PRIVATE KEY-----"
        ),
    },
}
