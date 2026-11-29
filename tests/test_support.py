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
                self.assertEqual(effect(rules, "shell", "python3 tool.py"), "ask")

    def test_qa_cannot_edit_and_needs_shell_approval(self):
        rules = self.convert("qa")["permissions"]
        self.assertEqual(effect(rules, "edit", "src/main.py"), "deny")
        self.assertEqual(effect(rules, "edit", ".staff/status.md"), "deny")
        self.assertEqual(effect(rules, "shell", "python3 tool.py"), "ask")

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
        self.env = os.environ.copy()
        for key in list(self.env):
            if key.startswith("COS_"):
                del self.env[key]
        self.env.update(
            HOME=str(self.home),
            XDG_CONFIG_HOME=str(self.config),
            PATH=f"{self.stub_bin}:{self.env['PATH']}",
        )
        for name in ("claude", "opencode"):
            stub = self.stub_bin / name
            stub.write_text(
                f"#!{sys.executable}\n"
                "import json, os, sys\n"
                "print(json.dumps({'program': os.path.basename(sys.argv[0]), "
                "'args': sys.argv[1:], 'cwd': os.getcwd()}))\n"
            )
            stub.chmod(0o755)
        (self.repo / "bin/cos-opencode").chmod(0o755)

    def run_command(self, *args, check=True):
        return subprocess.run(
            args, cwd=self.base, env=self.env, text=True, capture_output=True, check=check
        )

    def install(self, *args):
        return self.run_command("bash", str(self.repo / "install.sh"), *args)

    def launch(self, name, *args):
        result = json.loads(self.run_command(str(self.repo / "bin" / name), *args).stdout)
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
        self.run_command(str(self.home / ".local/bin/cos-opencode"), "--help")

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

    def test_opencode_launch_modes(self):
        cases = [
            ([], ["mini", "--agent", "chief-of-staff"]),
            (["A request with spaces"], ["mini", "--agent", "chief-of-staff", "--prompt", "A request with spaces"]),
            (["--continue"], ["mini", "--agent", "chief-of-staff", "--continue"]),
            (["mini", "A request"], ["mini", "--agent", "chief-of-staff", "--prompt", "A request"]),
            (["--model", "provider/model", "--prompt", "A request"], ["mini", "--agent", "chief-of-staff", "--model", "provider/model", "--prompt", "A request"]),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                result = self.launch("cos-opencode", *args)
                self.assertEqual(result["program"], "opencode")
                self.assertEqual(result["args"], expected)
        for mode in ("run", "-p", "--print"):
            result = self.launch("cos-opencode", mode, "A request", "--format", "json")
            self.assertEqual(
                result["args"], ["run", "--agent", "chief-of-staff", "A request", "--format", "json"]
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
