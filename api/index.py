import base64
from datetime import datetime
from html import escape
import json
import os
import time
from urllib.parse import unquote

from fastapi import FastAPI, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
import httpx

app = FastAPI()

CONFIG_FILE = "channels.json"
# Serverless fonksiyon sıcak (warm) kaldığı sürece GitHub API yükünü azaltır
CACHE_TTL_SEC = float(os.environ.get("CHANNEL_CACHE_TTL", "60.0"))

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")
GITHUB_REPO = os.environ.get("GITHUB_REPO")
VERCEL_DEPLOY_HOOK = os.environ.get("VERCEL_DEPLOY_HOOK")
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "iptv123")

# Serverless instance içi önbellek değişkenleri
_raw_channels: dict = {}
_fast_lookup: dict = {}
_cache_ts: float = 0.0
_github_etag: str | None = None


def _build_fast_lookup(raw_data: dict) -> dict:
    lookup = {}
    for name, val in raw_data.items():
        if isinstance(val, dict):
            sources = val.get("linkler") or []
        elif isinstance(val, list):
            sources = val
        else:
            sources = []

        valid = [
            str(u).strip()
            for u in sources
            if u and str(u).strip().startswith(("http://", "https://"))
        ]
        if valid:
            lookup[name.strip().lower()] = valid
    return lookup


def _read_bundled_file() -> dict:
    """Deploy paketindeki yerel channels.json dosyasını yedek olarak okur."""
    for path in (CONFIG_FILE, os.path.join(os.path.dirname(__file__), "..", CONFIG_FILE)):
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        return data
            except Exception:
                pass
    return {}


async def get_channels_fast(force_refresh: bool = False) -> tuple[dict, dict]:
    global _raw_channels, _fast_lookup, _cache_ts, _github_etag

    now = time.time()
    if not force_refresh and _raw_channels and (now - _cache_ts) < CACHE_TTL_SEC:
        return _raw_channels, _fast_lookup

    local_channels = _raw_channels if _raw_channels else _read_bundled_file()
    updated = False

    if GITHUB_TOKEN and GITHUB_REPO:
        url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{CONFIG_FILE}"
        headers = {
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json",
        }
        if _github_etag and not force_refresh:
            headers["If-None-Match"] = _github_etag

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.get(url, headers=headers)
                if res.status_code == 304:
                    _cache_ts = now
                    if not _fast_lookup and local_channels:
                        _raw_channels = local_channels
                        _fast_lookup = _build_fast_lookup(local_channels)
                    return _raw_channels, _fast_lookup

                if res.status_code == 200:
                    _github_etag = res.headers.get("ETag")
                    fd = res.json()
                    if "content" in fd:
                        dc = base64.b64decode(fd["content"]).decode("utf-8")
                        gh_data = json.loads(dc)
                        if isinstance(gh_data, dict):
                            local_channels = gh_data
                            updated = True
        except Exception as e:
            print(f"GitHub Load Error: {e}")

    if not _raw_channels or updated or force_refresh:
        _raw_channels = local_channels
        _fast_lookup = _build_fast_lookup(local_channels)

    _cache_ts = now
    return _raw_channels, _fast_lookup


