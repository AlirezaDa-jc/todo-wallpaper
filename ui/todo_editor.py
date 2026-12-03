from uuid import uuid4

from PySide6.QtCore import Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from core.todo_manager import Todo


class TaskDialog(QDialog):
    def __init__(self, manager, todo, parent):
        super().__init__(parent)
        self.manager = manager
        self.todo = todo
        self.pending = False
        self.new_online_id = str(uuid4())
        self.setWindowTitle("Edit task" if todo else "Add task")

        layout = QVBoxLayout(self)
        self.text = QLineEdit(todo.text if todo else "")
        self.text.setPlaceholderText("Task")
        layout.addWidget(self.text)
        self.local = QCheckBox("Local only")
        self.local.setChecked(todo.local if todo else False)
        self.can_change_scope = todo is None or todo.local
        self.local.setEnabled(self.can_change_scope)
        layout.addWidget(self.local)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        manager.online_saved.connect(self.online_finished)

    def save(self):
        text = self.text.text().strip()
        if not text or len(text.splitlines()) != 1:
            self.status.setText("Enter a task on one line.")
            return

        operation = "edit" if self.todo else "add"
        try:
            if self.local.isChecked():
                self.manager.save_local(operation, self.todo, text)
                self.accept()
            else:
                if self.todo is None or self.todo.local:
                    online_todo = Todo(self.new_online_id, text, False)
                    self.manager.save_online("add", online_todo, text)
                else:
                    self.manager.save_online(operation, self.todo, text)
                self.pending = True
                self.text.setEnabled(False)
                self.local.setEnabled(False)
                self.buttons.setEnabled(False)
                self.status.setText("Saving to Neon…")
        except (OSError, ValueError) as error:
            self.status.setText(str(error))

    @Slot(str)
    def online_finished(self, error):
        if not self.pending:
            return

        self.pending = False
        if not error:
            if self.todo and self.todo.local:
                try:
                    self.manager.save_local("delete", self.todo, "")
                except (OSError, ValueError) as local_error:
                    QMessageBox.warning(
                        self,
                        "Local copy kept",
                        f"The task was saved online. The local copy could not be removed.\n\n{local_error}",
                    )
            self.accept()
            return

        self.text.setEnabled(True)
        self.local.setEnabled(self.can_change_scope)
        self.buttons.setEnabled(True)
        self.status.setText(error)

    def reject(self):
        if not self.pending:
            super().reject()


class TodoEditor(QDialog):
    def __init__(self, manager, parent):
        super().__init__(parent)
        self.manager = manager
        self.tasks = []
        self.deleting = False
        self.setWindowTitle("Edit Todos")
        self.resize(540, 450)

        layout = QVBoxLayout(self)
        self.status = QLabel(manager.online_status)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self.edit_task)
        layout.addWidget(self.list)

        actions = QHBoxLayout()
        self.add_button = QPushButton("Add task")
        self.add_button.clicked.connect(self.add_task)
        actions.addWidget(self.add_button)
        self.edit_button = QPushButton("Edit")
        self.edit_button.clicked.connect(self.edit_task)
        actions.addWidget(self.edit_button)
        self.delete_button = QPushButton("Delete")
        self.delete_button.clicked.connect(self.delete_task)
        actions.addWidget(self.delete_button)
        actions.addStretch()
        refresh_button = QPushButton("Sync online")
        refresh_button.setEnabled(manager.online is not None)
        refresh_button.clicked.connect(manager.refresh_online)
        actions.addWidget(refresh_button)
        layout.addLayout(actions)

        self.list.currentRowChanged.connect(self.update_buttons)
        manager.changed.connect(self.reload)
        manager.online_status_changed.connect(self.status.setText)
        manager.online_saved.connect(self.delete_finished)
        self.reload()

    def selected_task(self):
        index = self.list.currentRow()
        return self.tasks[index] if 0 <= index < len(self.tasks) else None

    @Slot()
    def reload(self):
        selected = self.selected_task()
        try:
            self.tasks = self.manager.tasks()
        except OSError as error:
            self.status.setText(str(error))
            return

        self.list.clear()
        for index, todo in enumerate(self.tasks):
            scope = "Local" if todo.local else "Online"
            self.list.addItem(f"[{scope}] {todo.text}")
            if todo == selected:
                self.list.setCurrentRow(index)
        self.update_buttons()

    def update_buttons(self):
        has_selection = self.selected_task() is not None
        self.add_button.setEnabled(not self.deleting)
        self.edit_button.setEnabled(has_selection and not self.deleting)
        self.delete_button.setEnabled(has_selection and not self.deleting)

    def add_task(self):
        dialog = TaskDialog(self.manager, None, self)
        dialog.exec()
        dialog.deleteLater()

    def edit_task(self):
        todo = self.selected_task()
        if todo is not None and not self.deleting:
            dialog = TaskDialog(self.manager, todo, self)
            dialog.exec()
            dialog.deleteLater()

    def delete_task(self):
        todo = self.selected_task()
        if todo is None:
            return
        answer = QMessageBox.question(self, "Delete task", f"Delete “{todo.text}”?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            if todo.local:
                self.manager.save_local("delete", todo, "")
            else:
                self.manager.save_online("delete", todo)
                self.deleting = True
                self.update_buttons()
        except (OSError, ValueError) as error:
            self.status.setText(str(error))

    @Slot(str)
    def delete_finished(self, error):
        if self.deleting:
            self.deleting = False
            self.update_buttons()

    def reject(self):
        if not self.deleting:
            super().reject()
