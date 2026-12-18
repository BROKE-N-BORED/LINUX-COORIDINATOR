# Build Log — PC Coordinator v1.0.0

## What was built
Native Linux (Python + PySide6) coordinator program:
- Read-only app discovery (.desktop files + PATH executables) → `registry.json`, grouped by category.
- Compartments: one folder per project and per discovered app, each with `config.json`, `logs/`, `work/`.
- Coordinator core: on-disk task queue, keyword/category routing to a project + app lead, lifecycle queued→running→done/failed, Records Keeper (dedupe + gap flagging), Emergency Stop (blocks new tasks, never kills running).
- GUI: Home (compartments/apps with icons + search, tasks, queue/work/stop), Workflows, Details tabs. Dark glass-style theme, large buttons.
- Headless mode: localhost-only (127.0.0.1) stdlib HTTP API, token file 0600, endpoints GET /status, /apps, /compartments, /tasks, /workflows; POST /tasks; POST /workflows/{name}/start. GUI and API share the same queue files.
- Installer: `install.sh` (bash) + double-click `.desktop` launchers; installs to `~/.local/share/pc-coordinator-app` and verifies the import before reporting success.

## Addition during v1: Workflows layer
Per the user's clarification, workflows are a first-class layer, not an extra:
- Pack format (JSON): name, purpose, steps; each step is one role with job in plain words, inputs, outputs, handoff, generic app slots, gate, core crew, dependencies. A role missing its job fails validation.
- Starting a workflow (GUI or API) creates a project compartment pre-wired with roles + matched apps (`workflow.json`) and queues its steps in dependency order in the shared queue, respecting Emergency Stop.
- Starter packs (only these two in v1): `workflows/full-stack-development.json` (Coordinator, Spec/Planner, Frontend, Backend/API, Database, Testing/QA, Build/Release, Records Keeper) and `workflows/blank-workflow.json` (template). Engine is generic; no other packs built.

## Tests — real counts
- Unit/integration: **14 tests, all passing** (`python3 -m unittest discover -s tests`): discovery parsing (3), compartments (1), queue routing/lifecycle, emergency stop, records dedupe (3), workflows validation/instantiation/dependency order (3), headless API incl. auth, token perms, GUI/API task parity, workflow-start GUI/API parity (4).
- GUI smoke: real launch under Xvfb with the Qt test env, seeded from a live scan of this machine (1,672 registry entries). Screenshots inspected by the builder: `screenshots/main-window.png` (Home: project + real apps with icons, 1 done task, 8 workflow tasks queued in dependency order, Emergency Stop off) and `screenshots/workflows-view.png` (roles with jobs, inputs/outputs, handoffs, gates, crews in plain words).
- Examples-are-not-content gate: grep for private names/circumstances across all product files — **zero hits**.
- Packaging: zip built by `build_zip.py`; modes verified after test-extract (0o100755 for .sh/.desktop, 0o100644 else); clean-copy install smoke test run from the extracted zip (see zip path below).

## Package
- Zip: `dist/pc-coordinator-v1.0.0.zip` (local build only — NOT pushed to GitHub, no release).

## Known limits (honest)
- Working a task writes a routing/work note into its compartment and marks it done; v1 does **not** launch apps or execute workflow steps inside apps yet. The workflow engine creates and orders the real work; doing the work inside each app is the next layer.
- The PATH scan adds many command-line tools to the registry (1,672 entries on the build machine), so the app list is long; desktop apps are shown first and search filters by name. On the user's PC the count will differ.
- GUI needs PySide6 available to the system python3 (or a venv at `~/pc-coordinator-venv`); headless mode needs no GUI libraries. This was verified in the sandbox Qt env, not on the user's PC.
- Glass/vision-blur is approximated with a dark translucent stylesheet under Qt; true window blur depends on the desktop compositor.
- Not yet run on the user's real Mint PC — install, first launch, and look-and-feel verdict are owed there.

---

# Build Log — PC Coordinator v1.1.0 (execution layer)

## Why
v1 queued and routed work but did not launch apps or execute steps. That
was the core of the request, so v1.1 adds the execution engine on top of
v1 — nothing in v1 was rebuilt or removed.

## What stays untouched (v1, still working)
App discovery/registry, compartments, coordinator queue + routing + Records
Keeper + Emergency Stop semantics, GUI shell, headless API base endpoints,
workflow pack format, installer/zip system. All 14 v1 tests still pass,
unchanged.

## What was added
- `pc_coordinator/runner.py` — execution engine + process manager.
  - Actions: `run_command` (argv list, no shell; cwd = compartment `work/`;
    stdout/stderr to compartment `logs/`; exit code recorded; non-zero =
    failed and the workflow halts, later steps stay queued; one retry only
    if the pack declares it), `launch_app` (real app from the registry,
    process-group tracked with pid + start time in `processes.json`;
    step completes when confirmed running; stop = group terminate, then
    kill on timeout), `write_file` (defined content, path cannot escape
    the compartment), `gate` (pauses to `waiting_gate`; pack `gate` fields
    also require approval before that step executes). Steps with no action
    are labelled manual and are never auto-marked done.
  - Runner executes a project's queued steps in dependency order, writing
    the same on-disk task records GUI and API read (status, timestamps,
    exit codes, log paths, pid). Emergency Stop blocks new executions and
    does not kill running processes.
