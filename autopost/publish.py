#!/usr/bin/env python3
"""
Публикация постов Дым Пар в Telegram-канал через бота-админа.

Без сторонних библиотек (только стандартный Python 3).

Порядок работы:
  1) Превью — пост уходит только вам в личку с ботом (TG_PREVIEW_CHAT_ID):
       python3 publish.py preview <папка_поста>
  2) Публикация — только с явным флагом --yes; куда — флагом --to (по умолчанию tg):
       python3 publish.py publish <папка_поста> --yes --to tg,vk
  Проверка без сети (ничего не отправляет):
       python3 publish.py check <папка_поста>
  Узнать свой chat_id для превью (сначала напишите боту /start):
       python3 publish.py whoami

Папка поста содержит:
  caption.html  — текст в Telegram-HTML (<b>, <i>, <a href>, <u>, <s>, <code>)
  *.png|*.jpg   — 1 картинка = фото-пост, 2–10 = альбом (по алфавиту)
  Подвал со ссылками добавляется автоматически из footer.html (если в тексте его ещё нет).

Секреты читаются из ~/DymPar/.env:
  TG_BOT_TOKEN=...            токен от @BotFather
  TG_CHANNEL=@dympar_boutique канал (бот должен быть админом с правом публикации)
  TG_PREVIEW_CHAT_ID=...      ваш личный chat_id для превью
  VK_GROUP_ID=227272277       сообщество ВК
  VK_USER_TOKEN=...           (необязательно) ключ админа ВК; без него ВК идёт через RSS-ленту (rss.py)
"""
import json, os, sys, uuid, mimetypes, datetime, urllib.request, urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV_FILE = Path.home() / "DymPar" / ".env"
LOG_FILE = HERE / "publications.csv"
CAPTION_LIMIT = 1024   # лимит подписи к фото в Telegram
TEXT_LIMIT = 4096
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}


def load_env():
    env = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    env.update({k: v for k, v in os.environ.items() if k.startswith(("TG_", "VK_"))})
    return env


def need(env, key):
    if not env.get(key):
        sys.exit(f"Нет {key} в {ENV_FILE}. См. smm/publisher/.env.example")
    return env[key]


