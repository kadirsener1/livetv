import re
import sys
import time
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from bs4 import BeautifulSoup

PROXY = "https://seep.eu.org/"
BASE = "https://seep.eu.org/https://www.freeshot.live"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
REFERER = "https://wideiptv.top/"
LOGO = "https://i.hizliresim.com/8xzjgqv.jpg"
GROUP = "Freeshot-Panel"
OUT_FILE = "playlist.m3u"
OUT_DIR = "freeshot"          # ← kanal başına m3u8 klasörü

# ── HIZ AYARLARI ─────────────────────────────────────────────
WORKERS = 16
PAGE_WORKERS = 6
SLEEP = 0.05
TIMEOUT = 20
RETRIES = 2
# ─────────────────────────────────────────────────────────────

COUNTRIES = {
    "Turkiye": "turkey", "USA": "usa", "United Kingdom": "united-kingdom",
    "Almanya": "germany", "Fransa": "france", "Italya": "italia",
    "Ispanya": "spain", "Hollanda": "belgium-netherlands", "Rusya": "russia",
    "Brezilya": "brasil", "Arjantin": "argentina", "Kanada": "canada",
    "Avustralya": "australia", "Yeni Zelanda": "new-zealand",
    "Yunanistan": "cyprus-greece", "Cekya & Slovakya": "czech-slovak",
    "Polonya": "poland", "Romanya": "romania", "Bulgaristan": "bulgaria",
    "Israel": "israel", "Arap": "arabia", "Malezya": "malaysia",
    "Meksika": "mexico", "Iskandinav": "scandinavia", "EX-YU": "ex-yu",
    "Arnavutluk": "albania-kosovo", "Afrika": "east-south-africa",
}

FALLBACKS = [
    r"""videoSrc\s*[=:]\s*["']([^"']+)["']""",
    r"""["']file["']\s*:\s*["']([^"']+\.m3u8[^"']*)["']""",
    r"""<video[^>]+src=["']([^"']+)["']""",
    r"""["'](blob:https?://[^"']+)["']""",
    r"""["'](https?://[^"'\r\n]+\.m3u8[^"'\r\n]*)["']""",
    r"""(https?://[^\s"'<>]+\.m3u8[^\s"'<>]*)""",
]

sess = requests.Session()
sess.mount("https://", requests.adapters.HTTPAdapter(pool_connections=64, pool_maxsize=64))
sess.mount("http://", requests.adapters.HTTPAdapter(pool_connections=64, pool_maxsize=64))


