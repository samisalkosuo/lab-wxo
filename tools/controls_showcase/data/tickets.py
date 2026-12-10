"""Synthetic project tickets for the Regex Pattern scene.

Ticket codes are PRJ- plus 6 digits and employee ids are EMP- plus 5 digits, so a regex
control can match them. Each row is (ticket code, title, owner employee id, status).
"""

PROJECTS = {
    "delta": [
        ("PRJ-410233", "Migrate invoice archive", "EMP-61204", "open"),
        ("PRJ-410871", "Retire old export jobs", "EMP-29977", "in progress"),
        ("PRJ-411502", "Add access reviews", "EMP-61204", "done"),
    ],
    "echo": [
        ("PRJ-520045", "Replace API gateway", "EMP-33840", "open"),
        ("PRJ-520388", "Renew signing certificates", "EMP-84004", "open"),
        ("PRJ-521916", "Write recovery runbook", "EMP-33840", "in progress"),
    ],
    "fjord": [
        ("PRJ-630120", "Upgrade search cluster", "EMP-72619", "in progress"),
        ("PRJ-630745", "Tune reporting queries", "EMP-72619", "open"),
        ("PRJ-631209", "Archive old dashboards", "EMP-15351", "done"),
    ],
}
