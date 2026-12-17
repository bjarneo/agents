#!/usr/bin/env python3
"""Create OpenCode agents from the shared Claude Code agent files."""

import argparse
import json
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TOOL_ACTIONS = {
    "Agent": "subagent",
    "Read": "read",
    "Grep": "grep",
    "Glob": "glob",
    "Bash": "shell",
    "Write": "edit",
    "Edit": "edit",
    "NotebookEdit": "edit",
    "Skill": "skill",
    "AskUserQuestion": "question",
    "WebSearch": "websearch",
    "WebFetch": "webfetch",
}
STAFF_PATHS = {
    "chief-of-staff": [".staff/*"],
    "product-manager": [".staff/*"],
    "cto": [".staff/plans/*", ".staff/decisions/*"],
    "researcher": [".staff/research/*"],
}
RUNTIME = """## OpenCode runtime

- Use `shell` where these instructions say Bash.
- Follow the project instructions in `AGENTS.md` or the `CLAUDE.md` fallback.
- Load skills by their exact IDs. Report a missing skill. Do not claim that it ran.
- Do not bypass a denied tool through the shell or another tool.
"""
ORCHESTRATOR = """
- Use `question` for AskUserQuestion.
- Call `subagent` once per ready task in the same turn. Each call starts a background child with a fresh context.
- Use the exact agent ID. Reuse the returned `sessionID` only for follow-ups on that task.
- Wait for their reports only when work depends on them. Do not poll.
- Leave the tool's model field unset unless the owner requests a specific model.
"""
CHILD = """
- Do not start subagents. Return questions to the chief of staff in your report.
"""


def read_agent(path):
    text = path.read_text()
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        raise ValueError(f"{path}: The agent needs frontmatter.")
    end = lines.index("---", 1)
    metadata = {}
    for line in lines[1:end]:
        key, separator, value = line.partition(":")
        if not separator or not value.strip():
            raise ValueError(f"{path}: Use one scalar value per frontmatter line.")
        if key not in {"name", "description", "tools", "disallowedTools", "model"}:
            raise ValueError(f"{path}: Unsupported frontmatter field: {key}")
        metadata[key] = value.strip()
    if metadata.get("name") != path.stem or not metadata.get("description"):
        raise ValueError(f"{path}: The agent needs a matching name and a description.")
    return metadata, "\n".join(lines[end + 1:]).strip()


def rule(action, resource, effect):
    return {"action": action, "resource": resource, "effect": effect}


def tool_actions(value):
    return {TOOL_ACTIONS[tool.strip()] for tool in value.split(",")}


def convert(path, staff):
    metadata, body = read_agent(path)
    name = metadata["name"]
    chief = name == "chief-of-staff"
    denied = {"subagent"}
    if not chief:
        denied.add("question")
    if "tools" in metadata:
        denied.update(set(TOOL_ACTIONS.values()) - tool_actions(metadata["tools"]))
    if "disallowedTools" in metadata:
        denied.update(tool_actions(metadata["disallowedTools"]))

    permissions = [rule(action, "*", "deny") for action in sorted(denied)]
    if chief:
        permissions.extend(rule("subagent", agent, "allow") for agent in staff)

    if name in STAFF_PATHS:
        permissions.append(rule("edit", "*", "deny"))
        for resource in STAFF_PATHS[name]:
            permissions.append(rule("edit", resource, "allow"))
            permissions.append(rule("edit", f"*/{resource}", "allow"))
    elif name == "engineer":
        permissions.append(rule("edit", ".staff/*", "deny"))
        permissions.append(rule("edit", "*/.staff/*", "deny"))

    description = metadata["description"].replace(
        "`claude --agent chief-of-staff`", "`cos-opencode`"
    )
    result = {
        "description": description,
        "mode": "primary" if chief else "subagent",
        "permissions": permissions,
    }
    alias = metadata.get("model", "")
    model = os.environ.get(f"COS_OPENCODE_{alias.upper()}_MODEL", "")
    if model:
        if "/" not in model or any(character.isspace() for character in model):
            raise ValueError("The OpenCode model must use provider/model format.")
        result["model"] = model

    # JSON values are valid YAML scalars and collections.
    header = "\n".join(f"{key}: {json.dumps(value)}" for key, value in result.items())
    runtime = RUNTIME + (ORCHESTRATOR if chief else CHILD)
    return f"---\n{header}\n---\n\n{body}\n\n{runtime}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".generated/opencode/agents")
    args = parser.parse_args()
    sources = sorted((ROOT / "agents").glob("*.md"))
    staff = [path.stem for path in sources if path.stem != "chief-of-staff"]
    rendered = {path.name: convert(path, staff) for path in sources}
    args.output.mkdir(parents=True, exist_ok=True)
    for name, content in rendered.items():
        destination = args.output / name
        if not destination.exists() or destination.read_text() != content:
            destination.write_text(content)


if __name__ == "__main__":
    main()
