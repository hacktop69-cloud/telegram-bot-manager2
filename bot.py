#!/usr/bin/env python3
# ============================================================
# ADVANCED TELEGRAM VPS BOT MANAGER
# Fixed: Background Process, Stop, Restart, Python Logs
# ============================================================

import os
import sys
import time
import signal
import shutil
import subprocess
import zipfile
import html
import json
from pathlib import Path

# ============================================================
# CONFIGURATION
# ============================================================

BOT_TOKEN = os.getenv("7864775009:AAFv3hzaMkRVGtmIeOGGvlNramzhhxoimEY", "7864775009:AAFv3hzaMkRVGtmIeOGGvlNramzhhxoimEY").strip()
ADMIN_ID = 7233128595

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable is missing!")

try:
    import telebot
    from telebot import types
except ImportError:
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "pyTelegramBotAPI"],
        check=True
    )
    import telebot
    from telebot import types

BASE = Path(os.getenv("BOT_MANAGER_DIR", str(Path.home() / "python_bots"))).expanduser().resolve()
LOG_DIR = BASE / ".logs"
PID_DIR = BASE / ".pids"

BASE.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)
PID_DIR.mkdir(parents=True, exist_ok=True)

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

processes = {}
user_state = {}

ALLOWED_RUN = {".py", ".js"}
ALLOWED_UPLOAD = {".py", ".js", ".zip"}

# ============================================================
# SECURITY / PATH
# ============================================================

def is_admin(message):
    return bool(
        message.from_user and
        message.from_user.id == ADMIN_ID
    )


def safe_name(name):
    return Path(name).name


def script_path(name):
    path = (BASE / safe_name(name)).resolve()

    if BASE.resolve() not in path.parents:
        return None

    if not path.is_file():
        return None

    if path.suffix.lower() not in ALLOWED_RUN:
        return None

    return path


def log_file(name):
    return LOG_DIR / (safe_name(name) + ".log")


def pid_file(name):
    return PID_DIR / (safe_name(name) + ".json")


# ============================================================
# PROCESS DETECTION
# ============================================================

def process_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False
    except OSError:
        return False


def process_matches(pid, target):
    """
    Check whether the PID belongs to the expected script.
    Linux VPS /proc support required.
    """
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
        decoded = cmdline.replace(b"\x00", b" ").decode(
            "utf-8", errors="replace"
        )

        return str(target) in decoded

    except Exception:
        return False


def get_saved_pid(name):
    path = pid_file(name)

    if not path.exists():
        return None

    try:
        data = json.loads(path.read_text())
        pid = int(data["pid"])
        target = str(script_path(name) or "")

        if not target:
            return None

        if not process_alive(pid):
            path.unlink(missing_ok=True)
            return None

        if process_matches(pid, target):
            return pid

        return None

    except Exception:
        return None


def get_running_process(name):
    name = safe_name(name)

    process = processes.get(name)

    if process and process.poll() is None:
        return process.pid

    return get_saved_pid(name)


def get_command(name):
    path = script_path(name)

    if not path:
        return None

    if path.suffix.lower() == ".py":
        return [sys.executable, "-u", str(path)]

    if path.suffix.lower() == ".js":
        node = shutil.which("node")

        if not node:
            return None

        return [node, str(path)]

    return None


# ============================================================
# START PROCESS
# ============================================================

