"""
Автопостинг Дым Пар: очередь согласованных постов для Telegram + ВК.

queue.csv: when (ISO с часовым поясом), folder (папка поста или картинка сторис), to (tg | vk | tg,vk | tgstory), status (wait | done | error: ...)
В очередь попадают ТОЛЬКО посты, на которые Максим дал «ок».

  python3 queue.py list           # что в очереди
  python3 queue.py run            # опубликовать всё, чьё время наступило (запускает launchd каждые 10 минут)
  python3 queue.py add <ISO-время> <папка> [tg,vk]
"""
import csv, os, sys, subprocess, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
Q = Path(os.environ.get("DYMPAR_QUEUE") or HERE / "queue.csv")
LOG = HERE / "queue.log"
FIELDS = ["when", "folder", "to", "status"]


def load():
    if not Q.exists():
        return []
    with Q.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save(rows):
    with Q.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)


def log(msg):
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} {msg}\n")


def run():
    rows = load()
    now = datetime.datetime.now(datetime.timezone.utc)
    changed = False
    for r in rows:
        if r["status"] != "wait" or datetime.datetime.fromisoformat(r["when"]) > now:
            continue
        if r["to"] == "tgstory":  # folder = путь к картинке сторис 1080×1920
            if "TG_API_ID=" not in (Path.home() / "DymPar" / ".env").read_text(encoding="utf-8") or \
                    not (Path.home() / "DymPar" / ".secrets" / "tg_story.session").exists():
                continue  # вход Telegram ещё не настроен — ждём, а не падаем
            cmd = [str(HERE / ".venv" / "bin" / "python"), str(HERE / "tg_story.py"), "post", r["folder"], "--link", "https://t.me/dym_par_bot"]
        else:
            cmd = [sys.executable, str(HERE / "publish.py"), "publish", r["folder"], "--yes", "--to", r["to"]]
        p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, timeout=600)
        links = [l for l in p.stdout.splitlines() if l.startswith("Опубликовано")]
        r["status"] = "done " + " ".join(l.split(": ", 1)[-1] for l in links) if p.returncode == 0 and links \
            else "error: " + (p.stderr or p.stdout).strip().splitlines()[-1][:200]
        log(f"{r['folder']} → {r['status']}")
        changed = True
    if changed:
        save(rows)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "run":
        run()
    elif cmd == "add":
        rows = load()
        datetime.datetime.fromisoformat(sys.argv[2])  # проверка формата
        rows.append({"when": sys.argv[2], "folder": str(Path(sys.argv[3]).resolve()),
                     "to": sys.argv[4] if len(sys.argv) > 4 else "tg,vk", "status": "wait"})
        save(rows)
        print("В очереди:", sys.argv[2], sys.argv[3])
    else:
        for r in load():
            print(r["when"], r["to"], r["status"], Path(r["folder"]).name, sep="  ")


if __name__ == "__main__":
    main()
