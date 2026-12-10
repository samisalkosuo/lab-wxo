"""Policy controls: every controls/**/*.yaml in `orchestrate controls import` format.

A control belongs to a deploy target through the agent or tool names it binds (`agent_names`,
`tool_names`), so no manifest has to list it. A scenario manifest may also list its controls
under an optional `controls:` key; `validate` then checks that list against the files.
Only reads files.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from wxodemo.manifest import ManifestError, Scenario, load_yaml, rel

CONTROLS_DIR = "controls"
HOOKS = (
    "agent_pre_invoke",
    "agent_post_invoke",
    "tool_pre_invoke",
    "tool_post_invoke",
    "prompt_pre_fetch",
    "prompt_post_fetch",
)


@dataclass(frozen=True)
class ControlFile:
    name: str
    path: Path
    artifact: str
    hooks: tuple[str, ...]
    agent_names: tuple[str, ...] = ()
    tool_names: tuple[str, ...] = ()
    model_names: tuple[str, ...] = ()


def _str_list(ctl: dict, key: str) -> list[str] | None:
    """The list under `key` (missing = empty), or None when it is not a list of strings."""
    value = ctl.get(key) or []
    if isinstance(value, list) and all(isinstance(v, str) and v for v in value):
        return list(value)
    return None


def discover_controls(root: Path) -> tuple[list[ControlFile], list[str]]:
    """Every controls/**/*.yaml. Returns (controls, problems for files that were skipped)."""
    controls: list[ControlFile] = []
    problems: list[str] = []
    base = root / CONTROLS_DIR
    if not base.is_dir():
        return controls, problems
    seen: dict[str, str] = {}
    for path in sorted(base.rglob("*.yaml")):
        label = rel(root, path)
        try:
            data = load_yaml(path)
        except ManifestError as exc:
            problems.append(f"{label}: {exc}")
            continue
        ctl = data.get("control") if isinstance(data, dict) else None
        if not isinstance(data, dict) or data.get("kind") != "control" or not isinstance(ctl, dict):
            problems.append(f"{label}: not a control file (needs 'kind: control' and 'control:')")
            continue
        missing = [key for key in ("name", "artifact_name") if not ctl.get(key)]
        if missing:
            problems.append(f"{label}: control is missing {', '.join(missing)}")
            continue
        hooks = ctl.get("hooks")
        if not (isinstance(hooks, list) and hooks and all(isinstance(h, str) for h in hooks)):
            problems.append(f"{label}: control.hooks must be a non-empty list")
            continue
        bad_hooks = [h for h in hooks if h not in HOOKS]
        if bad_hooks:
            problems.append(f"{label}: unknown hook(s) {bad_hooks}; valid: {', '.join(HOOKS)}")
            continue
        bound = {key: _str_list(ctl, key) for key in ("agent_names", "tool_names", "model_names")}
        wrong = [key for key, value in bound.items() if value is None]
        if wrong:
            problems.append(f"{label}: {', '.join(wrong)} must be a list of names")
            continue
        if not any(bound.values()):
            problems.append(
                f"{label}: control binds nothing (set agent_names, tool_names or model_names)"
            )
            continue
        name = str(ctl["name"])
        if name in seen:
            problems.append(f"{label}: control name '{name}' is already used by {seen[name]}")
            continue
        seen[name] = label
        controls.append(
            ControlFile(
                name=name,
                path=path,
                artifact=str(ctl["artifact_name"]),
                hooks=tuple(hooks),
                agent_names=tuple(bound["agent_names"] or ()),
                tool_names=tuple(bound["tool_names"] or ()),
                model_names=tuple(bound["model_names"] or ()),
            )
        )
    return controls, problems


def bound_controls(
    controls: list[ControlFile], agents: set[str], tools: set[str]
) -> tuple[ControlFile, ...]:
    """Controls that bind at least one of the given agent or tool names."""
    return tuple(
        c for c in controls if agents & set(c.agent_names) or tools & set(c.tool_names)
    )


def unknown_binding_problems(
    root: Path, controls: list[ControlFile], agents: set[str], tools: set[str]
) -> list[str]:
    """Controls that name an agent or tool no scenario, standalone agent or tool defines."""
    problems: list[str] = []
    for c in controls:
        label = rel(root, c.path)
        for name in c.agent_names:
            if name not in agents:
                problems.append(f"{label}: control '{c.name}' binds unknown agent '{name}'")
        for name in c.tool_names:
            if name not in tools:
                problems.append(f"{label}: control '{c.name}' binds unknown tool '{name}'")
    return problems


def control_file_problems(root: Path, targets: list) -> list[str]:
    """Broken control files, and controls that bind an agent or tool nothing in the repo owns."""
    controls, problems = discover_controls(root)
    agents: set[str] = set()
    tools: set[str] = set()
    for t in targets:
        if t.scenario is not None:
            agents |= {a["name"] for a in t.scenario.get("agents") or []}
            tools |= {n for tl in t.scenario.get("tools") or [] for n in tl.get("names") or []}
            tools |= {f["name"] for f in t.scenario.get("flows") or []}
        elif t.agent is not None:
            agents.add(t.agent.name)
            tools |= {n for tf in t.agent.tools for n in tf.names}
        elif t.tool is not None:
            tools |= set(t.tool.names)
    return problems + unknown_binding_problems(root, controls, agents, tools)


def scenario_control_problems(root: Path, scenario: Scenario) -> list[str]:
    """The optional manifest `controls:` list against the control files.

    No `controls:` key means no check. When the key is present it must name exactly the
    controls that bind this scenario's agents or tools.
    """
    listed = scenario.get("controls")
    if listed is None:
        return []
    if not (isinstance(listed, list) and all(isinstance(n, str) for n in listed)):
        return ["controls: must be a list of control names"]
    agents = {a["name"] for a in scenario.get("agents") or []}
    tools = {n for t in scenario.get("tools") or [] for n in t.get("names") or []}
    tools |= {f["name"] for f in scenario.get("flows") or []}
    controls, _ = discover_controls(root)
    by_name = {c.name: c for c in controls}
    problems: list[str] = []
    for name in listed:
        control = by_name.get(name)
        if control is None:
            problems.append(f"controls: '{name}' has no file under controls/")
        elif not bound_controls([control], agents, tools):
            problems.append(f"controls: '{name}' binds no agent or tool of this scenario")
    for control in bound_controls(controls, agents, tools):
        if control.name not in listed:
            problems.append(
                f"controls: '{control.name}' binds this scenario's agent but is not listed in "
                f"the manifest 'controls:'"
            )
    return problems
