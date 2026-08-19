import os
import subprocess
import threading
import json
import time
import platform
import shutil
import tempfile
from pathlib import Path

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# ============================================================
# CONFIGURATION
# ============================================================

# Read Telegram token from Windows environment
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

# Your Telegram numeric user ID
ALLOWED_USER_ID = 7853551306

# OpenCode executable
OPENCODE_PATH = r"C:\Users\tyron\AppData\Roaming\npm\opencode.cmd"

# Starting directory
CURRENT_DIRECTORY = Path.home()

# Save the selected directory here
STATE_FILE = Path(
    r"C:\Users\tyron\Videos\opencode-telegram\state.json"
)

MAX_MESSAGE_LENGTH = 4000
PROCESS_TIMEOUT = 600

current_process = None
process_lock = threading.Lock()

pending_action = None

BOT_STARTED_AT = time.time()

notes = []

bg_counter = 0
background_tasks = {}
bg_lock = threading.Lock()


# ============================================================
# TOKEN CHECK
# ============================================================

if not TOKEN:
    raise RuntimeError(
        "TELEGRAM_BOT_TOKEN is not available to bot.py.\n\n"
        "Set it in PowerShell with:\n"
        '$env:TELEGRAM_BOT_TOKEN = "YOUR_TOKEN"'
    )


# ============================================================
# STATE
# ============================================================

def load_state():
    global CURRENT_DIRECTORY, notes

    try:
        if STATE_FILE.exists():
            data = json.loads(
                STATE_FILE.read_text(
                    encoding="utf-8"
                )
            )

            saved = data.get("current_directory")

            if saved:
                path = Path(saved)

                if path.exists() and path.is_dir():
                    CURRENT_DIRECTORY = path

            saved_notes = data.get("notes", [])

            if isinstance(saved_notes, list):
                notes[:] = saved_notes[-50:]

    except Exception as e:
        print(f"Could not load state: {e}")


