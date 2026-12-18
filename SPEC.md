# PC Coordinator — Spec v1 (+ v1.1 execution layer, see bottom)

## Goal
A native Linux program that compartmentalizes every app/program on the user's
computer and every project, coordinated by one main coordinator — the way a
personal assistant coordinator distributes work — and also runnable headless
so an external agent can connect to it on the same machine.

## Scope (v1, one item)
- Read-only discovery of installed apps/programs.
- A compartment (folder + config + logs + work area) per project and per app.
- A real on-disk task queue with routing, lifecycle, records keeping, and an
  Emergency Stop.
- A native PySide6 GUI (not a web UI).
- A headless daemon mode with a localhost-only HTTP API sharing the same core
  and queue as the GUI.
- Double-click installer + GUI launcher, no terminal step for the user.

Out of scope for v1: launching apps on task execution (tasks are routed,
recorded, and worked as routing/work-note jobs only), remote/network access
beyond localhost, cloud accounts, paid services, selecting an AI model.
**Superseded in v1.1:** the execution layer below adds real launching and
step execution — that was always the point of the program.

## Workflows (first-class layer)
A workflow pack is a JSON file describing designed work: `name`, `purpose`,
and ordered steps. Each step is one role with: role name, job/responsibility
in plain words, inputs, outputs, handoff to the next role, app slots matched
generically from the discovered registry (by category or keyword — no
hard-coded product brands), a gate/approval if any, core crew roles under it,
and `depends_on` dependencies. A role missing its job is invalid.

Picking a workflow instantiates it: a project compartment is created
pre-wired with those roles and matched apps (`workflow.json` inside it), and
its steps become queued tasks in dependency order in the shared queue,
respecting Emergency Stop. GUI and headless API start workflows identically.

v1 ships two generic starter packs only: **Full-Stack Development** (example
of the system, not the only workflow) and **Blank Workflow** (a template to
copy and fill in). The engine is generic so other packs plug in the same way;
no other packs are built in v1.

## Architecture
- **Main Coordinator** (`coordinator.py`): owns the task queue, routes each
  plain-language task to one project compartment and one app lead.
- **Leads**: one lead per real thing — every discovered app and every project
  compartment. A lead is a registry record with its own compartment folder,
  config, logs, and launch-command template.
- **Core crew (always present)**: Coordinator, Discovery Lead, Records Keeper,
  Emergency Stop. Duplicate helper workers are created only when real queued
  work exists; there are no fixed worker counts or caps.
- **Discovery** (`discovery.py`): parses `.desktop` files from
  `/usr/share/applications`, `~/.local/share/applications`, and Flatpak
  application folders, plus executables on `PATH`. Produces `registry.json`
  grouped by category. Read-only; never launches anything.
- **Compartments** (`compartments.py`): each compartment is a folder under the
  compartments root containing `config.json`, `logs/`, and `work/`. Creating
  a compartment creates folders and config only.
- **Task queue** (`coordinator.py`): one JSON file per task on disk, atomic
  writes. Lifecycle: `queued -> running -> done | failed`. Emergency Stop is a
  flag file: it blocks new tasks and new starts, and never kills a running
  task.
- **Records Keeper** (`coordinator.py`): maintains `task_log.jsonl`, removes
  exact duplicate entries, and reports gaps (missing task files).
- **Headless API** (`headless.py`): Python standard-library HTTP server bound
  to `127.0.0.1` only. Auth is a token stored in a file with `0600`
  permissions inside the data root; the token is never written into code or
  logs. Endpoints: `GET /status`, `GET /apps`, `GET /compartments`,
  `POST /tasks`, `GET /tasks`.
- **GUI** (`gui.py`): PySide6 window. First screen answers three questions:
  what compartments exist, what is running, what needs a decision. Search by
  app name with its `.desktop` icon where one exists. Create a project
  compartment, add an app to it, queue a task, watch live task status read
  from the same queue records the API writes.

## Data layout (default `~/.local/share/pc-coordinator/`, override `PC_COORD_DATA`)
- `registry.json` — discovered apps
- `compartments/<id>/config.json`, `logs/`, `work/`
- `tasks/<task-id>.json`, `task_log.jsonl`
- `api_token` (0600) — headless API token
- `STOP` — present only while Emergency Stop is on

## Proof required
- Unit tests: discovery parsing, compartment creation, routing, queue
  lifecycle, records dedupe, emergency stop, headless API on an ephemeral
  port, and GUI/API queue parity (identical task record shape from both).
- GUI smoke test under Xvfb/offscreen with a screenshot inspected by the
  builder.
- Zip packaging with correct file modes, test-extracted, and a clean-copy
  install smoke test.
- No private names or circumstances in product or docs (generic "user" only);
  verified by grep before packaging.
- Local build only. No GitHub push, no release. The user's verdict on their
  real PC closes v1.

## Execution layer (v1.1)

The coordinator does not just queue work — it executes it with the tools on
the machine, inside the project compartment.

- **Step actions.** A workflow step may declare an `action`:
  - `run_command` — argv list (no shell string), run with cwd = the
    compartment's `work/`, stdout/stderr captured to `logs/`, exit code
    recorded. Non-zero exit = step failed; the workflow halts there and
    later steps stay queued. One retry only if the pack declares `retry: 1`.
  - `launch_app` — launches a real installed app from the registry
    (`.desktop` Exec, field codes stripped), cwd = `work/`, tracked in the
    process table (pid, start time, compartment). The step completes when
    the process is confirmed running. GUI and API can stop it (terminate
    the process group, kill on timeout). **Limit, stated plainly:**
    launch_app starts the app; it does not drive the app's internal UI.
  - `write_file` — writes defined content into `work/` (from the pack or
    the task's brief). Paths may not escape the compartment.
  - `gate` — pauses for user approval (GUI button or
    `POST /tasks/{id}/approve`). A step whose pack `gate` field is not
    `none` also waits for approval before it executes.
  - Steps with no action are **manual** tasks: labelled manual, never
    auto-marked done.
- **Runner** (`runner.py`) executes queued tasks in dependency order per
  project, writing the same on-disk queue records the GUI and API read
  (status, real timestamps, exit codes, log paths, pid). Emergency Stop
  blocks starting new executions; it does not kill running processes —
  stopping a process is a separate, per-process action.
- **Processes**: `processes.json` in the data root is the process table;
  every record carries its compartment id. API: `GET /processes`,
  `POST /processes/{pid}/stop`.
- **Run**: API `POST /projects/{id}/run` runs a project; the GUI has a
  Run button per project, live step status (2s refresh from real records),
  a process list with Stop, gate Approve, and a log view that shows a
  failed step's log tail.
- **Brief**: starting a workflow takes a project brief (GUI dialog or API
  `brief` field). It is stored in the compartment's `workflow.json`, on
  every task, and used by the Spec/Planner step.
- **Full-Stack Development pack (real actions)**: Coordinator writes
  `PLAN.md`; Spec/Planner writes `SPEC.md` from the brief; Frontend
  scaffolds `frontend/index.html|styles.css|app.js`; Backend/API scaffolds
  a stdlib Python HTTP server and smoke-checks it (ephemeral port, GET
  /health, response recorded to `backend/health-check.json`); Database
  builds `data/app.db` from the pack-provided `data/schema.sql` and
  verifies it with a real table query; Testing/QA runs the frontend file
  checks + backend smoke + database check and its exit code decides
  pass/fail; Build/Release packages `work/` into `dist/app-package.zip`
  with a sha256 file; Records Keeper compiles `RUN-RECORD.md` from the
  real task records, deduped.
