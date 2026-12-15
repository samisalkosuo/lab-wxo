#!/usr/bin/env python3
"""Build script for watsonx Orchestrate Showcase.

Reads scenario manifests (scenarios/*/scenario.yaml), standalone agents
(standalone/*/agent.yaml), policy controls (controls/**/*.yaml), and demo
metadata to generate docs/showcase-data.js and docs/showcase-data.json.

Run from repository root:
    python scripts/build_showcase.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "docs"
SCENARIOS_DIR = ROOT / "scenarios"
STANDALONE_DIR = ROOT / "standalone"
CONTROLS_DIR = ROOT / "controls"
DEMO_DIR = DOCS_DIR / "demo"
DEMO_SCENARIOS_DIR = DEMO_DIR / "scenarios"

OUTPUT_JS = DOCS_DIR / "showcase-data.js"
OUTPUT_JSON = DOCS_DIR / "showcase-data.json"

# Categorization mapping for business domains
DOMAIN_MAP: dict[str, str] = {
    "incident-triage": "IT & DevOps",
    "cloud-finops": "Cloud & FinOps",
    "release-readiness": "Software Engineering",
    "customer-returns": "Customer Service",
    "field-maintenance": "Industrial & Asset Operations",
    "hr-onboarding": "Human Resources",
    "hr-tacit-knowledge": "Human Resources & KM",
    "citizen-qa": "Public Sector & Gov",
    "travel-request": "Finance & Compliance",
    "pipeline-doc-gap": "Data Engineering",
    "pension-disability-triage": "Insurance & Pensions",
    "pension-ove-advisor": "Insurance & Pensions",
    "yel-income-assessment": "Insurance & Underwriting",
    "controls-showcase": "Governance & Security",
}


def extract_prompts_from_demo_md(md_path: Path) -> list[str]:
    """Extract prompt strings from docs/demo/<id>-demo.md."""
    if not md_path.is_file():
        return []
    content = md_path.read_text(encoding="utf-8-sig")
    prompts: list[str] = []
    # Match ``` blocks right after **Prompt** lines or prompt markers
    pattern = re.compile(
        r"\*\*Prompt[^\n]*\*\*.*?\n```(?:text|markdown)?\s*\n(.*?)\n```",
        re.DOTALL,
    )
    for match in pattern.finditer(content):
        prompt_text = match.group(1).strip()
        if prompt_text and prompt_text not in prompts:
            prompts.append(prompt_text)
    return prompts


def extract_meta_from_scenario_js(scenario_id: str) -> dict[str, Any]:
    """Extract rich presentation metadata from docs/demo/scenarios/<id>.js."""
    js_path = DEMO_SCENARIOS_DIR / f"{scenario_id}.js"
    if not js_path.is_file():
        return {}
    content = js_path.read_text(encoding="utf-8-sig")
    meta: dict[str, Any] = {}

    ind_match = re.search(r'industry:\s*"([^"]+)"', content)
    if ind_match:
        meta["industry"] = ind_match.group(1)

    func_match = re.search(r'function:\s*"([^"]+)"', content)
    if func_match:
        meta["function"] = func_match.group(1)

    roles_match = re.search(r"roles:\s*\[(.*?)\]", content, re.DOTALL)
    if roles_match:
        raw_roles = roles_match.group(1)
        roles = [r.strip().strip('"').strip("'") for r in raw_roles.split(",") if r.strip()]
        meta["roles"] = roles

    return meta


def build_scenarios() -> list[dict[str, Any]]:
    scenarios: list[dict[str, Any]] = []
    if not SCENARIOS_DIR.is_dir():
        return scenarios

    for scenario_dir in sorted(SCENARIOS_DIR.iterdir()):
        manifest_path = scenario_dir / "scenario.yaml"
        if not manifest_path.is_file():
            continue

        with manifest_path.open(encoding="utf-8-sig") as f:
            data = yaml.safe_load(f) or {}

        scenario_id = data.get("id", scenario_dir.name)
        demo_meta = extract_meta_from_scenario_js(scenario_id)

        demo_script = data.get("demo", {}).get("script", "")
        prompts: list[str] = []
        if demo_script:
            prompts = extract_prompts_from_demo_md(ROOT / demo_script)

        agents = [a.get("name") for a in data.get("agents", []) if isinstance(a, dict)]
        tools_list: list[str] = []
        for t in data.get("tools", []):
            if isinstance(t, dict):
                tools_list.extend(t.get("names", []))

        flows = [fl.get("name") for fl in data.get("flows", []) if isinstance(fl, dict)]
        kbs = [kb.get("name") for kb in data.get("knowledge_bases", []) if isinstance(kb, dict)]
        controls = data.get("controls", [])

        # Tags identification
        tags: list[str] = []
        if flows:
            tags.append("Human Approval Flow")
        if kbs:
            tags.append("Knowledge Base (RAG)")
        if len(agents) > 1:
            tags.append("Multi-Agent Collaboration")
        if controls:
            tags.append("Policy Controls")
        if tools_list:
            tags.append("Python Tools")

        domain = DOMAIN_MAP.get(scenario_id, "Enterprise Automation")
        fallback_prompt = f"Show me what {data.get('name', scenario_id)} can do."

        scenarios.append({
            "id": scenario_id,
            "name": data.get("name", scenario_id),
            "description": data.get("description", ""),
            "status": data.get("status", "live"),
            "domain": domain,
            "industry": demo_meta.get("industry", "Cross-Industry"),
            "function": demo_meta.get("function", domain),
            "roles": demo_meta.get("roles", []),
            "agents": agents,
            "tools": tools_list,
            "flows": flows,
            "knowledge_bases": kbs,
            "controls": controls,
            "tags": tags,
            "prompts": prompts[:4] if prompts else [fallback_prompt],
            "demo_script": demo_script,
            "slide_hash": f"scenario-{scenario_id}",
        })

    return scenarios


def build_standalone_agents() -> list[dict[str, Any]]:
    agents: list[dict[str, Any]] = []
    if not STANDALONE_DIR.is_dir():
        return agents

    for agent_dir in sorted(STANDALONE_DIR.iterdir()):
        yaml_path = agent_dir / "agent.yaml"
        if not yaml_path.is_file():
            continue

        with yaml_path.open(encoding="utf-8-sig") as f:
            data = yaml.safe_load(f) or {}

        name = data.get("name", agent_dir.name)
        desc = " ".join(str(data.get("description", "")).split())
        kbs = list(data.get("knowledge_base") or [])
        tools = list(data.get("tools") or [])

        tags: list[str] = ["Standalone"]
        if agent_dir.name.startswith("ctrl-"):
            tags.append("Policy Control Showcase")
        if kbs:
            tags.append("Knowledge Base (RAG)")
        if tools:
            tags.append("Python Tools")
        if not tools and not kbs:
            tags.append("Prompt & Guardrails")

        agents.append({
            "id": agent_dir.name,
            "name": name,
            "description": desc,
            "tools": tools,
            "knowledge_bases": kbs,
            "tags": tags,
            "category": "Controls" if agent_dir.name.startswith("ctrl-") else "Utility Agent",
        })

    return agents


def build_benefits() -> list[dict[str, Any]]:
    return [
        {
            "id": "multi-agent-orchestration",
            "title": "Enterprise Multi-Agent Orchestration & Autonomous Workflows",
            "tagline": "From conversational chatbots to autonomous enterprise workers",
            "summary": (
                "watsonx Orchestrate coordinates specialized AI agents, dynamic tool "
                "invocation, and deterministic business logic into coherent automations."
            ),
            "points": [
                (
                    "**Autonomous Task Decomposition:** Agents reason, plan multi-step "
                    "workflows, call diagnostic tools, and adapt to intermediate feedback."
                ),
                (
                    "**Supervisor-Collaborator Architecture:** Multi-agent hierarchies "
                    "where supervisors delegate to specialists (e.g. Release Readiness)."
                ),
                (
                    "**Deterministic Guardrails with AI Reasoning:** Pairs generative LLM "
                    "flexibility with deterministic schema validation and reproducible logic."
                ),
            ],
            "scenarios": [
                "release-readiness",
                "incident-triage",
                "citizen-qa",
                "field-maintenance",
            ],
        },
        {
            "id": "governance-human-in-the-loop",
            "title": "Enterprise Governance, Policy Controls & Human-in-the-Loop",
            "tagline": "Safe, auditable, and compliant execution for enterprise operations",
            "summary": (
                "Enterprise-grade control plane ensuring sensitive actions are reviewed by "
                "humans and content is filtered against strict organizational policies."
            ),
            "points": [
                (
                    "**5 Zero-Code Policy Controls:** Out-of-the-box runtime enforcement for "
                    "PII Masking, Secrets Detection, Regex Redaction, Guardrails, and Bounds."
                ),
                (
                    "**Governed Write Operations (HITL):** High-stakes actions trigger "
                    "interactive Approve/Reject cards in the chat."
                ),
                (
                    "**Auditability & Compliance:** Every tool execution and human decision "
                    "is tracked, logged, and reproducible for enterprise compliance."
                ),
            ],
            "scenarios": [
                "controls-showcase",
                "customer-returns",
                "cloud-finops",
                "pension-disability-triage",
            ],
        },
        {
            "id": "open-extensibility-bob",
            "title": "Open Extensibility & Accelerated Development with IBM Bob",
            "tagline": "Universal connectivity powered by AI-accelerated agent engineering",
            "summary": (
                "An open architecture connecting to any enterprise system (Python, OpenAPI, "
                "MCP, RAG) combined with rapid AI-assisted development using IBM Bob."
            ),
            "points": [
                (
                    "**Universal Tool & Data Bindings:** Native support for Python tools, "
                    "OpenAPI REST services, MCP, and enterprise knowledge bases without lock-in."
                ),
                (
                    "**Tailored Bob Modes & Skills:** Custom Bob modes and skills "
                    "(wxo-adk, wxo-scenario-authoring, scenario-demo-docs) streamline authoring."
                ),
                (
                    "**Plan-First Engineering Lifecycle:** Automated scaffolding of scenario "
                    "manifests, mock data, tools, flows, evals, and interactive slide decks."
                ),
            ],
            "scenarios": [
                "pipeline-doc-gap",
                "hr-tacit-knowledge",
                "travel-request",
                "yel-income-assessment",
            ],
        },
    ]


def build_bob_spotlight() -> dict[str, Any]:
    return {
        "title": "Accelerating WXO Development with IBM Bob",
        "subtitle": "How this entire lab was designed, scaffolded, and built with Bob",
        "modes": [
            {
                "name": "Scenario Builder",
                "id": "scenario-builder",
                "description": (
                    "Scaffolds complete multi-agent business scenarios: mock-data tools, "
                    "knowledge bases, approval flows, manifests, evaluation suites, and decks."
                ),
            },
            {
                "name": "Standalone Builder",
                "id": "standalone-builder",
                "description": (
                    "Quickly generates focused, single-purpose agents and policy control "
                    "demonstrators under standalone/ with minimal configuration."
                ),
            },
        ],
        "skills": [
            {
                "name": "wxo-adk",
                "description": (
                    "ADK CLI command execution, Python skill writing, YAML agent definitions, "
                    "and deployment lifecycle management."
                ),
            },
            {
                "name": "wxo-scenario-authoring",
                "description": (
                    "Manifest schema validation, tool package structuring, flow-only "
                    "permission modeling, and reference scenario consistency."
                ),
            },
            {
                "name": "scenario-demo-docs",
                "description": (
                    "Authoring interactive presentation slide decks, live demo scripts, "
                    "prompt copy cards, and expected outcome annotations."
                ),
            },
        ],
        "workflow_steps": [
            {
                "step": "1",
                "title": "Plan-First Design",
                "desc": "Draft technical plans in plans/ defining architecture and flow gates.",
            },
            {
                "step": "2",
                "title": "Scaffold & Author",
                "desc": "Generate YAML specs, mock Python tool packages, KBs, and approval flows.",
            },
            {
                "step": "3",
                "title": "One-Command Deploy",
                "desc": "Deploy to live WXO instances via wxodemo.py in dependency order.",
            },
            {
                "step": "4",
                "title": "Verify & Present",
                "desc": "Run smoke and eval suites, then present live with presentation.html.",
            },
        ],
    }


def main() -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    scenarios = build_scenarios()
    standalone = build_standalone_agents()
    benefits = build_benefits()
    bob_spotlight = build_bob_spotlight()

    payload = {
        "generated_at": "2026-12-15",
        "stats": {
            "scenario_count": len(scenarios),
            "standalone_count": len(standalone),
            "total_agents": sum(len(s.get("agents", [])) for s in scenarios) + len(standalone),
            "controls_count": 5,
        },
        "benefits": benefits,
        "bob_spotlight": bob_spotlight,
        "scenarios": scenarios,
        "standalone_agents": standalone,
    }

    # Write JSON
    raw_json = json.dumps(payload, indent=2, ensure_ascii=False)
    OUTPUT_JSON.write_text(raw_json + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT_JSON} ({len(scenarios)} scenarios, {len(standalone)} agents)")

    # Write JS bundle for zero-CORS browser loading
    js_content = (
        "// Auto-generated by scripts/build_showcase.py\n"
        f"window.SHOWCASE_DATA = {raw_json};\n"
    )
    OUTPUT_JS.write_text(js_content, encoding="utf-8")
    print(f"Wrote {OUTPUT_JS}")


if __name__ == "__main__":
    main()