def save_state():
    try:
        STATE_FILE.write_text(
            json.dumps(
                {
                    "current_directory": str(
                        CURRENT_DIRECTORY
                    ),
                    "notes": notes[-50:],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    except Exception as e:
        print(f"Could not save state: {e}")


# ============================================================
# AUTHORIZATION
# ============================================================

async def authorized(update: Update) -> bool:

    if not update.effective_user:
        return False

    user_id = update.effective_user.id

    print(
        f"Telegram user ID received: {user_id}"
    )

    if user_id != ALLOWED_USER_ID:

        if update.message:
            await update.message.reply_text(
                "Unauthorized."
            )

        return False

    return True


# ============================================================
# SEND LONG TELEGRAM MESSAGE
# ============================================================

async def send_long_message(
    update: Update,
    text: str,
):
    await send_long_to_target(
        update.message.reply_text,
        text,
    )


async def send_long_to_target(
    send_fn,
    text: str,
):

    if not text:
        text = "No output."

    while len(text) > MAX_MESSAGE_LENGTH:

        chunk = text[:MAX_MESSAGE_LENGTH]

        split_at = chunk.rfind("\n")

        if split_at > 1000:
            chunk = chunk[:split_at]

        await send_fn(chunk)

        text = text[len(chunk):]

    if text:
        await send_fn(text)


# ============================================================
# /START
# ============================================================

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    await update.message.reply_text(
        "🚀 OpenCode Telegram Agent is online.\n\n"
        "Use /help for commands.\n\n"
        f"Current folder:\n{CURRENT_DIRECTORY}"
    )


# ============================================================
# /HELP
# ============================================================

async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    await update.message.reply_text(
        """
🚀 OpenCode Telegram Agent

PROJECT

/open <path>
Switch to any Windows folder.

/pwd
Show current folder.

/files
List files.

/read <file>
Show file content.

/find <name>
Find files by name.

/grep <pattern>
Search file contents.

/head <file> [lines]
Show start of a file.

/tail <file> [lines]
Show end of a file (logs).

/tree [depth]
Folder tree.

GIT

/status /diff /log /branch
Repository info.

/pull /fetch
Sync with remote.

/checkout <branch>
Switch branch.

/stash [message] /stash_pop
Stash and restore changes.

/commit <msg> + /confirm_commit
Prepare and confirm a commit.

/push + /confirm_push
Prepare and confirm a push.

/reset + /confirm_reset
Prepare and confirm a hard reset.

/cancel
Cancel pending action.

TESTS

/test
Run tests.

OPENCODE

/model
Show model information.

/stop
Stop OpenCode.

SYSTEM

/screenshot
Take a screenshot of the PC.

/ps
Top processes.

/kill <pid>
Kill a process.

/ip
Local and public IP.

/ping <host>
Ping a host.

/lock
Lock the PC.

/shutdown + /confirm_shutdown
Schedule shutdown.

/restart + /confirm_restart
Schedule restart.

/abort_shutdown
Cancel scheduled shutdown.

/disk /sysinfo /uptime
System information.

POWER

/run <command>
Run a shell command.

/bg <command>
Run in background, get result later.

/bgs
List background tasks.

/bgkill <id>
Stop a background task.

/upload <path>
Send a file (folder gets zipped).

/download
Send any file to the bot — saved
to the current folder.

/note <text> /notes
Quick notes.

/id
Show your Telegram ID.

Normal text messages are sent to OpenCode.
"""
    )


# ============================================================
# /OPEN
# ============================================================

async def open_directory(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global CURRENT_DIRECTORY

    if not await authorized(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n\n"
            "/open C:\\Users\\tyron\\Videos\\my-project"
        )

        return

    requested = " ".join(context.args)

    requested = (
        requested
        .strip('"')
        .strip("'")
    )

    path = Path(requested).expanduser()

    try:
        path = path.resolve()
    except Exception as e:

        await update.message.reply_text(
            f"Could not resolve path:\n{e}"
        )

        return

    if not path.exists():

        await update.message.reply_text(
            f"❌ Path does not exist:\n{path}"
        )

        return

    if not path.is_dir():

        await update.message.reply_text(
            f"❌ Not a directory:\n{path}"
        )

        return

    CURRENT_DIRECTORY = path

    save_state()

    await update.message.reply_text(
        "✅ Folder changed.\n\n"
        f"{CURRENT_DIRECTORY}"
    )


# ============================================================
# /PWD
# ============================================================

async def pwd_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    await update.message.reply_text(
        f"📁 Current folder:\n\n"
        f"{CURRENT_DIRECTORY}"
    )


# ============================================================
# /FILES
# ============================================================

async def files_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    try:

        entries = sorted(
            CURRENT_DIRECTORY.iterdir(),
            key=lambda x: (
                not x.is_dir(),
                x.name.lower(),
            ),
        )

        if not entries:

            await update.message.reply_text(
                "Folder is empty."
            )

            return

        lines = []

        for entry in entries[:100]:

            if entry.is_dir():
                lines.append(
                    f"📁 {entry.name}"
                )
            else:
                lines.append(
                    f"📄 {entry.name}"
                )

        output = "\n".join(lines)

        if len(entries) > 100:
            output += "\n\n...first 100 entries."

        await send_long_message(
            update,
            output,
        )

    except Exception as e:

        await update.message.reply_text(
            f"Files error:\n{e}"
        )


# ============================================================
# /STATUS
# ============================================================

async def status_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    try:

        result = subprocess.run(
            [
                "git",
                "status",
                "--short",
                "--branch",
            ],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=60,
        )

        output = (
            result.stdout
            or result.stderr
            or "No Git output."
        )

        await send_long_message(
            update,
            f"📊 Git status:\n\n{output}",
        )

    except FileNotFoundError:

        await update.message.reply_text(
            "Git is not installed or unavailable."
        )

    except Exception as e:

        await update.message.reply_text(
            f"Git error:\n{e}"
        )


# ============================================================
# /DIFF
# ============================================================

async def diff_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    try:

        result = subprocess.run(
            [
                "git",
                "diff",
            ],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=60,
        )

        output = (
            result.stdout
            or result.stderr
            or "No Git changes."
        )

        await send_long_message(
            update,
            f"📝 Git diff:\n\n{output}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Git diff error:\n{e}"
        )


# ============================================================
# /TEST
# ============================================================

async def test_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    if (
        CURRENT_DIRECTORY / "package.json"
    ).exists():

        command = "npm test"

    elif (
        CURRENT_DIRECTORY / "pyproject.toml"
    ).exists():

        command = "pytest"

    elif (
        CURRENT_DIRECTORY / "pytest.ini"
    ).exists():

        command = "pytest"

    elif (
        CURRENT_DIRECTORY / "requirements.txt"
    ).exists():

        command = "pytest"

    else:

        await update.message.reply_text(
            "I couldn't automatically determine "
            "the test command."
        )

        return

    await update.message.reply_text(
        f"🧪 Running:\n{command}"
    )

    try:

        result = subprocess.run(
            command,
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=300,
            shell=True,
        )

        output = (
            result.stdout
            or result.stderr
            or "No test output."
        )

        await send_long_message(
            update,
            output,
        )

    except subprocess.TimeoutExpired:

        await update.message.reply_text(
            "Tests exceeded 5 minutes."
        )

    except Exception as e:

        await update.message.reply_text(
            f"Test error:\n{e}"
        )


# ============================================================
# /MODEL
# ============================================================

async def model_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    await update.message.reply_text(
        "🤖 OpenCode uses the model/provider "
        "configured in your OpenCode installation.\n\n"
        "The Telegram bot passes requests to OpenCode."
    )


# ============================================================
# /STOP
# ============================================================

async def stop_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global current_process

    if not await authorized(update):
        return

    with process_lock:

        if current_process is None:

            await update.message.reply_text(
                "No OpenCode process is running."
            )

            return

        try:

            current_process.terminate()

            current_process = None

            await update.message.reply_text(
                "🛑 OpenCode stopped."
            )

        except Exception as e:

            await update.message.reply_text(
                f"Could not stop OpenCode:\n{e}"
            )


# ============================================================
# NORMAL MESSAGE → OPENCODE
# ============================================================

async def opencode_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global current_process

    if not await authorized(update):
        return

    message = update.message.text

    await update.message.reply_text(
        "🧠 Sending request to OpenCode...\n\n"
        f"📁 {CURRENT_DIRECTORY}"
    )

    try:

        with process_lock:

            if current_process is not None:

                await update.message.reply_text(
                    "⚠️ OpenCode is already working.\n"
                    "Use /stop first."
                )

                return

            current_process = subprocess.Popen(
                [
                    OPENCODE_PATH,
                    "run",
                    message,
                ],
                cwd=str(CURRENT_DIRECTORY),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                shell=True,
            )

            process = current_process

        output, _ = process.communicate(
            timeout=PROCESS_TIMEOUT
        )

        with process_lock:
            current_process = None

        await send_long_message(
            update,
            output or "OpenCode returned no output.",
        )

    except subprocess.TimeoutExpired:

        with process_lock:

            if current_process:

                try:
                    current_process.kill()
                except Exception:
                    pass

            current_process = None

        await update.message.reply_text(
            "⏱️ OpenCode timed out and was stopped."
        )

    except Exception as e:

        with process_lock:
            current_process = None

        await update.message.reply_text(
            f"❌ OpenCode error:\n\n{e}"
        )


# ============================================================
# /LOG
# ============================================================

async def log_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    try:

        result = subprocess.run(
            [
                "git",
                "log",
                "--oneline",
                "-20",
            ],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=60,
        )

        output = (
            result.stdout
            or result.stderr
            or "No commits yet."
        )

        await send_long_message(
            update,
            f"📜 Recent commits:\n\n{output}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Git log error:\n{e}"
        )


# ============================================================
# /BRANCH
# ============================================================

async def branch_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    try:

        result = subprocess.run(
            ["git", "branch", "-a"],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=60,
        )

        output = (
            result.stdout
            or result.stderr
            or "No branches."
        )

        await send_long_message(
            update,
            f"🌿 Branches:\n\n{output}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Git branch error:\n{e}"
        )


# ============================================================
# /PULL
# ============================================================

async def pull_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    try:

        result = subprocess.run(
            ["git", "pull"],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=300,
        )

        output = (
            result.stdout
            or result.stderr
            or "Pull finished."
        )

        await send_long_message(
            update,
            f"⬇️ Git pull:\n\n{output}",
        )

    except subprocess.TimeoutExpired:

        await update.message.reply_text(
            "Pull exceeded 5 minutes."
        )

    except Exception as e:

        await update.message.reply_text(
            f"Git pull error:\n{e}"
        )


# ============================================================
# /COMMIT
# ============================================================

async def commit_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global pending_action

    if not await authorized(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n\n/commit <message>"
        )

        return

    message = " ".join(context.args)

    try:

        stage = subprocess.run(
            ["git", "add", "-A"],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=60,
        )

        if stage.returncode != 0:

            await update.message.reply_text(
                "❌ Staging failed:\n\n"
                f"{stage.stderr or stage.stdout}"
            )

            return

        stat = subprocess.run(
            ["git", "diff", "--cached", "--stat"],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=60,
        )

        staged = (
            stat.stdout
            or stat.stderr
            or "(no changes staged)"
        )

        pending_action = {
            "type": "commit",
            "message": message,
        }

        await send_long_message(
            update,
            "📦 Commit prepared:\n\n"
            f"📝 {message}\n\n"
            f"Staged changes:\n{staged}\n\n"
            "Run /confirm_commit to commit.\n"
            "Run /cancel to abort.",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Commit error:\n{e}"
        )


# ============================================================
# /CONFIRM_COMMIT
# ============================================================

async def confirm_commit_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global pending_action

    if not await authorized(update):
        return

    if (
        not pending_action
        or pending_action.get("type") != "commit"
    ):

        await update.message.reply_text(
            "No pending commit.\n"
            "Use /commit <message> first."
        )

        return

    message = pending_action["message"]

    pending_action = None

    try:

        result = subprocess.run(
            ["git", "commit", "-m", message],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=120,
        )

        output = (
            result.stdout
            or result.stderr
            or "Commit finished."
        )

        if result.returncode != 0:

            await update.message.reply_text(
                f"❌ Commit failed:\n\n{output}"
            )

            return

        await send_long_message(
            update,
            f"✅ Committed:\n\n{output}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Commit error:\n{e}"
        )


# ============================================================
# /PUSH
# ============================================================

async def push_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global pending_action

    if not await authorized(update):
        return

    try:

        branch = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=60,
        ).stdout.strip()

        commits = subprocess.run(
            [
                "git",
                "log",
                f"origin/{branch}..HEAD",
                "--oneline",
            ],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=60,
        )

        commits_output = (
            commits.stdout.strip()
            or commits.stderr.strip()
            or "No new commits to push."
        )

        pending_action = {"type": "push"}

        await send_long_message(
            update,
            "🚀 Push prepared:\n\n"
            f"Branch: {branch}\n\n"
            f"Commits to push:\n{commits_output}\n\n"
            "Run /confirm_push to push.\n"
            "Run /cancel to abort.",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Push error:\n{e}"
        )


# ============================================================
# /CONFIRM_PUSH
# ============================================================

async def confirm_push_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global pending_action

    if not await authorized(update):
        return

    if (
        not pending_action
        or pending_action.get("type") != "push"
    ):

        await update.message.reply_text(
            "No pending push.\n"
            "Use /push first."
        )

        return

    pending_action = None

    try:

        result = subprocess.run(
            ["git", "push"],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=300,
        )

        output = (
            result.stdout
            or result.stderr
            or "Push finished."
        )

        if result.returncode != 0:

            await update.message.reply_text(
                f"❌ Push failed:\n\n{output}"
            )

            return

        await send_long_message(
            update,
            f"✅ Pushed:\n\n{output}",
        )

    except subprocess.TimeoutExpired:

        await update.message.reply_text(
            "Push exceeded 5 minutes."
        )

    except Exception as e:

        await update.message.reply_text(
            f"Push error:\n{e}"
        )


# ============================================================
# /CANCEL
# ============================================================

async def cancel_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global pending_action

    if not await authorized(update):
        return

    if pending_action is None:

        await update.message.reply_text(
            "Nothing to cancel."
        )

        return

    action_type = pending_action.get("type")

    pending_action = None

    await update.message.reply_text(
        f"🚫 Cancelled pending {action_type}."
    )


# ============================================================
# /READ
# ============================================================

async def read_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n\n/read <file>"
        )

        return

    requested = (
        " ".join(context.args)
        .strip('"')
        .strip("'")
    )

    try:

        path = (
            CURRENT_DIRECTORY / requested
        ).resolve()

        if not path.exists():

            await update.message.reply_text(
                f"❌ File not found:\n{path}"
            )

            return

        if path.is_dir():

            await update.message.reply_text(
                f"❌ That is a folder, not a file:\n{path}"
            )

            return

        if path.stat().st_size > 200_000:

            await update.message.reply_text(
                "❌ File is too large to send "
                "(>200 KB)."
            )

            return

        content = path.read_text(
            encoding="utf-8",
            errors="replace",
        )

        await send_long_message(
            update,
            f"📄 {path}\n\n{content}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Read error:\n{e}"
        )


# ============================================================
# /FIND
# ============================================================

async def find_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n\n/find <name>"
        )

        return

    name = " ".join(context.args).lower()

    skipped = {
        ".git",
        ".venv",
        "node_modules",
        "__pycache__",
        ".next",
        ".cache",
        "dist",
        "build",
    }

    matches = []

    try:

        for entry in CURRENT_DIRECTORY.rglob("*"):

            if any(
                part in skipped
                for part in entry.parts
            ):
                continue

            if name in entry.name.lower():

                matches.append(
                    str(
                        entry.relative_to(
                            CURRENT_DIRECTORY
                        )
                    )
                )

            if len(matches) >= 100:
                break

        if not matches:

            await update.message.reply_text(
                f"🔍 No files matching:\n{name}"
            )

            return

        output = "\n".join(matches)

        if len(matches) >= 100:
            output += "\n\n...first 100 matches."

        await send_long_message(
            update,
            f"🔍 Matches:\n\n{output}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Find error:\n{e}"
        )


# ============================================================
# /GREP
# ============================================================

async def grep_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n\n/grep <pattern>"
        )

        return

    pattern = " ".join(context.args)

    try:

        result = subprocess.run(
            [
                "git",
                "grep",
                "-n",
                "-I",
                "--",
                pattern,
            ],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=120,
        )

        lines = result.stdout.splitlines()

        if not lines:

            await update.message.reply_text(
                "🔍 No matches."
            )

            return

        output = "\n".join(lines[:100])

        if len(lines) > 100:
            output += "\n\n...first 100 matches."

        await send_long_message(
            update,
            f"🔍 Search results:\n\n{output}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Grep error:\n{e}"
        )


