import os
import sys
import json
import shutil
import zipfile
import subprocess
from pathlib import Path
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

TOKEN = "9241471044:AAFfr2icoXF1Ea9iN_Q6p4MGyKokUNl9SIE"
ADMIN_ID = 9071386675
STORE = Path("/app/hosted")
STORE.mkdir(parents=True, exist_ok=True)
STATE_FILE = STORE / "state.json"

procs: dict[str, subprocess.Popen] = {}

def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except Exception:
            return {}
    return {}

def save_state(state: dict):
    STATE_FILE.write_text(json.dumps(state, indent=2))

def is_admin(uid: int) -> bool:
    return uid == ADMIN_ID

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    await update.message.reply_text(
        "Host bot online.\n"
        "Send a .py or .zip file to upload.\n"
        "/list — show bots\n"
        "/run <name> — start\n"
        "/stop <name> — stop\n"
        "/logs <name> — last lines\n"
        "/remove <name> — delete"
    )

async def handle_doc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    doc = update.message.document
    if not doc:
        await update.message.reply_text("Send as file.")
        return
    fname = doc.file_name or ""
    if not (fname.endswith(".py") or fname.endswith(".zip")):
        await update.message.reply_text("Only .py or .zip.")
        return
    name = Path(fname).stem
    folder = STORE / name
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    tg_file = await context.bot.get_file(doc.file_id)
    dest = folder / fname
    await tg_file.download_to_drive(custom_path=str(dest))
    if fname.endswith(".zip"):
        with zipfile.ZipFile(dest) as z:
            z.extractall(folder)
        dest.unlink()
        entries = list(folder.glob("*.py"))
        if not entries:
            await update.message.reply_text("Zip has no .py.")
            return
        script = entries[0].name
    else:
        script = fname
    state = load_state()
    state[name] = {"script": script, "running": False, "pid": None}
    save_state(state)
    await update.message.reply_text(f"Saved `{name}` ({script}). /run {name}", parse_mode="Markdown")

async def do_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    state = load_state()
    if not state:
        await update.message.reply_text("Nothing hosted.")
        return
    lines = []
    for name, info in state.items():
        alive = name in procs and procs[name].poll() is None
        lines.append(f"{'●' if alive else '○'} {name} — {info['script']}")
    await update.message.reply_text("\n".join(lines))

async def do_run(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Usage: /run <name>")
        return
    name = context.args[0]
    state = load_state()
    if name not in state:
        await update.message.reply_text("No such bot.")
        return
    if name in procs and procs[name].poll() is None:
        await update.message.reply_text("Already running.")
        return
    folder = STORE / name
    script = folder / state[name]["script"]
    log_path = folder / "run.log"
    log_f = open(log_path, "ab")
    proc = subprocess.Popen(
        [sys.executable, "-u", str(script)],
        cwd=str(folder),
        stdout=log_f,
        stderr=log_f,
        env={**os.environ, "PYTHONUNBUFFERED": "1"}
    )
    procs[name] = proc
    state[name]["running"] = True
    state[name]["pid"] = proc.pid
    save_state(state)
    await update.message.reply_text(f"Started `{name}` (pid {proc.pid}).", parse_mode="Markdown")

async def do_stop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Usage: /stop <name>")
        return
    name = context.args[0]
    proc = procs.get(name)
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    state = load_state()
    if name in state:
        state[name]["running"] = False
        state[name]["pid"] = None
        save_state(state)
    await update.message.reply_text(f"Stopped `{name}`.", parse_mode="Markdown")

async def do_logs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Usage: /logs <name>")
        return
    name = context.args[0]
    log_path = STORE / name / "run.log"
    if not log_path.exists():
        await update.message.reply_text("No logs.")
        return
    tail = log_path.read_text(errors="replace").splitlines()[-30:]
    await update.message.reply_text("```\n" + "\n".join(tail) + "\n```", parse_mode="Markdown")

async def do_remove(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("Usage: /remove <name>")
        return
    name = context.args[0]
    proc = procs.pop(name, None)
    if proc and proc.poll() is None:
        proc.kill()
    state = load_state()
    state.pop(name, None)
    save_state(state)
    shutil.rmtree(STORE / name, ignore_errors=True)
    await update.message.reply_text(f"Removed `{name}`.", parse_mode="Markdown")

async def on_startup(app: Application):
    state = load_state()
    for name, info in state.items():
        if info.get("running") and (STORE / name / info["script"]).exists():
            folder = STORE / name
            log_f = open(folder / "run.log", "ab")
            proc = subprocess.Popen(
                [sys.executable, "-u", str(folder / info["script"])],
                cwd=str(folder),
                stdout=log_f,
                stderr=log_f,
                env={**os.environ, "PYTHONUNBUFFERED": "1"}
            )
            procs[name] = proc
            info["pid"] = proc.pid
    save_state(state)

def main():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("list", do_list))
    app.add_handler(CommandHandler("run", do_run))
    app.add_handler(CommandHandler("stop", do_stop))
    app.add_handler(CommandHandler("logs", do_logs))
    app.add_handler(CommandHandler("remove", do_remove))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_doc))
    app.post_init = on_startup
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()