import asyncio
import os
import re
import requests
from urllib.parse import urljoin
from playwright.async_api import async_playwright

# Scriptin bulunduğu klasörü esas alıyoruz. Böylece komut hangi çalışma
# klasöründen verilirse verilsin "boss" klasörü hep aynı yerde güncellenir.
try:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:  # interaktif/notebook ortamı için yedek
    BASE_DIR = os.getcwd()

OUTPUT_FILE = os.path.join(BASE_DIR, "tv247tr.m3u")
BOSS_DIR = os.path.join(BASE_DIR, "boss")
API_URL = "https://tflix-document-channels.cloudvix001.workers.dev/api/channels"
CONCURRENCY_LIMIT = 4  # Aynı anda taranacak kanal sayısı
PAGE_WAIT_MS = 6000    # Sayfa yüklendikten sonra yayın taraması için bekleme

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

INVALID_FILENAME_CHARS = re.compile(r'[\\/*?:"<>|]')
MAX_FILENAME_LENGTH = 180


def fetch_channels_from_api():
    try:
        print("API'den kanal listesi alınıyor...")
        response = requests.get(API_URL, timeout=10)
        if response.status_code == 200:
            data = response.json()
            channels = []
            items = data if isinstance(data, list) else data.get("channels", data.get("data", []))

            for item in items:
                # Sadece Türkiye bölgesine ait kanalları filtrele
                region = str(item.get("region", "")).lower()
                region_name = str(item.get("regionName", "")).lower()

                if "turkey" in region or "turkey" in region_name or "türkiye" in region_name:
                    name = item.get("name") or item.get("title")
                    path = item.get("path") or item.get("url") or item.get("code")
                    logo = item.get("logo", "")

                    if name and path:
                        channels.append({"name": name, "url": path, "logo": logo})

            print(f"API'den toplam {len(channels)} Türkiye kanalı başarıyla filtrelendi.")
            return channels
    except Exception as e:
        print(f"API'den kanal listesi alınırken hata oluştu: {e}")
    return []


def safe_filename(name):
    """Windows/Linux'ta güvenli bir .m3u8 dosya adı üretir."""
    name = INVALID_FILENAME_CHARS.sub("_", str(name))
    name = re.sub(r"\s+", " ", name).strip().rstrip(". ")
    if not name:
        name = "kanal"
    filename = name + ".m3u8"
    if len(filename) > MAX_FILENAME_LENGTH:
        filename = filename[: MAX_FILENAME_LENGTH - 5] + ".m3u8"
    return filename


def logo_attribute(logo):
    if not isinstance(logo, str):
        return ""
    logo = logo.strip().replace('"', "%22")
    return f' tvg-logo="{logo}"' if logo else ""


def build_boss_content(ch_name, logo, link):
    return (
        "#EXTM3U\n"
        f'#EXTINF:-1 tvg-name="{ch_name}"{logo_attribute(logo)} group-title="Spor-BS",{ch_name}\n'
        f"#EXTVLCOPT:http-user-agent={USER_AGENT}\n"
        "#EXTVLCOPT:network-caching=5000\n"
        "#EXTVLCOPT:live-caching=5000\n"
        f"{link}\n"
    )


