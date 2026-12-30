import asyncio
import os
import re
import requests
from playwright.async_api import async_playwright

TARGET_URL = "https://golbettv6.com/kanal-izle/s-sport"
OUTPUT_DIR = "golbet"
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "s-sport.m3u8")
PROXY_PREFIX = "https://golbet.magnitude2.workers.dev/?url="

async def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    m3u8_urls = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()

        # Ağ isteklerini dinle, m3u8 içeren istekleri yakala
        def on_request(request):
            url = request.url
            if ".m3u8" in url and url not in m3u8_urls:
                m3u8_urls.append(url)

        page.on("request", on_request)

        await page.goto(TARGET_URL, wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(3000)  # JS oluşturmasını bekle

        # Sayfa kaynağından da bir kez daha ara (yedek)
        content = await page.content()
        for match in re.findall(r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*', content):
            if match not in m3u8_urls:
                m3u8_urls.append(match)

        await browser.close()

    if not m3u8_urls:
        print("m3u8 bağlantısı bulunamadı. Site yapısı değişmiş veya ek doğrulama gerekebilir.")
        return

    # İlk m3u8 bağlantısını al (genellikle ana oynatma listesidir)
    m3u8_url = m3u8_urls[0]
    print(f"Bulunan m3u8: {m3u8_url}")

    # Proxy prefix'i ile birleştir
    proxied_url = PROXY_PREFIX + m3u8_url
    print(f"Proxy'li m3u8: {proxied_url}")

    # m3u8 içeriğini indir ve kaydet
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": TARGET_URL,
    }
    resp = requests.get(proxied_url, headers=headers, timeout=30)
    resp.raise_for_status()

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(resp.text)

    print(f"Kaydedildi: {OUTPUT_FILE}")

if __name__ == "__main__":
    asyncio.run(main())