# ============================================================
# /RUN
# ============================================================

async def run_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n\n/run <command>"
        )

        return

    command = " ".join(context.args)

    await update.message.reply_text(
        f"⚙️ Running:\n{command}"
    )

    try:

        result = subprocess.run(
            command,
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=PROCESS_TIMEOUT,
            shell=True,
        )

        output = (
            result.stdout
            or result.stderr
            or "No output."
        )

        if result.returncode != 0:

            output = (
                f"Exit code: {result.returncode}\n\n"
                f"{output}"
            )

        await send_long_message(
            update,
            f"⚙️ {command}\n\n{output}",
        )

    except subprocess.TimeoutExpired:

        await update.message.reply_text(
            "⏱️ Command exceeded 10 minutes "
            "and was stopped."
        )

    except Exception as e:

        await update.message.reply_text(
            f"❌ Command error:\n\n{e}"
        )


# ============================================================
# /FETCH
# ============================================================

async def fetch_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    try:

        result = subprocess.run(
            ["git", "fetch", "--all"],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=300,
        )

        output = (
            result.stdout
            or result.stderr
            or "Fetch finished."
        )

        await send_long_message(
            update,
            f"⬇️ Fetch:\n\n{output}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Git fetch error:\n{e}"
        )


# ============================================================
# /CHECKOUT
# ============================================================

