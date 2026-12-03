import hashlib
import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import certifi
from dotenv import dotenv_values
from PySide6.QtCore import QIODevice, QObject, QRunnable, QSaveFile, QThreadPool, QTimer, Signal, Slot

from config import APP_DATA_DIR, TODO_FILE


@dataclass(frozen=True)
class Todo:
    id: int | str
    text: str
    local: bool


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    file = QSaveFile(str(path))
    data = text.encode("utf-8")
    if not file.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(file.errorString())
    if file.write(data) != len(data) or not file.commit():
        raise OSError(file.errorString())


class TodoConflict(Exception):
    pass


class OnlineTodoError(Exception):
    pass


def database_error_message(error):
    sqlstate = getattr(error, "sqlstate", None)
    if sqlstate == "42501":
        return "The Neon role lacks access to public.todos. Run the grants in schema.sql."
    if sqlstate in {"42P01", "42703"}:
        return "The Neon database is missing the expected todos table or columns. Check schema.sql."
    if sqlstate in {"28P01", "28000"} or "password authentication failed" in str(error).lower():
        return "Neon rejected the login. Check the role and password in TODO_DATABASE_URL."
    if sqlstate == "3D000":
        return "The database in TODO_DATABASE_URL does not exist on this Neon endpoint."
    if "certificate" in str(error).lower():
        return "Neon TLS certificate verification failed. Check this computer's trusted certificates."
    return "Could not connect to Neon. Check the host, database name, and network connection."


class OnlineTodos:
    def __init__(self, database_url):
        self.database_url = database_url

    def execute(self, operation, todo, text):
        try:
            import psycopg
        except ImportError as error:
            raise OnlineTodoError(
                "The PostgreSQL driver is unavailable. Run python -m pip install -r requirements.txt "
                "with the Python interpreter that starts Todo Wallpaper."
            ) from error

        try:
            return self.execute_query(psycopg, operation, todo, text)
        except psycopg.ProgrammingError as error:
            if error.sqlstate is None:
                raise OnlineTodoError("Check the connection string in Database Settings.") from error
            raise OnlineTodoError(database_error_message(error)) from error
        except psycopg.Error as error:
            raise OnlineTodoError(database_error_message(error)) from error

    def execute_query(self, psycopg, operation, todo, text):
        with psycopg.connect(
            self.database_url, connect_timeout=5, sslmode="verify-full",
            sslrootcert=certifi.where(),
        ) as connection:
            connection.execute("SET LOCAL statement_timeout = 5000")
            if operation == "add":
                connection.execute(
                    "INSERT INTO public.todos (id, body) VALUES (%s, %s) ON CONFLICT (id) DO NOTHING",
                    (todo.id, text),
                )
            elif operation == "edit":
                result = connection.execute(
                    "UPDATE public.todos SET body = %s WHERE id = %s AND body = %s",
                    (text, todo.id, todo.text),
                )
                if result.rowcount != 1:
                    raise TodoConflict("This task changed on another computer. Reopen it and try again.")
            elif operation == "delete":
                result = connection.execute(
                    "DELETE FROM public.todos WHERE id = %s AND body = %s", (todo.id, todo.text)
                )
                if result.rowcount != 1:
                    raise TodoConflict("This task changed on another computer. Reopen it and try again.")
            rows = connection.execute("SELECT id, body FROM public.todos ORDER BY position").fetchall()
            return [Todo(str(task_id), body, False) for task_id, body in rows]


class OnlineJobSignals(QObject):
    finished = Signal(object, str)


class OnlineJob(QRunnable):
    def __init__(self, store, operation, todo, text):
        super().__init__()
        self.store = store
        self.operation = operation
        self.todo = todo
        self.text = text
        self.signals = OnlineJobSignals()

    def run(self):
        try:
            todos = self.store.execute(self.operation, self.todo, self.text)
        except (TodoConflict, OnlineTodoError) as error:
            self.signals.finished.emit(None, str(error))
        except Exception:
            self.signals.finished.emit(
                None, "Could not sync with Neon. Check the connection and database setup."
            )
        else:
            self.signals.finished.emit(todos, "")


