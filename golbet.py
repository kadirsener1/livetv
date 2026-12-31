import asyncio
import os
from playwright.async_api import async_playwright

TARGET_URLS = [
    "https://gmatv61.live/canli-izle/s-sport",
    "https://gmatv61.live/canli-izle/tivibu-spor-1",
    "https://gmatv61.live/canli-izle/spor-smart",
    "https://gmatv61.live/canli-izle/euro-1",
    "https://gmatv61.live/canli-izle/euro-2",
    # buraya diğer kanal URL'lerini ekleyin
]
OUTPUT_DIR = "golbet"
PROXY_PREFIX = "https://golbet.magnitude2.workers.dev/?url="
M3U8_HEADER = "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-STREAM-INF:BANDWIDTH=8000000\n"

async def process_channel(browser, target_url):
    mono_url = None
    all_m3u8 = []

    context = await browser.new_context(
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/159.0.0.0 Safari/537.36"
        ),
        viewport={"width": 1280, "height": 800},
        locale="tr-TR",
    )
    page = await context.new_page()

    # Otomasyon izlerini gizle
    await page.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    )

    def on_request(request):
        nonlocal mono_url
        url = request.url
        if ".m3u8" in url:
            if url not in all_m3u8:
                all_m3u8.append(url)
                print(f"[m3u8] {url}")
            if "mono.m3u8" in url:
                mono_url = url

    page.on("request", on_request)

    await page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_timeout(5000)

    # Ana sayfada tıklama
    for selector in ["video", "iframe", ".play-button", "#player", ".player", "button"]:
        try:
            await page.click(selector, timeout=2000)
            print(f"Ana sayfa tıklandı: {selector}")
            break
        except Exception:
            continue

    await page.wait_for_timeout(3000)

    # iframe içi tıklama
    for frame in page.frames:
        if frame == page.main_frame:
            continue
        for selector in ["video", ".play-button", "button", "#player"]:
            try:
                await frame.click(selector, timeout=1500)
                print(f"Frame tıklandı: {selector}")
                break
            except Exception:
                continue

    # mono.m3u8 yakalanana kadar bekle (en fazla 20 sn)
    for i in range(20):
        if mono_url:
            break
        await page.wait_for_timeout(1000)

    await context.close()

    if mono_url:
        chosen = mono_url
    elif all_m3u8:
        chosen = all_m3u8[0]
    else:
        print(f"m3u8 bulunamadı: {target_url}")
        return None

    print(f"Seçilen: {chosen}")
    proxied = PROXY_PREFIX + chosen
    return proxied

async def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ],
        )

        for target_url in TARGET_URLS:
            # Kanal adını URL'den türet (son parça)
            channel_name = target_url.rstrip("/").split("/")[-1]
            output_file = os.path.join(OUTPUT_DIR, f"{channel_name}.m3u8")

            proxied = await process_channel(browser, target_url)
            if proxied:
                with open(output_file, "w", encoding="utf-8") as f:
                    f.write(M3U8_HEADER + proxied + "\n")
                print(f"Kaydedildi: {output_file}")

        await browser.close()

if __name__ == "__main__":
    asyncio.run(main())