async def checkout_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n\n/checkout <branch>"
        )

        return

    branch = " ".join(context.args)

    try:

        result = subprocess.run(
            ["git", "checkout", branch],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=120,
        )

        output = (
            result.stdout
            or result.stderr
            or "Checkout finished."
        )

        if result.returncode != 0:

            await update.message.reply_text(
                f"❌ Checkout failed:\n\n{output}"
            )

            return

        await send_long_message(
            update,
            f"✅ Switched branch:\n\n{output}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Checkout error:\n{e}"
        )


# ============================================================
# /STASH
# ============================================================

async def stash_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    args = ["git", "stash"]

    if context.args:
        args += [
            "push",
            "-m",
            " ".join(context.args),
        ]

    try:

        result = subprocess.run(
            args,
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=120,
        )

        output = (
            result.stdout
            or result.stderr
            or "Stash finished."
        )

        await send_long_message(
            update,
            f"📥 Stash:\n\n{output}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Stash error:\n{e}"
        )


# ============================================================
# /STASH_POP
# ============================================================

async def stash_pop_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    try:

        result = subprocess.run(
            ["git", "stash", "pop"],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=120,
        )

        output = (
            result.stdout
            or result.stderr
            or "Stash pop finished."
        )

        await send_long_message(
            update,
            f"📤 Stash pop:\n\n{output}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Stash pop error:\n{e}"
        )


# ============================================================
# /RESET
# ============================================================

async def reset_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global pending_action

    if not await authorized(update):
        return

    try:

        status = subprocess.run(
            ["git", "status", "--short"],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=60,
        ).stdout.strip()

        clean_dry = subprocess.run(
            ["git", "clean", "-nd"],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=60,
        ).stdout.strip()

        pending_action = {"type": "reset"}

        lines = [
            "⚠️ Hard reset prepared:\n\n"
            "This will discard ALL uncommitted "
            "changes and delete untracked files."
        ]

        if status:
            lines.append(
                f"\nModified / untracked:\n{status}"
            )

        if clean_dry:
            lines.append(
                f"\nWill be deleted:\n{clean_dry}"
            )

        lines.append(
            "\nRun /confirm_reset to proceed.\n"
            "Run /cancel to abort."
        )

        await send_long_message(
            update,
            "\n".join(lines),
        )

    except Exception as e:

        await update.message.reply_text(
            f"Reset error:\n{e}"
        )


# ============================================================
# /CONFIRM_RESET
# ============================================================

async def confirm_reset_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global pending_action

    if not await authorized(update):
        return

    if (
        not pending_action
        or pending_action.get("type") != "reset"
    ):

        await update.message.reply_text(
            "No pending reset.\n"
            "Use /reset first."
        )

        return

    pending_action = None

    try:

        result = subprocess.run(
            ["git", "reset", "--hard"],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=120,
        )

        output = (
            result.stdout
            or result.stderr
            or "Reset finished."
        )

        if result.returncode != 0:

            await update.message.reply_text(
                f"❌ Reset failed:\n\n{output}"
            )

            return

        clean = subprocess.run(
            ["git", "clean", "-fd"],
            cwd=str(CURRENT_DIRECTORY),
            capture_output=True,
            text=True,
            timeout=120,
        )

        clean_output = (
            clean.stdout
            or clean.stderr
            or ""
        )

        reply_text = (
            f"✅ Hard reset done:\n\n{output}"
        )

        if clean_output:
            reply_text += f"\n\nCleaned:\n{clean_output}"

        await send_long_message(
            update,
            reply_text,
        )

    except Exception as e:

        await update.message.reply_text(
            f"Reset error:\n{e}"
        )


# ============================================================
# /HEAD
# ============================================================

async def head_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n\n/head <file> [lines]"
        )

        return

    requested = (
        context.args[0]
        .strip('"')
        .strip("'")
    )

    lines_count = 50

    if len(context.args) > 1:

        try:
            lines_count = max(
                1,
                int(context.args[1]),
            )
        except ValueError:
            pass

    try:

        path = (
            CURRENT_DIRECTORY / requested
        ).resolve()

        if not path.exists():

            await update.message.reply_text(
                f"❌ File not found:\n{path}"
            )

            return

        if path.is_dir():

            await update.message.reply_text(
                f"❌ That is a folder, not a file:\n{path}"
            )

            return

        content = path.read_text(
            encoding="utf-8",
            errors="replace",
        )

        lines = content.splitlines()

        if len(lines) > lines_count:

            lines = lines[:lines_count]

            prefix = (
                f"📄 {path}\n\n"
                f"...first {lines_count} lines:\n\n"
            )

        else:

            prefix = f"📄 {path}\n\n"

        await send_long_message(
            update,
            prefix + "\n".join(lines),
        )

    except Exception as e:

        await update.message.reply_text(
            f"Head error:\n{e}"
        )


# ============================================================
# /TAIL
# ============================================================

