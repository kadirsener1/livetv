# -*- coding: utf-8 -*-
"""
Boss (Spor-BS) M3U Güncelleyici — düzeltilmiş sürüm

Orijinal koda göre değişiklikler:
  1. Yollar script klasörüne göre çözülüyor (cwd'den bağımsız):
     tv247tr.m3u -> <script_dir>/tv247tr.m3u , boss/ -> <script_dir>/boss
  2. boss/ dosyaları mevcut dosya adlarıyla TÜRKÇE-DUYARLI, büyük/küçük harf
     bağımsız eşleştirilir. API kanal adını değiştirdiyse (örn. 'beIN Sports 1'
     -> 'beIN Sports 1 HD') eski dosya tanınıp AYNI dosya güncellenir; kopya
     dosya oluşmaz.
  3. Her kanal için log: + oluşturuldu / ~ güncellendi / = değişmedi.
  4. Bu çalıştırmada güncellenmeyen eski boss dosyaları listelenir (sessiz
     kalmaz).
  5. Ana m3u'da eşleşme artık #EXTINF görünen adı üzerinden yapılır (kanal adı
     substring'i yalnızca geriye dönük yedek). #EXTVLCOPT satırları korunur,
     #EXTINF satırları asla 'yorum' sanılıp yutulmaz.
  6. Dosya yazma hataları loglanır; run sonunda boss/ doğrulama listesi basılır.
"""

import asyncio
import os
import re
import time
import requests
from playwright.async_api import async_playwright

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_FILE = os.path.join(BASE_DIR, "tv247tr.m3u")
BOSS_DIR = os.path.join(BASE_DIR, "boss")
API_URL = "https://tflix-document-channels.cloudvix001.workers.dev/api/channels"
CONCURRENCY_LIMIT = 4  # Aynı anda taranacak kanal sayısı

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
RESET = "\033[0m"


def log(msg):
    print(msg, flush=True)


# ----------------------------------------------------------------------------
# İsim normalizasyonu: dosya adı eşleştirmesi için (TR karakter + büyük/küçük)
# ----------------------------------------------------------------------------
_TR_MAP = str.maketrans({
    "İ": "i", "I": "i", "ı": "i",
    "Ş": "s", "ş": "s", "Ğ": "g", "ğ": "g",
    "Ü": "u", "ü": "u", "Ö": "o", "ö": "o", "Ç": "c", "ç": "c",
})


def sanitize_filename(name: str) -> str:
    """Windows/Unix'te dosya adında geçersiz karakterleri temizler."""
    cleaned = re.sub(r'[\\/*?:"<>|\r\n\t]', "", name)
    cleaned = cleaned.strip().strip(".")
    return cleaned or "kanal"


def norm_key(name: str) -> str:
    """Eşleştirme anahtarı: 'beIN Sports 1' == 'bein sports 1' == 'BEİN SPORTS 1'"""
    return sanitize_filename(name).translate(_TR_MAP).casefold()


# Kalite ekleri: 'beIN Sports 1 HD' ~ 'beIN Sports 1' eşleşsin, ama
# 'S Sport' ~ 'S Sport 2' EŞLEŞMESİN (numara/kanal farkı korunur)
_QUALITY_TOKENS = {"hd", "fhd", "uhd", "sd", "4k", "hq", "fullhd", "tr"}


def loose_key(name: str) -> str:
    """Kalite ekleri atılmış, boşlukları normalize edilmiş anahtar."""
    k = norm_key(name)
    toks = [t for t in re.split(r"[\s._\-]+", k) if t and t not in _QUALITY_TOKENS]
    return " ".join(toks)


def find_channel(name: str, lookup: dict, loose_lookup: dict):
    """Önce tam eşleşme, sonra (tek aday varsa) kalite-eki toleranslı eşleşme."""
    k = norm_key(name)
    if k in lookup:
        return lookup[k]
    cands = loose_lookup.get(loose_key(name))
    if cands and len(cands) == 1:
        return cands[0]
    return None


def fetch_channels_from_api():
    try:
        log("API'den kanal listesi alınıyor...")
        response = requests.get(API_URL, timeout=10)
        if response.status_code == 200:
            data = response.json()
            channels = []
            items = data if isinstance(data, list) else data.get("channels", data.get("data", []))

            for item in items:
                # Sadece Turkey (Türkiye) bölgesine ait kanalları filtrele
                region = str(item.get("region", "")).lower()
                region_name = str(item.get("regionName", "")).lower()

                if "turkey" in region or "turkey" in region_name or "türkiye" in region_name:
                    name = item.get("name") or item.get("title")
                    path = item.get("path") or item.get("url") or item.get("code")
                    logo = item.get("logo", "")

                    if name and path:
                        channels.append({"name": name, "url": path, "logo": logo})

            log(f"API'den toplam {len(channels)} Türkiye kanalı başarıyla filtrelendi.")
            return channels
    except Exception as e:
        log(f"API'den kanal listesi alınırken hata oluştu: {e}")
    return []