def start_bot_file(name):
    name = safe_name(name)

    if get_running_process(name):
        return f"⚠️ <b>{name}</b> ইতিমধ্যে চলছে।"

    command = get_command(name)

    if not command:
        return "❌ ফাইল পাওয়া যায়নি অথবা Run করা যাবে না।"

    logfile = log_file(name)

    # Keep the Hosting Manager's Telegram credentials private to this process.
    # Uploaded child bots must use only their own token/configuration.
    env = os.environ.copy()
    env.pop("BOT_TOKEN", None)
    env.pop("TELEGRAM_BOT_TOKEN", None)
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    try:
        with logfile.open("a", encoding="utf-8") as f:

            f.write(
                f"\n\n===== START {time.ctime()} =====\n"
            )
            f.flush()

            process = subprocess.Popen(
                command,
                cwd=str(BASE),
                stdin=subprocess.DEVNULL,
                stdout=f,
                stderr=subprocess.STDOUT,
                env=env,
                start_new_session=True,
                close_fds=True
            )

        processes[name] = process

        data = {
            "pid": process.pid,
            "name": name,
            "path": str(script_path(name)),
            "started": time.time()
        }

        pid_file(name).write_text(
            json.dumps(data),
            encoding="utf-8"
        )

        time.sleep(0.4)

        if process.poll() is not None:
            pid_file(name).unlink(missing_ok=True)
            return (
                f"❌ <b>{name}</b> চালু হয়ে আবার বন্ধ হয়েছে।\n"
                f"📋 Logs দেখে কারণ জানুন।"
            )

        return (
            f"🟢 <b>{name}</b> চালু হয়েছে।\n"
            f"🆔 PID: <code>{process.pid}</code>\n"
            f"⚙️ Background Mode: ON"
        )

    except Exception as e:
        return f"❌ Start Error:\n<code>{html.escape(str(e))}</code>"


# ============================================================
# STOP PROCESS GROUP
# ============================================================

def group_exists(pid):
    try:
        os.killpg(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def stop_process_group(pid):
    """
    Stop main process and all child processes
    in its dedicated process group.
    """

    if not group_exists(pid):
        return True

    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except Exception:
        pass

    # Graceful shutdown wait
    for _ in range(50):
        if not group_exists(pid):
            return True
        time.sleep(0.1)

    # Force kill remaining processes
    try:
        if group_exists(pid):
            os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except Exception:
        pass

    for _ in range(20):
        if not group_exists(pid):
            return True
        time.sleep(0.1)

    return not group_exists(pid)


def stop_bot_file(name):
    name = safe_name(name)

    process = processes.get(name)
    pid = None

    if process and process.poll() is None:
        pid = process.pid
    else:
        pid = get_saved_pid(name)

    if not pid:
        return f"⚪ <b>{name}</b> চলছে না।"

    success = stop_process_group(pid)

    if success:
        if process:
            try:
                process.wait(timeout=1)
            except Exception:
                pass

        processes.pop(name, None)
        pid_file(name).unlink(missing_ok=True)

        with log_file(name).open("a", encoding="utf-8") as f:
            f.write(f"\n===== STOP {time.ctime()} =====\n")

        return f"🛑 <b>{name}</b> সম্পূর্ণ বন্ধ হয়েছে।"

    return (
        f"❌ <b>{name}</b> পুরোপুরি বন্ধ করা যায়নি।\n"
        f"PID: <code>{pid}</code>"
    )


# ============================================================
# RESTART
# ============================================================

def restart_bot_file(name):
    name = safe_name(name)

    pid = get_running_process(name)

    if pid:
        result = stop_bot_file(name)

        if "সম্পূর্ণ বন্ধ হয়েছে" not in result:
            return (
                f"❌ Restart বাতিল।\n{result}"
            )

    time.sleep(0.5)

    return start_bot_file(name)


# ============================================================
# LOG MANAGEMENT
# ============================================================

def read_logs(name):
    path = log_file(name)

    if not path.exists():
        return "📭 কোনো Log পাওয়া যায়নি।"

    try:
        with path.open(
            "r",
            encoding="utf-8",
            errors="replace"
        ) as f:
            lines = f.readlines()

        output = "".join(lines[-80:])

        return output[-3500:] or "📭 Log খালি।"

    except Exception as e:
        return f"Log Error: {e}"


# ============================================================
# RUNNING STATUS
# ============================================================

def running_status():
    result = []

    names = set(processes.keys())

    for path in PID_DIR.glob("*.json"):
        names.add(path.stem)

    for name in sorted(names):

        pid = get_running_process(name)

        if pid:
            result.append(
                f"🟢 <b>{html.escape(name)}</b> "
                f"— PID <code>{pid}</code>"
            )
        else:
            result.append(
                f"⚪ <b>{html.escape(name)}</b> — STOPPED"
            )

    return "\n".join(result) if result else "📭 কোনো প্রসেস চলছে না।"


# ============================================================
# FILE MANAGER
# ============================================================

def file_list():
    result = []

    for path in sorted(BASE.iterdir()):

        if path.name.startswith("."):
            continue

        if path.is_file():
            result.append(f"📄 {html.escape(path.name)}")

        elif path.is_dir():
            result.append(f"📁 {html.escape(path.name)}/")

    return "\n".join(result) if result else "📭 কোনো ফাইল নেই।"


def main_keyboard():
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True)

    keyboard.row("📂 Files", "🟢 Running")
    keyboard.row("📤 Upload", "▶️ Run")
    keyboard.row("🔄 Restart", "🛑 Stop")
    keyboard.row("📋 Logs", "🛑 Stop All")
    keyboard.row("💻 Shell Command", "⚙️ Setup JS")
    keyboard.row("ℹ️ Status")

    return keyboard


