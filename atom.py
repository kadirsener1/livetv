# -*- coding: utf-8 -*-
"""
AtomSporTV Playwright M3U8 Güncelleyici (sadece atom/ klasörü)

Özellikler:
1. Dosya yolları script'in bulunduğu klasöre göre çözülür (cwd'den bağımsız):
     INDIVIDUAL_DIR -> <script_dir>/atom
2. Ana M3U dosyasına hiçbir şekilde yazma veya güncelleme yapılmaz.
3. Playwright hataları log'a yazılır.
4. Her kanal için atom/<id>.m3u8 dosyasının durumu log'lanır:
     '+' oluşturuldu / '~' güncellendi / '=' değişmedi (link aynı).
5. Mevcut .m3u8 dosyasında group-title varsa korunur, yoksa 'Spor' yazılır.
6. Her .m3u8 dosyasında stream linkinden hemen önce #EXT-X-VERSION:3 ve
     #EXT-X-STREAM-INF:BANDWIDTH=8000000 satırları eklenir.
7. Run sonunda atom/ klasörünün içeriği doğrulanıp listelenir ve özet basılır.
"""

import os
import re
import time
from playwright.sync_api import sync_playwright

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INDIVIDUAL_DIR = os.path.join(BASE_DIR, "atom")

GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
RESET = "\033[0m"


def log(msg):
    print(msg, flush=True)


def get_channel_m3u8_with_browser(channel_id):
    """Playwright kullanarak tarayıcı tabanlı m3u8 / stream linkini yakala"""
    base_domain = "https://www.atomsportv520.top"
    target_url = f"{base_domain}/matches?id={channel_id}"
    captured_url = None

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        )
        context.set_extra_http_headers({
            "Referer": "https://url24.link/",
            "Origin": base_domain
        })

        page = context.new_page()

        def handle_request(request):
            nonlocal captured_url
            if captured_url:
                return
            if ".m3u8" in request.url or "manifest" in request.url:
                captured_url = request.url

        page.on("request", handle_request)

        try:
            page.goto(target_url, timeout=15000)
            page.wait_for_timeout(4000)

            if not captured_url:
                content = page.content()
                match = re.search(r'(https?://[^\s\'"]+?\.m3u8[^\s\'"]*)', content)
                if match:
                    captured_url = match.group(1).replace('\\', '')

        except Exception as e:
            log(f"{YELLOW}[!] {channel_id}: tarayıcı hatası: {type(e).__name__}: {e}{RESET}")
        finally:
            browser.close()

    return captured_url


def get_all_channels():
    """Sadece TV kanallarının ID ve isim listesi"""
    return [
        ("bein-sports-1", "BEIN SPORTS 1-A"),
        ("bein-sports-2", "BEIN SPORTS 2-A"),
        ("bein-sports-3", "BEIN SPORTS 3-A"),
        ("bein-sports-4", "BEIN SPORTS 4-A"),
        ("bein-sports-5", "BEIN SPORTS 5-A"),
        ("bein-sports-max-1", "BEIN SPORTS MAX 1-A"),
        ("bein-sports-max-2", "BEIN SPORTS MAX 2-A"),
        ("s-sport", "S SPORT-A"),
        ("s-sport-2", "S SPORT 2-A"),
        ("a-spor", "A SPOR-A"),
    ]


def _extract_group_from_extinf(extinf_line, default_group="Spor"):
    """#EXTINF satırındaki mevcut group-title değerini döndürür"""
    match = re.search(r'group-title="([^"]*)"', extinf_line)
    if match:
        return match.group(1)
    return default_group


def save_individual_m3u8_files(working_channels):
    """Bulunan her kanal için 'atom' klasörü içinde ayrı bir .m3u8 dosyası oluşturur/günceller"""
    os.makedirs(INDIVIDUAL_DIR, exist_ok=True)
    saved = 0
    changed = 0
    same = 0

    for ch in working_channels:
        url = ch.get("url", "").strip()
        if not url:
            continue
        safe_id = re.sub(r'[^a-zA-Z0-9_-]', '_', ch["id"].strip())
        file_path = os.path.join(INDIVIDUAL_DIR, f"{safe_id}.m3u8")

        old_content = None
        group_title = "Spor"
        if os.path.exists(file_path):
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                old_content = f.read()
            for old_line in old_content.splitlines():
                if old_line.strip().startswith("#EXTINF"):
                    group_title = _extract_group_from_extinf(old_line, default_group="Spor")
                    break

        new_content = (
            "#EXTM3U\n"
            f'#EXTINF:-1 tvg-id="{ch["id"]}" tvg-name="{ch["name"]}" group-title="{group_title}",{ch["name"]}\n'
            "#EXT-X-VERSION:3\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=8000000\n"
            f"{url}\n"
        )

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(new_content)

        saved += 1
        if old_content is None:
            changed += 1
            log(f"  + atom/{safe_id}.m3u8 oluşturuldu")
        elif old_content != new_content:
            changed += 1
            log(f"  ~ atom/{safe_id}.m3u8 güncellendi")
        else:
            same += 1
            log(f"  = atom/{safe_id}.m3u8 değişmedi (link öncekiyle aynı)")

    log(f"{GREEN}[✓] '{INDIVIDUAL_DIR}' klasörüne {saved} dosya yazıldı "
        f"({changed} değişti, {same} aynı kaldı).{RESET}")
    return saved, changed, same


def main():
    log(f"{GREEN}AtomSporTV Playwright M3U8 Güncelleyici (Sadece atom/){RESET}")
    log("=" * 60)
    log(f"[i] Çalışma klasörü : {BASE_DIR}")
    log(f"[i] Kanal klasörü  : {INDIVIDUAL_DIR}")

    channels = get_all_channels()
    working_channels = []

    log(f"\n{len(channels)} kanal taranıyor...")
    for i, (cid, name) in enumerate(channels):
        log(f"{i+1:2d}. {name}...")
        url = get_channel_m3u8_with_browser(cid)
        if url:
            log(f"{GREEN}✓ Bulundu{RESET}")
            working_channels.append({"id": cid, "name": name, "url": url})
        else:
            log("✗ Bulunamadı")
        time.sleep(0.3)

    if not working_channels:
        log(f"\n{RED}❌ Hiçbir kanal linki yakalanamadı. 'atom/' dosyalarına dokunulmadı.{RESET}")
        return

    log("")
    save_individual_m3u8_files(working_channels)

    # --- Doğrulama: atom/ klasöründe gerçekten ne var? ---
    try:
        existing = sorted(f for f in os.listdir(INDIVIDUAL_DIR) if f.endswith(".m3u8"))
        log(f"\n[i] Doğrulama: atom/ klasöründe şu an {len(existing)} adet .m3u8 var:")
        for f in existing:
            p = os.path.join(INDIVIDUAL_DIR, f)
            log(f"    - {f}  ({os.path.getsize(p)} byte, son değişiklik: "
                f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(os.path.getmtime(p)))})")
    except Exception as e:
        log(f"{YELLOW}[!] atom/ doğrulama listesi alınamadı: {e}{RESET}")

    log(f"\n{GREEN}Özet: {len(working_channels)}/{len(channels)} kanal bulundu.{RESET}")


if __name__ == "__main__":
    main()
