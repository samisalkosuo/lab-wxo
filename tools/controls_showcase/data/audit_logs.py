"""Synthetic audit log data for the Output Length Guard scene.

The report is generated from fixed templates so its length is the same on every call.
It is long on purpose (about 4,500 characters) so a length control has something to cut.
"""

SYSTEMS = {
    "gateway": "api-gateway",
    "scheduler": "job-scheduler",
    "warehouse": "data-warehouse",
}

EVENTS = [
    "Access review completed and no accounts were found with unused privileges.",
    "Configuration change was approved by two reviewers and recorded in the change log.",
    "Backup verification ran and restored a sample file with matching checksums.",
    "Failed sign-in attempts from one address were rate limited and then stopped.",
    "Audit export finished and the signed archive was written to cold storage.",
    "Patch window closed and all nodes reported the expected package versions.",
    "Role mapping sync finished and no differences were found against the directory.",
    "Retention job removed expired records and wrote a summary line to the audit store.",
]

LINES_PER_REPORT = 40
