import requests

API_URL = "https://macizle1.com/api/channels"
OUTPUT_FILE = "playlist.m3u"

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json, text/plain, */*",
}


def main():
    response = requests.get(API_URL, headers=HEADERS, timeout=15)
    response.raise_for_status()

    data = response.json()
    channels = data.get("channels", [])

    lines = ["#EXTM3U"]
    for ch in channels:
        raw_name = (ch.get("name") or "").strip()
        logo = (ch.get("logo") or "").strip()
        m3u8_url = (ch.get("m3u8_url") or "").strip()

        if not raw_name or not m3u8_url:
            continue

        name = raw_name if raw_name.endswith("-Mİ") else f"{raw_name}-Mİ"

        if logo:
            lines.append(f'#EXTINF:-1 tvg-logo="{logo}",{name}')
        else:
            lines.append(f"#EXTINF:-1,{name}")

        lines.append(m3u8_url)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(f"Toplam {len(channels)} kanal tarandı ve {OUTPUT_FILE} oluşturuldu.")


if __name__ == "__main__":
    main()
