# agents

Run a product team with Claude Code or OpenCode. Give the chief of staff a request such as "make this app", "add this feature" or "fix this bug". It plans the work, sends it to 8 staff agents and reports the result to you.

```bash
cos "Fix: the app crashes when the queue is empty"
cos-opencode "Fix: the app crashes when the queue is empty"
```

## Requirements

- `bash`.
- `~/.local/bin` on your `PATH`.
- For Claude Code: a version with the `--agent` flag. To check, run `claude --help | grep -- --agent`.
- For OpenCode: OpenCode V2 and Python 3. Python creates the agent definitions and starts OpenCode.
- For the local status index: Python 3. The chief can search the status file if Python is unavailable.

You need only the backend that you use. The install script does not install either backend.

Optional skills:

- `impeccable`: the designer and the marketing agents load it for UI work.
- `omarchy-app`: the CTO, the designer and the release manager load it for Omarchy desktop apps.

## Install

```bash
git clone https://github.com/bjarneo/agents.git ~/Code/agents
cd ~/Code/agents
./install.sh
```

The script installs support for both backends by default:

| Backend | Agent source | Install path | Launcher |
|---|---|---|---|
| Claude Code | `agents/*.md` | `~/.claude/agents/` | `cos` |
| OpenCode | `.generated/opencode/agents/*.md` | `~/.config/opencode/agents/` | `cos-opencode` |

OpenCode uses `$XDG_CONFIG_HOME/opencode/agents/` when `XDG_CONFIG_HOME` is set.
The script links the launchers into `~/.local/bin/`.
It preserves existing files, directories and links to other targets. It prints `skip` for each conflict.
It does not change your OpenCode config or your default agent.

To install support for only one backend, run:

```bash
./install.sh claude
./install.sh opencode
```

To check the install, run:

```bash
cos -p "List the agents that you can start."
cos-opencode run "List the agents that you can start."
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

To see the work rows without a model call, run these commands in the project root:

```bash
cos --staff-status
cos --staff-status 004
cos-opencode --staff-status 004-playlist-search
```

Both launchers read `.staff/status.md` locally. The first command shows up to 32 active rows, their line numbers and the next work number. It flags IDs that also appear under `Closed`. Use a number or full ID to see the original rows in both sections. The index omits nested reports. It does not change files or reserve numbers.

To make a new app, start `cos` in any folder:

```bash
cos "Make a CLI app that tracks the time I spend on each project"
```

### Claude Code

`cos` uses Claude Code by default. It runs `claude --agent chief-of-staff` and passes all other arguments to Claude Code.
To resume the last session, run:

```bash
cos --continue
```

### OpenCode

`cos-opencode` starts the full OpenCode terminal interface with `chief-of-staff` as the session agent.
It does not change your global OpenCode default agent.

```bash
cos-opencode "Add search to the playlist view"
cos-opencode --auto "Continue where you left off"
cos-opencode --continue
cos-opencode "Fix the empty queue crash" --model provider/model
```

Pass `--auto` to approve permission prompts automatically while still enforcing every `deny` rule.
Pass `--continue` or `-c` to resume the latest `chief-of-staff` session in the current folder.

To use the minimal interface instead of the full interface, pass `mini` as the first argument:

```bash
cos-opencode mini "Add search to the playlist view"
```

To print the result without an interactive interface, pass `run`, `-p` or `--print` as the first argument:

```bash
cos-opencode run "Check the current status"
cos-opencode run --auto "Fix the empty queue crash"
cos-opencode -p "List the agents that you can start."
```

You can also select the backend through `cos`:

```bash
cos --backend opencode "Add search to the playlist view"
COS_BACKEND=opencode cos "Add search to the playlist view"
cos --backend claude "Add search to the playlist view"
```

OpenCode starts staff agents in background child sessions. Each report lets the chief start dependent work while other agents continue.
New agent files load automatically. To force a reload, run:

```bash
opencode reload
```

## Request flow

| Request | Flow | You approve |
|---|---|---|
| New app | Product manager, researcher, CTO and designer plan version 1. Engineer and QA build each milestone. Release manager sets up CI. | The version 1 scope, the stack and the milestones. |
| Local feature with an existing pattern | Product manager gives a verdict and a short spec. One engineer or UI designer builds. QA checks. | The same plan rules as other features. |
| Larger feature | Product manager gives a verdict. CTO and designer plan together. Engineers build independent parts in parallel. QA verifies the combined result. | A plan that changes the architecture, adds a dependency or has more than 1 milestone. |
| Bug fix | Engineer reproduces the bug, adds a regression test when possible and fixes the cause. QA repeats the original steps. | Nothing. |
| Release | Release manager prepares the version, the changelog and the commands. Then it runs the approved commands. | The release. |
| Website or launch post | Marketing writes the copy and builds the page. Designer adds a new visual design if needed. | Each publish, deploy or post. |

The chief of staff asks you before each push, tag, release, deploy or post. It does not commit unless you ask.

When QA fails 3 times in a row, the chief of staff stops and asks you what to do.

### Parallel work

The chief starts independent tasks together by default. Each task has a writer, a set of files and a check. For example, after the team agrees on a search API, 3 engineers can work at once:

| Task | Can start after | Needs for the final check |
|---|---|---|
| Implement the endpoint and its unit tests | The API contract | A test database |
| Build the UI against the response shape | The API contract and design | The endpoint |
| Prepare browser tests and fixtures | The API contract and design | The combined app |

One engineer combines the changes and runs shared checks. A busy test database delays only the checks that need it. QA can review a stable diff during a long test run. The chief resumes the original agent for a fix when possible.

Use the optional `.staff/workflow.md` for project rules such as shared file ownership, test slots and exclusive checks. Keep it short. Point to the project commands and constraints that apply across requests.

### How the team checks a change

The engineer starts with the smallest test that exercises the change. The scope includes affected callers and packages.
For example, a queue fix starts with the empty queue case. A change to the shared queue API also needs checks in its callers.

- A `ready` report means the assigned edits and focused checks passed. Integration or shared checks remain. The chief requires a final QA pass.
- The engineer and QA run independent checks in parallel. Checks that share build outputs, ports or test data run in sequence.
- QA reviews the diff and verifies the behavior independently. QA reuses results only when the commands, inputs and environment still match.
- After a fix, the team repeats failed checks and checks affected by the new edits. A test filter that matches nothing does not count as a pass.
- The team runs all checks that you or the project require. It runs the full suite when required or when focused checks cannot cover the risk.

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

Claude Code uses `opus` for the chief of staff, the product manager and the CTO. The other agents use `sonnet`.
OpenCode inherits the session model by default. It does not require an Anthropic provider.

To map the Claude Code model groups to OpenCode models, set these variables during install:

```bash
COS_OPENCODE_OPUS_MODEL=provider/planning-model \
COS_OPENCODE_SONNET_MODEL=provider/implementation-model \
./install.sh opencode
```

Replace the example values with available `provider/model` IDs. A model can include a `#variant` suffix.
OpenCode stores the primary session model separately. Use `--model` to choose it when you start `cos-opencode`.