def file_keyboard(action):
    keyboard = types.InlineKeyboardMarkup()

    for path in sorted(BASE.iterdir()):

        if path.is_file() and path.suffix.lower() in ALLOWED_RUN:

            keyboard.add(
                types.InlineKeyboardButton(
                    path.name,
                    callback_data=f"{action}:{path.name}"
                )
            )

    return keyboard


# ============================================================
# TELEGRAM COMMANDS
# ============================================================

@bot.message_handler(commands=["start", "menu"])
def start_command(message):

    if not is_admin(message):
        return

    bot.send_message(
        message.chat.id,
        "🛠 <b>Remote Bot Manager</b>\n"
        "🟢 VPS Manager Ready.",
        reply_markup=main_keyboard()
    )


@bot.message_handler(commands=["shell"])
def shell_command_cmd(message):

    if not is_admin(message):
        return

    _, _, cmd = message.text.partition(" ")

    execute_shell(message.chat.id, cmd.strip())


@bot.message_handler(commands=["cancel"])
def cancel_command(message):

    if not is_admin(message):
        return

    user_state.pop(message.chat.id, None)

    bot.send_message(
        message.chat.id,
        "❎ Shell mode বন্ধ হয়েছে।",
        reply_markup=main_keyboard()
    )


# ============================================================
# FILE UPLOAD
# ============================================================

@bot.message_handler(content_types=["document"])
def upload_document(message):

    if not is_admin(message):
        return

    filename = safe_name(message.document.file_name or "")

    if not filename:
        bot.reply_to(message, "❌ Invalid filename.")
        return

    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_UPLOAD:
        bot.reply_to(
            message,
            "❌ শুধু .py, .js অথবা .zip ফাইল গ্রহণ করা হবে।"
        )
        return

    try:
        file_info = bot.get_file(message.document.file_id)
        data = bot.download_file(file_info.file_path)

        destination = BASE / filename

        if extension == ".zip":

            temp_zip = BASE / ".upload_temp.zip"
            temp_zip.write_bytes(data)

            try:
                with zipfile.ZipFile(temp_zip) as archive:

                    for member in archive.infolist():

                        target = (BASE / member.filename).resolve()

                        if (
                            target != BASE.resolve()
                            and BASE.resolve() not in target.parents
                        ):
                            raise ValueError(
                                "ZIP contains an unsafe path."
                            )

                    archive.extractall(BASE)

                temp_zip.unlink(missing_ok=True)

                bot.reply_to(
                    message,
                    "✅ ZIP আপলোড ও Extract সম্পন্ন।",
                    reply_markup=main_keyboard()
                )

            except Exception:
                temp_zip.unlink(missing_ok=True)
                raise

        else:
            destination.write_bytes(data)

            bot.reply_to(
                message,
                f"✅ <code>{html.escape(filename)}</code> আপলোড হয়েছে।",
                reply_markup=main_keyboard()
            )

    except Exception as error:
        bot.reply_to(
            message,
            f"❌ Upload Error:\n<code>{html.escape(str(error))}</code>"
        )


# ============================================================
# INLINE CALLBACKS
# ============================================================