- Bundled step tools (`pc_coordinator/assets/`): frontend scaffold, backend
  scaffold (stdlib HTTP API), backend smoke check (ephemeral port, GET
  /health, response recorded, server shut down), database build from
  schema + real table query, QA check (frontend files + backend smoke +
  database), package build (zip with correct modes + sha256), run-record
  compiler (deduped).
- Full-Stack Development pack now has real actions for all 8 roles and a
  project **brief** (GUI dialog / API `brief` field, stored in
  `workflow.json` and on every task) that Spec/Planner turns into SPEC.md.
- GUI: Run Selected Project button, Approve Selected Gate button, live
  step status from real records, process list with Stop Selected Process,
  log view showing the selected task's result and log tail (a failed step
  shows its log there).
- API: `POST /projects/{id}/run`, `POST /tasks/{id}/approve`,
  `GET /processes`, `POST /processes/{pid}/stop`; workflow start accepts
  `brief`. GUI/API parity: API-started runs write the identical records
  the GUI displays (proven in tests).

## Tests — real counts
- Full suite: **22 tests, all passing** (`TMPDIR=/tmp xvfb-run -a python -m
  unittest discover -s tests`) = the 14 v1 tests unchanged + 8 new:
  run_command success + failure (exit 3 recorded, workflow halted, next
  step stayed queued, log contained the output), write_file + manual step
  left queued, gate action pause/approve, gated step approval, Emergency
  Stop during a running 3s command (running step finished, next step
  stayed queued), launch_app with a real desktop app, full-stack
  end-to-end, API run/approve/processes.
- **launch_app proof (real, under Xvfb):** LibreOffice Calc
  (`soffice --calc --norestore`, the desktop app present in this sandbox)
  was launched through the engine; the test waited until the real
  `soffice.bin` process appeared inside the tracked process group, then
  stopped it through the process manager and confirmed the group was
  empty (status `stopped`).
- **Full-stack end-to-end proof:** one run with brief "A small notes app."
  finished all 8 steps `done`, every exit code 0, gates approved at
  Spec/Planner, Testing/QA, and Build/Release. Files produced by the
  execution and read back by the test: PLAN.md, SPEC.md (contains the
  brief), frontend/index.html, frontend/styles.css, frontend/app.js,
  backend/server.py, backend/health-check.json
  (`{"http_status": 200, "body": {"status": "ok", "service": "backend"}}`),
  data/schema.sql, data/app.db (12,288 bytes, built from the schema and
  verified by query), data/db-verify.json, qa-results.json (all checks
  true), dist/app-package.zip + dist/app-package.zip.sha256, RUN-RECORD.md.
- **GUI smoke:** real launch under Xvfb after a real run (live scan:
  1,672 apps). Screenshot inspected by the builder:
  `screenshots/run-window.png` — summary reconciles (8 done, 0 failed,
  Emergency Stop off), task list shows the steps' real [done] statuses,
  Testing/QA selected with its log panel showing "exit code 0" and its
  log file, Run/Approve buttons and the (empty) process list visible.
- **Clean-copy install + headless-only run:** the v1.1.0 zip was extracted
  fresh, `bash install.sh` in a throwaway HOME installed and verified,
  extracted `.sh`/`.desktop` files kept their exec bits, and a complete
  Full-Stack workflow was then started, run, gate-approved, and finished
  **through the API only** against the installed copy — all 8 steps done,
  exit code 0, health response recorded, files on disk. Unauthenticated
  requests were refused (401).
- **Examples-are-not-content gate:** grep for private names/circumstances
  across all product files — **zero hits**.
- **Packaging:** `dist/pc-coordinator-v1.1.0.zip`, 29 entries, stored
  modes verified (0o100755 for `.sh`/`.desktop`, 0o100644 otherwise, zero
  mismatches). Local build only — NOT pushed to GitHub, no release.

## Known limits (honest)
- `launch_app` starts a GUI app and tracks/stops its process; it does
  **not** drive the app's internal UI (no clicking or typing inside other
  programs). Executing work *inside* a launched app is not in this build.
- `run_command` steps run the tools named in the pack; packs are trusted
  local files, same as in v1.
- The Full-Stack pack's frontend is a real static scaffold and its backend
  is a real stdlib server — a starting application, not a finished product
  tailored to the brief. The brief shapes SPEC.md and PLAN.md.
- Verified in the sandbox (Xvfb + Qt test env) only. Not yet run on the
  user's real Mint PC — double-click install, first launch, a real
  workflow run, and the look-and-feel verdict are owed there.

## Ship — v1.1.0 to GitHub (2026-12-18)
- Program icon created (pc_coordinator/assets/icon.svg, top-level icon.svg) and wired into PC-Coordinator.desktop, install.sh (installs to the user icon folder as pc-coordinator.svg), and build_zip.py.
- Zip rebuilt: 31 files, stored modes verified (0o100755 for .sh/.desktop, 0o100644 otherwise), icon present in the package.
- Full suite re-run after the icon fix: 22 tests ran, OK (1 skipped). Clean-copy install smoke from the extracted zip passed, including the installed icon file and menu entry.
- Source pushed to BROKE-N-BORED/LINUX-COORIDINATOR (main) with the v1.1.0 Release carrying the install zip as its asset.