def write_boss_file(ch_name, logo, link, boss_dir=BOSS_DIR):
    """Bir kanalın boss/*.m3u8 dosyasını yenisiyle yerine yazar."""
    os.makedirs(boss_dir, exist_ok=True)
    path = os.path.join(boss_dir, safe_filename(ch_name))
    tmp_path = path + ".tmp"

    try:
        # Önce geçici dosyaya yazıp tek seferde yerine koyuyoruz.
        # Böylece yarım yazılmış/bozuk bir .m3u8 dosyası kalmaz.
        with open(tmp_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(build_boss_content(ch_name, logo, link))
        os.replace(tmp_path, path)
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        raise

    # Yazılan dosyayı geri okuyup bağlantının gerçekten güncel olduğunu kontrol edelim.
    with open(path, "r", encoding="utf-8") as f:
        content_lines = [line.strip() for line in f
                         if line.strip() and not line.startswith("#")]
    if not content_lines or content_lines[-1] != str(link).strip():
        raise RuntimeError(f"Yazılan dosya doğrulanamadı: {path}")
    return path


async def get_stream_url(browser, ch):
    page = await browser.new_page()
    stream_url = None

    def handle_request(request):
        nonlocal stream_url
        if stream_url is None and ".m3u8" in request.url:
            stream_url = request.url

    page.on("request", handle_request)

    try:
        print(f"Taranıyor: {ch['name']} ({ch['url']})")
        await page.goto(ch['url'], timeout=45000, wait_until="domcontentloaded")
        await page.wait_for_timeout(PAGE_WAIT_MS)
    except Exception as e:
        print(f"Yükleme hatası ({ch['name']}): {e}")
    finally:
        # Sayfa yüklenemediyse bile HTML'de manşet linki olabilir; son çare olarak bakarız.
        if not stream_url:
            try:
                if page.url.startswith("http"):
                    html = await page.content()
                    match = re.search(r'["\']([^"\']+\.m3u8(?:\?[^"\']*)?)["\']', html)
                    if match:
                        stream_url = urljoin(page.url, match.group(1))
            except Exception:
                pass
        await page.close()

    return ch['name'], ch['logo'], stream_url


def extinf_name(line):
    """#EXTINF satırından kanal adını çıkarır (tvg-name öncelikli)."""
    match = re.match(r'^#EXTINF:[^\n]*?tvg-name="([^"]*)"', line)
    if match:
        return match.group(1)
    if line.startswith("#EXTINF"):
        return line.rsplit(",", 1)[-1].strip()
    return None


def update_main_list(updated_links, output_file=OUTPUT_FILE):
    """Ana .m3u listesindeki bağlantıları günceller; yeni kanalları ekler."""
    if not os.path.exists(output_file):
        with open(output_file, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")

    with open(output_file, "r", encoding="utf-8") as f:
        lines = f.readlines()

    new_lines = []
    updated_names = set()
    i = 0

    while i < len(lines):
        line = lines[i]
        name = extinf_name(line)

        if name and name in updated_links:
            # Kanal başlığı ve ona ait EXTINF/EXTVLCOPT satırları korunur.
            new_lines.append(line)
            i += 1
            while i < len(lines) and lines[i].strip().startswith("#"):
                new_lines.append(lines[i])
                i += 1
            if i < len(lines):
                new_lines.append(updated_links[name]["link"] + "\n")
                i += 1
            updated_names.add(name)
        else:
            new_lines.append(line)
            i += 1

    added = []
    for ch_name, data in updated_links.items():
        if ch_name in updated_names:
            continue
        new_lines.append("\n")
        new_lines.append(
            f'#EXTINF:-1 tvg-name="{ch_name}"{logo_attribute(data.get("logo"))} '
            f'group-title="Spor-BS",{ch_name}\n'
        )
        new_lines.append(f"#EXTVLCOPT:http-user-agent={USER_AGENT}\n")
        new_lines.append("#EXTVLCOPT:network-caching=5000\n")
        new_lines.append("#EXTVLCOPT:live-caching=5000\n")
        new_lines.append(f"{data['link']}\n")
        added.append(ch_name)

    with open(output_file, "w", encoding="utf-8") as f:
        f.writelines(new_lines)

    return {"updated": len(updated_names), "added": len(added)}


async def main():
    print(f"Çalışma klasörü : {BASE_DIR}")
    print(f"Ana liste      : {OUTPUT_FILE}")
    print(f"Boss klasörü    : {BOSS_DIR}")

    channels_to_update = fetch_channels_from_api()
    if not channels_to_update:
        print("Taranacak Türkiye kanalı bulunamadı!")
        return

    updated_links = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"],
        )

        semaphore = asyncio.Semaphore(CONCURRENCY_LIMIT)

        async def sem_task(ch):
            async with semaphore:
                try:
                    return await get_stream_url(browser, ch)
                except Exception as e:
                    print(f"[HATA] {ch['name']}: {e}")
                    return ch['name'], ch['logo'], None

        tasks = [sem_task(ch) for ch in channels_to_update]
        results = await asyncio.gather(*tasks)

        try:
            await browser.close()
        except Exception:
            pass

    for name, logo, link in results:
        if link:
            print(f"Başarılı: {name}")
            updated_links[name] = {"link": link, "logo": logo}
        else:
            # Bu kanalın eski dosyası bilinçli olarak korunuyor; üzerine yazmıyoruz.
            print(f"Link alınamadı: {name} (eski dosya korunuyor)")

    if not updated_links:
        print("Hiçbir kanal için yeni bağlantı alınamadı; dosyaların üzerine yazılmadı.")
        return

    os.makedirs(BOSS_DIR, exist_ok=True)
    boss_ok = 0
    boss_failed = 0

    for name, data in updated_links.items():
        try:
            path = write_boss_file(name, data.get("logo"), data["link"])
            boss_ok += 1
            print(f"boss güncellendi: {os.path.relpath(path, BASE_DIR)}")
        except Exception as e:
            boss_failed += 1
            print(f"[HATA] boss dosyası yazılamadı ({name}): {e}")

    main_stats = update_main_list(updated_links)

    print("\nİşlem tamam!")
    print(f"  boss klasörü : {boss_ok} dosya güncellendi"
          + (f", {boss_failed} başarısız" if boss_failed else ""))
    print(f"  ana liste    : {main_stats['updated']} güncellendi"
          + (f", {main_stats['added']} yeni eklendi" if main_stats['added'] else ""))


if __name__ == "__main__":
    asyncio.run(main())
