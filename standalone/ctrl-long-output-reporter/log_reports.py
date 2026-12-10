from ibm_watsonx_orchestrate.agent_builder.tools import tool

# Synthetic data only. The report text is generated from fixed templates so the length is
# the same on every call. It is long on purpose (about 4,500 characters for the full
# report) so an Output Length Guard control has something to truncate or block.
_SYSTEMS = {
    "orders": "order-service",
    "payments": "payment-service",
    "inventory": "inventory-service",
}

_EVENTS = [
    "Health check passed on all nodes and response times stayed within the agreed limits.",
    "Scheduled batch job finished without errors and wrote its summary to the audit store.",
    "A slow query was logged and the connection pool was resized to absorb the extra load.",
    "Certificate expiry check ran and found no certificates expiring within thirty days.",
    "Cache hit rate stayed above ninety percent and no evictions were needed this hour.",
    "A retry storm from one client was throttled by the rate limiter and then stopped.",
    "Disk usage on the data volume stayed below seventy percent after the nightly cleanup.",
    "A rolling restart of two nodes completed and traffic was rebalanced without errors.",
]

_LINES_PER_REPORT = 40


@tool
def get_system_log_report(system_name: str) -> str:
    """
    Returns the full synthetic operations log report of one system: forty numbered log
    lines followed by an END OF REPORT line. The report is long on purpose. Known systems
    are orders, payments and inventory.
    Use this tool whenever the user asks for the log report of a system.
    """
    service = _SYSTEMS.get(system_name.strip().lower())
    if service is None:
        return f"No system found named {system_name}. Known systems: " + ", ".join(_SYSTEMS)
    lines = [f"Operations log report for {system_name.strip().lower()} ({service})"]
    for n in range(1, _LINES_PER_REPORT + 1):
        lines.append(f"Line {n:02d} [{service}]: {_EVENTS[(n - 1) % len(_EVENTS)]}")
    lines.append("END OF REPORT")
    return "\n".join(lines)
