import json
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from config import CHECK_INTERVAL, CONFIG_FILE
from core.startup import STARTUP_LABEL, is_startup_enabled, set_startup_enabled
from core.todo_renderer import (
    cleanup_old_wallpapers,
    create_wallpaper,
    save_wallpaper,
)
from ui.monitor_card import MonitorCard
from ui.todo_editor import TodoEditor


class MainWindow(QMainWindow):
    def __init__(
        self,
        wallpaper_manager,
        todo_manager,
    ):
        super().__init__()

        self.setWindowTitle("Todo Wallpaper")
        self.resize(
            850,
            750,
        )

        self.wallpaper_manager = wallpaper_manager
        self.todo_manager = todo_manager

        self.monitor_cards = {}
        self.wallpapers = {}
        self.todo_monitor = 0

        self.previous_wallpapers = {}
        self.active_todo_monitor = None
        self.last_modified = None

        self.monitors = self.wallpaper_manager.get_monitors()
        self.load_config()
        self.build_ui()
        self.start_watcher()
        self.todo_manager.changed.connect(self.todos_changed)

    def load_config(self):
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return

        self.wallpapers = data.get("wallpapers", {})
        self.previous_wallpapers = data.get("previous_wallpapers", {})
        self.active_todo_monitor = data.get("active_todo_monitor")

        selected = data.get("todo_monitor", 0)
        if isinstance(selected, int) and 0 <= selected < len(self.monitors):
            self.todo_monitor = selected
        for index, monitor in enumerate(self.monitors):
            if monitor.monitor_id == self.active_todo_monitor:
                self.todo_monitor = index
                break

    def save_config(self):
        data = {
            "todo_monitor": self.todo_monitor,
            "wallpapers": self.wallpapers,
            "previous_wallpapers": self.previous_wallpapers,
            "active_todo_monitor": self.active_todo_monitor,
        }

        file = QSaveFile(str(CONFIG_FILE))
        if not file.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError(file.errorString())
        contents = json.dumps(data, indent=4).encode("utf-8")
        if file.write(contents) != len(contents) or not file.commit():
            raise OSError(file.errorString())

    def build_ui(self):
        central = QWidget()

        self.setCentralWidget(central)

        main_layout = QVBoxLayout(central)

        main_layout.setContentsMargins(
            30,
            25,
            30,
            25,
        )

        title = QLabel("Todo Wallpaper")

        title.setStyleSheet(
            """
            font-size: 30px;
            font-weight: bold;
            """
        )

        main_layout.addWidget(title)

        subtitle = QLabel("Choose one monitor for your todo list and wallpapers for the others.")

        subtitle.setStyleSheet(
            """
            color: #888888;
            margin-bottom: 15px;
            """
        )

        main_layout.addWidget(subtitle)

        scroll = QScrollArea()

        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        container = QWidget()

        monitor_layout = QVBoxLayout(container)

        monitor_layout.setSpacing(15)

        for index, monitor in enumerate(self.monitors):
            card = MonitorCard(
                index,
                monitor.width,
                monitor.height,
                monitor.device_name,
            )

            card.todo_radio.toggled.connect(
                lambda checked, i=index: self.todo_monitor_changed(
                    i,
                    checked,
                )
            )

            card.browse_button.clicked.connect(
                lambda checked=False, i=index: self.browse_wallpaper(i)
            )

            self.monitor_cards[index] = card

            monitor_layout.addWidget(card)

        monitor_layout.addStretch()

        scroll.setWidget(container)

        main_layout.addWidget(scroll)

        settings_layout = QVBoxLayout()

        self.startup_checkbox = QCheckBox(STARTUP_LABEL)

        self.startup_checkbox.setChecked(is_startup_enabled())

        settings_layout.addWidget(self.startup_checkbox)

        database_settings = QPushButton("Database Settings")
        database_settings.clicked.connect(self.edit_database_settings)
        settings_layout.addWidget(database_settings, alignment=Qt.AlignmentFlag.AlignLeft)

        main_layout.addLayout(settings_layout)

        bottom_layout = QHBoxLayout()

        self.status_label = QLabel("Ready")

        bottom_layout.addWidget(self.status_label)

        bottom_layout.addStretch()

        open_button = QPushButton("Edit Todos")

        open_button.clicked.connect(self.edit_todos)

        bottom_layout.addWidget(open_button)

        self.revert_button = QPushButton("Revert Wallpapers")
        self.revert_button.setEnabled(bool(self.previous_wallpapers))
        self.revert_button.clicked.connect(self.revert_wallpapers)
        bottom_layout.addWidget(self.revert_button)

        apply_button = QPushButton("Apply")

        apply_button.setMinimumWidth(120)

        apply_button.clicked.connect(self.apply_settings)

        bottom_layout.addWidget(apply_button)

        main_layout.addLayout(bottom_layout)

        self.refresh_cards()

    def edit_todos(self):
        editor = TodoEditor(self.todo_manager, self)
        editor.exec()
        editor.deleteLater()

    def edit_database_settings(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Database Settings")
        dialog.setMinimumWidth(460)
        layout = QVBoxLayout(dialog)

        url_field = QLineEdit(self.todo_manager.database_url, dialog)
        url_field.setEchoMode(QLineEdit.EchoMode.Password)
        label = QLabel("&Database URL")
        label.setBuddy(url_field)
        layout.addWidget(label)
        layout.addWidget(url_field)
        layout.addWidget(QLabel("Leave blank to use local tasks only."))

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        layout.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)

        def save():
            try:
                self.todo_manager.save_database_url(url_field.text())
            except OSError as error:
                QMessageBox.warning(dialog, "Could not save database settings", str(error))
                return
            dialog.accept()
            self.status_label.setText("Database settings saved")

        buttons.accepted.connect(save)
        dialog.exec()
        dialog.deleteLater()

    def todos_changed(self):
        self.check_todos(force=True)

    def todo_monitor_changed(
        self,
        monitor_index,
        checked,
    ):
        if not checked:
            return

        self.todo_monitor = monitor_index

        self.refresh_cards()

    def refresh_cards(self):
        for index, card in self.monitor_cards.items():
            card.set_todo_selected(index == self.todo_monitor)

            if index != self.todo_monitor:
                card.set_wallpaper(
                    self.wallpapers.get(
                        str(index),
                        "",
                    )
                )

    def browse_wallpaper(
        self,
        monitor_index,
    ):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select wallpaper",
            "",
            "Images (*.jpg *.jpeg *.png *.bmp *.webp);;All files (*.*)",
        )

        if not path:
            return

        self.wallpapers[str(monitor_index)] = path

        self.refresh_cards()

    def apply_settings(self):
        try:
            self.status_label.setText("Applying...")

            todo_monitor = self.monitors[self.todo_monitor]
            targets = {}
            for index, monitor in enumerate(self.monitors):
                if index == self.todo_monitor:
                    continue
                path = self.wallpapers.get(str(index))
                if path:
                    if not Path(path).is_file():
                        raise FileNotFoundError(f"Wallpaper for Monitor {index + 1} is missing: {path}")
                    targets[monitor.monitor_id] = path

            targets[todo_monitor.monitor_id] = self.render_todo_wallpaper(todo_monitor)

            snapshots = {
                monitor_id: self.wallpaper_manager.capture_wallpaper(monitor_id)
                for monitor_id in targets
                if monitor_id not in self.previous_wallpapers
            }

            startup_enabled = self.startup_checkbox.isChecked()
            if startup_enabled != is_startup_enabled():
                set_startup_enabled(startup_enabled)

            for monitor_id, path in targets.items():
                if monitor_id in snapshots:
                    self.previous_wallpapers[monitor_id] = snapshots[monitor_id]
                    try:
                        self.save_config()
                    except OSError:
                        del self.previous_wallpapers[monitor_id]
                        raise
                self.wallpaper_manager.set_wallpaper(monitor_id, path)

            self.active_todo_monitor = todo_monitor.monitor_id
            self.save_config()
            self.cleanup_wallpapers()

            self.last_modified = self.todo_manager.modified_time()

            self.status_label.setText("Applied successfully")

        except Exception as error:
            self.status_label.setText("Failed")

            QMessageBox.critical(
                self,
                "Failed to apply wallpapers",
                str(error),
            )

        finally:
            self.revert_button.setEnabled(bool(self.previous_wallpapers))

    def revert_wallpapers(self):
        try:
            active_monitor = self.active_todo_monitor
            self.active_todo_monitor = None
            try:
                self.save_config()
            except OSError:
                self.active_todo_monitor = active_monitor
                raise

            failures = []
            for monitor_id, snapshot in list(self.previous_wallpapers.items()):
                try:
                    self.wallpaper_manager.restore_wallpaper(monitor_id, snapshot)
                    del self.previous_wallpapers[monitor_id]
                    try:
                        self.save_config()
                    except OSError:
                        self.previous_wallpapers[monitor_id] = snapshot
                        raise
                except Exception as error:
                    failures.append(str(error))

            if failures:
                raise RuntimeError("\n".join(failures))

            self.status_label.setText("Previous wallpapers restored")

        except Exception as error:
            self.status_label.setText("Restore incomplete")
            QMessageBox.warning(self, "Could not restore all wallpapers", str(error))

        finally:
            self.revert_button.setEnabled(bool(self.previous_wallpapers))

    def render_todo_wallpaper(self, monitor):
        image = create_wallpaper(self.todo_manager.read(), monitor.width, monitor.height)
        return save_wallpaper(image)

    def cleanup_wallpapers(self):
        protected_paths = [snapshot["path"] for snapshot in self.previous_wallpapers.values()]
        cleanup_old_wallpapers(protected_paths=protected_paths)

    def start_watcher(self):
        self.last_modified = self.todo_manager.modified_time()

        self.timer = QTimer(self)

        self.timer.timeout.connect(self.check_todos)

        self.timer.start(CHECK_INTERVAL)

    def check_todos(self, force=False):
        if self.active_todo_monitor is None:
            return

        try:
            modified = self.todo_manager.modified_time()

        except OSError:
            return

        if not force and modified == self.last_modified:
            return

        self.last_modified = modified

        self.update_todo_wallpaper()

    def update_todo_wallpaper(self):
        try:
            monitor = next(
                (monitor for monitor in self.wallpaper_manager.get_monitors()
                 if monitor.monitor_id == self.active_todo_monitor),
                None,
            )
            if monitor is None:
                raise RuntimeError("The Todo display is disconnected.")

            wallpaper_path = self.render_todo_wallpaper(monitor)
            self.wallpaper_manager.set_wallpaper(monitor.monitor_id, wallpaper_path)
            self.cleanup_wallpapers()

            self.status_label.setText("Todo wallpaper updated")

        except Exception as error:
            self.status_label.setText(f"Update failed: {error}")
