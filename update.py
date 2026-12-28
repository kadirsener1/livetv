import asyncio
import os
import re
from urllib.parse import urljoin, urlparse, urlunparse
import requests
from playwright.async_api import async_playwright

OUTPUT_FILE = "tv247tr.m3u"
BOSS_DIR = "boss"
API_URL = "https://tflix-document-channels.cloudvix001.workers.dev/api/channels"
BASE_URL = "https://tflix-document-channels.cloudvix001.workers.dev"
CONCURRENCY_LIMIT = 4

# Sabitlenecek domain (site üzerinden açıldığında çıkan domain)
FIXED_DOMAIN = "elif.eromaxe.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


def normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9ğüşıöç]", "", name.lower())


def fix_domain(raw_url: str) -> str:
    """
    Yakalanan .m3u8 linkinin domainini FIXED_DOMAIN ile değiştirir.
    Path (yol) kısmı aynen korunur; çünkü site aynı path'i farklı bir
    geçici CDN domaini üzerinden sunuyor.
    """
    if not raw_url:
        return raw_url
    try:
        parsed = urlparse(raw_url)
        if not parsed.netloc:
            return raw_url
        fixed = parsed._replace(netloc=FIXED_DOMAIN)
        return urlunparse(fixed)
    except Exception:
        return raw_url


def fetch_channels_from_api():
    try:
        print("API'den kanal listesi alınıyor...")
        response = requests.get(API_URL, timeout=15)
        response.raise_for_status()
        data = response.json()
        channels = []
        items = data if isinstance(data, list) else data.get("channels", data.get("data", []))

        for item in items:
            region = str(item.get("region", "")).lower()
            region_name = str(item.get("regionName", "")).lower()

            if "turkey" in region or "turkey" in region_name or "türkiye" in region_name:
                name = (item.get("name") or item.get("title") or "").strip()
                raw_path = item.get("path") or item.get("url") or item.get("code") or ""
                logo = item.get("logo", "")

                if name and raw_path:
                    full_url = (
                        urljoin(BASE_URL + "/", str(raw_path).lstrip("/"))
                        if not str(raw_path).startswith("http")
                        else str(raw_path)
                    )
                    channels.append({"name": name, "url": full_url, "logo": logo})

        print(f"API'den toplam {len(channels)} Türkiye kanalı başarıyla filtrelendi.")
        return channels
    except Exception as e:
        print(f"API'den kanal listesi alınırken hata oluştu: {e}")
    return []


async def get_stream_url(browser, ch):
    context = await browser.new_context(user_agent=USER_AGENT)
    page = await context.new_page()
    found_urls = []

    def add_url(url: str):
        """Domaini düzeltilmiş URL'yi listeye ekler (tekilleştirme ile)."""
        if not url or ".m3u8" not in url:
            return
        fixed = fix_domain(url)
        if fixed not in found_urls:
            found_urls.append(fixed)
            print(f"   [YAKALANDI] {fixed}")

    def handle_request(request):
        add_url(request.url)

    async def handle_response(response):
        add_url(response.url)
        try:
            ctype = response.headers.get("content-type", "").lower()
            if "json" in ctype or "text" in ctype or "mpegurl" in ctype:
                text = await response.text()
                for m in re.findall(r'https?://[^\s"\'<>\\]+\.m3u8[^\s"\'<>\\]*', text):
                    add_url(m)
        except Exception:
            pass

    page.on("request", handle_request)
    page.on("response", handle_response)

    try:
        print(f"Taranıyor: {ch['name']} ({ch['url']})")
        await page.goto(ch["url"], wait_until="domcontentloaded", timeout=45000)
        # Oynatıcının .m3u8 isteğini tetiklemesini bekle
        for _ in range(10):
            if found_urls:
                await page.wait_for_timeout(1500)
                break
            await page.wait_for_timeout(1500)
    except Exception as e:
        print(f"Yükleme hatası ({ch['name']}): {e}")
    finally:
        await context.close()

    # Son yakalanan .m3u8 (genellikle gerçek playlist/master linki) seçilir
    stream_url = found_urls[-1] if found_urls else None
    return ch["name"], ch["logo"], stream_url