async def tail_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n\n/tail <file> [lines]"
        )

        return

    requested = (
        context.args[0]
        .strip('"')
        .strip("'")
    )

    lines_count = 50

    if len(context.args) > 1:

        try:
            lines_count = max(
                1,
                int(context.args[1]),
            )
        except ValueError:
            pass

    try:

        path = (
            CURRENT_DIRECTORY / requested
        ).resolve()

        if not path.exists():

            await update.message.reply_text(
                f"❌ File not found:\n{path}"
            )

            return

        if path.is_dir():

            await update.message.reply_text(
                f"❌ That is a folder, not a file:\n{path}"
            )

            return

        content = path.read_text(
            encoding="utf-8",
            errors="replace",
        )

        lines = content.splitlines()

        if len(lines) > lines_count:

            lines = lines[-lines_count:]

            prefix = (
                f"📄 {path}\n\n"
                f"...last {lines_count} lines:\n\n"
            )

        else:

            prefix = f"📄 {path}\n\n"

        await send_long_message(
            update,
            prefix + "\n".join(lines),
        )

    except Exception as e:

        await update.message.reply_text(
            f"Tail error:\n{e}"
        )


# ============================================================
# /DISK
# ============================================================

async def disk_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    try:

        usage = shutil.disk_usage(
            str(CURRENT_DIRECTORY)
        )

        total = usage.total / (1024 ** 3)
        used = usage.used / (1024 ** 3)
        free = usage.free / (1024 ** 3)

        percent = (
            usage.used / usage.total * 100
        )

        await update.message.reply_text(
            "💾 Disk usage:\n\n"
            f"Total: {total:.1f} GB\n"
            f"Used:  {used:.1f} GB "
            f"({percent:.1f}%)\n"
            f"Free:  {free:.1f} GB"
        )

    except Exception as e:

        await update.message.reply_text(
            f"Disk error:\n{e}"
        )


# ============================================================
# /SYSINFO
# ============================================================

def get_ram_info():

    try:

        import ctypes

        class MEMORYSTATUSEX(
            ctypes.Structure
        ):

            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()

        stat.dwLength = ctypes.sizeof(
            MEMORYSTATUSEX
        )

        ctypes.windll.kernel32.GlobalMemoryStatusEx(
            ctypes.byref(stat)
        )

        total = (
            stat.ullTotalPhys / (1024 ** 3)
        )

        free = (
            stat.ullAvailPhys / (1024 ** 3)
        )

        return total, free

    except Exception:

        return None, None


async def sysinfo_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    try:

        total_ram, free_ram = get_ram_info()

        lines = [
            f"OS:       {platform.system()} "
            f"{platform.release()}",
            f"Machine:  {platform.machine()}",
            f"CPU:      {os.cpu_count()} cores",
            f"Python:   {platform.python_version()}",
            f"Folder:   {CURRENT_DIRECTORY}",
        ]

        if total_ram:
            lines.append(
                f"RAM:      {free_ram:.1f} / "
                f"{total_ram:.1f} GB free"
            )

        await update.message.reply_text(
            "🖥️ System info:\n\n"
            + "\n".join(lines)
        )

    except Exception as e:

        await update.message.reply_text(
            f"System info error:\n{e}"
        )


# ============================================================
# /UPTIME
# ============================================================

async def uptime_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    seconds = int(time.time() - BOT_STARTED_AT)

    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)

    await update.message.reply_text(
        "⏱️ Bot uptime: "
        f"{days}d {hours}h {minutes}m {secs}s"
    )


# ============================================================
# /ID
# ============================================================

async def id_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    user = update.effective_user

    await update.message.reply_text(
        f"🆔 Your Telegram ID:\n\n{user.id}\n\n"
        f"Name: {user.full_name}"
    )


# ============================================================
# /NOTE
# ============================================================

async def note_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global notes

    if not await authorized(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n\n/note <text>"
        )

        return

    text = " ".join(context.args)

    notes.append(
        {
            "time": time.strftime(
                "%Y-%m-%d %H:%M"
            ),
            "text": text,
        }
    )

    if len(notes) > 50:
        del notes[0]

    save_state()

    await update.message.reply_text(
        "📝 Note saved."
    )


# ============================================================
# /NOTES
# ============================================================

async def notes_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    if not notes:

        await update.message.reply_text(
            "No notes yet.\n"
            "Use /note <text> to add one."
        )

        return

    lines = [
        f"{i + 1}. [{n['time']}] {n['text']}"
        for i, n in enumerate(
            reversed(notes)
        )
    ]

    await send_long_message(
        update,
        "🗒️ Notes:\n\n" + "\n".join(lines),
    )


# ============================================================
# /BG — BACKGROUND TASK
# ============================================================

async def bg_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global bg_counter

    if not await authorized(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n\n/bg <command>"
        )

        return

    command = " ".join(context.args)

    chat_id = update.effective_chat.id

    with bg_lock:

        bg_counter += 1

        task_id = bg_counter

        background_tasks[task_id] = {
            "command": command,
            "process": None,
        }

    application = context.application

    def worker():

        output = ""

        try:

            process = subprocess.Popen(
                command,
                cwd=str(CURRENT_DIRECTORY),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                shell=True,
            )

            with bg_lock:

                if task_id in background_tasks:
                    background_tasks[task_id][
                        "process"
                    ] = process

            try:

                output, _ = process.communicate(
                    timeout=3600
                )

            except subprocess.TimeoutExpired:

                process.kill()

                output = (
                    "⏱️ Task exceeded 1 hour "
                    "and was stopped."
                )

            if process.returncode not in (
                None,
                0,
            ):

                output = (
                    f"Exit code: {process.returncode}\n\n"
                    f"{output or 'No output.'}"
                )

        except Exception as e:

            output = f"❌ Task error:\n\n{e}"

        application.create_task(
            send_bg_result(
                application,
                chat_id,
                task_id,
                command,
                output,
            )
        )

    thread = threading.Thread(
        target=worker,
        daemon=True,
    )

    thread.start()

    await update.message.reply_text(
        "⏳ Task started in background:\n\n"
        f"#{task_id} {command}\n\n"
        "You will get the result when it "
        "finishes.\n/bgs to list, "
        "/bgkill <id> to stop."
    )