@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):

    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "Access denied")
        return

    try:
        action, name = call.data.split(":", 1)
        name = safe_name(name)

    except ValueError:
        bot.answer_callback_query(call.id)
        return

    if action == "run":
        result = start_bot_file(name)

    elif action == "stop":
        result = stop_bot_file(name)

    elif action == "restart":
        result = restart_bot_file(name)

    elif action == "logs":
        result = f"<pre>{html.escape(read_logs(name))}</pre>"

    else:
        result = "Unknown action."

    bot.answer_callback_query(call.id)

    bot.send_message(
        call.message.chat.id,
        result
    )


# ============================================================
# FILE BUTTON
# ============================================================

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "📂 Files")
def button_files(message):

    bot.send_message(
        message.chat.id,
        f"📂 <b>Files</b>\n\n{file_list()}"
    )


# ============================================================
# RUNNING BUTTON
# ============================================================

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "🟢 Running")
def button_running(message):

    bot.send_message(
        message.chat.id,
        f"🟢 <b>Process Status</b>\n\n{running_status()}"
    )


# ============================================================
# UPLOAD BUTTON
# ============================================================

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "📤 Upload")
def button_upload(message):

    bot.send_message(
        message.chat.id,
        "📤 এখন .py, .js অথবা .zip ফাইল পাঠান।"
    )


# ============================================================
# RUN BUTTON
# ============================================================

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "▶️ Run")
def button_run(message):

    bot.send_message(
        message.chat.id,
        "▶️ কোন ফাইল Run করবেন?",
        reply_markup=file_keyboard("run")
    )


# ============================================================
# RESTART BUTTON
# ============================================================

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "🔄 Restart")
def button_restart(message):

    bot.send_message(
        message.chat.id,
        "🔄 কোন ফাইল Restart করবেন?",
        reply_markup=file_keyboard("restart")
    )


# ============================================================
# STOP BUTTON
# ============================================================

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "🛑 Stop")
def button_stop(message):

    bot.send_message(
        message.chat.id,
        "🛑 কোন ফাইল Stop করবেন?",
        reply_markup=file_keyboard("stop")
    )


# ============================================================
# LOG BUTTON
# ============================================================

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "📋 Logs")
def button_logs(message):

    bot.send_message(
        message.chat.id,
        "📋 কোন ফাইলের Log দেখবেন?",
        reply_markup=file_keyboard("logs")
    )


# ============================================================
# STOP ALL
# ============================================================

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "🛑 Stop All")
def button_stop_all(message):

    names = set(processes.keys())

    for path in PID_DIR.glob("*.json"):
        names.add(path.stem)

    count = 0
    failed = []

    for name in names:

        pid = get_running_process(name)

        if pid:
            result = stop_bot_file(name)

            if "সম্পূর্ণ বন্ধ হয়েছে" in result:
                count += 1
            else:
                failed.append(name)

    text = f"🛑 {count}টি Process বন্ধ হয়েছে।"

    if failed:
        text += "\n\n❌ বন্ধ করা যায়নি:\n" + "\n".join(failed)

    bot.send_message(message.chat.id, text)


# ============================================================
# SHELL COMMAND
# ============================================================

MENU_BUTTONS = {
    "📂 Files",
    "🟢 Running",
    "📤 Upload",
    "▶️ Run",
    "🔄 Restart",
    "🛑 Stop",
    "📋 Logs",
    "🛑 Stop All",
    "💻 Shell Command",
    "⚙️ Setup JS",
    "ℹ️ Status"
}


@bot.message_handler(
    func=lambda m: (
        is_admin(m)
        and m.text == "💻 Shell Command"
    )
)
def button_shell(message):

    user_state[message.chat.id] = "awaiting_shell"

    bot.send_message(
        message.chat.id,
        "💻 <b>Shell Command Mode</b>\n\n"
        "আপনার VPS কমান্ড লিখে পাঠান।\n\n"
        "উদাহরণ:\n"
        "<code>pwd</code>\n"
        "<code>ls -la</code>\n"
        "<code>free -h</code>\n\n"
        "বন্ধ করতে /cancel লিখুন।"
    )


@bot.message_handler(
    func=lambda m: (
        is_admin(m)
        and user_state.get(m.chat.id) == "awaiting_shell"
        and bool(m.text)
        and m.text not in MENU_BUTTONS
        and not m.text.startswith("/")
    )
)
def handle_shell_input(message):

    user_state.pop(message.chat.id, None)

    execute_shell(
        message.chat.id,
        message.text.strip()
    )


