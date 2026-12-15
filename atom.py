# -*- coding: utf-8 -*-
"""
AtomSporTV Playwright M3U Güncelleyici (düzeltilmiş sürüm)

Orijinal koda göre değişiklikler:
1. Dosya yolları artık script'in bulunduğu klasöre göre çözülüyor (cwd'den bağımsız).
     OUTPUT_FILE -> <script_dir>/tv247tr.m3u , INDIVIDUAL_DIR -> <script_dir>/atom
2. Playwright hataları artık 'except: pass' ile yutulmuyor; log'a yazılıyor.
3. Her kanal için atom/<id>.m3u8 dosyasının durumu log'lanıyor:
     '+' oluşturuldu / '~' güncellendi / '=' değişmedi (link aynı).
4. Run sonunda atom/ klasörünün içeriği doğrulanıp listeleniyor.
5. Özet: kaç kanal bulundu, kaçı bulunamadı.
6. Mevcut M3U ve tekil .m3u8 dosyalarındaki group-title değerleri korunuyor;
     yalnızca kanal adına göre link güncelleniyor.
"""

import os
import re
import time
from playwright.sync_api import sync_playwright

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_FILE = os.path.join(BASE_DIR, "tv247tr.m3u")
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
            # Eskiden bu hata sessizce yutuluyordu; artık log'da görünür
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


def update_m3u(working_channels):
    """Mevcut M3U dosyasını ve kanal gruplarını bozmadan SADECE eşleşen kanal linklerini günceller"""
    log(f"\nM3U dosyası taranıyor ve güncelleniyor: {OUTPUT_FILE}...")

    new_channels_dict = {
        ch["name"].strip().lower(): {
            "id": ch["id"],
            "name": ch["name"],
            "url": ch["url"].strip(),
            "group": "Spor"
        }
        for ch in working_channels if "url" in ch
    }

    if not os.path.exists(OUTPUT_FILE):
        with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")
            for ch in working_channels:
                f.write(f'#EXTINF:-1 tvg-id="{ch["id"]}" tvg-name="{ch["name"]}" group-title="Spor",{ch["name"]}\n')
                f.write(f'{ch["url"]}\n\n')
        log(f"{GREEN}[✓] Yeni M3U dosyası oluşturuldu.{RESET}")
        return

    with open(OUTPUT_FILE, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()

    updated_lines = []
    updated_count = 0
    processed_channels = set()

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("#EXTINF"):
            if "," in stripped:
                channel_name = stripped.rsplit(",", 1)[1].strip().lower()
                if channel_name in new_channels_dict:
                    ch_info = new_channels_dict[channel_name]
                    processed_channels.add(channel_name)

                    # Mevcut #EXTINF satırını (ve içindeki group-title'ı) aynen koru
                    updated_lines.append(line if line.endswith("\n") else line + "\n")
                    i += 1

                    # Bir sonraki satırdaki stream URL'sini güncelle
                    if i < len(lines):
                        updated_lines.append(ch_info["url"] + "\n")
                        updated_count += 1
                    else:
                        updated_lines.append(ch_info["url"] + "\n")
                        updated_count += 1
                    i += 1
                    continue

            updated_lines.append(line)
            i += 1
        else:
            updated_lines.append(line)
            i += 1

    added_new_count = 0
    for ch_name_lower, ch_data in new_channels_dict.items():
        if ch_name_lower not in processed_channels:
            updated_lines.append(f'\n#EXTINF:-1 tvg-id="{ch_data["id"]}" tvg-name="{ch_data["name"]}" group-title="{ch_data["group"]}",{ch_data["name"]}\n')
            updated_lines.append(ch_data["url"] + "\n")
            added_new_count += 1

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.writelines(updated_lines)

    log(f"{GREEN}[✓] M3U güncellendi! {updated_count} kanalın linki yenilendi, "
        f"{added_new_count} yeni kanal eklendi. Gruplar ve diğer kanallar korundu.{RESET}")


def main():
    log(f"{GREEN}AtomSporTV Playwright M3U Güncelleyici{RESET}")
    log("=" * 60)
    log(f"[i] Çalışma klasörü : {BASE_DIR}")
    log(f"[i] Ana M3U        : {OUTPUT_FILE}")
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
        log(f"\n{RED}❌ Hiçbir kanal linki yakalanamadı. M3U dosyasına dokunulmadı.{RESET}")
        return

    log("")
    save_individual_m3u8_files(working_channels)
    update_m3u(working_channels)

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