async def send_bg_result(
    application,
    chat_id,
    task_id,
    command,
    output,
):

    with bg_lock:
        background_tasks.pop(
            task_id,
            None,
        )

    async def send(chunk):
        await application.bot.send_message(
            chat_id=chat_id,
            text=chunk,
        )

    await send_long_to_target(
        send,
        f"✅ Task #{task_id} finished:\n\n"
        f"{command}\n\n{output}",
    )


# ============================================================
# /BGS — LIST BACKGROUND TASKS
# ============================================================

async def bgs_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    with bg_lock:
        items = list(background_tasks.items())

    if not items:

        await update.message.reply_text(
            "No background tasks running."
        )

        return

    lines = [
        f"#{tid} {task['command']}"
        for tid, task in items
    ]

    await update.message.reply_text(
        "⏳ Background tasks:\n\n"
        + "\n".join(lines)
    )


# ============================================================
# /BGKILL — STOP BACKGROUND TASK
# ============================================================

async def bgkill_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    if (
        not context.args
        or not context.args[0].isdigit()
    ):

        await update.message.reply_text(
            "Usage:\n\n/bgkill <task_id>"
        )

        return

    task_id = int(context.args[0])

    with bg_lock:
        task = background_tasks.get(task_id)

    if not task:

        await update.message.reply_text(
            f"No background task #{task_id}."
        )

        return

    process = task["process"]

    if process:

        try:

            process.terminate()

            await update.message.reply_text(
                f"🛑 Task #{task_id} terminated."
            )

        except Exception as e:

            await update.message.reply_text(
                f"Could not stop task:\n{e}"
            )

    else:

        await update.message.reply_text(
            f"Task #{task_id} is starting or "
            "already finished."
        )


# ============================================================
# /UPLOAD — SEND FILE TO TELEGRAM
# ============================================================

async def upload_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n\n/upload <path>"
        )

        return

    requested = (
        " ".join(context.args)
        .strip('"')
        .strip("'")
    )

    try:

        path = (
            CURRENT_DIRECTORY / requested
        ).resolve()

        if not path.exists():

            await update.message.reply_text(
                f"❌ Path does not exist:\n{path}"
            )

            return

        temp_zip = None

        if path.is_dir():

            await update.message.reply_text(
                f"📦 Zipping folder...\n{path.name}"
            )

            zip_base = Path(tempfile.gettempdir()) / (
                f"telegram_{int(time.time())}"
            )

            shutil.make_archive(
                str(zip_base),
                "zip",
                root_dir=str(path.parent),
                base_dir=path.name,
            )

            temp_zip = zip_base.with_suffix(".zip")

            send_path = temp_zip
            filename = f"{path.name}.zip"
            caption = (
                f"📦 Folder: {path.name}"
            )

        else:

            send_path = path
            filename = path.name
            caption = f"📄 {path.name}"

        if send_path.stat().st_size > 49_000_000:

            await update.message.reply_text(
                "❌ File is larger than the "
                "49 MB Telegram limit."
            )

            if temp_zip:
                temp_zip.unlink(
                    missing_ok=True
                )

            return

        with open(
            str(send_path),
            "rb",
        ) as f:

            await update.message.reply_document(
                document=f,
                filename=filename,
                caption=caption,
            )

        if temp_zip:
            temp_zip.unlink(missing_ok=True)

    except Exception as e:

        await update.message.reply_text(
            f"Upload error:\n{e}"
        )


# ============================================================
# DOCUMENT RECEIVED — SAVE TO CURRENT FOLDER
# ============================================================

async def document_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    doc = update.message.document

    if (
        doc.file_size
        and doc.file_size > 50_000_000
    ):

        await update.message.reply_text(
            "❌ File is larger than 50 MB."
        )

        return

    filename = Path(
        doc.file_name or "download"
    ).name

    dest = CURRENT_DIRECTORY / filename

    try:

        file = await context.bot.get_file(
            doc.file_id
        )

        await file.download_to_drive(
            str(dest)
        )

        size_mb = (
            doc.file_size / (1024 ** 2)
            if doc.file_size
            else 0
        )

        await update.message.reply_text(
            f"✅ Saved to:\n{dest}\n\n"
            f"📄 {filename} ({size_mb:.2f} MB)"
        )

    except Exception as e:

        await update.message.reply_text(
            f"❌ Download error:\n{e}"
        )


# ============================================================
# /SCREENSHOT
# ============================================================

async def screenshot_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    shot_path = Path(tempfile.gettempdir()) / (
        f"telegram_shot_{int(time.time())}.png"
    )

    script = (
        "Add-Type -AssemblyName System.Windows.Forms;\n"
        "Add-Type -AssemblyName System.Drawing;\n"
        "$bounds = "
        "[System.Windows.Forms.Screen]::PrimaryScreen.Bounds;\n"
        "$bmp = New-Object System.Drawing.Bitmap "
        "$bounds.Width, $bounds.Height;\n"
        "$g = [System.Drawing.Graphics]::FromImage($bmp);\n"
        "$g.CopyFromScreen($bounds.Location, "
        "[System.Drawing.Point]::Empty, $bounds.Size);\n"
        f'$bmp.Save("{shot_path}", '
        "[System.Drawing.Imaging.ImageFormat]::Png);\n"
        "$g.Dispose();\n"
        "$bmp.Dispose()"
    )

    await update.message.reply_text(
        "📸 Taking screenshot..."
    )

    try:

        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )

        if result.returncode != 0:

            await update.message.reply_text(
                f"❌ Screenshot failed:\n\n"
                f"{result.stderr or result.stdout}"
            )

            return

        if not shot_path.exists():

            await update.message.reply_text(
                "❌ Screenshot file was not created."
            )

            return

        with open(
            str(shot_path),
            "rb",
        ) as f:

            await update.message.reply_photo(
                photo=f
            )

        shot_path.unlink(missing_ok=True)

    except Exception as e:

        await update.message.reply_text(
            f"Screenshot error:\n{e}"
        )

        shot_path.unlink(missing_ok=True)


# ============================================================
# /PS — TOP PROCESSES
# ============================================================

