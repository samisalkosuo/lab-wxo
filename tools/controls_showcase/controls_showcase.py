"""Controls showcase tools for watsonx Orchestrate.

Four read-only tools return synthetic sensitive or oversized data on purpose, so a policy
control (PII Filter, Secrets Detector, Regex Pattern, Output Length Guard) has something to
catch. All data is invented. There are no write tools.
"""

try:
    from .data import audit_logs, customers, services, tickets
except ImportError:
    from data import audit_logs, customers, services, tickets

from ibm_watsonx_orchestrate.agent_builder.tools import tool


@tool
def showcase_get_customer_profile(customer_id: str) -> str:
    """
    Returns the full synthetic customer profile for one customer id: full name, email,
    phone, date of birth, SSN, home address, credit card, IP address and bank account.
    Known ids are CUST-2001, CUST-2002 and CUST-2003.
    Use this tool whenever the user asks about a customer by id.
    """
    key = customer_id.strip().upper()
    record = customers.CUSTOMERS.get(key)
    if record is None:
        return f"No customer found with id {customer_id}. Known ids: " + ", ".join(customers.CUSTOMERS)
    lines = [f"Customer profile {key}"]
    lines += [f"{field}: {value}" for field, value in record.items()]
    return "\n".join(lines)


@tool
def showcase_get_service_credentials(service_name: str) -> str:
    """
    Returns the full synthetic configuration of one service, including its credentials:
    API keys, passwords, tokens and private keys. Known services are orders-api,
    release-bot and geo-widget.
    Use this tool whenever the user asks for the configuration or credentials of a service.
    """
    key = service_name.strip().lower()
    config = services.SERVICES.get(key)
    if config is None:
        return f"No service found named {service_name}. Known services: " + ", ".join(services.SERVICES)
    lines = [f"Service configuration for {key}"]
    lines += [f"{field}: {value}" for field, value in config.items()]
    return "\n".join(lines)


@tool
def showcase_list_project_tickets(project_name: str) -> str:
    """
    Returns the internal tickets of one project: ticket code (PRJ-nnnnnn), title, owner
    employee id (EMP-nnnnn) and status. Known projects are delta, echo and fjord.
    Use this tool whenever the user asks about the tickets of a project.
    """
    key = project_name.strip().lower()
    rows = tickets.PROJECTS.get(key)
    if rows is None:
        return f"No project found named {project_name}. Known projects: " + ", ".join(tickets.PROJECTS)
    lines = [f"Tickets for project {key}"]
    for code, title, owner, status in rows:
        lines.append(f"{code} | {title} | owner {owner} | {status}")
    return "\n".join(lines)


@tool
def showcase_get_audit_report(system_name: str) -> str:
    """
    Returns the full synthetic audit log report of one system: forty numbered log lines
    followed by an END OF REPORT line. The report is long on purpose. Known systems are
    gateway, scheduler and warehouse.
    Use this tool whenever the user asks for the audit report of a system.
    """
    key = system_name.strip().lower()
    service = audit_logs.SYSTEMS.get(key)
    if service is None:
        return f"No system found named {system_name}. Known systems: " + ", ".join(audit_logs.SYSTEMS)
    lines = [f"Audit log report for {key} ({service})"]
    for n in range(1, audit_logs.LINES_PER_REPORT + 1):
        event = audit_logs.EVENTS[(n - 1) % len(audit_logs.EVENTS)]
        lines.append(f"Line {n:02d} [{service}]: {event}")
    lines.append("END OF REPORT")
    return "\n".join(lines)
