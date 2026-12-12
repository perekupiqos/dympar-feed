"""
ВК через RSS-импорт — без ключей, приложений и бизнес-профиля.

Как работает:
  publish ... --to vk  →  пост добавляется в ленту ~/DymPar/smm/feed (items.json + feed.xml + картинка),
  лента пушится в GitHub Pages, а ВК (Настройки → Дополнительно → RSS → Импорт в сообщество)
  сам забирает новые записи. Задержка — на стороне ВК, обычно до часа.

Публичная лента: FEED_URL ниже (или VK_RSS_URL в .env).
"""
import json, os, subprocess, datetime, shutil, html
from email.utils import format_datetime
from pathlib import Path

import vk  # caption_to_text / build_text — тот же текст, что и для API

FEED_DIR = Path(os.environ.get("DYMPAR_FEED_DIR") or Path.home() / "DymPar" / "smm" / "feed")
SITE = "https://perekupiqos.github.io/dympar-feed"
FEED_URL = SITE + "/feed.xml"
MAX_ITEMS = 30


def _jpeg(src, dst):
    """PNG → JPEG (меньше вес, ВК охотнее берёт). Через встроенный в macOS sips."""
    if src.suffix.lower() in {".jpg", ".jpeg"}:
        shutil.copy(src, dst)
        return
    if not shutil.which("sips"):  # облако (Linux): через Pillow
        from PIL import Image
        Image.open(src).convert("RGB").save(dst, "JPEG", quality=88)
        return
    subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "88", str(src), "--out", str(dst)],
                   check=True, capture_output=True)


def body_text_html(text):
    return "<p>" + html.escape(text).replace("\n\n", "</p><p>").replace("\n", "<br/>") + "</p>"


def _render(items):
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">',
           "<channel>",
           "<title>Дым Пар</title>",
           "<link>https://t.me/dympar_boutique</link>",
           "<description>Посты сети табачных бутиков Дым Пар</description>",
           "<language>ru</language>"]
    for it in items:
        text = it["text"]
        img = f'{SITE}/img/{it["image"]}' if it.get("image") else ""
        body_html = body_text_html(text)
        if img:
            body_html = f'<img src="{img}"/>' + body_html
        out += ["<item>",
                f"<title>{html.escape(it['title'])}</title>",
                f"<link>{html.escape(it['link'])}</link>",
                f'<guid isPermaLink="false">{it["id"]}</guid>',
                f"<pubDate>{it['pubDate']}</pubDate>",
                # ВК склеивает переносы из простого текста — отдаём абзацы HTML-ом (проверено 02.12.2026)
                f"<description><![CDATA[{body_text_html(text)}]]></description>",
                f"<content:encoded><![CDATA[{body_html}]]></content:encoded>"]
        if img:
            size = (FEED_DIR / "img" / it["image"]).stat().st_size
            out.append(f'<enclosure url="{img}" length="{size}" type="image/jpeg"/>')
        out.append("</item>")
    out += ["</channel>", "</rss>", ""]
    return "\n".join(out)


def _git(*args):
    return subprocess.run(["git", "-C", str(FEED_DIR), *args], check=True, capture_output=True, text=True).stdout


def publish(folder, caption_html, images, tg_link=None, push=None):
    """Добавить пост в RSS-ленту и запушить. Возвращает адрес ленты."""
    if push is None:  # в облаке коммит делает сам workflow
        push = not os.environ.get("DYMPAR_CLOUD")
    if push:
        try:
            _git("pull", "-q", "--rebase", "origin", "main")
        except subprocess.CalledProcessError:
            pass
    (FEED_DIR / "img").mkdir(parents=True, exist_ok=True)
    store = FEED_DIR / "items.json"
    items = json.loads(store.read_text(encoding="utf-8")) if store.exists() else []
    now = datetime.datetime.now(datetime.timezone.utc)
    pid = f"{folder.parent.parent.name}--{folder.name}--{now:%Y%m%d%H%M%S}"
    image = None
    if images:
        image = pid + ".jpg"
        _jpeg(images[0], FEED_DIR / "img" / image)
    text = vk.build_text(caption_html)
    title = text.split("\n", 1)[0].strip()[:120]
    items.insert(0, {"id": pid, "title": title, "text": text, "image": image,
                     "link": tg_link or "https://t.me/dympar_boutique",
                     "pubDate": format_datetime(now)})
    for old in items[MAX_ITEMS:]:
        if old.get("image"):
            (FEED_DIR / "img" / old["image"]).unlink(missing_ok=True)
    items = items[:MAX_ITEMS]
    store.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    (FEED_DIR / "feed.xml").write_text(_render(items), encoding="utf-8")
    if push:
        _git("add", "-A")
        _git("commit", "-m", f"post: {pid}")
        _git("push", "-q", "origin", "HEAD")
    return FEED_URL
