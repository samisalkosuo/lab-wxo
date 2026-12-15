# Plan: Dedicated Carbon-Themed WXO Showcase Landing Page & Automated GitHub Pages Deployment

## Top-Level Overview
Design and build a modern, responsive, Carbon-themed showcase landing page for this repository and configure an automated GitHub Actions pipeline to publish and keep it continuously updated on GitHub Pages.

The showcase portal will:
1. Prominently articulate and demonstrate the **Three Major Benefits of IBM watsonx Orchestrate (WXO)**:
   - **Enterprise Multi-Agent Orchestration & Autonomous Workflows**: Hierarchical agent collaboration, ReAct reasoning, and automated task decomposition.
   - **Enterprise Governance, Policy Controls & Human-in-the-Loop (HITL)**: Built-in safety controls (PII, secrets, regex, guardrails, token limits) and governed human approval flows.
   - **Open Extensibility & Accelerated Developer Experience (ADK + IBM Bob)**: Standardized ADK lifecycle, Python/OpenAPI/MCP tools, RAG knowledge bases, and AI-accelerated agent development using **IBM Bob** (with tailored custom modes, specialized skills, plan-first workflows, and end-to-end scaffolding for scenarios and standalone agents).
2. Showcase the **IBM Bob Development Workflow**: How developers author production-grade agents, approval flows, evaluation suites, and demo presentations seamlessly using Bob's custom modes (`Scenario Builder`, `Standalone Builder`) and skills (`wxo-adk`, `wxo-scenario-authoring`, `scenario-demo-docs`).
3. Provide an interactive scenario and agent catalog with real-time filtering, search, prompt copy utilities, and direct integration with the existing slide presentation and demo scripts (`docs/demo/presentation.html`).
3. Include an automated metadata generator (`scripts/build_showcase.py`) and a GitHub Actions workflow (`.github/workflows/deploy-pages.yml`) to automatically re-generate and deploy the site whenever agents, scenarios, demo scripts, or docs change on `main`.

---

## Sub-Tasks

### Sub-Task 1: Showcase Data Extractor & Build Script
- **Intent**: Create an automated Python script that scans scenario manifests (`scenarios/*/scenario.yaml`), standalone agents (`standalone/*/agent.yaml`), controls (`controls/`), and demo scripts (`docs/demo/`) to produce a consolidated, single-source-of-truth metadata payload for the showcase page.
- **Expected Outcomes**:
  - Script `scripts/build_showcase.py` runnable via `python scripts/build_showcase.py`.
  - Discovers all 14 scenario agents and 12 standalone agents, extracts their domains, features (tools, flows, knowledge bases, multi-agent, controls), descriptions, sample prompts, and links.
  - Automatically updates or embeds the data payload for the showcase frontend.
- **Todo List**:
  1. Implement parser in `scripts/build_showcase.py` reading `scenarios/`, `agents/`, `standalone/`, `controls/`, and `docs/demo/`.
  2. Map each scenario and agent to the corresponding WXO benefit pillars and feature tags.
  3. Generate JSON bundle or inject directly into static template assets.
- **Relevant Context**:
  - `scenarios/*/scenario.yaml`
  - `standalone/*/agent.yaml`
  - `docs/demo/build-demo-scripts-bundle.py`
- **Status**: `[x] done`

---

