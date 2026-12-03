# Todo Wallpaper

A lightweight Windows and macOS desktop app that turns a simple `todos.txt` file into a Todo wallpaper and lets you configure wallpapers across multiple monitors.

![Todo Wallpaper](desktop_screenshot.png)
![Todo App_Wallpaper](app_screenshot.png)

## Features

* 🖥️ **Multi-monitor support**
* 📝 Uses a simple `todos.txt` file as the Todo list
* 🔄 Automatically updates the Todo wallpaper when `todos.txt` changes
* 🎨 Automatically follows the system light/dark theme
* 🖼️ Choose a custom wallpaper for each non-Todo monitor
* 📐 Generates the Todo wallpaper using the actual monitor resolution
* ⚙️ Saves monitor and wallpaper configuration
* ↩️ Restores your previous wallpapers across app restarts
* 🧩 Modular Python/PySide6 architecture

## How it works

The application lets you choose one monitor for your Todo list.

That monitor receives a generated wallpaper based on the contents of:

```text
todos.txt
```

Every non-empty line is treated as a Todo.

For example:

```text
First task
Second task
Third task
```

The remaining monitors can use any image you select through the application.

When `todos.txt` changes, the Todo wallpaper is automatically regenerated.

## Installation

### Requirements

* Windows 10/11 or macOS
* Python 3.10+
* PySide6
* Pillow
* comtypes on Windows, PyObjC on macOS

Install the dependencies:

```bash
pip install -r requirements.txt
```

## Running

Clone the repository:

```bash
git clone https://github.com/AlirezaDa-jc/todo-wallpaper
cd todo-wallpaper
```

Run:

```bash
python main.py
```

On the first run, the application creates a default `todos.txt` if one does not already exist.

## Usage

### 1. Choose the Todo monitor

Select:

> **Use this monitor for Todos**

for the monitor where you want your Todo list displayed.

### 2. Select wallpapers

For the other monitors, click:

> **Browse...**

and select the wallpaper you want to use.

### 3. Apply

Click:

> **Apply**

The application will generate the Todo wallpaper and apply all selected wallpapers.

### 4. Edit your Todos

Click **Edit Todos** to add, edit, or delete tasks. When adding a task, check **Local only** to keep it in this computer's `todos.txt`. Leave it unchecked to save the task in Neon. Editing an existing task keeps it in its original location. The wallpaper shows both kinds of tasks and refreshes after saves and syncs while the Todo wallpaper is active.

You can still edit the local `todos.txt` directly. Existing file entries remain local.

### 5. Restore your previous wallpapers

Click **Revert Wallpapers** to restore the image that was on each affected display before Todo Wallpaper first changed it. Reapplying settings or editing `todos.txt` preserves the saved originals. Reverting pauses automatic updates until you click **Apply** again.

Reconnect any unplugged displays before retrying a restore. On macOS, restoration covers desktop images exposed by the system for the current Space. Animated wallpapers and wallpaper rotation may need to be restored in System Settings.

## Neon setup for online tasks

Online tasks are optional. Local tasks work without a database connection.

1. In a Neon project, use the SQL Editor as the database owner to create a dedicated Postgres login. Replace the placeholder with a unique, strong password.

   ```sql
   CREATE ROLE todo_wallpaper LOGIN PASSWORD 'replace-with-a-strong-password';
   ```
2. Run [`schema.sql`](schema.sql) in the same database. It creates the task table and grants the login access to that table.
3. Open **Database Settings** in Todo Wallpaper, paste the Neon connection string for the `todo_wallpaper` login into **Database URL**, and click **Save**.

   ```text
   postgresql://todo_wallpaper:PASSWORD@HOST/DATABASE
   ```

   The app saves the URL in your local app data and starts syncing immediately. Clear the field and save to use local tasks only. Until you save the setting, the app can also read the `TODO_DATABASE_URL` environment variable or, when run from source, the project's `.env`.

The app connects directly to Neon with TLS certificate verification. It syncs online tasks at launch, once a minute while running, and when you click **Sync online**. The last synced list is available offline. Online edits require a connection, and local edits stay local when Neon is unavailable.

## Project structure

```text
todo-wallpaper/
│
├── main.py
├── config.py
├── requirements.txt
├── README.md
│
├── core/
│   ├── __init__.py
│   ├── wallpaper.py
│   ├── wallpaper_macos.py
│   ├── wallpaper_windows.py
│   ├── todo_manager.py
│   └── todo_renderer.py
│
└── ui/
    ├── __init__.py
    ├── main_window.py
    ├── monitor_card.py
    └── theme.py
```

### `core/`

Contains the application logic:

* `wallpaper.py` — selects the macOS or Windows wallpaper backend
* `todo_manager.py` — reading and monitoring `todos.txt`
* `todo_renderer.py` — generating the Todo wallpaper

### `ui/`

Contains the graphical interface:

* `main_window.py` — main application window
* `monitor_card.py` — individual monitor configuration cards
* `theme.py` — system light/dark theme styling

## Monitor handling

The application does not assume that the order of monitors returned by different Windows APIs is identical.

Instead, it matches the physical monitor geometry reported by Windows with the monitor identifiers used by the Windows Desktop Wallpaper API.

On macOS, the app uses AppKit to enumerate displays and macOS display UUIDs to identify them.

## Configuration

The application creates a local `config.json` containing the selected Todo monitor, wallpaper paths, and saved restore information.

This file is intentionally not tracked by Git because the paths are specific to each user's computer.

Generated wallpaper images are stored in:

```text
generated/
```

These files are also ignored by Git.

## Todo format

Each non-empty line in `todos.txt` represents one Todo:

```text
First task
Second task
Third task
```

No special syntax is required.

## Technologies

* **Python**
* **PySide6 / Qt**
* **Pillow**
* **Windows Desktop Wallpaper API**
* **COM / `comtypes`** on Windows
* **AppKit / PyObjC** on macOS

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