def update_boss_m3u8_files(updated_links: dict):
    os.makedirs(BOSS_DIR, exist_ok=True)

    existing_files = {}
    for fname in os.listdir(BOSS_DIR):
        if fname.lower().endswith(".m3u8"):
            fpath = os.path.join(BOSS_DIR, fname)
            base_no_ext = os.path.splitext(fname)[0]
            existing_files[normalize_name(base_no_ext)] = fpath

    for ch_name, data in updated_links.items():
        logo_attr = f' tvg-logo="{data["logo"]}"' if data["logo"] else ""
        norm_ch = normalize_name(ch_name)

        target_path = existing_files.get(norm_ch)
        if not target_path:
            for norm_key, fpath in existing_files.items():
                if norm_ch and (norm_ch in norm_key or norm_key in norm_ch):
                    target_path = fpath
                    break

        if not target_path:
            safe_filename = re.sub(r'[\\/*?:"<>|]', "", ch_name).strip() + ".m3u8"
            target_path = os.path.join(BOSS_DIR, safe_filename)

        if os.path.exists(target_path):
            with open(target_path, "r", encoding="utf-8", errors="ignore") as cf:
                lines = cf.readlines()

            replaced = False
            new_lines = []
            for line in lines:
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    new_lines.append(f"{data['link']}\n")
                    replaced = True
                else:
                    new_lines.append(line)

            if not replaced:
                new_lines.append(f"{data['link']}\n")

            with open(target_path, "w", encoding="utf-8") as cf:
                cf.writelines(new_lines)
        else:
            with open(target_path, "w", encoding="utf-8") as cf:
                cf.write("#EXTM3U\n")
                cf.write(f'#EXTINF:-1 tvg-name="{ch_name}"{logo_attr} group-title="Spor-BS",{ch_name}\n')
                cf.write(f"#EXTVLCOPT:http-user-agent={USER_AGENT}\n")
                cf.write("#EXTVLCOPT:network-caching=5000\n")
                cf.write("#EXTVLCOPT:live-caching=5000\n")
                cf.write(f"{data['link']}\n")


async def main():
    channels_to_update = fetch_channels_from_api()
    if not channels_to_update:
        print("Taranacak Türkiye kanalı bulunamadı!")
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
                print(f"Başarılı! {name} linki alındı: {link}")
                updated_links[name] = {"link": link, "logo": logo}
            else:
                print(f"{name} için link alınamadı.")

        await browser.close()

    if not updated_links:
        print("Hiçbir kanaldan .m3u8 linki yakalanamadı; dosyalar güncellenmedi.")
        return

    update_boss_m3u8_files(updated_links)

    if not os.path.exists(OUTPUT_FILE):
        with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")

    with open(OUTPUT_FILE, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()

    new_lines = []
    i = 0
    while i < len(lines):
        line = lines[i]
        matched_channel = None
        for ch_name in updated_links.keys():
            if ch_name.lower() in line.lower():
                matched_channel = ch_name
                break

        if matched_channel:
            new_lines.append(line)
            i += 1
            while i < len(lines) and lines[i].strip().startswith("#"):
                new_lines.append(lines[i])
                i += 1
            if i < len(lines):
                new_lines.append(f"{updated_links[matched_channel]['link']}\n")
                i += 1
        else:
            new_lines.append(line)
            i += 1

    existing_content = "".join(new_lines).lower()
    for ch_name, data in updated_links.items():
        logo_attr = f' tvg-logo="{data["logo"]}"' if data["logo"] else ""
        if ch_name.lower() not in existing_content:
            new_lines.append(f'\n#EXTINF:-1 tvg-name="{ch_name}"{logo_attr} group-title="Spor-BS",{ch_name}\n')
            new_lines.append(f"#EXTVLCOPT:http-user-agent={USER_AGENT}\n")
            new_lines.append("#EXTVLCOPT:network-caching=5000\n")
            new_lines.append("#EXTVLCOPT:live-caching=5000\n")
            new_lines.append(f"{data['link']}\n")

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.writelines(new_lines)

    print("\nİşlem tamam! Ana liste ve 'boss' klasöründeki .m3u8 dosyaları güncellendi.")


if __name__ == "__main__":
    asyncio.run(main())
