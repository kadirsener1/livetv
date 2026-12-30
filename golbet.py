import asyncio
import os
import re
import html
import requests
from urllib.parse import urlparse, urlunparse, parse_qs, urlencode
from playwright.async_api import async_playwright

TARGET_URL = "https://golbettv6.com/kanal-izle/s-sport"
OUTPUT_DIR = "golbet"
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "s-sport.m3u8")
PROXY_PREFIX = "https://golbet.magnitude2.workers.dev/?url="

def clean_url(url: str) -> str:
    """HTML entity'lerini (&amp; gibi) düzeltir."""
    return html.unescape(url)

def build_proxy_url(original_url: str) -> str:
    """Proxy URL'sini oluşturur; orijinal URL'yi doğru şekilde encode eder."""
    original_url = clean_url(original_url)
    # Sorgu parametrelerini yeniden oluştur, böylece &amp; gibi bozulmalar temizlenir
    parsed = urlparse(original_url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    # parse_qs değerleri liste olarak döndürür, tekrar birleştir
    clean_query = urlencode({k: v[0] if len(v) == 1 else v for k, v in query.items()}, doseq=True)
    rebuilt = urlunparse(parsed._replace(query=clean_query))
    return PROXY_PREFIX + rebuilt

async def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    m3u8_urls = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()

        def on_request(request):
            url = request.url
            if ".m3u8" in url and url not in m3u8_urls:
                m3u8_urls.append(url)

        page.on("request", on_request)

        await page.goto(TARGET_URL, wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(3000)

        content = await page.content()
        for match in re.findall(r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*', content):
            cleaned = clean_url(match)
            if cleaned not in m3u8_urls:
                m3u8_urls.append(cleaned)

        await browser.close()

    if not m3u8_urls:
        print("m3u8 bağlantısı bulunamadı.")
        return

    m3u8_url = clean_url(m3u8_urls[0])
    print(f"Bulunan m3u8: {m3u8_url}")

    proxied_url = build_proxy_url(m3u8_url)
    print(f"Proxy'li m3u8: {proxied_url}")

    # Worker proxy'yi tarayıcı gibi göstermek için tam başlık seti
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "*/*",
        "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
        "Referer": TARGET_URL,
        "Origin": "https://golbettv6.com",
    }

    try:
        resp = requests.get(proxied_url, headers=headers, timeout=30)
        resp.raise_for_status()
        m3u8_content = resp.text
    except requests.exceptions.HTTPError as e:
        print(f"Proxy üzerinden alınamadı: {e}")
        print("Doğrudan orijinal URL deneniyor...")
        try:
            resp = requests.get(m3u8_url, headers=headers, timeout=30)
            resp.raise_for_status()
            m3u8_content = resp.text
        except requests.exceptions.HTTPError as e2:
            print(f"Doğrudan da alınamadı: {e2}")
            # Yine de proxy URL'sini dosyaya yaz (player tarafında çalışabilir)
            with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
                f.write(proxied_url)
            print(f"Dosyaya yalnızca proxy URL yazıldı: {OUTPUT_FILE}")
            return

    # m3u8 içeriğindeki segment URL'lerine de proxy uygula
    lines = m3u8_content.splitlines()
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            # Mutlak ya da göreli segment URL'si olabilir
            if stripped.startswith("http"):
                new_lines.append(PROXY_PREFIX + stripped)
            else:
                new_lines.append(PROXY_PREFIX + stripped)
        else:
            new_lines.append(line)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(new_lines))

    print(f"Kaydedildi: {OUTPUT_FILE}")

if __name__ == "__main__":
    asyncio.run(main())
