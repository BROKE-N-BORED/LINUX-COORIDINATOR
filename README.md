# PC Coordinator

A native Linux program that compartmentalizes every app and project on your
computer, coordinated by one main coordinator, and also runnable headless so
an external agent on the same machine can use it too.

## What it does
- **Discovers** your installed apps (read-only scan of application menus and
  programs on your PATH) and gives each one its own compartment: an isolated
  folder with config, logs, and a work area.
- **Projects** are compartments too: create one, add apps to it.
- **Workflows** are designed packs of roles. Each role says what it is, what
  it does, what it takes in, what it hands off, and which kinds of apps it
  uses. Starting a workflow creates a project compartment wired with those
  roles and queues its steps in order. Two starter packs are included:
  *Full-Stack Development* and a *Blank Workflow* template you can copy.
- **Tasks**: describe a task in plain words; the coordinator routes it to a
  project compartment and an app lead, and tracks it
  (waiting → running → done/failed) on disk.
- **Execution (v1.1)**: workflow steps carry real actions — run a command or
  tool on this machine, launch an installed app (tracked in a process list
  you can stop), write a file, or pause at an approval gate. Press **Run**
  on a project and the steps execute in order inside its compartment, with
  real logs and exit codes. Steps with no action stay manual and are never
  auto-marked done. The included Full-Stack Development pack really builds:
  spec from your brief, a static frontend, a working Python API server
  (health-checked), a SQLite database, QA checks, a packaged zip, and a
  run record. Note: launching an app starts it; the coordinator does not
  drive the inside of the app's own windows.
- **Emergency Stop**: blocks new tasks; never kills work already running.
- **Records Keeper**: cleans duplicate log entries and flags gaps.

## Install (no terminal)
1. Unzip the package.
2. Double-click `Install-PC-Coordinator.desktop` — or, if your file manager
   asks, choose to run `install.sh`. It installs into
   `~/.local/share/pc-coordinator-app` and puts **PC Coordinator** in your
   applications menu.
3. Open **PC Coordinator** from the menu like any other app.

## Headless mode (for an external agent)
Run the installed launcher with the `--headless` flag, or:
`python3 -m pc_coordinator --headless --port 8765`

- Address: `http://127.0.0.1:8765` — localhost only, nothing is exposed to
  the network.
- Token: read from `~/.local/share/pc-coordinator/api_token` (file
  permissions 0600; never share it in chat or logs).
- Endpoints: `GET /status`, `GET /apps`, `GET /compartments`, `GET /tasks`,
  `POST /tasks` with body `{"text": "..."}`,
  `GET /workflows`, `POST /workflows/<name>/start` with body
  `{"project": "My Project", "brief": "what to build"}`,
  `POST /projects/<id>/run` to execute a project's queued steps,
  `POST /tasks/<id>/approve` to approve a step waiting at a gate,
  `GET /processes`, `POST /processes/<pid>/stop`.

Example:
```
TOKEN=$(cat ~/.local/share/pc-coordinator/api_token)
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8765/status
curl -H "Authorization: Bearer $TOKEN" -X POST -d '{"text":"tidy the downloads folder"}' http://127.0.0.1:8765/tasks
```

The GUI and the headless API share the same files and queue: a task sent
through the API shows up in the GUI, and the other way around.

## Data
Everything lives in `~/.local/share/pc-coordinator/` (registry, compartments,
tasks, logs, API token). Delete that folder to start fresh. Local only, $0,
no account, no model selected by default.
