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
            url = request.url
            if ".m3u8" not in url:
                return
            if "mono.m3u8" in url:
                m3u8_url = url
            elif m3u8_url is None:
                m3u8_url = url

        page.on("request", on_request)

        await page.goto(TARGET_URL, wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(3000)

        # 1) Ana sayfada tıklama denemeleri
        for selector in ["video", "iframe", ".play-button", "#player", ".player", "button"]:
            try:
                await page.click(selector, timeout=2000)
                print(f"Ana sayfada tıklandı: {selector}")
                break
            except Exception:
                continue

        # 2) iframe içinde tıklama denemeleri
        for frame in page.frames:
            if frame == page.main_frame:
                continue
            for selector in ["video", ".play-button", "button", "#player"]:
                try:
                    await frame.click(selector, timeout=1500)
                    print(f"Frame içinde tıklandı: {selector}")
                    break
                except Exception:
                    continue

        # 3) Oynatıcının mono.m3u8 isteğini atmasını bekle
        for _ in range(10):
            if m3u8_url and "mono.m3u8" in m3u8_url:
                break
            await page.wait_for_timeout(1000)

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
