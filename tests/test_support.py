import fnmatch
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location(
    "generate_opencode", ROOT / "scripts/generate-opencode.py"
)
GENERATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GENERATOR)
SOURCES = sorted((ROOT / "agents").glob("*.md"))
STAFF = [path.stem for path in SOURCES if path.stem != "chief-of-staff"]


def metadata(text):
    header = text.split("\n---\n", 1)[0].removeprefix("---\n")
    return {
        key: json.loads(value)
        for key, value in (line.split(": ", 1) for line in header.splitlines())
    }


def effect(rules, action, resource):
    result = "allow"
    for rule in rules:
        if fnmatch.fnmatchcase(action, rule["action"]) and fnmatch.fnmatchcase(
            resource, rule["resource"]
        ):
            result = rule["effect"]
    return result


OPENCODE_STUB = f"""#!{sys.executable}
import json, os, pathlib, sys

args = sys.argv[1:]
log_path = pathlib.Path(os.environ["OPENCODE_STUB_LOG"])
if args[:2] == ["service", "status"]:
    sys.exit(0)
if args[:1] == ["reload"]:
    sys.exit(0)
if args and args[0] == "api":
    entry = {{"api": args[1:]}}
    with log_path.open("a") as handle:
        handle.write(json.dumps(entry) + "\\n")
    rest = args[1:]
    if rest[:1] == ["--server"]:
        rest = rest[2:]
    elif rest[:1] == ["--standalone"]:
        rest = rest[1:]
    op = rest[0]
    data = None
    if "--data" in rest:
        data = json.loads(rest[rest.index("--data") + 1])
    if op == "session.create":
        existing = json.loads(os.environ.get("OPENCODE_STUB_EXISTING", "{{}}"))
        if data and data.get("id") in existing:
            print(json.dumps({{"data": existing[data["id"]]}}))
        else:
            info = {{
                "id": (data or {{}}).get("id") or "ses_created_1",
                "agent": (data or {{}}).get("agent") or "build",
                "location": (data or {{}}).get("location") or {{"directory": os.getcwd()}},
            }}
            if data and "model" in data:
                info["model"] = data["model"]
            print(json.dumps({{"data": info}}))
    elif op == "session.list":
        sessions = json.loads(os.environ.get("OPENCODE_STUB_SESSIONS", "[]"))
        params = dict(arg.split("=", 1) for arg in rest if "=" in arg)
        start = int(params.get("cursor", 0))
        end = start + int(params.get("limit", 50))
        cursor = {{"next": str(end) if end < len(sessions) else None}}
        print(json.dumps({{"data": sessions[start:end], "cursor": cursor}}))
    elif op in ("session.switchAgent", "session.switchModel"):
        pass
    else:
        sys.stderr.write(f"unexpected api op: {{op}}\\n")
        sys.exit(1)
    sys.exit(0)

print(json.dumps({{
    "program": os.path.basename(sys.argv[0]),
    "args": args,
    "cwd": os.getcwd(),
    "config_content": os.environ.get("OPENCODE_CONFIG_CONTENT"),
}}))
"""


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(
            os.environ,
            {"COS_OPENCODE_OPUS_MODEL": "", "COS_OPENCODE_SONNET_MODEL": ""},
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def convert(self, name):
        return metadata(GENERATOR.convert(ROOT / "agents" / f"{name}.md", STAFF))

    def test_all_roles_keep_the_shared_body_and_use_v2_fields(self):
        for path in SOURCES:
            with self.subTest(agent=path.stem):
                rendered = GENERATOR.convert(path, STAFF)
                source_metadata, body = GENERATOR.read_agent(path)
                self.assertIn(body, rendered)
                result = metadata(rendered)
                self.assertEqual(set(result), {"description", "mode", "permissions"})
                self.assertEqual(
                    result["mode"],
                    "primary" if path.stem == "chief-of-staff" else "subagent",
                )
                self.assertEqual(source_metadata["name"], path.stem)

    def test_only_the_chief_can_start_staff(self):
        chief = self.convert("chief-of-staff")["permissions"]
        for name in STAFF:
            self.assertEqual(effect(chief, "subagent", name), "allow")
            rules = self.convert(name)["permissions"]
            self.assertEqual(effect(rules, "subagent", "engineer"), "deny")
            self.assertEqual(effect(rules, "question", "*"), "deny")
        self.assertEqual(effect(chief, "subagent", "general"), "deny")

    def test_staff_document_paths(self):
        for name, paths in GENERATOR.STAFF_PATHS.items():
            rules = self.convert(name)["permissions"]
            with self.subTest(agent=name):
                for path in paths:
                    resource = path.replace("*", "001-test.md")
                    self.assertEqual(effect(rules, "edit", resource), "allow")
                    self.assertEqual(
                        effect(rules, "edit", f"/project/{resource}"), "allow"
                    )
                self.assertEqual(effect(rules, "edit", "src/main.py"), "deny")
                self.assertEqual(effect(rules, "shell", "python3 tool.py"), "allow")

    def test_qa_cannot_edit_and_can_run_shell_checks(self):
        rules = self.convert("qa")["permissions"]
        self.assertEqual(effect(rules, "edit", "src/main.py"), "deny")
        self.assertEqual(effect(rules, "edit", ".staff/status.md"), "deny")
        self.assertEqual(effect(rules, "shell", "python3 tool.py"), "allow")

    def test_engineer_cannot_edit_staff_files(self):
        rules = self.convert("engineer")["permissions"]
        self.assertEqual(effect(rules, "edit", ".staff/status.md"), "deny")
        self.assertEqual(effect(rules, "edit", "/project/.staff/status.md"), "deny")
        self.assertEqual(effect(rules, "edit", "src/main.py"), "allow")

    def test_tool_restrictions_preserve_global_rules_for_allowed_tools(self):
        rules = self.convert("product-manager")["permissions"]
        self.assertEqual(effect(rules, "websearch", "a query"), "deny")
        inherited = [{"action": "read", "resource": "secret", "effect": "deny"}]
        self.assertEqual(effect(inherited + rules, "read", "secret"), "deny")

    def test_optional_model_mapping(self):
        with patch.dict(os.environ, {"COS_OPENCODE_SONNET_MODEL": "provider/model#high"}):
            self.assertEqual(self.convert("engineer")["model"], "provider/model#high")
            self.assertNotIn("model", self.convert("cto"))
        with patch.dict(os.environ, {"COS_OPENCODE_OPUS_MODEL": "opus"}):
            with self.assertRaises(ValueError):
                self.convert("cto")

    def test_background_runtime_instructions(self):
        rendered = GENERATOR.convert(ROOT / "agents/chief-of-staff.md", STAFF)
        self.assertIn("Wait for their reports", rendered)
        self.assertIn("Do not poll", rendered)
        self.assertIn("Leave the tool's model field unset", rendered)


class InstallAndLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="agents-test-")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.repo = self.base / "repo with spaces"
        shutil.copytree(
            ROOT,
            self.repo,
            ignore=shutil.ignore_patterns(".git", ".generated", "__pycache__"),
        )
        self.home = self.base / "home"
        self.config = self.base / "config home"
        self.stub_bin = self.base / "bin"
        self.stub_bin.mkdir()
        self.api_log = self.base / "api.log"
        self.env = os.environ.copy()
        for key in list(self.env):
            if key.startswith("COS_") or key.startswith("OPENCODE_"):
                del self.env[key]
        self.env.update(
            HOME=str(self.home),
            XDG_CONFIG_HOME=str(self.config),
            PATH=f"{self.stub_bin}:{self.env['PATH']}",
            OPENCODE_STUB_LOG=str(self.api_log),
        )
        claude_stub = self.stub_bin / "claude"
        claude_stub.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys\n"
            "print(json.dumps({'program': os.path.basename(sys.argv[0]), "
            "'args': sys.argv[1:], 'cwd': os.getcwd()}))\n"
        )
        claude_stub.chmod(0o755)
        opencode_stub = self.stub_bin / "opencode"
        opencode_stub.write_text(OPENCODE_STUB)
        opencode_stub.chmod(0o755)
        (self.repo / "bin/cos-opencode").chmod(0o755)

    def clear_api_log(self):
        if self.api_log.exists():
            self.api_log.unlink()

    def api_calls(self):
        if not self.api_log.exists():
            return []
        return [json.loads(line)["api"] for line in self.api_log.read_text().splitlines()]

    def run_command(self, *args, check=True, env=None):
        return subprocess.run(
            args,
            cwd=self.base,
            env=env or self.env,
            text=True,
            capture_output=True,
            check=check,
        )

    def install(self, *args):
        return self.run_command("bash", str(self.repo / "install.sh"), *args)

    def launch(self, name, *args, env=None):
        self.clear_api_log()
        result = json.loads(
            self.run_command(str(self.repo / "bin" / name), *args, env=env).stdout
        )
        self.assertEqual(result["cwd"], str(self.base))
        return result

    def test_default_install_supports_both_and_is_repeatable(self):
        self.install()
        for source in SOURCES:
            self.assertEqual(
                (self.home / ".claude/agents" / source.name).resolve(),
                self.repo / "agents" / source.name,
            )
            target = self.config / "opencode/agents" / source.name
            self.assertTrue(target.is_symlink())
            self.assertEqual(
                target.resolve(), self.repo / ".generated/opencode/agents" / source.name
            )
        self.assertTrue((self.home / ".local/bin/cos").is_symlink())
        self.assertTrue((self.home / ".local/bin/cos-opencode").is_symlink())
        generated = self.repo / ".generated/opencode/agents/engineer.md"
        modified = generated.stat().st_mtime_ns
        self.install()
        self.assertEqual(generated.stat().st_mtime_ns, modified)
        self.clear_api_log()
        output = json.loads(
            self.run_command(str(self.home / ".local/bin/cos-opencode"), "--help").stdout
        )
        self.assertEqual(output["args"], ["--help"])
        self.assertEqual(self.api_calls(), [])
        output = json.loads(
            self.run_command(
                str(self.home / ".local/bin/cos-opencode"), "--auto", "continue where you left off"
            ).stdout
        )
        self.assertEqual(
            output["args"],
            ["--auto", "--session", "ses_created_1", "--prompt", "continue where you left off"],
        )

    def test_install_preserves_conflicting_files_directories_and_links(self):
        agents = self.config / "opencode/agents"
        agents.mkdir(parents=True)
        (agents / "engineer.md").write_text("Custom agent\n")
        (agents / "qa.md").mkdir()
        (agents / "cto.md").symlink_to(self.base / "missing-custom-agent")
        result = self.install("opencode")
        self.assertIn("skip:", result.stdout)
        self.assertEqual((agents / "engineer.md").read_text(), "Custom agent\n")
        self.assertTrue((agents / "qa.md").is_dir())
        self.assertEqual((agents / "cto.md").readlink(), self.base / "missing-custom-agent")

    def test_claude_only_install(self):
        self.install("claude")
        self.assertTrue((self.home / ".claude/agents/engineer.md").is_symlink())
        self.assertFalse((self.config / "opencode").exists())
        self.assertFalse((self.repo / ".generated").exists())

    def test_opencode_only_install_uses_default_config_path(self):
        del self.env["XDG_CONFIG_HOME"]
        self.install("opencode")
        self.assertTrue((self.home / ".config/opencode/agents/engineer.md").is_symlink())
        self.assertFalse((self.home / ".claude").exists())

    def test_installer_rejects_invalid_arguments(self):
        for args in (("unknown",), ("claude", "extra")):
            result = self.run_command("bash", str(self.repo / "install.sh"), *args, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.home.exists())

    def test_claude_keeps_native_arguments(self):
        result = self.launch("cos", "-p", "A request with spaces", "--continue")
        self.assertEqual(result["program"], "claude")
        self.assertEqual(
            result["args"], ["--agent", "chief-of-staff", "-p", "A request with spaces", "--continue"]
        )

    def test_staff_status_reads_only_work_rows_without_starting_a_backend(self):
        self.install()
        cos = self.home / ".local/bin/cos"
        status = self.base / ".staff/status.md"
        self.assertIn("Next work ID: 001", self.run_command(cos, "--staff-status").stdout)
        self.assertFalse(status.parent.exists())
        status.parent.mkdir()
        original = (
            "# Status\n## Active\n"
            "- 002-search | feature | step: build\n"
            "  - 999-example | nested report\n"
            "- 007-queue | fix | step: test\n"
            "- A note about 800-other\n"
            "## Closed\n"
            "- 002-search | feature | done\n"
            "- 099-player | feature | done\n"
        )
        status.write_text(original)
        summary = self.run_command(cos, "--staff-status").stdout
        self.assertIn("Next work ID: 100", summary)
        self.assertIn("007-queue | fix | step: test", summary)
        self.assertIn("also Closed at line 8", summary)
        self.assertNotIn("nested report", summary)
        self.assertNotIn("099-player", summary)
        focused = self.run_command(
            self.home / ".local/bin/cos-opencode", "--staff-status", "002"
        ).stdout
        self.assertIn("002-search | feature | step: build", focused)
        self.assertIn("002-search | feature | done", focused)
        self.assertNotIn("007-queue", focused)
        self.assertEqual(status.read_text(), original)
        self.assertEqual(self.api_calls(), [])

    def test_staff_status_bounds_large_histories_and_can_find_an_omitted_item(self):
        status = self.base / ".staff/status.md"
        status.parent.mkdir()
        status.write_text(
            "## Active\n"
            + "".join(f"- {n:03d}-feature | {'long text ' * 500} | step: review\n" for n in range(1, 61))
            + "## Closed\n- 1024-archive | done\n"
        )
        cos = self.repo / "bin/cos"
        summary = self.run_command(cos, "--staff-status").stdout
        self.assertLess(len(summary), 12000)
        self.assertIn("Next work ID: 1025", summary)
        self.assertIn("step: review", summary)
        self.assertIn("more rows", summary)
        self.assertNotIn("060-feature", summary)
        focused = self.run_command(cos, "--staff-status", "060-feature").stdout
        self.assertIn("060-feature | long text", focused)
        self.assertNotIn("059-feature", focused)

    def test_opencode_full_tui_default_and_auto(self):
        result = self.launch("cos-opencode")
        self.assertEqual(result["program"], "opencode")
        self.assertEqual(result["args"], ["--session", "ses_created_1"])
        calls = self.api_calls()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "session.create")
        self.assertEqual(
            json.loads(calls[0][2]),
            {"agent": "chief-of-staff", "location": {"directory": str(self.base)}},
        )

        result = self.launch("cos-opencode", "--auto", "continue where you left off")
        self.assertEqual(
            result["args"],
            ["--auto", "--session", "ses_created_1", "--prompt", "continue where you left off"],
        )

        for flag in ("--prompt", "-p"):
            result = self.launch("cos-opencode", "tui", flag, "A request", "--auto")
            self.assertEqual(
                result["args"],
                ["--auto", "--session", "ses_created_1", "--prompt", "A request"],
            )

    def test_opencode_full_tui_continue_finds_chief_session(self):
        env = self.env.copy()
        env["OPENCODE_STUB_SESSIONS"] = json.dumps(
            [
                {"id": "ses_build", "agent": "build"},
                {"id": "ses_chief", "agent": "chief-of-staff"},
            ]
        )
        result = self.launch("cos-opencode", "-c", "--auto", "continue", env=env)
        self.assertEqual(
            result["args"],
            ["--auto", "--session", "ses_chief", "--prompt", "continue"],
        )
        self.assertEqual(self.api_calls()[0][0], "session.list")

        env["OPENCODE_STUB_SESSIONS"] = json.dumps([{"id": "ses_build", "agent": "build"}])
        result = self.launch("cos-opencode", "--continue", env=env)
        self.assertEqual(result["args"], ["--session", "ses_created_1"])
        self.assertEqual([call[0] for call in self.api_calls()], ["session.list", "session.create"])

    def test_opencode_continue_finds_older_chief_and_reuses_its_model(self):
        env = self.env.copy()
        model = {"providerID": "provider", "id": "model", "variant": "high"}
        sessions = [{"id": f"ses_{i}", "agent": "build"} for i in range(100)]
        sessions.append({"id": "ses_chief", "agent": "chief-of-staff", "model": model})
        env["OPENCODE_STUB_SESSIONS"] = json.dumps(sessions)
        server = "http://127.0.0.1:4096"
        result = self.launch(
            "cos-opencode", "--server", server, "-c", "-m", "provider/model#high", env=env
        )
        self.assertEqual(result["args"], ["--server", server, "--session", "ses_chief"])
        first, second = self.api_calls()
        self.assertIn(f"directory={self.base}", first)
        self.assertEqual(second[:3], ["--server", server, "session.list"])
        self.assertIn("cursor=100", second)

    def test_opencode_standalone_continue_skips_unrelated_sessions(self):
        env = self.env.copy()
        env["OPENCODE_STUB_SESSIONS"] = json.dumps([
            {"id": "ses_build", "agent": "build"},
            {"id": "ses_chief", "agent": "chief-of-staff"},
        ])
        result = self.launch("cos-opencode", "--standalone", "--continue", env=env)
        self.assertEqual(result["args"], ["--standalone", "--session", "ses_chief"])
        self.assertEqual(self.api_calls()[0][:2], ["--standalone", "session.list"])

    def test_opencode_full_tui_session_model_server_and_directory(self):
        project_dir = self.base / "other project"
        project_dir.mkdir()
        env = self.env.copy()
        env["OPENCODE_STUB_EXISTING"] = json.dumps(
            {"ses_old": {"id": "ses_old", "agent": "build"}}
        )
        result = self.launch(
            "cos-opencode",
            "--server",
            "http://127.0.0.1:4096",
            "--session",
            "ses_old",
            "--model",
            "openrouter/google/gemini-4-neon#xhigh",
            str(project_dir),
            "check status",
            env=env,
        )
        self.assertEqual(
            result["args"],
            [
                "--server",
                "http://127.0.0.1:4096",
                "--session",
                "ses_old",
                "--prompt",
                "check status",
                str(project_dir),
            ],
        )
        calls = self.api_calls()
        self.assertEqual(
            [call[2] for call in calls],
            ["session.create", "session.switchAgent", "session.switchModel"],
        )
        self.assertEqual(calls[0][:2], ["--server", "http://127.0.0.1:4096"])
        self.assertEqual(
            json.loads(calls[0][4]),
            {
                "agent": "chief-of-staff",
                "location": {"directory": str(project_dir)},
                "model": {
                    "providerID": "openrouter",
                    "id": "google/gemini-4-neon",
                    "variant": "xhigh",
                },
                "id": "ses_old",
            },
        )

    def test_opencode_standalone_and_disabled_service_use_inline_config(self):
        env = self.env.copy()
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps({"update": "disable"})
        result = self.launch(
            "cos-opencode",
            "--standalone",
            "--auto",
            "--model",
            "openrouter/google/gemini-4-neon#xhigh",
            "fix bug",
            env=env,
        )
        self.assertEqual(self.api_calls(), [])
        self.assertEqual(
            result["args"],
            ["--standalone", "--auto", "--prompt", "fix bug"],
        )
        self.assertEqual(
            json.loads(result["config_content"]),
            {
                "update": "disable",
                "default_agent": "chief-of-staff",
                "model": "openrouter/google/gemini-4-neon",
            },
        )

        service_dir = self.config / "opencode"
        service_dir.mkdir(parents=True, exist_ok=True)
        (service_dir / "service.json").write_text(json.dumps({"disabled": True}))
        result = self.launch("cos-opencode", "--auto", "fix bug")
        self.assertEqual(self.api_calls(), [])
        self.assertEqual(result["args"], ["--auto", "--prompt", "fix bug"])
        self.assertEqual(
            json.loads(result["config_content"]),
            {"default_agent": "chief-of-staff"},
        )

    def test_opencode_mini_and_run_modes(self):
        result = self.launch("cos-opencode", "mini", "A request")
        self.assertEqual(
            result["args"], ["mini", "--agent", "chief-of-staff", "--prompt", "A request"]
        )
        result = self.launch("cos-opencode", "mini", "--continue")
        self.assertEqual(result["args"], ["mini", "--agent", "chief-of-staff", "--continue"])
        for mode in ("run", "-p", "--print"):
            result = self.launch("cos-opencode", mode, "--auto", "A request", "--format", "json")
            self.assertEqual(
                result["args"],
                ["run", "--agent", "chief-of-staff", "--auto", "A request", "--format", "json"],
            )

    def test_backend_selection_and_override(self):
        self.env["COS_BACKEND"] = "opencode"
        self.assertEqual(self.launch("cos")["program"], "opencode")
        self.assertEqual(self.launch("cos", "--backend", "claude")["program"], "claude")
        self.assertEqual(self.launch("cos-opencode")["program"], "opencode")
        for args in (("--backend",), ("--backend", "unknown")):
            result = self.run_command(str(self.repo / "bin/cos"), *args, check=False)
            self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
