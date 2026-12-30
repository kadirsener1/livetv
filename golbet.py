import asyncio
import os
import re
import html
from playwright.async_api import async_playwright

TARGET_URL = "https://golbettv6.com/kanal-izle/s-sport"
OUTPUT_DIR = "golbet"
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "s-sport.m3u8")
PROXY_PREFIX = "https://golbet.magnitude2.workers.dev/?url="

def clean_url(url: str) -> str:
    """HTML entity'lerini (&amp; gibi) düzeltir."""
    return html.unescape(url)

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
        await page.wait_for_timeout(8000)  # Tüm kaynakların yüklenmesini bekle

        content = await page.content()
        for match in re.findall(r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*', content):
            cleaned = clean_url(match)
            if cleaned not in m3u8_urls:
                m3u8_urls.append(cleaned)

        await browser.close()

    if not m3u8_urls:
        print("m3u8 bağlantısı bulunamadı.")
        return

    print("Yakalanan tüm m3u8 bağlantıları:")
    for i, url in enumerate(m3u8_urls):
        print(f"[{i}] {url}")

    # mono.m3u8 içereni önceliklendir
    target_url = None
    for url in m3u8_urls:
        if "mono.m3u8" in url:
            target_url = url
            break

    if target_url is None:
        print("mono.m3u8 bulunamadı, ilk bağlantı kullanılıyor.")
        target_url = m3u8_urls[0]

    target_url = clean_url(target_url)
    print(f"\nSeçilen m3u8: {target_url}")

    proxied_url = PROXY_PREFIX + target_url
    print(f"Proxy'li m3u8: {proxied_url}")

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(proxied_url)

    print(f"Kaydedildi: {OUTPUT_FILE}")

if __name__ == "__main__":
    asyncio.run(main())