def api(token, method, fields=None, files=None):
    url = f"https://api.telegram.org/bot{token}/{method}"
    fields = fields or {}
    if files:
        boundary = uuid.uuid4().hex
        body = b""
        for k, v in fields.items():
            body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
        for k, p in files.items():
            mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{p.name}\"\r\n"
                     f"Content-Type: {mime}\r\n\r\n").encode() + p.read_bytes() + b"\r\n"
        body += f"--{boundary}--\r\n".encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    else:
        req = urllib.request.Request(url, data=json.dumps(fields).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        data = json.loads(e.read() or b"{}")
    if not data.get("ok"):
        sys.exit(f"Telegram ответил ошибкой в {method}: {data.get('description')}")
    return data["result"]


def visible_len(html):
    """Длина текста так, как её считает Telegram (без тегов)."""
    import re, html as h
    return len(h.unescape(re.sub(r"<[^>]+>", "", html)))


def load_post(folder):
    folder = Path(folder).resolve()
    cap_file = folder / "caption.html"
    if not cap_file.exists():
        sys.exit(f"Нет {cap_file}")
    caption = cap_file.read_text(encoding="utf-8").strip()
    footer_file = HERE / "footer.html"
    if footer_file.exists():
        footer = footer_file.read_text(encoding="utf-8").strip()
        if "dympar_boutique" not in caption and footer:
            caption += "\n\n" + footer
    images = sorted(p for p in folder.iterdir() if p.suffix.lower() in IMG_EXT and "story" not in p.name)
    if len(images) > 10:
        sys.exit("В альбоме максимум 10 картинок")
    return folder, caption, images


def describe(folder, caption, images):
    n = visible_len(caption)
    print(f"Пост: {folder.name}")
    print(f"Картинки: {', '.join(p.name for p in images) or 'нет (текстовый пост)'}")
    print(f"Текст: {n} символов", "(влезает в подпись)" if n <= CAPTION_LIMIT else "(длиннее 1024 — уйдёт отдельным сообщением после фото)")
    if n > TEXT_LIMIT:
        sys.exit("Текст длиннее 4096 символов — сократите")
    print("-" * 40); print(caption); print("-" * 40)


def send(token, chat, caption, images):
    base = {"chat_id": chat, "parse_mode": "HTML"}
    long_text = visible_len(caption) > CAPTION_LIMIT
    if not images:
        msg = api(token, "sendMessage", {**base, "text": caption, "link_preview_options": {"is_disabled": True}})
        return [msg]
    if len(images) == 1:
        f = {"chat_id": chat, "parse_mode": "HTML"}
        if not long_text:
            f["caption"] = caption
        msgs = [api(token, "sendPhoto", f, {"photo": images[0]})]
    else:
        media = []
        for i, p in enumerate(images):
            item = {"type": "photo", "media": f"attach://f{i}"}
            if i == 0 and not long_text:
                item.update(caption=caption, parse_mode="HTML")
            media.append(item)
        msgs = api(token, "sendMediaGroup", {"chat_id": chat, "media": json.dumps(media)},
                   {f"f{i}": p for i, p in enumerate(images)})
    if long_text:
        msgs.append(api(token, "sendMessage", {**base, "text": caption, "link_preview_options": {"is_disabled": True}}))
    return msgs


def post_link(channel, msg):
    ch = msg.get("chat", {})
    if ch.get("username"):
        return f"https://t.me/{ch['username']}/{msg['message_id']}"
    return f"{channel} #{msg['message_id']}"


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in {"check", "preview", "publish", "whoami"}:
        sys.exit(__doc__)
    cmd = sys.argv[1]
    env = load_env()

    if cmd == "whoami":
        token = need(env, "TG_BOT_TOKEN")
        me = api(token, "getMe")
        print(f"Бот: @{me['username']}")
        for u in api(token, "getUpdates"):
            m = u.get("message") or {}
            if m.get("chat"):
                print(f"chat_id={m['chat']['id']}  от {m['chat'].get('first_name','')} @{m['chat'].get('username','')}")
        ch = env.get("TG_CHANNEL")
        if ch:
            try:
                chat = api(token, "getChat", {"chat_id": ch})
                member = api(token, "getChatMember", {"chat_id": ch, "user_id": me["id"]})
                ok = member.get("status") == "administrator" and member.get("can_post_messages")
                print(f"Канал {chat.get('title')}: бот {'может публиковать ✅' if ok else 'НЕ может публиковать — дайте права администратора «Публикация сообщений»'}")
            except SystemExit as e:
                print(f"Канал {ch}: {e}")
        if env.get("VK_USER_TOKEN"):
            import vk
            try:
                who, group, admin = vk.check_token(env["VK_USER_TOKEN"], env.get("VK_GROUP_ID", "227272277"))
                print(f"ВК: ключ {who}, сообщество {group}: {'может публиковать ✅' if admin else 'НЕ админ — публикация не пройдёт'}")
            except vk.VKError as e:
                print(f"ВК: {e}")
        else:
            import rss
            print(f"ВК: через RSS-импорт, лента {rss.FEED_URL}")
        return

    if len(sys.argv) < 3:
        sys.exit("Укажите папку поста")
    folder, caption, images = load_post(sys.argv[2])
    describe(folder, caption, images)
    targets = {"tg"}
    if "--to" in sys.argv:
        targets = set(sys.argv[sys.argv.index("--to") + 1].split(","))
        if not targets <= {"tg", "vk"}:
            sys.exit("--to принимает tg, vk или tg,vk")
    if cmd == "check":
        import vk
        print("Текст для ВК:"); print("-" * 40); print(vk.build_text(caption)); print("-" * 40)
        return

    token = need(env, "TG_BOT_TOKEN")
    if cmd == "preview":
        chat = need(env, "TG_PREVIEW_CHAT_ID")
        send(token, chat, caption, images)
        print("Превью отправлено вам в личку с ботом.")
        return

    if "--yes" not in sys.argv:
        sys.exit("Публикация только с флагом --yes (после проверки превью).")
    results = []
    if "tg" in targets:
        channel = need(env, "TG_CHANNEL")
        msgs = send(token, channel, caption, images)
        results.append((channel, post_link(channel, msgs[0])))
    if "vk" in targets:
        import vk
        if env.get("VK_USER_TOKEN"):  # прямой API, если когда-нибудь появится ключ админа
            try:
                results.append(("vk", vk.publish(env["VK_USER_TOKEN"], env.get("VK_GROUP_ID", "227272277"), caption, images)))
            except vk.VKError as e:
                print(f"ВК: не опубликовано — {e}")
        else:  # основной путь: RSS-лента → импорт в сообществе ВК (без ключей)
            import rss
            tg_link = results[0][1] if results else (sys.argv[sys.argv.index("--tg-link") + 1] if "--tg-link" in sys.argv else None)
            feed = rss.publish(folder, caption, images, tg_link=tg_link)
            print(f"ВК: пост добавлен в RSS-ленту {feed} — ВК заберёт его сам (обычно до часа)")
            results.append(("vk-rss", feed))
    new = not LOG_FILE.exists()
    with LOG_FILE.open("a", encoding="utf-8") as f:
        if new:
            f.write("datetime,channel,link,folder\n")
        for where, link in results:
            f.write(f"{datetime.datetime.now().isoformat(timespec='seconds')},{where},{link},{folder}\n")
    for where, link in results:
        print(f"Опубликовано ({where}): {link}")


if __name__ == "__main__":
    main()