### Sub-Task 2: Design & Implement Carbon-Themed Showcase Landing Page (`docs/index.html`)
- **Intent**: Build the responsive, Carbon-styled single-page web portal at `docs/index.html` featuring hero branding, the 3 WXO benefits section, interactive catalog, prompt drawer/modal, and architecture visualizer.
- **Expected Outcomes**:
  - `docs/index.html` with clean IBM Carbon styling (Plex fonts, Carbon 2x grid, Carbon color tokens, theme switcher).
  - **Section 1: Hero & Vision**: WXO value proposition, quick links to GitHub repo, demo slides, and setup instructions.
  - **Section 2: The Three Core Pillars of WXO**:
    - *Pillar 1: Multi-Agent Orchestration & Autonomous Workflows* (with live scenario spotlights like `release-readiness` and `incident-triage`).
    - *Pillar 2: Enterprise Governance & Human-in-the-Loop* (highlighting 5 policy controls and interactive approval flows).
    - *Pillar 3: Open Extensibility & Accelerated Development with IBM Bob* (highlighting Python/OpenAPI/MCP tools, RAG knowledge bases, the ADK CLI, and AI-assisted agent creation with IBM Bob's custom modes and skills).
  - **Section 3: Developing Agents with IBM Bob**: Interactive spotlight on how Bob accelerates WXO agent creation:
    - *Scenario Builder & Standalone Builder* custom modes.
    - Specialized skills (`wxo-adk`, `wxo-scenario-authoring`, `scenario-demo-docs`).
    - Plan-first engineering workflow: generating manifests, tools, mock data, flows, evaluation sets, and demo decks.
  - **Section 4: Interactive Agent & Scenario Explorer**:
    - Search by keyword, domain (DevOps, IT, HR, Public Sector, Insurance/Finance), and feature tags (Approval Flow, Knowledge Base, Policy Controls, Multi-Agent, Tools).
    - Card modal with architecture overview, tools list, prompt copy buttons, and link to demo script / slides.
  - **Section 5: Architecture & Getting Started**: Visual map of how ADK, agents, flows, tools, and WXO connect.
- **Todo List**:
  1. Create `docs/index.html` with embedded or modular Carbon CSS and vanilla JS (zero external runtime dependencies).
  2. Implement responsive grid, navigation header, dark/light theme toggle, and search/filter engine.
  3. Integrate scenario cards with one-click prompt copy and links to `presentation.html`.
- **Relevant Context**:
  - `docs/demo/presentation.html`
  - `README.md`
- **Status**: `[x] done`

---

### Sub-Task 3: GitHub Actions Automated Pages Deployment Workflow
- **Intent**: Configure a GitHub Actions workflow to build the showcase data bundle, build demo bundles, and deploy the `docs/` site to GitHub Pages on every push to `main`.
- **Expected Outcomes**:
  - `.github/workflows/deploy-pages.yml` with standard `actions/deploy-pages` and permissions.
  - Automates running `build-demo-scripts-bundle.py`, `build-sample-docs-bundle.py`, and `build_showcase.py` before publishing.
  - Triggers on pushes modifying `agents/`, `scenarios/`, `standalone/`, `knowledge/`, `tools/`, `flows/`, `docs/`, or `.github/workflows/deploy-pages.yml`.
- **Todo List**:
  1. Create `.github/workflows/deploy-pages.yml` using GitHub's native Pages deployment actions (`actions/upload-pages-artifact` and `actions/deploy-pages`).
  2. Include step to run Python build scripts to ensure metadata is always refreshed before deployment.
- **Relevant Context**:
  - `docs/demo/build-demo-scripts-bundle.py`
  - `docs/demo/build-sample-docs-bundle.py`
- **Status**: `[x] done`

---

### Sub-Task 4: Validation & Consistency Verification
- **Intent**: Validate that all scenarios and standalone agents are accurately represented, links between the showcase landing page and `presentation.html` work seamlessly, and tests pass.
- **Expected Outcomes**:
  - Local validation of `build_showcase.py` and `docs/index.html`.
  - Pytest test suite runs cleanly (`python -m pytest -q`).
  - Ruff code linting runs cleanly (`python -m ruff check`).
- **Todo List**:
  1. Execute metadata build script and test landing page in browser / local HTTP server.
  2. Run `pytest` and `ruff` checks.
  3. Verify responsive layout, search filters, prompt copy functionality, and theme switching.
- **Relevant Context**:
  - `tests/`
  - `wxodemo.py`
- **Status**: `[x] done`

---

### Sub-Task 5: Integrate WXO Architecture Diagram into Showcase Hero
- **Intent**: Add a modern, responsive, Carbon-styled architecture diagram directly at the top of `docs/index.html` (immediately below Hero), visualizing the technical platform layers and capabilities that power watsonx Orchestrate.
- **Expected Outcomes**:
  - Prominent architectural visualizer with standard enterprise technical terminology:
    - **Layer 1: Channels & Ingress**: `Users & Channels` (Web chat, HR portals, IT service desk, API consumers) $\rightarrow$ `watsonx Orchestrate Control Plane` (Unified routing, session state, policy enforcement).
    - **Layer 2: Core Platform Capabilities**:
      - `Agent Orchestrator`: Real-time task decomposition, supervisor-collaborator dispatch, ReAct reasoning, and cross-system context.
      - `Open Agent & Model Ecosystem`: Custom agents via Bob/ADK, prebuilt domain agents, 3rd-party/MCP tools, and flexible model selection.
      - `Governance & Observability`: 5 runtime policy controls (PII, secrets, regex, guardrails, length), Human-in-the-Loop approval gates, audit logging, and tracing.
    - **Layer 3: Execution & Integration Foundation**:
      - `Agents, Tools & Knowledge Bases`: Domain scenarios, standalone utility agents, Python tool packages, RAG vector stores.
      - `Enterprise Systems, APIs & Data`: CRM, ERP, Maximo, ServiceNow, PagerDuty, GitLab, unstructured documents.
    - **Layer 4: Operational Outcomes**: Unified banner summarizing measurable impact (Zero unreviewed write actions • Accelerated MTTR • Open extensibility without lock-in • Auditable enterprise AI).
  - Interactive click/hover targets connecting diagram nodes directly to relevant sections (3 Pillars, Bob Spotlight, Scenarios, and Policy Controls).
  - High visual fidelity in both Dark (G100) and Light (White/G10) Carbon themes.
- **Todo List**:
  1. Add responsive CSS rules for the architecture diagram grid, cards, node hierarchy, and status chips.
  2. Embed the architecture diagram structure into `docs/index.html` right below the hero stats.
  3. Re-run `build_showcase.py`, `pytest`, and `ruff` to verify consistency.
- **Relevant Context**:
  - WXO Architecture Overview Diagram
  - `docs/index.html`
  - `scripts/build_showcase.py`
- **Status**: `[x] done`
