"""Native PySide6 GUI. First screen: compartments, what's running, decisions."""
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QListWidget, QListWidgetItem, QLabel, QLineEdit, QPushButton,
    QTabWidget, QPlainTextEdit, QMessageBox, QInputDialog, QSplitter)

STYLE = """
QMainWindow, QWidget { background: rgba(28,32,44,235); color: #eef1f6; font-size: 15px; }
QListWidget { background: rgba(255,255,255,14); border: 1px solid rgba(255,255,255,40); border-radius: 10px; padding: 6px; }
QListWidget::item { padding: 10px; min-height: 28px; }
QPushButton { background: rgba(255,255,255,24); border: 1px solid rgba(255,255,255,60); border-radius: 10px; padding: 12px 16px; min-height: 24px; }
QPushButton:hover { background: rgba(120,170,255,60); }
QLineEdit { background: rgba(255,255,255,18); border: 1px solid rgba(255,255,255,50); border-radius: 8px; padding: 10px; }
QTabWidget::pane { border: 1px solid rgba(255,255,255,40); border-radius: 10px; }
QTabBar::tab { padding: 10px 18px; }
QLabel#title { font-size: 22px; font-weight: bold; }
"""

class MainWindow(QMainWindow):
    def __init__(self, coord):
        super().__init__()
        self.coord = coord
        self.setWindowTitle("PC Coordinator")
        self.resize(1080, 720)
        self.setStyleSheet(STYLE)
        tabs = QTabWidget()
        tabs.addTab(self._home_tab(), "Home")
        tabs.addTab(self._workflows_tab(), "Workflows")
        tabs.addTab(self._details_tab(), "Details")
        self.setCentralWidget(tabs)
        self.timer = QTimer(self, timeout=self.refresh); self.timer.start(2000)
        self.refresh()

    def _home_tab(self):
        w = QWidget(); lay = QVBoxLayout(w)
        title = QLabel("PC Coordinator"); title.setObjectName("title"); lay.addWidget(title)
        self.summary = QLabel(""); lay.addWidget(self.summary)
        split = QSplitter(Qt.Horizontal)
        left = QWidget(); ll = QVBoxLayout(left)
        ll.addWidget(QLabel("Apps and Compartments"))
        self.search = QLineEdit(placeholderText="Search apps by name")
        self.search.textChanged.connect(self.refresh); ll.addWidget(self.search)
        self.list = QListWidget(); self.list.setIconSize(self.list.iconSize())
        ll.addWidget(self.list)
        btns = QHBoxLayout()
        b1 = QPushButton("New Project"); b1.clicked.connect(self.new_project)
        b2 = QPushButton("Add Selected App to Project"); b2.clicked.connect(self.add_app)
        b3 = QPushButton("Rescan Apps"); b3.clicked.connect(self.rescan)
        for b in (b1, b2, b3): btns.addWidget(b)
        ll.addLayout(btns); split.addWidget(left)
        right = QWidget(); rl = QVBoxLayout(right)
        rl.addWidget(QLabel("Tasks"))
        self.tasks = QListWidget(); self.tasks.itemSelectionChanged.connect(self.show_task_log)
        self.tasks.setMinimumHeight(200)
        rl.addWidget(self.tasks, 1)
        self.task_text = QLineEdit(placeholderText="Describe a task in plain words")
        rl.addWidget(self.task_text)
        tb = QHBoxLayout()
        bq = QPushButton("Queue Task"); bq.clicked.connect(self.queue_task)
        bw = QPushButton("Work Next Task"); bw.clicked.connect(self.work_next)
        self.stop_btn = QPushButton("Emergency Stop: OFF"); self.stop_btn.clicked.connect(self.toggle_stop)
        for b in (bq, bw, self.stop_btn): tb.addWidget(b)
        rl.addLayout(tb)
        rb = QHBoxLayout()
        br = QPushButton("Run Selected Project"); br.clicked.connect(self.run_project)
        ba = QPushButton("Approve Selected Gate"); ba.clicked.connect(self.approve_selected)
        for b in (br, ba): rb.addWidget(b)
        rl.addLayout(rb)
        rl.addWidget(QLabel("Running Apps (processes)"))
        self.processes = QListWidget(); self.processes.setMaximumHeight(96)
        rl.addWidget(self.processes)
        bp = QPushButton("Stop Selected Process"); bp.clicked.connect(self.stop_selected_process)
        rl.addWidget(bp)
        rl.addWidget(QLabel("Log"))
        self.log_view = QPlainTextEdit(readOnly=True); self.log_view.setMaximumHeight(150)
        rl.addWidget(self.log_view)
        split.addWidget(right)
        lay.addWidget(split, 1)
        return w

    def _workflows_tab(self):
        w = QWidget(); lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Workflows — pick one to start a project"))
        self.wf_list = QListWidget(); self.wf_list.itemSelectionChanged.connect(self.show_workflow)
        lay.addWidget(self.wf_list)
        self.wf_detail = QPlainTextEdit(readOnly=True); lay.addWidget(self.wf_detail)
        b = QPushButton("Start Selected Workflow as a Project"); b.clicked.connect(self.start_workflow)
        lay.addWidget(b)
        return w

    def _details_tab(self):
        w = QWidget(); lay = QVBoxLayout(w)
        self.details = QPlainTextEdit(readOnly=True); lay.addWidget(self.details)
        b = QPushButton("Clean Up Records (Records Keeper)"); b.clicked.connect(self.keeper)
        lay.addWidget(b)
        return w

    # --- actions ---
    def rescan(self):
        from .discovery import discover
        apps = discover()
        self.coord.set_apps(apps)
        self.coord.store.ensure_app_compartments(apps)
        self.refresh()

    def new_project(self):
        name, ok = QInputDialog.getText(self, "New Project", "Project name:")
        if ok and name.strip():
            self.coord.store.create(name.strip(), kind="project"); self.refresh()

    def _selected_app_id(self):
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def add_app(self):
        app_id = self._selected_app_id()
        projects = [c for c in self.coord.store.list() if c["kind"] == "project"]
        if not app_id or not projects:
            QMessageBox.information(self, "Add App", "Select an app and create a project first."); return
        names = [p["name"] for p in projects]
        name, ok = QInputDialog.getItem(self, "Add App", "Project:", names, 0, False)
        if ok:
            pid = next(p["id"] for p in projects if p["name"] == name)
            self.coord.store.add_app(pid, app_id); self.refresh()

    def queue_task(self):
        try:
            self.coord.queue_task(self.task_text.text(), source="gui")
            self.task_text.clear()
        except (ValueError, RuntimeError) as e:
            QMessageBox.warning(self, "Task", str(e))
        self.refresh()

    def work_next(self):
        self.coord.process_next(); self.refresh()

    def toggle_stop(self):
        self.coord.set_stop(not self.coord.stopped()); self.refresh()

    def keeper(self):
        r = self.coord.records_keeper()
        QMessageBox.information(self, "Records Keeper",
            f"Removed {r['duplicates_removed']} duplicates. {r['entries']} entries. Gaps: {len(r['gaps'])}")
        self.refresh()

    def show_workflow(self):
        from .workflows import list_workflows
        item = self.wf_list.currentItem()
        if not item: return
        wf = next((x for x in list_workflows(self.coord.root) if x["name"] == item.text()), None)
        if not wf: return
        lines = [wf["purpose"], ""]
        for s in wf["steps"]:
            lines += [f"{s['role']} — {s['job']}",
                      f"  Takes: {', '.join(s['inputs'])}  →  Gives: {', '.join(s['outputs'])}",
                      f"  Hands off to: {s['handoff_to']}   Apps: {', '.join(s['apps'])}   Gate: {s['gate']}",
                      f"  Crew: {', '.join(s['crew'])}", ""]
        self.wf_detail.setPlainText("\n".join(lines))

    def start_workflow(self):
        from .workflows import list_workflows, start_workflow
        item = self.wf_list.currentItem()
        if not item: return
        wf = next((x for x in list_workflows(self.coord.root) if x["name"] == item.text()), None)
        name, ok = QInputDialog.getText(self, "Start Workflow", "Project name:")
        if not (ok and name.strip()): return
        brief, ok = QInputDialog.getMultiLineText(self, "Start Workflow",
            "Project brief — what should be built, in plain words:")
        if not ok: return
        try: start_workflow(self.coord, wf, name.strip(), source="gui", brief=brief.strip())
        except (ValueError, RuntimeError) as e: QMessageBox.warning(self, "Workflow", str(e))
        self.refresh()

    # --- execution (v1.1) ---
    def _selected_project_id(self):
        item = self.list.currentItem()
        if item is not None and item.data(Qt.UserRole + 1):
            return item.data(Qt.UserRole + 1)
        projects = [c for c in self.coord.store.list() if c["kind"] == "project"]
        runnable = [p for p in projects if any(
            t.get("project_id") == p["id"] and t["status"] in ("queued", "waiting_gate")
            for t in self.coord.list_tasks())]
        if len(runnable) == 1: return runnable[0]["id"]
        if runnable:
            names = [p["name"] for p in runnable]
            name, ok = QInputDialog.getItem(self, "Run Project", "Project:", names, 0, False)
            if ok: return next(p["id"] for p in runnable if p["name"] == name)
        return None

    def run_project(self):
        pid = self._selected_project_id()
        if not pid:
            QMessageBox.information(self, "Run Project", "Select a project first."); return
        import threading
        from .runner import Runner
        def work():
            try: Runner(self.coord).run_project(pid)
            except Exception: pass
        threading.Thread(target=work, daemon=True).start()
        self.refresh()

    def approve_selected(self):
        item = self.tasks.currentItem()
        if not item or not item.data(Qt.UserRole):
            QMessageBox.information(self, "Approve", "Select a task that is waiting at a gate."); return
        from .runner import Runner
        try: Runner(self.coord).approve_task(item.data(Qt.UserRole))
        except (KeyError, ValueError) as e: QMessageBox.warning(self, "Approve", str(e))
        self.refresh()

    def stop_selected_process(self):
        item = self.processes.currentItem()
        if not item or not item.data(Qt.UserRole):
            QMessageBox.information(self, "Stop Process", "Select a running process first."); return
        from .runner import Runner
        try: Runner(self.coord).processes.stop(int(item.data(Qt.UserRole)))
        except KeyError as e: QMessageBox.warning(self, "Stop Process", str(e))
        self.refresh()

    def show_task_log(self):
        item = self.tasks.currentItem()
        if not item or not item.data(Qt.UserRole): return
        task = self.coord.get_task(item.data(Qt.UserRole))
        if not task: return
        ex = task.get("execution") or {}
        text = f"Status: {task['status']}\nResult: {task.get('result') or '—'}\n"
        log = ex.get("log_path")
        if log and Path(log).exists():
            lines = Path(log).read_text(errors="replace").splitlines()
            text += "\n--- log (last 30 lines) ---\n" + "\n".join(lines[-30:])
        self.log_view.setPlainText(text)

    # --- refresh from real records ---
    def refresh(self):
        st = self.coord.status()
        self.summary.setText(
            f"{st['apps']} apps  •  {st['compartments']} compartments  •  "
            f"Tasks: {st['tasks_by_status']['queued']} waiting, {st['tasks_by_status']['running']} running, "
            f"{st['tasks_by_status']['done']} done, {st['tasks_by_status']['failed']} failed  •  "
            f"Emergency Stop: {'ON — new tasks blocked' if st['stopped'] else 'off'}")
        self.stop_btn.setText(f"Emergency Stop: {'ON' if st['stopped'] else 'OFF'}")
        q = self.search.text().lower() if hasattr(self, "search") else ""
        self.list.clear()
        for c in self.coord.store.list():
            if c["kind"] == "project":
                it = QListWidgetItem(f"Project: {c['name']}  ({len(c['apps'])} apps)")
                it.setData(Qt.UserRole, None); it.setData(Qt.UserRole + 1, c["id"])
                self.list.addItem(it)
        for a in sorted(self.coord.apps, key=lambda a: (a.get("kind") != "desktop", a["name"].lower())):
            if q and q not in a["name"].lower(): continue
            it = QListWidgetItem(f"{a['name']}  —  {a['category']}")
            it.setData(Qt.UserRole, a["id"])
            if a.get("icon"):
                icon = QIcon.fromTheme(a["icon"]) if not Path(a["icon"]).is_file() else QIcon(a["icon"])
                if not icon.isNull(): it.setIcon(icon)
            self.list.addItem(it)
        self.tasks.clear()
        for t in self.coord.list_tasks():
            label = f"[{t['status']}] {t['text']}  ({t['lead']})"
            if t.get("manual"): label += "  [manual]"
            it = QListWidgetItem(label); it.setData(Qt.UserRole, t["id"])
            self.tasks.addItem(it)
        if hasattr(self, "processes"):
            from .runner import Runner
            current = self.processes.currentItem()
            sel_pid = current.data(Qt.UserRole) if current else None
            self.processes.clear()
            for r in Runner(self.coord).processes.list():
                it = QListWidgetItem(
                    f"[{r['status']}] pid {r['pid']} — {r['exec']}  ({r['project_id'] or 'no project'}, since {r['started_at']})")
                it.setData(Qt.UserRole, r["pid"]); self.processes.addItem(it)
                if sel_pid == r["pid"]: self.processes.setCurrentItem(it)
        if hasattr(self, "wf_list") and self.wf_list.count() == 0:
            from .workflows import list_workflows
            for wf in list_workflows(self.coord.root):
                self.wf_list.addItem(wf["name"])
        if hasattr(self, "details"):
            import json
            self.details.setPlainText(json.dumps(st, indent=2) +
                f"\n\nData folder: {self.coord.root}\nHeadless: run with --headless, see README.")

def main(coord=None):
    from .coordinator import Coordinator
    app = QApplication(sys.argv)
    win = MainWindow(coord or Coordinator())
    win.show()
    return app.exec()

if __name__ == "__main__":
    sys.exit(main())