def execute_shell(chat_id, cmd):

    if not cmd:
        bot.send_message(
            chat_id,
            "❌ কমান্ড খালি রাখা যাবে না।"
        )
        return

    bot.send_message(
        chat_id,
        f"⏳ রান হচ্ছে:\n<code>{html.escape(cmd)}</code>"
    )

    try:
        result = subprocess.run(
            cmd,
            shell=True,
            cwd=str(BASE),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300
        )

        output = result.stdout[-3500:] or "⚠️ কোনো আউটপুট নেই।"

        status = "✅" if result.returncode == 0 else "❌"

        bot.send_message(
            chat_id,
            f"{status} <b>Exit Code:</b> "
            f"<code>{result.returncode}</code>\n"
            f"<pre>{html.escape(output)}</pre>"
        )

    except subprocess.TimeoutExpired:
        bot.send_message(
            chat_id,
            "⏰ Command Timeout: 300 seconds."
        )

    except Exception as e:
        bot.send_message(
            chat_id,
            f"❌ Error:\n<code>{html.escape(str(e))}</code>"
        )


# ============================================================
# SETUP JS
# ============================================================

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "⚙️ Setup JS")
def button_setup(message):

    pkg = shutil.which("pkg")

    if not pkg:
        bot.send_message(
            message.chat.id,
            "❌ Termux pkg পাওয়া যায়নি।"
        )
        return

    bot.send_message(
        message.chat.id,
        "⚙️ Node.js + Python + FFmpeg সেটআপ চলছে..."
    )

    try:
        result = subprocess.run(
            [pkg, "install", "-y", "nodejs", "python", "ffmpeg"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=1200
        )

        output = result.stdout[-2500:]

        msg = (
            "✅ সেটআপ সফল হয়েছে।"
            if result.returncode == 0
            else "❌ সেটআপ ব্যর্থ হয়েছে।"
        )

        bot.send_message(
            message.chat.id,
            f"{msg}\n<pre>{html.escape(output)}</pre>"
        )

    except Exception as error:
        bot.send_message(
            message.chat.id,
            f"❌ Error: {html.escape(str(error))}"
        )


# ============================================================
# SYSTEM STATUS
# ============================================================

@bot.message_handler(func=lambda m: is_admin(m) and m.text == "ℹ️ Status")
def button_status(message):

    try:
        disk = shutil.disk_usage(BASE)

        disk_info = (
            f"Total: {disk.total // (1024**3)} GB\n"
            f"Used: {disk.used // (1024**3)} GB\n"
            f"Free: {disk.free // (1024**3)} GB"
        )

    except Exception:
        disk_info = "Unavailable"

    try:
        import psutil

        cpu = psutil.cpu_percent(interval=0.5)
        ram = psutil.virtual_memory()

        usage = (
            f"CPU: {cpu}%\n"
            f"RAM: {ram.percent}% "
            f"({ram.used // (1024**2)} MB / "
            f"{ram.total // (1024**2)} MB)"
        )

    except ImportError:
        usage = "Install psutil for CPU/RAM usage."

    node = shutil.which("node") or "NOT FOUND"
    npm = shutil.which("npm") or "NOT FOUND"
    ffmpeg = shutil.which("ffmpeg") or "NOT FOUND"

    bot.send_message(
        message.chat.id,
        "🖥 <b>System Status</b>\n\n"
        f"🐍 Python: <code>{sys.version.split()[0]}</code>\n"
        f"🟢 Node: <code>{node}</code>\n"
        f"📦 NPM: <code>{npm}</code>\n"
        f"🎬 FFmpeg: <code>{ffmpeg}</code>\n\n"
        f"📊 <b>Resources</b>\n{usage}\n\n"
        f"💾 <b>Disk</b>\n{disk_info}\n\n"
        f"⚙️ <b>Processes</b>\n{running_status()}"
    )


# ============================================================
# START BOT
# ============================================================

print("Advanced VPS Bot Manager Started.", flush=True)

bot.infinity_polling(
    skip_pending=True,
    timeout=30,
    long_polling_timeout=30
)
