"""
Публикация поста Дым Пар на стену сообщества ВК.

Нужен ключ пользователя-администратора сообщества (VK_USER_TOKEN в ~/DymPar/.env):
ключ сообщества (VK_GROUP_TOKEN) ВК не пускает к wall.post и загрузке фото на стену.
Как получить ключ — smm/publisher/README.md, раздел «ВК».
"""
import json, re, html, uuid, mimetypes, urllib.request, urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
API = "https://api.vk.com/method/"
V = "5.199"


class VKError(Exception):
    pass


def _call(token, method, **params):
    params.update(access_token=token, v=V)
    data = urllib.parse.urlencode(params).encode()
    r = json.loads(urllib.request.urlopen(API + method, data=data, timeout=60).read())
    if "error" in r:
        raise VKError(f"{method}: {r['error'].get('error_msg')} (код {r['error'].get('error_code')})")
    return r["response"]


def _upload(url, path):
    boundary = uuid.uuid4().hex
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"{path.name}\"\r\n"
            f"Content-Type: {mime}\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    return json.loads(urllib.request.urlopen(req, timeout=120).read())


def caption_to_text(caption_html):
    """Telegram-HTML → обычный текст для ВК (ВК не понимает HTML).
    Ссылки «текст» → «текст: url», @упоминания из Telegram — по словарю vk_mentions.json."""
    tg_footer = HERE / "footer.html"
    if tg_footer.exists():  # подвал со ссылками — телеграмный, в ВК свой (vk_footer.txt)
        caption_html = caption_html.replace(tg_footer.read_text(encoding="utf-8").strip(), "")
    t = caption_html.replace("<br>", "\n")
    t = re.sub(r'<a href="([^"]+)">([^<]+)</a>', r"\2: \1", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t)
    mfile = HERE / "vk_mentions.json"
    mentions = json.loads(mfile.read_text(encoding="utf-8")) if mfile.exists() else {}
    for tg, vk in mentions.items():  # только отдельные @упоминания, не куски ссылок
        t = re.sub(r"(?<![\w/])" + re.escape(tg) + r"\b", vk, t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def build_text(caption_html):
    text = caption_to_text(caption_html)
    footer = HERE / "vk_footer.txt"
    if footer.exists():
        text += "\n\n" + footer.read_text(encoding="utf-8").strip()
    return text


def check_token(token, group_id):
    """Проверка без публикации: кто владелец ключа и админ ли он в сообществе."""
    me = _call(token, "users.get")[0]
    g = _call(token, "groups.getById", group_id=group_id, fields="is_admin")
    g = g["groups"][0] if isinstance(g, dict) else g[0]
    return f"{me.get('first_name')} {me.get('last_name')}", g.get("name"), bool(g.get("is_admin"))


def publish(token, group_id, caption_html, images):
    gid = str(group_id).lstrip("-")
    attachments = []
    if images:
        server = _call(token, "photos.getWallUploadServer", group_id=gid)
        for p in images:
            up = _upload(server["upload_url"], p)
            saved = _call(token, "photos.saveWallPhoto", group_id=gid,
                          photo=up["photo"], server=up["server"], hash=up["hash"])[0]
            attachments.append(f"photo{saved['owner_id']}_{saved['id']}")
    res = _call(token, "wall.post", owner_id=f"-{gid}", from_group=1,
                message=build_text(caption_html), attachments=",".join(attachments))
    return f"https://vk.com/wall-{gid}_{res['post_id']}"