async def save_and_push_channels(channels: dict):
    global _raw_channels, _fast_lookup, _cache_ts, _github_etag

    _raw_channels = channels
    _fast_lookup = _build_fast_lookup(channels)
    _cache_ts = time.time()

    if GITHUB_TOKEN and GITHUB_REPO:
        url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{CONFIG_FILE}"
        headers = {
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json",
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                sha = None
                res = await client.get(url, headers=headers)
                if res.status_code == 200:
                    sha = res.json().get("sha")

                cs = json.dumps(channels, ensure_ascii=False, indent=4)
                ce = base64.b64encode(cs.encode("utf-8")).decode("utf-8")
                payload = {
                    "message": "channels.json güncellendi",
                    "content": ce,
                }
                if sha:
                    payload["sha"] = sha

                put_res = await client.put(url, headers=headers, json=payload)
                if put_res.status_code in (200, 201):
                    _github_etag = put_res.headers.get("ETag")
                    # Opsiyonel: GitHub entegrasyonu kapalıysa manuel Vercel Deploy Hook tetikler
                    if VERCEL_DEPLOY_HOOK:
                        try:
                            await client.post(VERCEL_DEPLOY_HOOK)
                        except Exception as hook_err:
                            print(f"Vercel Hook Error: {hook_err}")
                else:
                    print(f"GitHub Push Error: {put_res.status_code} {put_res.text[:200]}")
        except Exception as e:
            print(f"GitHub Sync Error: {e}")


def require_basic_auth(request: Request):
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Yetkisiz erişim.",
            headers={"WWW-Authenticate": 'Basic realm="IPTV Admin Paneli"'},
        )
    try:
        auth_type, encoded = auth_header.split(None, 1)
        if auth_type.lower() == "basic":
            decoded = base64.b64decode(encoded).decode("utf-8")
            u, p = decoded.split(":", 1)
            if u == ADMIN_USER and p == ADMIN_PASS:
                return
    except Exception:
        pass

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Yetkisiz erişim.",
        headers={"WWW-Authenticate": 'Basic realm="IPTV Admin Paneli"'},
    )


@app.get("/ping", response_class=PlainTextResponse)
async def ping():
    return "OK"


