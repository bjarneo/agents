# agents

Run a product team of Claude Code agents with 1 command. Give `cos` a request such as "make this app", "add this feature" or "fix this bug". The chief of staff plans the work, sends it to 8 staff agents and reports the result to you.

```bash
cos "Fix: the app crashes when the queue is empty"
```

## Requirements

- Claude Code with the `--agent` flag. To check, run `claude --help | grep -- --agent`.
- `bash`.
- `~/.local/bin` on your `PATH`.

Optional skills:

- `impeccable`: the designer and the marketing agents load it for UI work.
- `omarchy-app`: the CTO, the designer and the release manager load it for Omarchy desktop apps.

## Install

```bash
git clone https://github.com/bjarneo/agents.git ~/Code/agents
cd ~/Code/agents
./install.sh
```

The script links each file in `agents/` into `~/.claude/agents/`. It links `bin/cos` into `~/.local/bin/cos`. It does not overwrite a file that is not a link.

To check the install, run:

```bash
cos -p "List the agents that you can start."
```

## Usage

Start `cos` in the project folder. Give the request as an argument, or type it in the session.

```bash
cd ~/Code/my-project
cos "Add search to the playlist view"
cos "Fix: the app crashes when the queue is empty"
cos "Prepare a release"
cos "What is the status?"
```

To make a new app, start `cos` in any folder:

```bash
cos "Make a CLI app that tracks the time I spend on each project"
```

`cos` runs `claude --agent chief-of-staff`. All other `claude` flags work. To resume the last session, run `cos --continue`.

## Request flow

| Request | Flow | You approve |
|---|---|---|
| New app | Product manager, researcher, CTO and designer plan version 1. Engineer and QA build each milestone. Release manager sets up CI. | The version 1 scope, the stack and the milestones. |
| New feature | Product manager gives a verdict. CTO plans. Designer designs UI changes. Engineer builds. QA checks. | A plan that changes the architecture, adds a dependency or has more than 1 milestone. |
| Bug fix | Engineer writes a test that fails, then fixes the cause. QA confirms the fix. | Nothing. |
| Release | Release manager prepares the version, the changelog and the commands. Then it runs the approved commands. | The release. |
| Website or launch post | Marketing writes the copy and builds the page. Designer adds a new visual design if needed. | Each publish, deploy or post. |

The chief of staff asks you before each push, tag, release, deploy or post. It does not commit unless you ask.

When QA fails 3 times in a row, the chief of staff stops and asks you what to do.

## The team

| Agent | Responsibility | Writes to |
|---|---|---|
| `chief-of-staff` | Takes requests, sends work to agents, tracks status and reports to you. | `.staff/status.md` |
| `product-manager` | Accepts, defers or rejects requests. Writes the brief, the roadmap and the specs. | `.staff/` |
| `researcher` | Answers questions and gives a source for each fact. | `.staff/research/` |
| `cto` | Chooses the stack and the architecture. Writes plans and decision records. | `.staff/plans/`, `.staff/decisions/` |
| `designer` | Designs flows, screens and the design system. | `.staff/design/`, UI code |
| `engineer` | Builds features and fixes bugs. | Code and tests |
| `qa` | Checks the work against the acceptance criteria. | Nothing |
| `release-manager` | Sets up CI and packages. Prepares and runs releases. | CI files, version files, changelog |
| `marketing` | Writes landing pages, website copy and launch posts. | Website files, `.staff/marketing/` |

The chief of staff, the product manager and the CTO use `opus`. The other agents use `sonnet`.

## The staff folder

The agents do not remember earlier sessions. They share local Markdown files in the `.staff/` folder of each project:

```text
.staff/
  status.md       active and closed work
  brief.md        problem, users, goals, non-goals
  roadmap.md      now, next, later
  not-doing.md    rejected and deferred requests with reasons
  specs/          1 spec for each accepted request
  plans/          technical plans
  decisions/      decision records
  research/       research with sources
  design/         design specs and the design system
  marketing/      copy
```

Each request gets a work ID, for example `004-playlist-search`. All files for that request use the ID in the file name.

To keep the history of decisions, commit `.staff/`. To keep it local, add `.staff/` to `.gitignore`.

## Override the product manager

The product manager rejects a request that does not fit the brief. It gives 1 reason. To build the request anyway, tell the chief of staff:

```text
I override the verdict on 005-dark-mode. Build it.
```

The product manager records the override in the spec.

## Customize

- To change a model, edit the `model:` line in `agents/<name>.md`.
- To change how an agent works, edit its file in `agents/`. The change is active in the next session.
- To add an agent, create `agents/<name>.md` and run `./install.sh`. Then add the agent to the table in `agents/chief-of-staff.md`.

## Uninstall

Run these commands in the repository folder:

```bash
find ~/.claude/agents -lname "$PWD/agents/*" -delete
rm ~/.local/bin/cos
```

## Limits

- A subagent cannot start other subagents. Only the chief of staff starts agents. When a skill tells a staff agent to start a subagent, the agent skips that step and says so in its report.
- The `qa` agent cannot use the Write and Edit tools. It can still write files with Bash. Its instructions forbid this.
- Only the chief of staff can ask you questions. The other agents return their questions in their report.