def get(url, ref=None):
    h = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,*/*",
        "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
    }
    if ref:
        h["Referer"] = ref
    last = None
    for _ in range(RETRIES):
        try:
            r = sess.get(url, headers=h, timeout=TIMEOUT)
            return r.text
        except Exception as e:
            last = e
            time.sleep(0.2)
    raise last


def proxied(u):
    return u if u.startswith(PROXY) else PROXY + u


def safe_name(name):
    """Dosya adı için güvenli hale getir."""
    name = name.strip()
    name = re.sub(r'[\\/:*?"<>|]+', '_', name)
    name = re.sub(r'\s+', ' ', name)
    name = name.strip('. ')
    return name or "kanal"


def parse_channels(html):
    out = []
    for a in BeautifulSoup(html, "html.parser").select("a.icon"):
        href = a.get("href", "")
        if not href or href == "#":
            continue
        h4 = a.select_one("h4.vfx_video_title") or a.find("h4")
        name = h4.get_text(strip=True) if h4 else ""
        href = BASE + href if not href.startswith("http") else proxied(href)
        out.append({"name": name or "Kanal", "url": href})
    return out


def _fetch_page(slug, page):
    try:
        return parse_channels(get(f"{BASE}/live-tv/{slug}?page={page}", BASE))
    except Exception as e:
        print(f"[{slug}] sayfa {page} hata: {e}", file=sys.stderr)
        return []


def list_channels(slug):
    res = []
    page = 1
    with ThreadPoolExecutor(max_workers=PAGE_WORKERS) as ex:
        while page <= 10:
            batch = list(range(page, min(page + PAGE_WORKERS, 11)))
            futures = {ex.submit(_fetch_page, slug, p): p for p in batch}
            results = {}
            for fut in as_completed(futures):
                results[futures[fut]] = fut.result()
            stop = False
            for p in batch:
                chunk = results.get(p, [])
                if not chunk:
                    stop = True
                    break
                res.extend(chunk)
            if stop:
                break
            page += PAGE_WORKERS
    return res


def resolve(url):
    page = get(url, BASE)
    m = re.search(r"""<iframe[^>]+src=["'](https?://(?:www\.)?freeshot\.live/embed/[^"']+)["']""", page, re.I)
    if not m:
        return None
    embed = proxied(m.group(1))

    page = get(embed, url)
    m = re.search(r"""<iframe[^>]+src=["'](//(?:wideiptv|videotv)[^"']+)["']""", page, re.I)
    if not m:
        return None
    player = proxied("https:" + m.group(1))

    page = get(player, embed)
    m = re.search(r"""streamUrl\s*[:=]\s*["']([^"']+)["']""", page, re.I)
    if m:
        return m.group(1).replace("\\/", "/").replace("\\", "").strip()

    page = page.replace("\\/", "/")
    for p in FALLBACKS:
        m = re.search(p, page, re.I)
        if m and m.group(1).strip().startswith(("http", "blob:")):
            return m.group(1).strip()
    return None


def save(items):
    """Birleşik playlist.m3u"""
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for name, link in items:
            f.write(f'#EXTINF:-1 tvg-logo="{LOGO}" group-title="{GROUP}", {name}\n')
            f.write(f"#EXTVLCOPT:http-referrer={REFERER}\n")
            f.write(link + "\n")


def save_per_channel(items):
    """Her kanal için freeshot/<kanal>.m3u8 dosyası yaz."""
    os.makedirs(OUT_DIR, exist_ok=True)
    used = {}   # aynı isim çakışmasını önle
    written = 0
    for name, link in items:
        base = safe_name(name)
        # çakışma varsa _2, _3 diye ekle
        count = used.get(base.lower(), 0)
        used[base.lower()] = count + 1
        fname = f"{base}.m3u8" if count == 0 else f"{base}_{count+1}.m3u8"
        path = os.path.join(OUT_DIR, fname)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("#EXTM3U\n")
                f.write(f'#EXTINF:-1 tvg-logo="{LOGO}" group-title="{GROUP}", {name}\n')
                f.write(f"#EXTVLCOPT:http-referrer={REFERER}\n")
                f.write(link + "\n")
            written += 1
        except Exception as e:
            print(f"yazma hatası {fname}: {e}", file=sys.stderr)
    return written


def choose():
    if len(sys.argv) > 1:
        arg = sys.argv[1].strip().lower()
        if arg == "all":
            return list(COUNTRIES.values())
        return [arg]
    names = list(COUNTRIES.items())
    for i, (name, slug) in enumerate(names, 1):
        print(f"{i:2d}  {name}")
    last = len(names) + 1
    print(f"{last:2d}  Tüm ülkeler")
    while True:
        c = input("\nSeçim: ").strip()
        if c.isdigit():
            n = int(c)
            if n == last:
                return [s for _, s in names]
            if 1 <= n < last:
                return [names[n - 1][1]]
        print("Geçersiz seçim")


def _resolve_one(ch):
    try:
        link = resolve(ch["url"])
    except Exception as e:
        return ch["name"], None, str(e)
    return ch["name"], link, None


def main():
    t0 = time.time()
    items = []

    for slug in choose():
        t_slug = time.time()
        channels = list_channels(slug)
        print(f"\n{slug}: {len(channels)} kanal  ({time.time()-t_slug:.1f}s)")

        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futures = {ex.submit(_resolve_one, ch): ch for ch in channels}
            for fut in as_completed(futures):
                name, link, err = fut.result()
                if err:
                    print(f"hata {name}: {err}")
                print(("OK  " if link else "YOK ") + name)
                if link:
                    items.append((name, link))

        time.sleep(SLEEP)

    # 1) birleşik playlist
    save(items)

    # 2) kanal başına ayrı .m3u8
    written = save_per_channel(items)

    print(f"\n{len(items)} kanal -> {OUT_FILE}")
    print(f"{written} dosya -> {OUT_DIR}/  |  toplam {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
