#!/usr/bin/env python3
"""Show the active rows or one work ID from .staff/status.md."""

import argparse
import re
from pathlib import Path


STATUS = Path(".staff/status.md")
MAX_ROWS = 32
MAX_CHARS = 320
ROW = re.compile(r"^- ((?:(\d{3,})-)?[^\s|]+)\s*\|")


def preview(work_id, text):
    if len(text) > MAX_CHARS and " | step: " in text:
        text = f"{work_id} | step: {text.split(' | step: ', 1)[1]}"
    if len(text) > MAX_CHARS:
        return text[: MAX_CHARS - 3] + "..."
    return text


def show_status(lines, focus):
    section = ""
    highest = 0
    rows = []
    closed = {}
    notes = []
    omitted = 0
    for number, line in enumerate(lines, 1):
        if line.startswith("## "):
            section = line[3:].strip()
        if section not in ("Active", "Closed") or not line.startswith("- "):
            continue
        match = ROW.match(line)
        if not match:
            if section == "Active" and not focus:
                notes.append(str(number))
            continue
        work_id, prefix = match.groups()
        if prefix:
            highest = max(highest, int(prefix))
        if section == "Closed":
            closed[work_id] = number
        if focus:
            if focus not in (work_id, prefix):
                continue
        elif section != "Active":
            continue
        if len(rows) == MAX_ROWS:
            omitted += 1
            continue
        rows.append((number, section, work_id, line[2:].strip()))

    print(f"{STATUS} | Next work ID: {highest + 1:03d}")
    for number, section, work_id, text in rows:
        if section == "Active" and work_id in closed:
            section += f", also Closed at line {closed[work_id]}"
            if not focus:
                text = work_id
        if not focus:
            text = preview(work_id, text)
        print(f"{number} [{section}] {text}")
    if notes:
        suffix = ", ..." if len(notes) > MAX_ROWS else ""
        print(f"Other notes under Active at lines {', '.join(notes[:MAX_ROWS])}{suffix}")
    if omitted:
        print(f"{omitted} more rows. Use cos --staff-status <work-id> or search {STATUS}.")
    if not rows:
        print("No matching rows." if focus else "No active rows.")


def main():
    parser = argparse.ArgumentParser(prog="cos --staff-status", description=__doc__)
    parser.add_argument("work_id", nargs="?", help="Work ID or number, such as 004")
    args = parser.parse_args()
    try:
        with STATUS.open(encoding="utf-8") as lines:
            show_status(lines, args.work_id)
    except FileNotFoundError:
        print(f"No {STATUS}. Next work ID: 001")


if __name__ == "__main__":
    main()
