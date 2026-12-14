#!/usr/bin/env python3
"""Launch OpenCode with the chief-of-staff agent."""

import json
import os
from pathlib import Path
import subprocess
import sys


AGENT_ID = "chief-of-staff"
PASSTHROUGH_FLAGS = {"-h", "--help", "-v", "--version", "--completions", "--wizard"}
VALUE_FLAGS = {"--server", "--session", "-s", "--prompt", "-p", "--model", "-m", "--log-level"}


def parse_model_ref(value):
    if not value or any(character.isspace() for character in value):
        raise ValueError("Use provider/model or provider/model#variant for --model.")
    base, has_variant, variant = value.partition("#")
    provider_id, has_slash, model_id = base.partition("/")
    if not has_slash or not provider_id or not model_id:
        raise ValueError("Use provider/model or provider/model#variant for --model.")
    result = {"providerID": provider_id, "id": model_id}
    if has_variant:
        if not variant:
            raise ValueError("Use provider/model#variant with a non-empty variant.")
        result["variant"] = variant
    return result


def service_disabled():
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    service_file = config_home / "opencode" / "service.json"
    if not service_file.is_file():
        return False
    try:
        data = json.loads(service_file.read_text())
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(data, dict) and data.get("disabled") is True


def looks_like_directory(value, has_prompt):
    expanded = os.path.expanduser(value)
    if not os.path.isdir(expanded):
        return False
    return has_prompt or value in (".", "..") or "/" in value


def run_api(api_args, payload=None):
    command = ["opencode", "api", *api_args]
    if payload is not None:
        command.extend(["--data", json.dumps(payload)])
    completed = subprocess.run(command, text=True, capture_output=True)
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError(detail or "opencode api failed.")
    if not completed.stdout.strip():
        return None
    return json.loads(completed.stdout)


def find_chief_session(directory, api_flags):
    command = [*api_flags, "session.list", "--param", "limit=100"]
    filters = [
        "--param", f"directory={directory}",
        "--param", "parentID=null",
        "--param", "archived=false",
    ]
    while True:
        response = run_api([*command, *filters]) or {}
        sessions = response.get("data") or []
        for session in sessions:
            if session.get("agent") == AGENT_ID and session.get("id"):
                return session
        cursor = (response.get("cursor") or {}).get("next")
        if not sessions or not cursor:
            return None
        # The cursor carries the original filters and sort order.
        filters = ["--param", f"cursor={cursor}"]


def resolve_chief_session(directory, api_flags, model, session_id, continue_last):
    info = find_chief_session(directory, api_flags) if continue_last and not session_id else None
    if info is None:
        payload = {"agent": AGENT_ID, "location": {"directory": directory}}
        if model is not None:
            payload["model"] = model
        if session_id is not None:
            payload["id"] = session_id
        response = run_api([*api_flags, "session.create"], payload)
        info = (response or {}).get("data") or {}
    resolved_id = info.get("id")
    if not resolved_id:
        raise RuntimeError("opencode api session.create returned no session ID.")
    if info.get("agent") != AGENT_ID:
        run_api(
            [*api_flags, "session.switchAgent", "--param", f"sessionID={resolved_id}"],
            {"agent": AGENT_ID},
        )
    if model is not None and info.get("model") != model:
        run_api(
            [*api_flags, "session.switchModel", "--param", f"sessionID={resolved_id}"],
            {"model": model},
        )
    return resolved_id


def merge_config_content(model_ref):
    existing = os.environ.get("OPENCODE_CONFIG_CONTENT", "").strip()
    config = {}
    if existing:
        try:
            parsed = json.loads(existing)
        except json.JSONDecodeError as error:
            raise ValueError("OPENCODE_CONFIG_CONTENT must be valid JSON.") from error
        if not isinstance(parsed, dict):
            raise ValueError("OPENCODE_CONFIG_CONTENT must be a JSON object.")
        config = parsed
    config["default_agent"] = AGENT_ID
    if model_ref:
        config["model"] = model_ref.partition("#")[0]
    return json.dumps(config)


def launch_mini(args):
    if args and not args[0].startswith("-"):
        prompt = args[0]
        rest = args[1:]
        os.execvp("opencode", ["opencode", "mini", "--agent", AGENT_ID, "--prompt", prompt, *rest])
    os.execvp("opencode", ["opencode", "mini", "--agent", AGENT_ID, *args])