async def get_stream_url(browser, ch):
    page = await browser.new_page()
    stream_url = None

    def handle_request(request):
        nonlocal stream_url
        if ".m3u8" in request.url and not stream_url:
            stream_url = request.url

    page.on("request", handle_request)

    try:
        log(f"Taranıyor: {ch['name']} ({ch['url']})")
        await page.goto(ch['url'], timeout=45000)
        await page.wait_for_timeout(5000)
    except Exception as e:
        log(f"Yükleme hatası ({ch['name']}): {e}")

    await page.close()
    return ch['name'], ch['logo'], stream_url


def boss_file_content(ch_name, data):
    logo_attr = f' tvg-logo="{data["logo"]}"' if data.get("logo") else ""
    return (
        "#EXTM3U\n"
        f'#EXTINF:-1 tvg-name="{ch_name}"{logo_attr} group-title="Spor-BS",{ch_name}\n'
        f"#EXTVLCOPT:http-user-agent={UA}\n"
        "#EXTVLCOPT:network-caching=5000\n"
        "#EXTVLCOPT:live-caching=5000\n"
        f"{data['link']}\n"
    )


def save_boss_files(updated_links):
    """Her kanal için boss/ klasörüne Tivimate uyumlu .m3u8 yazar/günceller."""
    os.makedirs(BOSS_DIR, exist_ok=True)

    # Mevcut boss dosyalarını normalize anahtarla indeksle (isim değişikliklerini yakala)
    existing_by_key = {}
    try:
        for fn in os.listdir(BOSS_DIR):
            if fn.lower().endswith(".m3u8"):
                existing_by_key.setdefault(norm_key(fn[:-5]), fn)
    except OSError:
        pass

    created = changed = same = failed = 0
    written_files = set()
    used_keys = {}

    # Kalite-eki toleranslı ikinci indeks (ör. 'BEİN SPORTS 1' <> 'beIN Sports 1 HD')
    loose_by_key = {}
    for fn in existing_by_key.values():
        loose_by_key.setdefault(loose_key(fn[:-5]), []).append(fn)

    for ch_name, data in updated_links.items():
        link = (data.get("link") or "").strip()
        if not link:
            continue

        key = norm_key(ch_name)
        if key in used_keys and used_keys[key] != ch_name:
            log(f"{YELLOW}[!] Uyarı: '{ch_name}' ve '{used_keys[key]}' aynı dosya adına düşüyor; son yazılan kazanır.{RESET}")
        used_keys[key] = ch_name

        # Repoda zaten bu kanalın bir dosyası varsa (farklı büyük/küçük harfle veya
        # kalite ekiyle yazılmış olsa bile) ONUN adıyla güncelle; yoksa yeni adla oluştur.
        fname = existing_by_key.get(key)
        if not fname:
            lk = loose_key(ch_name)
            cands = loose_by_key.get(lk, [])
            if len(cands) == 1:
                fname = cands[0]
        fname = fname or (sanitize_filename(ch_name) + ".m3u8")
        path = os.path.join(BOSS_DIR, fname)

        old = None
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    old = f.read()
            except OSError as e:
                log(f"{YELLOW}[!] boss/{fname} okunamadı: {e}{RESET}")

        content = boss_file_content(ch_name, data)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
        except OSError as e:
            failed += 1
            log(f"{RED}[✗] boss/{fname} yazılamadı: {e}{RESET}")
            continue

        written_files.add(fname)
        if old is None:
            created += 1
            log(f"  + boss/{fname} oluşturuldu")
        elif old != content:
            changed += 1
            log(f"  ~ boss/{fname} güncellendi")
        else:
            same += 1
            log(f"  = boss/{fname} değişmedi (link öncekiyle aynı)")

    log(f"{GREEN}[✓] boss/ klasörü: {created} yeni, {changed} güncellendi, {same} aynı kaldı"
        + (f", {RED}{failed} HATA{RESET}" if failed else RESET))

    # Bu çalıştırmada dokunulmayan dosyalar (= eski/isim değiştirmiş olabilir)
    try:
        all_files = sorted(f for f in os.listdir(BOSS_DIR) if f.lower().endswith(".m3u8"))
        stale = [f for f in all_files if f not in written_files]
        if stale:
            log(f"{YELLOW}[i] Bu çalıştırmada güncellenmeyen {len(stale)} boss dosyası var "
                f"(API'de aynı adla yok — kanal adı değişmiş olabilir):{RESET}")
            for f in stale[:40]:
                log(f"    - boss/{f}")
    except OSError:
        pass

    return created, changed, same, failed


