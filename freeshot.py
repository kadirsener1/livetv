import re
import sys
import time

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


def get(url, ref=None):
    h = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,*/*",
        "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
    }
    if ref:
        h["Referer"] = ref
    return sess.get(url, headers=h, timeout=30).text


def proxied(u):
    return u if u.startswith(PROXY) else PROXY + u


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


def list_channels(slug):
    res = []
    for page in range(1, 11):
        try:
            chunk = parse_channels(get(f"{BASE}/live-tv/{slug}?page={page}", BASE))
        except Exception as e:
            print(f"sayfa {page} hata: {e}", file=sys.stderr)
            continue
        if not chunk:
            break
        res.extend(chunk)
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
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for name, link in items:
            f.write(f'#EXTINF:-1 tvg-logo="{LOGO}" group-title="{GROUP}", {name}\n')
            f.write(f"#EXTVLCOPT:http-referrer={REFERER}\n")
            f.write(link + "\n")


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


def main():
    items = []
    for slug in choose():
        channels = list_channels(slug)
        print(f"\n{slug}: {len(channels)} kanal")
        for ch in channels:
            try:
                link = resolve(ch["url"])
            except Exception as e:
                link = None
                print(f"hata {ch['name']}: {e}")
            print(("OK  " if link else "YOK ") + ch["name"])
            if link:
                items.append((ch["name"], link))
            time.sleep(0.3)
    save(items)
    print(f"\n{len(items)} kanal -> {OUT_FILE}")


if __name__ == "__main__":
    main()