def parse_tui_args(args):
    forwarded = []
    server = None
    session_id = None
    prompt = None
    explicit_prompt = False
    model_ref = None
    continue_last = False
    standalone = False
    directory = None
    prompt_parts = []
    index = 0

    while index < len(args):
        arg = args[index]
        if arg == "--":
            for rest in args[index + 1 :]:
                if directory is None and looks_like_directory(rest, explicit_prompt):
                    directory = rest
                else:
                    prompt_parts.append(rest)
            break

        if arg in PASSTHROUGH_FLAGS or arg.startswith("--completions="):
            return {"passthrough": True}

        matched_flag = None
        inline_value = None
        if arg in VALUE_FLAGS:
            matched_flag = arg
            if index + 1 >= len(args):
                raise ValueError(f"Missing value for {arg}.")
            inline_value = args[index + 1]
            index += 2
        else:
            for flag in VALUE_FLAGS:
                prefix = f"{flag}="
                if arg.startswith(prefix):
                    matched_flag = flag
                    inline_value = arg[len(prefix) :]
                    index += 1
                    break

        if matched_flag is not None:
            if matched_flag == "--server":
                server = inline_value
                forwarded.extend(["--server", inline_value])
            elif matched_flag in ("--session", "-s"):
                session_id = inline_value
            elif matched_flag in ("--prompt", "-p"):
                prompt = inline_value
                explicit_prompt = True
            elif matched_flag in ("--model", "-m"):
                model_ref = inline_value
            elif matched_flag == "--log-level":
                forwarded.extend(["--log-level", inline_value])
            continue

        if arg in ("--continue", "-c"):
            continue_last = True
            index += 1
            continue
        if arg == "--standalone":
            standalone = True
            forwarded.append(arg)
            index += 1
            continue
        if arg.startswith("-"):
            forwarded.append(arg)
            index += 1
            continue

        if directory is None and looks_like_directory(arg, explicit_prompt):
            directory = arg
        else:
            prompt_parts.append(arg)
        index += 1

    if prompt is None and prompt_parts:
        prompt = " ".join(prompt_parts)
    elif explicit_prompt and prompt_parts:
        if directory is None and len(prompt_parts) == 1:
            directory = prompt_parts[0]
        else:
            raise ValueError("Pass either a positional prompt or --prompt, not both.")

    return {
        "passthrough": False,
        "forwarded": forwarded,
        "server": server,
        "session_id": session_id,
        "prompt": prompt,
        "model_ref": model_ref,
        "continue_last": continue_last,
        "standalone": standalone,
        "directory": directory,
    }


def launch_tui(args):
    parsed = parse_tui_args(args)
    if parsed["passthrough"]:
        os.execvp("opencode", ["opencode", *args])

    model = parse_model_ref(parsed["model_ref"]) if parsed["model_ref"] else None
    forwarded = list(parsed["forwarded"])
    server = parsed["server"]
    session_id = parsed["session_id"]
    prompt = parsed["prompt"]
    continue_last = parsed["continue_last"]
    standalone = parsed["standalone"]
    directory = parsed["directory"]

    if standalone and server:
        raise ValueError("Use either --standalone or --server.")
    private = standalone or (not server and service_disabled())
    api_flags = ["--server", server] if server else []
    if private:
        os.environ["OPENCODE_CONFIG_CONTENT"] = merge_config_content(parsed["model_ref"])
        api_flags = ["--standalone"]

    command = ["opencode", *forwarded]
    if not private or session_id or continue_last:
        target_dir = os.path.abspath(os.path.expanduser(directory)) if directory else os.getcwd()
        resolved = resolve_chief_session(target_dir, api_flags, model, session_id, continue_last)
        command.extend(["--session", resolved])
    if prompt is not None:
        command.extend(["--prompt", prompt])
    if directory is not None:
        command.append(directory)
    os.execvp("opencode", command)


def main():
    args = sys.argv[1:]
    if args and args[0] in ("run", "-p", "--print"):
        os.execvp("opencode", ["opencode", "run", "--agent", AGENT_ID, *args[1:]])
    if args and args[0] == "mini":
        launch_mini(args[1:])
    if args and args[0] == "tui":
        args = args[1:]
    launch_tui(args)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError) as error:
        print(f"cos-opencode: {error}", file=sys.stderr)
        sys.exit(1)
