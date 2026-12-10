"""Policy controls: discovery, deploy / undeploy / status actions, --no-controls, validate."""

from pathlib import Path

import pytest

from helpers import FakeOrchestrate, make_scenario, make_standalone, write
from wxodemo import cli, deploy
from wxodemo.adk import AdkError
from wxodemo.config import Config
from wxodemo.controls import (
    control_file_problems,
    discover_controls,
    scenario_control_problems,
)
from wxodemo.discovery import all_targets, resolve_targets
from wxodemo.logging_setup import setup_logging
from wxodemo.manifest import load_scenarios

CFG = Config(api_key="k-secret-1234", url="https://x/instances/1", env_name="demo")


def make_control(
    root: Path,
    name: str,
    *,
    agents: tuple[str, ...] = (),
    tools: tuple[str, ...] = (),
    folder: str = "",
    hooks: tuple[str, ...] = ("agent_post_invoke",),
) -> Path:
    """controls/[folder/]<name>.yaml in `orchestrate controls import` format."""
    lines = [
        "spec_version: v1",
        "kind: control",
        "control:",
        "  artifact_name: Regex Pattern",
        f"  name: {name}",
        "  hooks:",
        *[f"    - {h}" for h in hooks],
        "  priority: 100",
        "  config:",
        "    strategy: redact",
        "    regex_patterns: ['X-[0-9]+']",
    ]
    if agents:
        lines += ["  agent_names:", *[f"    - {a}" for a in agents]]
    if tools:
        lines += ["  tool_names:", *[f"    - {t}" for t in tools]]
    return write(root / "controls" / folder / f"{name}.yaml", "\n".join(lines) + "\n")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    make_scenario(tmp_path, "alpha")
    make_standalone(tmp_path, "hello-world", "hello_world", tool="greeting")
    make_standalone(tmp_path, "plain", "plain_agent")
    make_control(tmp_path, "ctl_alpha", agents=("agent_alpha",), folder="alpha")
    make_control(tmp_path, "ctl_plain", agents=("plain_agent",))
    return tmp_path


def targets_of(repo: Path, *names: str):
    targets, _ = all_targets(repo)
    return resolve_targets(targets, list(names), select_all=not names)


class ControlsOrchestrate(FakeOrchestrate):
    """FakeOrchestrate that also answers `controls list --verbose` like the real CLI."""

    def __init__(self, controls=(), **kwargs):
        super().__init__(**kwargs)
        self.controls = list(controls)
        self.controls_unavailable = False

    def __call__(self, args, **kwargs):
        if args[:3] == ["controls", "list", "--verbose"]:
            self.calls.append(list(args))
            if self.controls_unavailable:
                raise AdkError("unknown command 'controls'", 2)

            class Result:
                pass

            result = Result()
            if self.controls:
                import json

                body = json.dumps([{"name": n} for n in self.controls], indent=2)
                result.stdout = "\x1b[0;36m[INFO]\x1b[0;0m - noise\n" + body
            else:
                result.stdout = "\x1b[0;36m[INFO]\x1b[0;0m - No controls found\n"
            return result
        return super().__call__(args, **kwargs)

    def commands(self) -> list[str]:
        return [c for c in super().commands() if not c.startswith("controls list")]


@pytest.fixture
def fake(monkeypatch, tmp_path, capsys):
    setup_logging(tmp_path / "test.log")
    fake = ControlsOrchestrate()
    monkeypatch.setattr(deploy, "run_orchestrate", fake)
    monkeypatch.setattr(deploy, "login", lambda cfg: None)
    return fake


def exists(*, agents=(), tools=(), kbs=()):
    return {"agents": list(agents), "tools": list(tools), "knowledge-bases": list(kbs)}


# ---------------------------------------------------------------------------
# discovery
# ---------------------------------------------------------------------------


def test_discovers_controls_in_subfolders(repo):
    controls, problems = discover_controls(repo)
    assert problems == []
    assert [c.name for c in controls] == ["ctl_alpha", "ctl_plain"]
    assert controls[0].agent_names == ("agent_alpha",)
    assert controls[0].hooks == ("agent_post_invoke",)


def test_no_controls_folder_is_fine(tmp_path):
    assert discover_controls(tmp_path) == ([], [])


def test_broken_control_files_are_reported_and_skipped(tmp_path):
    write(tmp_path / "controls" / "a.yaml", "just: a mapping\n")
    write(tmp_path / "controls" / "b.yaml", "kind: control\ncontrol: {name: b}\n")
    make_control(tmp_path, "c_nobind")  # binds nothing
    make_control(tmp_path, "d_hook", agents=("x",), hooks=("agent_sometimes",))
    controls, problems = discover_controls(tmp_path)
    assert controls == []
    text = "\n".join(problems)
    assert "a.yaml: not a control file" in text
    assert "b.yaml: control is missing artifact_name" in text
    assert "c_nobind.yaml: control binds nothing" in text
    assert "unknown hook(s) ['agent_sometimes']" in text