@app.get("/play/{channel_name}")
async def handle_play(channel_name: str, idx: str | None = None):
    key = channel_name.strip().lower()
    _, fast_lookup = await get_channels_fast()

    valid_urls = fast_lookup.get(key)
    if not valid_urls:
        return PlainTextResponse("Kanal bulunamadı veya aktif link yok.", status_code=404)

    if idx:
        try:
            target_url = valid_urls[int(idx) % len(valid_urls)]
        except ValueError:
            target_url = valid_urls[0]
    else:
        target_url = valid_urls[0]

    return RedirectResponse(
        url=target_url,
        status_code=302,
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.get("/proxy")
async def handle_proxy_redirect(u: str = ""):
    target_url = unquote(u).strip()
    if not target_url.startswith(("http://", "https://")):
        return PlainTextResponse("Geçersiz URL.", status_code=400)
    return RedirectResponse(
        url=target_url,
        status_code=302,
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.post("/admin/save")
async def admin_save(
    request: Request,
    old_name: str = Form(""),
    channel_name: str = Form(""),
    urls: str = Form(""),
):
    require_basic_auth(request)
    old_clean = old_name.strip().lower()
    name_clean = channel_name.strip().lower()
    urls_clean = urls.strip()

    if name_clean and urls_clean:
        url_list = [u.strip() for u in urls_clean.replace(",", "\n").split("\n") if u.strip()]
        raw_channels, _ = await get_channels_fast(force_refresh=True)
        channels = raw_channels.copy()

        if old_clean and old_clean != name_clean and old_clean in channels:
            del channels[old_clean]

        channels[name_clean] = {
            "linkler": url_list,
            "son_guncelleme": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        await save_and_push_channels(channels)

    return RedirectResponse(url="/", status_code=302)


@app.get("/admin/delete/{channel_name}")
async def admin_delete(request: Request, channel_name: str):
    require_basic_auth(request)
    key = channel_name.strip().lower()
    raw_channels, _ = await get_channels_fast(force_refresh=True)
    channels = raw_channels.copy()
    if key in channels:
        del channels[key]
        await save_and_push_channels(channels)

    return RedirectResponse(url="/", status_code=302)


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    require_basic_auth(request)
    channels, _ = await get_channels_fast()

    edit_map = {}
    rows_html = ""
    for name, val in channels.items():
        if isinstance(val, dict):
            sources = val.get("linkler") or []
            updated_at = val.get("son_guncelleme", "-")
        elif isinstance(val, list):
            sources = val
            updated_at = "-"
        else:
            sources = []
            updated_at = "-"

        edit_map[name] = sources
        safe_name = escape(name)
        safe_js = json.dumps(name)
        play_link = f"/play/{name}"
        delete_link = f"/admin/delete/{name}"
        rows_html += f"""
        <tr>
            <td><strong>{safe_name}</strong></td>
            <td><span class="badge">302 Yönlendirme</span></td>
            <td>
                <a href="{escape(play_link)}" target="_blank">{escape(play_link)}</a><br>
                <small style="color:#94a3b8;">{len(sources)} kaynak | Son: {escape(str(updated_at))}</small>
            </td>
            <td>
                <button class="btn-warn" onclick='editChannel({safe_js})'>Düzenle</button>
                <a href="{escape(delete_link)}" class="btn-del" onclick="return confirm('Silinsin mi?')">Sil</a>
            </td>
        </tr>
        """

    channels_json_esc = json.dumps(edit_map, ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="tr">
<head>
    <meta charset="UTF-8">
    <title>IPTV 302 Yönlendirme Paneli (Vercel)</title>
    <style>
        body {{ font-family: sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 20px; }}
        .container {{ max-width: 1100px; margin: 0 auto; }}
        .card {{ background: #1e293b; padding: 20px; border-radius: 8px; margin-bottom: 20px; }}
        input, textarea {{ width: 100%; padding: 10px; margin: 6px 0 12px; background: #0f172a; border: 1px solid #334155; color: #fff; border-radius: 4px; box-sizing: border-box; }}
        button {{ background: #0284c7; color: #fff; border: none; padding: 10px 18px; border-radius: 6px; cursor: pointer; }}
        .btn-warn {{ background: #d97706; padding: 6px 12px; font-size: 12px; margin-right: 6px; }}
        .btn-del {{ background: #dc2626; color: #fff; padding: 6px 12px; font-size: 12px; border-radius: 6px; text-decoration: none; }}
        table {{ width: 100%; border-collapse: collapse; }}
        th, td {{ padding: 12px; text-align: left; border-bottom: 1px solid #334155; }}
        th {{ background: #0f172a; color: #38bdf8; }}
        .badge {{ background: #065f46; color: #6ee7b7; padding: 3px 8px; border-radius: 4px; font-size: 12px; }}
        a {{ color: #38bdf8; }}
    </style>
    <script>
        const allChannels = {channels_json_esc};
        function editChannel(name) {{
            const urls = allChannels[name];
            if (urls) {{
                document.getElementById('old_name').value = name;
                document.getElementById('channel_name').value = name;
                document.getElementById('urls').value = urls.join('\\n');
                document.getElementById('cancel-btn').style.display = 'inline-block';
                window.scrollTo({{ top: 0, behavior: 'smooth' }});
            }}
        }}
        function resetForm() {{
            document.getElementById('old_name').value = '';
            document.getElementById('channel_name').value = '';
            document.getElementById('urls').value = '';
            document.getElementById('cancel-btn').style.display = 'none';
        }}
    </script>
</head>
<body>
    <div class="container">
        <h2>IPTV 302 Yönlendirme Paneli</h2>
        <div class="card">
            <form action="/admin/save" method="POST">
                <input type="hidden" id="old_name" name="old_name" value="">
                <label>Kanal Adı:</label>
                <input type="text" id="channel_name" name="channel_name" required placeholder="atv">
                <label>Hedef M3U8 Linkleri (İlk geçerli linke 302 yönlendirilir):</label>
                <textarea id="urls" name="urls" rows="3" required placeholder="https://ornek.com/yayin.m3u8"></textarea>
                <button type="submit">Kaydet</button>
                <button type="button" id="cancel-btn" style="display:none;background:#475569;" onclick="resetForm()">İptal</button>
            </form>
        </div>
        <div class="card">
            <table>
                <thead><tr><th>Kanal</th><th>Mod</th><th>Link</th><th>İşlem</th></tr></thead>
                <tbody>{rows_html}</tbody>
            </table>
        </div>
    </div>
</body>
</html>"""
    return HTMLResponse(content=html, headers={"Cache-Control": "no-store"})
