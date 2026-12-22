"""User-approved local file organization, scheduled handoffs and macOS reminders."""
from datetime import datetime, timezone, timedelta
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from .connections import APPS



def reminder_plan(question):
    """Prepare a relative local reminder from a narrowly interpreted text or voice request."""
    numbers = {"one":1,"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9,"ten":10}
    quantity = r"(\d{1,4}|one|two|three|four|five|six|seven|eight|nine|ten)"
    unit = r"(minutes?|hours?|days?)"
    start = re.fullmatch(r"(?:please\s+)?remind me in "+quantity+r"\s+"+unit+r"\s+to\s+(.+?)[.!]?",question.strip(),re.I)
    end = re.fullmatch(r"(?:please\s+)?remind me to\s+(.+?)\s+in\s+"+quantity+r"\s+"+unit+r"[.!]?",question.strip(),re.I)
    if not start and not end:
        return None
    if start:
        count, span, title = start.groups()
    else:
        title, count, span = end.groups()
    n = int(count) if count.isdigit() else numbers[count.lower()]
    seconds = n * {"minute":60,"hour":3600,"day":86400}[span.lower().rstrip("s")]
    if not 0 < seconds < 366*86400:
        raise ValueError("Choose a reminder time within one year.")
    title = ComputerAssistant.title(title)
    due = datetime.now(timezone.utc)+timedelta(seconds=seconds)
    return dict(answer="Local reminder prepared: "+title+". Confirm scheduling below.",
                task_type="computer",model_name="ATLAS Computer",
                computer_plan=dict(op="schedule",title=title,due=due.isoformat(),app=""))


class ComputerAssistant:
    def __init__(self, state, runner=None, platform=None):
        self.db = state / "computer.sqlite3"
        self.runner = runner or subprocess.run
        self.platform = platform or sys.platform
        self.lock = threading.RLock()
        self.previews = {}
        with self.connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS schedules (id TEXT PRIMARY KEY, title TEXT, due REAL, app TEXT, dismissed INTEGER DEFAULT 0)")

    def connect(self):
        return sqlite3.connect(self.db, timeout=5)

    def status(self):
        now = time.time()
        with self.connect() as conn:
            rows = conn.execute("SELECT id,title,due,app FROM schedules WHERE dismissed=0 ORDER BY due LIMIT 200").fetchall()
        return dict(schedules=[dict(id=i, title=t, due=datetime.fromtimestamp(d, timezone.utc).isoformat(), app=a,
                                    ready=d <= now) for i,t,d,a in rows], native_available=self.platform == "darwin")

    @staticmethod
    def root(value):
        if not isinstance(value, str) or not value or len(value) > 1024:
            raise ValueError("Enter an absolute folder path.")
        path = Path(value).expanduser()
        if not path.is_absolute():
            raise ValueError("Enter an absolute folder path.")
        path = path.resolve(strict=True)
        if not path.is_dir() or path == Path("/"):
            raise ValueError("Choose a specific local folder.")
        return path

    @staticmethod
    def inside(root, value, must_exist=True):
        if not isinstance(value, str) or not value or len(value) > 1024:
            raise ValueError("Enter a relative path.")
        relative = Path(value)
        if relative.is_absolute() or ".." in relative.parts or relative == Path("."):
            raise ValueError("Paths must remain inside the selected folder.")
        target = root / relative
        # Disallow symlink components, including links pointing back into the root.
        probe = root
        for part in relative.parts:
            probe = probe / part
            if probe.is_symlink():
                raise ValueError("Symbolic links are excluded from file organization.")
        destination = target.resolve(strict=must_exist)
        if not destination.is_relative_to(root):
            raise ValueError("Paths must remain inside the selected folder.")
        return destination

    def search(self, root_value, query):
        root = self.root(root_value)
        if not isinstance(query, str) or not query.strip() or len(query) > 100:
            raise ValueError("Enter a filename or extension of up to 100 characters.")
        query = query.casefold().strip()
        matches, visited, started = [], 0, time.monotonic()
        pending = [root]
        limited = False
        while pending and not limited:
            folder = pending.pop()
            try:
                with os.scandir(folder) as entries:
                    for entry in entries:
                        visited += 1
                        if visited >= 5000 or time.monotonic()-started > 4 or len(matches) >= 50:
                            limited = True
                            break
                        if entry.name.startswith(".") or entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False) and query in entry.name.casefold():
                            matches.append(dict(path=str(Path(entry.path).relative_to(root)), size=entry.stat(follow_symlinks=False).st_size))
            except OSError:
                continue
        return dict(root=str(root), matches=sorted(matches, key=lambda m:m["path"].casefold()), scanned=visited, limited=limited)

    def preview_move(self, root_value, source, folder):
        root = self.root(root_value)
        path = self.inside(root, source)
        target_folder = self.inside(root, folder, must_exist=False)
        if not path.is_file() or path.is_symlink():
            raise ValueError("Choose an existing regular file.")
        dest = target_folder / path.name
        if dest.exists() or dest.is_symlink() or path == dest:
            raise ValueError("Destination already exists. Nothing was changed.")
        if target_folder.exists() and not target_folder.is_dir():
            raise ValueError("Destination must be a folder.")
        token = uuid.uuid4().hex
        stat = path.stat()
        with self.lock:
            now = time.monotonic()
            self.previews = {k:v for k,v in self.previews.items() if v[0] > now}
            if len(self.previews) >= 100:
                raise ValueError("Too many pending move previews.")
            self.previews[token] = (now+300, root, source, folder, stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size)
        return dict(token=token, source=str(path), destination=str(dest))

    def move(self, token):
        if not isinstance(token, str):
            raise ValueError("Invalid move approval.")
        with self.lock:
            preview = self.previews.pop(token, None)
            if not preview or preview[0] <= time.monotonic():
                raise ValueError("Move preview expired. Prepare it again.")
            _, root, source, folder, device, inode, modified, size = preview
            path = self.inside(root, source)
            target = self.inside(root, folder, must_exist=False)
            stat = path.stat()
            if (stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size) != (device, inode, modified, size):
                raise ValueError("The selected file changed. Prepare a new preview.")
            target.mkdir(parents=True, exist_ok=True)
            target = self.inside(root, folder)
            dest = target / path.name
            # A hard link has no overwrite semantics. Move only regular files within one filesystem.
            os.link(path, dest, follow_symlinks=False)
            try:
                if not os.path.samefile(path, dest):
                    raise OSError("File changed while moving.")
                path.unlink()
            except OSError:
                dest.unlink(missing_ok=True)
                raise
        return dict(status="moved", destination=str(dest))

    @staticmethod
    def date(value):
        if not isinstance(value, str) or len(value) > 50:
            raise ValueError("Choose a date and time.")
        try:
            date = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if date.tzinfo is None:
                raise ValueError()
            return date
        except ValueError:
            raise ValueError("Choose a valid date and time with timezone.")

    @staticmethod
    def title(value):
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= 200:
            raise ValueError("Enter a title between 1 and 200 characters.")
        return value.strip()

    def schedule(self, data):
        title, due = self.title(data.get("title")), self.date(data.get("due"))
        if not time.time() < due.timestamp() < time.time()+366*86400:
            raise ValueError("Choose a future date within one year.")
        app = data.get("app") or ""
        if not isinstance(app, str) or (app and app not in APPS):
            raise ValueError("Choose a supported app.")
        with self.connect() as conn:
            if conn.execute("SELECT COUNT(*) FROM schedules WHERE dismissed=0").fetchone()[0] >= 200:
                raise ValueError("Dismiss old scheduled items first.")
            conn.execute("INSERT INTO schedules VALUES (?,?,?,?,0)", (uuid.uuid4().hex,title,due.timestamp(),app))
        return self.status()

    def dismiss(self, key):
        if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{32}", key):
            raise ValueError("Invalid scheduled item.")
        with self.connect() as conn:
            conn.execute("DELETE FROM schedules WHERE id=?", (key,))
        return self.status()

    def native(self, data):
        if self.platform != "darwin":
            raise ValueError("Native Calendar and Reminders require macOS.")
        kind = data.get("kind")
        title = self.title(data.get("title"))
        collection = self.title(data.get("collection"))
        start = self.date(data.get("due"))
        date_args = lambda date: [str(x) for x in (date.astimezone().year,date.astimezone().month,date.astimezone().day,date.astimezone().hour,date.astimezone().minute)]
        common = """
on dateFromArgs(argv, argumentIndex)
    set d to current date
    set day of d to 1
    set year of d to (item argumentIndex of argv as integer)
    set month of d to (item (argumentIndex + 1) of argv as integer)
    set day of d to (item (argumentIndex + 2) of argv as integer)
    set hours of d to (item (argumentIndex + 3) of argv as integer)
    set minutes of d to (item (argumentIndex + 4) of argv as integer)
    set seconds of d to 0
    return d
end dateFromArgs
"""
        if kind == "calendar":
            end = self.date(data.get("end"))
            if not 0 < (end-start).total_seconds() <= 31*86400:
                raise ValueError("Event end must be after its start and within 31 days.")
            script = common + """
on run argv
    set titleText to item 1 of argv
    set collectionName to item 2 of argv
    set begins to my dateFromArgs(argv, 3)
    set endsAt to my dateFromArgs(argv, 8)
    tell application "Calendar"
        tell calendar collectionName to make new event with properties {summary:titleText, start date:begins, end date:endsAt}
    end tell
end run
"""
            args = [title, collection, *date_args(start), *date_args(end)]
        elif kind == "reminder":
            script = common + """
on run argv
    set titleText to item 1 of argv
    set collectionName to item 2 of argv
    set dueAt to my dateFromArgs(argv, 3)
    tell application "Reminders"
        tell list collectionName to make new reminder with properties {name:titleText, due date:dueAt}
    end tell
end run
"""
            args = [title, collection, *date_args(start)]
        else:
            raise ValueError("Choose Calendar or Reminders.")
        try:
            self.runner(["/usr/bin/osascript", "-e", script, *args], check=True, timeout=30, capture_output=True, shell=False)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("macOS did not confirm creation. Check Automation permission and the exact calendar/list name before retrying.") from exc
        return dict(status="created", kind=kind)

    def update(self, data):
        action = data.get("op")
        try:
            if action == "search": return self.search(data.get("root"), data.get("query"))
            if action == "move_preview": return self.preview_move(data.get("root"), data.get("source"), data.get("folder"))
            if action == "move_apply": return self.move(data.get("token"))
            if action == "schedule": return self.schedule(data)
            if action == "dismiss": return self.dismiss(data.get("id"))
            if action == "native": return self.native(data)
        except OSError as exc:
            raise ValueError("The local file or folder is unavailable, or the destination already exists.") from exc
        raise ValueError("Unknown computer assistant action.")