def test_duplicate_control_names_are_reported(tmp_path):
    make_control(tmp_path, "same", agents=("x",))
    make_control(tmp_path, "same", agents=("x",), folder="sub")
    controls, problems = discover_controls(tmp_path)
    assert len(controls) == 1
    assert "control name 'same' is already used" in problems[0]


def test_control_binding_unknown_agent_is_a_problem(repo):
    make_control(repo, "ctl_ghost", agents=("nobody",), tools=("no_tool",))
    targets, _ = all_targets(repo)
    text = "\n".join(control_file_problems(repo, targets))
    assert "binds unknown agent 'nobody'" in text
    assert "binds unknown tool 'no_tool'" in text
    assert "ctl_alpha" not in text


# ---------------------------------------------------------------------------
# manifest `controls:` key
# ---------------------------------------------------------------------------


def add_controls_key(repo: Path, names: list[str]) -> None:
    manifest = repo / "scenarios" / "alpha" / "scenario.yaml"
    body = "controls:\n" + "".join(f"  - {n}\n" for n in names) if names else "controls: []\n"
    manifest.write_text(manifest.read_text(encoding="utf-8") + body, encoding="utf-8")


def problems_for_alpha(repo: Path) -> list[str]:
    return scenario_control_problems(repo, load_scenarios(repo)["alpha"])


def test_manifest_without_controls_key_is_not_checked(repo):
    assert problems_for_alpha(repo) == []


def test_manifest_controls_list_matching_files_is_valid(repo):
    add_controls_key(repo, ["ctl_alpha"])
    assert problems_for_alpha(repo) == []


def test_manifest_lists_unknown_control(repo):
    add_controls_key(repo, ["ctl_alpha", "ctl_missing"])
    assert problems_for_alpha(repo) == ["controls: 'ctl_missing' has no file under controls/"]


def test_manifest_lists_control_of_another_agent(repo):
    add_controls_key(repo, ["ctl_alpha", "ctl_plain"])
    assert problems_for_alpha(repo) == [
        "controls: 'ctl_plain' binds no agent or tool of this scenario"
    ]


def test_manifest_forgets_a_control_that_binds_its_agent(repo):
    add_controls_key(repo, [])
    problems = problems_for_alpha(repo)
    assert "'ctl_alpha' binds this scenario's agent but is not listed" in problems[0]


def test_manifest_controls_must_be_a_list(repo):
    manifest = repo / "scenarios" / "alpha" / "scenario.yaml"
    manifest.write_text(manifest.read_text(encoding="utf-8") + "controls: nope\n", encoding="utf-8")
    assert problems_for_alpha(repo) == ["controls: must be a list of control names"]


# ---------------------------------------------------------------------------
# deploy
# ---------------------------------------------------------------------------


def test_deploy_imports_controls_after_the_agents(repo, fake):
    deploy.run_deploy(targets_of(repo, "alpha"), CFG, repo, dry_run=False)
    cmds = fake.commands()
    assert [c.split(" ")[0:2] for c in cmds] == [
        ["tools", "import"],
        ["knowledge-bases", "import"],
        ["agents", "import"],
        ["agents", "deploy"],
        ["controls", "import"],
    ]
    assert cmds[-1].endswith("ctl_alpha.yaml")


def test_deploy_only_imports_controls_of_the_deployed_targets(repo, fake):
    deploy.run_deploy(targets_of(repo, "plain_agent"), CFG, repo, dry_run=False)
    imports = [c for c in fake.commands() if c.startswith("controls import")]
    assert len(imports) == 1
    assert "ctl_plain.yaml" in imports[0]


def test_deploy_without_matching_control_adds_nothing(repo, fake):
    deploy.run_deploy(targets_of(repo, "hello_world"), CFG, repo, dry_run=False)
    assert not any(c.startswith("controls") for c in fake.commands())
    assert not any(c[:2] == ["controls", "list"] for c in fake.calls)


def test_no_controls_flag_skips_import_and_listing(repo, fake):
    deploy.run_deploy(targets_of(repo, "alpha"), CFG, repo, dry_run=False, with_controls=False)
    assert not any(c[0] == "controls" for c in fake.calls)


def test_existing_control_is_removed_before_it_is_imported(repo, fake):
    fake.controls = ["ctl_alpha"]
    deploy.run_deploy(targets_of(repo, "alpha"), CFG, repo, dry_run=False)
    tail = fake.commands()[-2:]
    assert tail[0] == "controls remove --name ctl_alpha"
    assert tail[1].startswith("controls import -f ")


def test_deploy_dry_run_lists_controls_and_runs_nothing(repo, fake, capsys):
    assert deploy.run_deploy(targets_of(repo, "alpha"), None, repo, dry_run=True) == 0
    assert fake.calls == []
    assert "Control ctl_alpha: orchestrate controls import -f controls" in capsys.readouterr().out


