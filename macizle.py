from pathlib import Path
import re
import requests

API_URL = "https://ronaldo.magnitude.workers.dev/?url=https://macizle1.com/api/channels"
OUTPUT_DIR = Path("maciz")

FETCH_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json, text/plain, */*",
}

STREAM_HEADERS = {
    "Referer": "https://macizle1.com/",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
}


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", name).strip(" .")
    return cleaned or "kanal"


def resolve_stream_url(master_url: str) -> str:
    try:
        resp = requests.get(master_url, headers=STREAM_HEADERS, timeout=10)
        resp.raise_for_status()
        for line in resp.text.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                return line
    except requests.RequestException:
        pass
    return master_url


def fetch_channel_links() -> dict[str, str]:
    response = requests.get(API_URL, headers=FETCH_HEADERS, timeout=15)
    response.raise_for_status()

    data = response.json()
    channels = data.get("channels", [])

    links: dict[str, str] = {}
    for ch in channels:
        raw_name = (ch.get("name") or "").strip()
        m3u8_url = (ch.get("m3u8_url") or "").strip()

        if not raw_name or not m3u8_url:
            continue

        links[raw_name] = resolve_stream_url(m3u8_url)

    return links


def write_m3u8_files(output_dir: Path, links: dict[str, str]) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    used_names: dict[str, int] = {}
    written_count = 0

    for channel_name, stream_url in links.items():
        base_name = sanitize_filename(channel_name)
        count = used_names.get(base_name, 0) + 1
        used_names[base_name] = count

        file_stem = base_name if count == 1 else f"{base_name}_{count}"
        target_file = output_dir / f"{file_stem}.m3u8"

        content = (
            "#EXTM3U\n"
            "#EXT-X-VERSION:3\n"
            '#EXT-X-STREAM-INF:BANDWIDTH=2254921,FRAME-RATE=50,RESOLUTION=1280x720,CODECS="avc1.640020,mp4a.40.2"\n'
            f"{stream_url}\n"
        )
        target_file.write_text(content, encoding="utf-8")
        written_count += 1

    return written_count


def main() -> None:
    links = fetch_channel_links()
    written_count = write_m3u8_files(OUTPUT_DIR, links)
    print(f"{OUTPUT_DIR} klasörüne {written_count} adet .m3u8 dosyası yazıldı.")


if __name__ == "__main__":
    main()