## The staff folder

The agents do not remember earlier sessions. They share local Markdown files in the `.staff/` folder of each project:

```text
.staff/
  status.md       active and closed work
  workflow.md     optional project rules for parallel work and checks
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

The chief keeps one row per item under `## Active` or `## Closed` in `.staff/status.md`. Each row starts with `- 004-playlist-search |`. Keep detailed evidence in the relevant work files. Link to it from the row.

To keep the history of decisions, commit `.staff/`. To keep it local, add `.staff/` to `.gitignore`.

## Override the product manager

The product manager rejects a request that does not fit the brief. It gives 1 reason. To build the request anyway, tell the chief of staff:

```text
I override the verdict on 005-dark-mode. Build it.
```

The product manager records the override in the spec.

## Customize

- To change a Claude Code model, edit the `model:` line in `agents/<name>.md`.
- To change how an agent works, edit its file in `agents/`.
- To add an agent, create `agents/<name>.md` and run `./install.sh`. Then add the agent to the table in `agents/chief-of-staff.md`.

`agents/*.md` contains the shared role instructions and Claude Code metadata.
`scripts/generate-opencode.py` converts the metadata to OpenCode V2 and adds runtime instructions.
The converter accepts one unquoted scalar value per frontmatter line, as the source files use now.
It maps tool restrictions to V2 permissions and limits delegation to the chief of staff.

After a source change, run `./install.sh` again to refresh the OpenCode files.
Do not edit `.generated/` directly. Git ignores these files.
The next Claude Code session uses the updated source files. OpenCode reloads updated agent definitions automatically.

## Tests

The tests use local substitutes for both backends. They need no provider credentials.

To check the agent definitions and the OpenCode converter, run:

```bash
python3 -m unittest discover -s tests -k GeneratorTests -v
```

To check session resume behavior, run:

```bash
python3 -m unittest discover -s tests -k continue -v
```

To run all CI checks locally, use:

```bash
bash -n install.sh
bash -n bin/cos
bash -n bin/cos-opencode
python3 -m unittest discover -s tests -v
```

## Uninstall

Run these commands in the repository folder:

```bash
find ~/.claude/agents -lname "$PWD/agents/*" -delete
find "${XDG_CONFIG_HOME:-$HOME/.config}/opencode/agents" -lname "$PWD/.generated/opencode/agents/*" -delete
find ~/.local/bin -maxdepth 1 -type l -lname "$PWD/bin/cos*" -delete
```

## Limits

- Only the chief of staff starts agents. When a skill tells a staff agent to start a subagent, it skips that step and reports it.
- Claude Code blocks Write and Edit for `qa`. OpenCode denies the `edit` action for `qa`.
- OpenCode restricts staff document edits by path for the chief, the product manager, the CTO and the researcher.
- Staff agents can still write files with shell commands. Their instructions forbid this.
- Only the chief of staff can ask you questions. The other agents return their questions in their report.