class TodoManager(QObject):
    changed = Signal()
    online_status_changed = Signal(str)
    online_saved = Signal(str)

    def __init__(self):
        super().__init__()
        self.ensure_file()
        self.pending_jobs = {}
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.sync_timer = QTimer(self)
        self.sync_timer.timeout.connect(self.refresh_online)
        self.database_url_file = APP_DATA_DIR / "database-url.secret"
        try:
            database_url = self.database_url_file.read_text(encoding="utf-8")
        except OSError:
            database_url = os.environ.get("TODO_DATABASE_URL")
            if database_url is None and not getattr(sys, "frozen", False):
                env_file = Path(__file__).resolve().parent.parent / ".env"
                database_url = dotenv_values(env_file, interpolate=False).get("TODO_DATABASE_URL")
        self.configure_database((database_url or "").strip())

    def save_database_url(self, database_url):
        database_url = database_url.strip()
        write_text(self.database_url_file, database_url)
        if database_url != self.database_url:
            self.configure_database(database_url)
            self.changed.emit()

    def configure_database(self, database_url):
        self.database_url = database_url
        self.sync_timer.stop()
        self.online = OnlineTodos(database_url) if database_url else None
        self.online_status = "Set the database URL in Settings to enable online tasks."
        self.online_todos = []
        if self.online:
            key = hashlib.sha256(database_url.encode()).hexdigest()[:16]
            self.cache_file = APP_DATA_DIR / f"online-todos-{key}.json"
            try:
                cached = json.loads(self.cache_file.read_text(encoding="utf-8"))
                self.online_todos = [Todo(**task) for task in cached]
            except (OSError, ValueError, TypeError):
                pass
            self.online_status = "Connecting to Neon…"
            self.sync_timer.start(60_000)
            self.refresh_online()
        self.online_status_changed.emit(self.online_status)

    def ensure_file(self):
        TODO_FILE.parent.mkdir(parents=True, exist_ok=True)
        if not TODO_FILE.exists():
            TODO_FILE.write_text("First task\nSecond task\nThird task\n", encoding="utf-8")

    def local_todos(self):
        self.ensure_file()
        lines = TODO_FILE.read_text(encoding="utf-8").splitlines()
        return [Todo(index, line.strip(), True) for index, line in enumerate(lines) if line.strip()]

    def tasks(self):
        return self.local_todos() + self.online_todos

    def read(self):
        return [task.text for task in self.tasks()]

    def modified_time(self):
        self.ensure_file()
        return TODO_FILE.stat().st_mtime_ns

    def save_local(self, operation, todo, text):
        self.ensure_file()
        lines = TODO_FILE.read_text(encoding="utf-8").splitlines()
        if operation == "add":
            lines.append(text)
        else:
            index = todo.id
            if index >= len(lines) or lines[index].strip() != todo.text:
                raise ValueError("The local file changed. Reopen the editor and try again.")
            if operation == "delete":
                del lines[index]
            else:
                lines[index] = text
        write_text(TODO_FILE, "".join(line + "\n" for line in lines))
        self.changed.emit()

    def refresh_online(self):
        if self.online and not self.pending_jobs:
            self.start_online_job("refresh")

    def save_online(self, operation, todo, text=""):
        if not self.online:
            raise ValueError("Set the database URL in Settings to save online tasks.")
        self.start_online_job(operation, todo, text)

    def start_online_job(self, operation, todo=None, text=""):
        job = OnlineJob(self.online, operation, todo, text)
        self.pending_jobs[job.signals] = (self.online, operation)
        job.signals.finished.connect(self.finish_online_job)
        self.pool.start(job)

    @Slot(object, str)
    def finish_online_job(self, todos, error):
        online, operation = self.pending_jobs.pop(self.sender())
        if online is not self.online:
            self.refresh_online()
            return
        self.online_status = error or "Online tasks synced"
        if todos is not None and todos != self.online_todos:
            self.online_todos = todos
            try:
                write_text(self.cache_file, json.dumps([asdict(task) for task in todos]))
            except OSError:
                self.online_status = "Online tasks synced. Could not save the offline copy."
            self.changed.emit()
        self.online_status_changed.emit(self.online_status)
        if operation != "refresh":
            self.online_saved.emit(error)
            if error:
                self.refresh_online()
