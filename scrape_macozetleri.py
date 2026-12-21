#!/usr/bin/env python3
"""
BeIN Sports Super Lig mac ozetlerini cekip tv247tr.m3u playlist'inin basina ekler.
Sadece group-title="Süper Lig Özetleri" olan eski kayitlari silip yenilerini en basa yazar,
listedeki diger kanallara dokunmaz.

Kullanim:
    python scrape_macozetleri.py
    OUTPUT=/path/to/tv247tr.m3u python scrape_macozetleri.py
"""
import html
import json
import os
import re
import sys
import time
import urllib.request

LIST_URL = "https://beinsports.com.tr/mac-ozetleri-goller/super-lig"
BASE = "https://beinsports.com.tr"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
GROUP = "Süper Lig Özetleri"
PLACEHOLDER_MARKERS = ("ligtvcomtr_tauri_haber_26_11_bas11_23kas_ip",)


def fetch(url):
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read().decode("utf-8", errors="replace")
                return data, r.geturl()
        except Exception as e:
            last = e
            time.sleep(2 * (attempt + 1))
    raise last


def get_summary_paths():
    text, _ = fetch(LIST_URL)
    paths = set(re.findall(r"/lig/super-lig/ozet/[A-Za-z0-9/_-]+", text))
    paths |= set(re.findall(r"/mac-ozetleri-goller/super-lig/ozet/[A-Za-z0-9/_-]+", text))
    return sorted(p.rstrip("/") for p in paths)


def parse_match(path):
    url = BASE + path
    text, _ = fetch(url)

    content_url = None
    thumb = ""
    name = None
    for m in re.finditer(r'<script type="application/ld\+json"[^>]*>(.*?)</script>',
                         text, re.S):
        try:
            obj = json.loads(m.group(1))
        except Exception:
            continue
        if isinstance(obj, dict) and obj.get("@type") == "VideoObject":
            content_url = html.unescape(obj.get("contentUrl") or "")
            thumbs = obj.get("thumbnailUrl") or []
            if isinstance(thumbs, list) and thumbs:
                thumb = thumbs[0]
            elif isinstance(thumbs, str):
                thumb = thumbs
            name = obj.get("name")

    if not name:
        m = re.search(r"<title[^>]*>(.*?)</title>", text, re.S)
        if m:
            name = m.group(1).split("|")[0].strip()

    if name:
        name = re.sub(r"\s*Maç Özeti.*", "", name, flags=re.I).strip()
        name = re.sub(r"\s+", " ", name)

    # resolve redirect -> direct mp4
    video_url = content_url
    if content_url:
        try:
            req = urllib.request.Request(content_url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                video_url = r.geturl()
        except Exception as e:
            print("WARN resolve redirect failed:", path, e, file=sys.stderr)

    slug = path.rstrip("/").split("/")[-1]
    tvg_id = "superlig_" + slug
    display = (name + " (Maç Özeti)") if name else (slug + " (Maç Özeti)")
    return slug, tvg_id, name or slug, display, video_url or "", thumb or ""


def is_placeholder_url(url, name="", tvg_id=""):
    if any(m in url for m in PLACEHOLDER_MARKERS):
        return True
    if name.startswith("Süper Lig Maçı ") and "super-lig-maci-" in tvg_id:
        return True
    return False


def filter_other_channels(lines):
    """
    Mevcut M3U satirlarini tarar:
    - group-title="Süper Lig Özetleri" olan kanallari cikarir.
    - Diger tum kanallari ve ust bilgileri (#EXTM3U vb.) korur.
    - #EXTM3U basliginin hemen altini (ekleme noktasi) dondurur.
    """
    kept_lines = []
    i = 0
    n = len(lines)

    while i < n:
        raw_line = lines[i].rstrip("\r\n")
        stripped = raw_line.lstrip()

        if stripped.startswith("#EXTINF"):
            m_group = re.search(r'group-title="([^"]*)"', raw_line)
            group_val = m_group.group(1) if m_group else ""

            block_end = i + 1
            while block_end < n:
                nxt = lines[block_end].strip()
                if nxt == "" or nxt.startswith("#"):
                    if nxt.startswith("#EXTINF"):
                        break
                    block_end += 1
                else:
                    block_end += 1
                    break

            if group_val == GROUP:
                i = block_end
                continue
            else:
                for k in range(i, block_end):
                    kept_lines.append(lines[k].rstrip("\r\n"))
                i = block_end
        else:
            kept_lines.append(raw_line)
            i += 1

    # #EXTM3U basligi yoksa en basa ekle, varsa hemen altindan ekleme yap
    if not kept_lines or not kept_lines[0].lstrip().startswith("#EXTM3U"):
        kept_lines.insert(0, "#EXTM3U")

    insert_idx = 1
    return kept_lines, insert_idx


def main():
    out_path = os.environ.get("OUTPUT", "tv247tr.m3u")

    # Yeni maç özetlerini çek
    new_entries = []
    seen_ids = set()
    try:
        paths = get_summary_paths()
    except Exception as e:
        print("ERROR fetching list page:", e, file=sys.stderr)
        paths = []

    for path in paths:
        try:
            slug, tvg_id, name, display, video_url, thumb = parse_match(path)
        except Exception as e:
            print("ERROR parsing", path, e, file=sys.stderr)
            continue
        if not video_url or is_placeholder_url(video_url, name, tvg_id):
            print("WARN no valid video url:", path, file=sys.stderr)
            continue
        if tvg_id in seen_ids:
            continue
        seen_ids.add(tvg_id)
        new_entries.append({
            "tvg_id": tvg_id,
            "tvg_name": name,
            "logo": thumb,
            "display": display,
            "url": video_url,
        })

    # Mevcut tv247tr.m3u dosyasını oku ve sadece Süper Lig Özetleri grubunu temizle
    existing_lines = []
    if os.path.exists(out_path):
        with open(out_path, encoding="utf-8") as f:
            existing_lines = f.read().splitlines()

    kept_lines, insert_idx = filter_other_channels(existing_lines)

    # Yeni özet satırlarını oluştur
    new_lines = []
    for e in new_entries:
        new_lines.append(
            '#EXTINF:-1 tvg-id="{tid}" tvg-name="{tn}" tvg-logo="{logo}" '
            'group-title="{group}",{disp}'.format(
                tid=e["tvg_id"],
                tn=e["tvg_name"],
                logo=e["logo"],
                group=GROUP,
                disp=e["display"],
            )
        )
        new_lines.append(e["url"])

    # Yeni özetleri #EXTM3U satırının hemen altına (listenin en başına) yerleştir
    final_lines = kept_lines[:insert_idx] + new_lines + kept_lines[insert_idx:]

    content = "\n".join(final_lines).rstrip("\n") + "\n"
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)

    print(f"Updated {out_path}: wrote {len(new_entries)} '{GROUP}' entries at top (other channels preserved).")


if __name__ == "__main__":
    main()