async def ps_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    script = (
        "Get-Process | "
        "Sort-Object WorkingSet64 -Descending | "
        "Select-Object -First 20 "
        "@{n='PID';e={$_.Id}},ProcessName,"
        "@{n='RAM(MB)';e={[math]::Round($_.WorkingSet64/1MB,0)}},"
        "@{n='CPU(s)';e={[math]::Round($_.CPU,0)}} | "
        "Format-Table -AutoSize | "
        "Out-String -Width 220"
    )

    try:

        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )

        output = (
            result.stdout
            or result.stderr
            or "No process output."
        )

        await send_long_message(
            update,
            f"🔄 Top processes:\n\n{output}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Process error:\n{e}"
        )


# ============================================================
# /KILL — KILL A PROCESS
# ============================================================

async def kill_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    if (
        not context.args
        or not context.args[0].isdigit()
    ):

        await update.message.reply_text(
            "Usage:\n\n/kill <pid>\n\n"
            "Get PIDs with /ps."
        )

        return

    pid = int(context.args[0])

    try:

        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                f"Stop-Process -Id {pid} "
                "-Force -ErrorAction Stop",
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )

        if result.returncode != 0:

            await update.message.reply_text(
                f"❌ Could not kill process {pid}:\n\n"
                f"{result.stderr or result.stdout}"
            )

            return

        await update.message.reply_text(
            f"💀 Process {pid} killed."
        )

    except Exception as e:

        await update.message.reply_text(
            f"Kill error:\n{e}"
        )


# ============================================================
# /TREE — FOLDER TREE
# ============================================================

SKIPPED_DIRS = {
    ".git",
    ".venv",
    "node_modules",
    "__pycache__",
    ".next",
    ".cache",
    "dist",
    "build",
    ".idea",
    ".vscode",
}


def build_tree(
    directory,
    depth,
    lines,
    prefix="",
):

    if depth < 0 or len(lines) >= 300:
        return

    try:

        entries = sorted(
            directory.iterdir(),
            key=lambda x: (
                not x.is_dir(),
                x.name.lower(),
            ),
        )

    except Exception:
        return

    for index, entry in enumerate(entries):

        if len(lines) >= 300:
            break

        is_last = index == len(entries) - 1

        connector = (
            "└── " if is_last else "├── "
        )

        suffix = "/" if entry.is_dir() else ""

        lines.append(
            f"{prefix}{connector}"
            f"{entry.name}{suffix}"
        )

        if (
            entry.is_dir()
            and depth > 0
            and entry.name not in SKIPPED_DIRS
        ):

            build_tree(
                entry,
                depth - 1,
                lines,
                prefix + (
                    "    " if is_last else "│   "
                ),
            )


async def tree_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    depth = 3

    if context.args:

        try:
            depth = max(
                1,
                int(context.args[0]),
            )
        except ValueError:
            pass

    lines = [
        f"🌳 {CURRENT_DIRECTORY}"
    ]

    build_tree(
        CURRENT_DIRECTORY,
        depth,
        lines,
    )

    if len(lines) >= 300:
        lines.append(
            "\n...first 300 entries."
        )

    await send_long_message(
        update,
        "\n".join(lines),
    )


# ============================================================
# /IP
# ============================================================

async def ip_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    script = (
        "$ips = (Get-NetIPAddress "
        "-AddressFamily IPv4 -ErrorAction SilentlyContinue | "
        "Where-Object { $_.IPAddress -notlike '127.*' "
        "-and $_.IPAddress -notlike '169.254.*' } | "
        "Select-Object -ExpandProperty IPAddress) "
        "-join ', ';\n"
        "$pub = 'unavailable';\n"
        "try { $pub = (Invoke-RestMethod "
        "-Uri 'https://api.ipify.org' "
        "-TimeoutSec 5) } catch {};\n"
        'Write-Output ("Local IPs: " + $ips);\n'
        'Write-Output ("Public IP: " + $pub)'
    )

    try:

        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )

        output = (
            result.stdout
            or result.stderr
            or "No IP output."
        )

        await send_long_message(
            update,
            f"🌐 Network:\n\n{output}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"IP error:\n{e}"
        )


# ============================================================
# /PING
# ============================================================

async def ping_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    if not context.args:

        await update.message.reply_text(
            "Usage:\n\n/ping <host>"
        )

        return

    host = " ".join(context.args)

    try:

        result = subprocess.run(
            ["ping", "-n", "4", host],
            capture_output=True,
            text=True,
            timeout=120,
        )

        output = (
            result.stdout
            or result.stderr
            or "No ping output."
        )

        await send_long_message(
            update,
            f"📡 Ping {host}:\n\n{output}",
        )

    except Exception as e:

        await update.message.reply_text(
            f"Ping error:\n{e}"
        )


# ============================================================
# /LOCK
# ============================================================

async def lock_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    try:

        subprocess.Popen(
            [
                "rundll32.exe",
                "user32.dll",
                "LockWorkStation",
            ]
        )

        await update.message.reply_text(
            "🔒 PC locked."
        )

    except Exception as e:

        await update.message.reply_text(
            f"Lock error:\n{e}"
        )


# ============================================================
# /SHUTDOWN
# ============================================================

async def shutdown_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global pending_action

    if not await authorized(update):
        return

    pending_action = {"type": "shutdown"}

    await update.message.reply_text(
        "⚠️ Shutdown prepared.\n\n"
        "Run /confirm_shutdown to schedule it.\n"
        "Run /cancel to abort."
    )


