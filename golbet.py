import asyncio
import os
from playwright.async_api import async_playwright

TARGET_URL = "https://golbettv6.com/kanal-izle/s-sport"
OUTPUT_DIR = "golbet"
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "s-sport.m3u8")
PROXY_PREFIX = "https://golbet.magnitude2.workers.dev/?url="

async def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    m3u8_url = None

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()

        def on_request(request):
            nonlocal m3u8_url
            if m3u8_url is None and ".m3u8" in request.url:
                m3u8_url = request.url

        page.on("request", on_request)

        await page.goto(TARGET_URL, wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(3000)

        # Oynatıcı alanına tıkla (video, iframe veya oynatma düğmesi)
        for selector in ["video", "iframe", "button[aria-label*='play']", ".play-button", "#player"]:
            try:
                await page.click(selector, timeout=2000)
                print(f"Tıklandı: {selector}")
                break
            except Exception:
                continue

        await page.wait_for_timeout(5000)

        await browser.close()

    if not m3u8_url:
        print("m3u8 bulunamadı")
        return

    proxied = PROXY_PREFIX + m3u8_url
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(proxied)

    print(f"Kaydedildi: {OUTPUT_FILE}")
    print(proxied)

if __name__ == "__main__":
    asyncio.run(main())
