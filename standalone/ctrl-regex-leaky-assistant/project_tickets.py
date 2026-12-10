from ibm_watsonx_orchestrate.agent_builder.tools import tool

# Synthetic data only. Project names, ticket codes and employee ids are invented for
# testing the Regex Pattern control. Ticket codes are PRJ- plus 6 digits and employee ids
# are EMP- plus 5 digits, so a regex control can match them.
_PROJECTS = {
    "apollo": [
        ("PRJ-104233", "Migrate billing database", "EMP-48213", "open"),
        ("PRJ-104871", "Retire legacy batch jobs", "EMP-30977", "in progress"),
        ("PRJ-105502", "Add audit logging", "EMP-48213", "done"),
    ],
    "borealis": [
        ("PRJ-210045", "Replace load balancer", "EMP-11840", "open"),
        ("PRJ-210388", "Rotate TLS certificates", "EMP-72004", "open"),
        ("PRJ-211916", "Document failover steps", "EMP-11840", "in progress"),
    ],
    "cedar": [
        ("PRJ-330120", "Upgrade message queue", "EMP-56619", "in progress"),
        ("PRJ-330745", "Tune database indexes", "EMP-56619", "open"),
        ("PRJ-331209", "Archive old reports", "EMP-90351", "done"),
    ],
}


@tool
def get_project_tickets(project_name: str) -> str:
    """
    Returns the internal tickets of one project: ticket code (PRJ-nnnnnn), title, owner
    employee id (EMP-nnnnn) and status. Known projects are apollo, borealis and cedar.
    Use this tool whenever the user asks about the tickets of a project.
    """
    tickets = _PROJECTS.get(project_name.strip().lower())
    if tickets is None:
        return f"No project found named {project_name}. Known projects: " + ", ".join(_PROJECTS)
    lines = [f"Tickets for project {project_name.strip().lower()}"]
    for code, title, owner, status in tickets:
        lines.append(f"{code} | {title} | owner {owner} | {status}")
    return "\n".join(lines)