def test_deploy_names_the_control_that_failed(repo, fake):
    fake.fail_on = ["controls import"]
    with pytest.raises(AdkError, match="Control ctl_alpha failed"):
        deploy.run_deploy(targets_of(repo, "alpha"), CFG, repo, dry_run=False)


def test_deploy_explains_missing_controls_feature(repo, fake):
    fake.controls_unavailable = True
    with pytest.raises(AdkError, match="--no-controls"):
        deploy.run_deploy(targets_of(repo, "alpha"), CFG, repo, dry_run=False)
    assert not any(c.startswith("agents") for c in fake.commands())


def test_no_controls_deploy_works_without_the_controls_feature(repo, fake):
    fake.controls_unavailable = True
    deploy.run_deploy(targets_of(repo, "alpha"), CFG, repo, dry_run=False, with_controls=False)
    assert any(c.startswith("agents import") for c in fake.commands())


# ---------------------------------------------------------------------------
# undeploy
# ---------------------------------------------------------------------------


def test_undeploy_removes_controls_before_the_agent(repo, fake):
    fake.existing = exists(agents=["agent_alpha"], tools=["do_it"], kbs=["kb_alpha"])
    fake.controls = ["ctl_alpha"]
    deploy.run_undeploy(targets_of(repo, "alpha"), CFG, repo, False, assume_yes=True)
    assert fake.commands() == [
        "controls remove --name ctl_alpha",
        "agents remove --name agent_alpha --kind native",
        "tools remove --name do_it",
        "knowledge-bases remove --name kb_alpha",
    ]


def test_undeploy_skips_absent_controls(repo, fake):
    fake.existing = exists(agents=["agent_alpha"])
    fake.controls = []
    deploy.run_undeploy(targets_of(repo, "alpha"), CFG, repo, False, assume_yes=True)
    assert fake.commands() == ["agents remove --name agent_alpha --kind native"]


def test_undeploy_removes_controls_even_if_the_agent_is_gone(repo, fake):
    fake.controls = ["ctl_plain"]
    deploy.run_undeploy(targets_of(repo, "plain_agent"), CFG, repo, False, assume_yes=True)
    assert fake.commands() == ["controls remove --name ctl_plain"]


def test_undeploy_dry_run_lists_controls_first(repo, fake, capsys):
    assert deploy.run_undeploy(targets_of(repo, "alpha"), None, repo, True, False) == 0
    out = capsys.readouterr().out
    assert fake.calls == []
    assert out.index("controls remove --name ctl_alpha") < out.index("agents remove")


def test_undeploy_without_controls_feature_still_removes_the_rest(repo, fake):
    fake.existing = exists(agents=["agent_alpha"])
    fake.controls_unavailable = True
    deploy.run_undeploy(targets_of(repo, "alpha"), CFG, repo, False, assume_yes=True)
    assert fake.commands() == ["agents remove --name agent_alpha --kind native"]


# ---------------------------------------------------------------------------
# status
# ---------------------------------------------------------------------------


def alpha_deployed():
    return exists(agents=["agent_alpha"], tools=["do_it"], kbs=["kb_alpha"])


def test_status_deployed_with_control(repo, fake, capsys):
    fake.existing = alpha_deployed()
    fake.controls = ["ctl_alpha"]
    deploy.run_status(targets_of(repo, "alpha"), CFG, repo)
    out = capsys.readouterr().out
    assert "deployed" in out
    assert "controls 1/1" in out


def test_status_partial_when_control_is_missing(repo, fake, capsys):
    fake.existing = alpha_deployed()
    deploy.run_status(targets_of(repo, "alpha"), CFG, repo)
    out = capsys.readouterr().out
    assert "partial" in out
    assert "missing: control ctl_alpha" in out


def test_status_without_root_ignores_controls(repo, fake, capsys):
    fake.existing = alpha_deployed()
    deploy.run_status(targets_of(repo, "alpha"), CFG)
    assert "deployed" in capsys.readouterr().out
    assert not any(c[:2] == ["controls", "list"] for c in fake.calls)


def test_status_without_controls_feature_still_reports(repo, fake, capsys):
    fake.existing = alpha_deployed()
    fake.controls_unavailable = True
    deploy.run_status(targets_of(repo, "alpha"), CFG, repo)
    assert "deployed" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# helpers and CLI
# ---------------------------------------------------------------------------


def test_control_names_reads_json_after_log_noise(fake):
    fake.controls = ["a", "b"]
    assert deploy.control_names() == frozenset({"a", "b"})


def test_control_names_empty_list(fake):
    assert deploy.control_names() == frozenset()


def test_deploy_parser_has_no_controls_flag():
    args = cli.build_parser().parse_args(["deploy", "alpha", "--no-controls"])
    assert args.no_controls is True
    assert cli.build_parser().parse_args(["deploy", "alpha"]).no_controls is False