async def confirm_shutdown_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global pending_action

    if not await authorized(update):
        return

    if (
        not pending_action
        or pending_action.get("type") != "shutdown"
    ):

        await update.message.reply_text(
            "No pending shutdown.\n"
            "Use /shutdown first."
        )

        return

    pending_action = None

    try:

        result = subprocess.run(
            [
                "shutdown",
                "/s",
                "/t",
                "60",
                "/c",
                "Scheduled from Telegram.",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )

        if result.returncode != 0:

            await update.message.reply_text(
                f"❌ Shutdown failed:\n\n"
                f"{result.stderr or result.stdout}"
            )

            return

        await update.message.reply_text(
            "🖥️ Shutdown scheduled in 60 seconds.\n"
            "/abort_shutdown to cancel."
        )

    except Exception as e:

        await update.message.reply_text(
            f"Shutdown error:\n{e}"
        )


# ============================================================
# /RESTART
# ============================================================

async def restart_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global pending_action

    if not await authorized(update):
        return

    pending_action = {"type": "restart"}

    await update.message.reply_text(
        "⚠️ Restart prepared.\n\n"
        "Run /confirm_restart to schedule it.\n"
        "Run /cancel to abort."
    )


async def confirm_restart_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    global pending_action

    if not await authorized(update):
        return

    if (
        not pending_action
        or pending_action.get("type") != "restart"
    ):

        await update.message.reply_text(
            "No pending restart.\n"
            "Use /restart first."
        )

        return

    pending_action = None

    try:

        result = subprocess.run(
            [
                "shutdown",
                "/r",
                "/t",
                "60",
                "/c",
                "Scheduled from Telegram.",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )

        if result.returncode != 0:

            await update.message.reply_text(
                f"❌ Restart failed:\n\n"
                f"{result.stderr or result.stdout}"
            )

            return

        await update.message.reply_text(
            "🔄 Restart scheduled in 60 seconds.\n"
            "/abort_shutdown to cancel."
        )

    except Exception as e:

        await update.message.reply_text(
            f"Restart error:\n{e}"
        )


# ============================================================
# /ABORT_SHUTDOWN
# ============================================================

async def abort_shutdown_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    if not await authorized(update):
        return

    try:

        result = subprocess.run(
            ["shutdown", "/a"],
            capture_output=True,
            text=True,
            timeout=30,
        )

        if result.returncode != 0:

            await update.message.reply_text(
                "No shutdown/restart scheduled "
                "to abort."
            )

            return

        await update.message.reply_text(
            "✅ Scheduled shutdown/restart "
            "cancelled."
        )

    except Exception as e:

        await update.message.reply_text(
            f"Abort error:\n{e}"
        )


# ============================================================
# MAIN
# ============================================================

def main():

    load_state()

    app = (
        Application
        .builder()
        .token(TOKEN)
        .build()
    )

    app.add_handler(
        CommandHandler("start", start)
    )

    app.add_handler(
        CommandHandler("help", help_command)
    )

    app.add_handler(
        CommandHandler("open", open_directory)
    )

    app.add_handler(
        CommandHandler("pwd", pwd_command)
    )

    app.add_handler(
        CommandHandler("files", files_command)
    )

    app.add_handler(
        CommandHandler("status", status_command)
    )

    app.add_handler(
        CommandHandler("diff", diff_command)
    )

    app.add_handler(
        CommandHandler("log", log_command)
    )

    app.add_handler(
        CommandHandler("branch", branch_command)
    )

    app.add_handler(
        CommandHandler("pull", pull_command)
    )

    app.add_handler(
        CommandHandler("commit", commit_command)
    )

    app.add_handler(
        CommandHandler(
            "confirm_commit",
            confirm_commit_command,
        )
    )

    app.add_handler(
        CommandHandler("push", push_command)
    )

    app.add_handler(
        CommandHandler(
            "confirm_push",
            confirm_push_command,
        )
    )

    app.add_handler(
        CommandHandler("cancel", cancel_command)
    )

    app.add_handler(
        CommandHandler("read", read_command)
    )

    app.add_handler(
        CommandHandler("find", find_command)
    )

    app.add_handler(
        CommandHandler("grep", grep_command)
    )

    app.add_handler(
        CommandHandler("run", run_command)
    )

    app.add_handler(
        CommandHandler("fetch", fetch_command)
    )

    app.add_handler(
        CommandHandler("checkout", checkout_command)
    )

    app.add_handler(
        CommandHandler("stash", stash_command)
    )

    app.add_handler(
        CommandHandler("stash_pop", stash_pop_command)
    )

    app.add_handler(
        CommandHandler("reset", reset_command)
    )

    app.add_handler(
        CommandHandler(
            "confirm_reset",
            confirm_reset_command,
        )
    )

    app.add_handler(
        CommandHandler("head", head_command)
    )

    app.add_handler(
        CommandHandler("tail", tail_command)
    )

    app.add_handler(
        CommandHandler("disk", disk_command)
    )

    app.add_handler(
        CommandHandler("sysinfo", sysinfo_command)
    )

    app.add_handler(
        CommandHandler("uptime", uptime_command)
    )

    app.add_handler(
        CommandHandler("id", id_command)
    )

    app.add_handler(
        CommandHandler("note", note_command)
    )

    app.add_handler(
        CommandHandler("notes", notes_command)
    )

    app.add_handler(
        CommandHandler("bg", bg_command)
    )

    app.add_handler(
        CommandHandler("bgs", bgs_command)
    )

    app.add_handler(
        CommandHandler("bgkill", bgkill_command)
    )

    app.add_handler(
        CommandHandler("upload", upload_command)
    )

    app.add_handler(
        CommandHandler(
            "screenshot",
            screenshot_command,
        )
    )

    app.add_handler(
        CommandHandler("ps", ps_command)
    )

    app.add_handler(
        CommandHandler("kill", kill_command)
    )

    app.add_handler(
        CommandHandler("tree", tree_command)
    )

    app.add_handler(
        CommandHandler("ip", ip_command)
    )

    app.add_handler(
        CommandHandler("ping", ping_command)
    )

    app.add_handler(
        CommandHandler("lock", lock_command)
    )

    app.add_handler(
        CommandHandler(
            "shutdown",
            shutdown_command,
        )
    )

    app.add_handler(
        CommandHandler(
            "confirm_shutdown",
            confirm_shutdown_command,
        )
    )

    app.add_handler(
        CommandHandler(
            "restart",
            restart_command,
        )
    )

    app.add_handler(
        CommandHandler(
            "confirm_restart",
            confirm_restart_command,
        )
    )

    app.add_handler(
        CommandHandler(
            "abort_shutdown",
            abort_shutdown_command,
        )
    )

    app.add_handler(
        MessageHandler(
            filters.DOCUMENT,
            document_message,
        )
    )

    app.add_handler(
        CommandHandler("test", test_command)
    )

    app.add_handler(
        CommandHandler("model", model_command)
    )

    app.add_handler(
        CommandHandler("stop", stop_command)
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            opencode_message,
        )
    )

    print(
        "=========================================="
    )
    print(
        " OpenCode Telegram Agent"
    )
    print(
        "=========================================="
    )
    print(
        f"Project: {CURRENT_DIRECTORY}"
    )
    print(
        "Telegram bot is running..."
    )
    print(
        "=========================================="
    )

    app.run_polling()


if __name__ == "__main__":
    main()