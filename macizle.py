import json
import requests

API_URL = "https://macizle1.com/api/channels"
OUTPUT_FILE = "playlist.m3u"

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json, text/plain, */*",
}


def extract_channels(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("channels", "data", "items", "streams", "results"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
    return []


def pick_field(item, candidates, default=""):
    for key in candidates:
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return default


def build_m3u(channels):
    lines = ["#EXTM3U"]
    for idx, ch in enumerate(channels, start=1):
        if not isinstance(ch, dict):
            continue

        name = pick_field(
            ch,
            ["name", "title", "channel_name", "channelName", "label"],
            default=f"Kanal {idx}",
        )
        stream_url = pick_field(
            ch,
            ["url", "stream_url", "streamUrl", "m3u8", "link", "src", "stream"],
        )
        logo = pick_field(
            ch,
            ["logo", "tvg_logo", "tvg-logo", "icon", "image", "poster"],
        )
        group = pick_field(
            ch,
            ["group", "group_title", "group-title", "category", "cat"],
        )

        if not stream_url:
            continue

        extinf = "#EXTINF:-1"
        if logo:
            extinf += f' tvg-logo="{logo}"'
        if group:
            extinf += f' group-title="{group}"'
        extinf += f",{name}"

        lines.append(extinf)
        lines.append(stream_url)

    return "\n".join(lines) + "\n"


def main():
    response = requests.get(API_URL, headers=HEADERS, timeout=15)
    response.raise_for_status()

    try:
        payload = response.json()
    except ValueError:
        payload = json.loads(response.text)

    channels = extract_channels(payload)
    m3u_content = build_m3u(channels)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(m3u_content)

    print(f"Tamamlandı: {OUTPUT_FILE} dosyası oluşturuldu.")


if __name__ == "__main__":
    main()