def update_main_playlist(updated_links):
    """Ana tv247tr.m3u dosyasında eşleşen kanalların linklerini yeniler, yenileri ekler."""
    if not os.path.exists(OUTPUT_FILE):
        with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")

    with open(OUTPUT_FILE, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()

    lookup = {norm_key(k): k for k in updated_links}
    loose_lookup = {}
    for k in updated_links:
        loose_lookup.setdefault(loose_key(k), []).append(k)
    processed = set()
    replaced = 0
    new_lines = []

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        matched = None

        if stripped.startswith("#EXTINF"):
            # Görünen ad (son virgülden sonrası) üzerinden eşleştir:
            # tam eşleşme, yoksa TEK adaylı kalite-eki toleranslı eşleşme.
            # (Eski substring yöntemi 'S Sport' -> 'S Sport 2' hatasına yol açıyordu.)
            if "," in stripped:
                display = stripped.rsplit(",", 1)[1].strip()
                matched = find_channel(display, lookup, loose_lookup)
            if not matched:
                # Görünen ad boşsa tvg-name özniteliğini dene
                m = re.search(r'tvg-name="([^"]+)"', stripped)
                if m:
                    matched = find_channel(m.group(1), lookup, loose_lookup)

        if matched:
            processed.add(matched)
            new_lines.append(line)
            i += 1
            # #EXTVLCOPT vb. yorum satırlarını koru; AMA #EXTINF'leri asla yutma
            while (i < len(lines)
                   and lines[i].strip().startswith("#")
                   and not lines[i].strip().startswith("#EXTINF")):
                new_lines.append(lines[i])
                i += 1
            # Sıradaki satır gerçekten bir URL ise linki yenile
            if i < len(lines) and lines[i].strip() and not lines[i].strip().startswith("#"):
                new_lines.append(updated_links[matched]["link"] + "\n")
                replaced += 1
                i += 1
            continue

        new_lines.append(line)
        i += 1

    # Eşleşmeyen (yeni) kanalları ekle
    added = 0
    for ch_name, data in updated_links.items():
        if ch_name in processed:
            continue
        logo_attr = f' tvg-logo="{data["logo"]}"' if data.get("logo") else ""
        new_lines.append(f'\n#EXTINF:-1 tvg-name="{ch_name}"{logo_attr} group-title="Spor-BS",{ch_name}\n')
        new_lines.append(f"#EXTVLCOPT:http-user-agent={UA}\n")
        new_lines.append("#EXTVLCOPT:network-caching=5000\n")
        new_lines.append("#EXTVLCOPT:live-caching=5000\n")
        new_lines.append(f"{data['link']}\n")
        added += 1

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.writelines(new_lines)

    log(f"{GREEN}[✓] tv247tr.m3u: {replaced} kanal linki yenilendi, {added} yeni kanal eklendi.{RESET}")


async def main():
    log(f"[i] Çalışma klasörü : {BASE_DIR}")
    log(f"[i] Ana M3U          : {OUTPUT_FILE}")
    log(f"[i] Boss klasörü     : {BOSS_DIR}")

    channels_to_update = fetch_channels_from_api()
    if not channels_to_update:
        log("Taranacak Türkiye kanalı bulunamadı!")
        return

    updated_links = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)

        semaphore = asyncio.Semaphore(CONCURRENCY_LIMIT)

        async def sem_task(ch):
            async with semaphore:
                return await get_stream_url(browser, ch)

        tasks = [sem_task(ch) for ch in channels_to_update]
        results = await asyncio.gather(*tasks)

        for name, logo, link in results:
            if link:
                log(f" Başarılı! {name} linki alındı.")
                updated_links[name] = {"link": link, "logo": logo}
            else:
                log(f" {name} için link alınamadı.")

        await browser.close()

    if not updated_links:
        log(f"{RED}Hiç link alınamadı; dosyalara dokunulmadı.{RESET}")
        return

    # 1) boss/ klasöründeki kanal dosyaları
    log("")
    save_boss_files(updated_links)

    # 2) ana m3u
    update_main_playlist(updated_links)

    # 3) Doğrulama: boss/ klasöründe şu an ne var?
    try:
        files = sorted(f for f in os.listdir(BOSS_DIR) if f.lower().endswith(".m3u8"))
        log(f"\n[i] Doğrulama: boss/ klasöründe şu an {len(files)} adet .m3u8 var:")
        for f in files[:40]:
            p = os.path.join(BOSS_DIR, f)
            log(f"    - {f}  ({os.path.getsize(p)} byte, son değişiklik: "
                f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(os.path.getmtime(p)))})")
        if len(files) > 40:
            log(f"    ... ve {len(files) - 40} dosya daha")
    except OSError as e:
        log(f"{YELLOW}[!] boss/ doğrulama listesi alınamadı: {e}{RESET}")

    log(f"\n{GREEN}İşlem tamam! Ana liste ve 'boss' klasöründeki .m3u8 dosyaları "
        f"Tivimate uyumlu formatla güncellendi.{RESET}")


if __name__ == "__main__":
    asyncio.run(main())
