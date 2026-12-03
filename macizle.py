from pathlib import Path
import requests

API_URL = "https://macizle1.com/api/channels"
OUTPUT_FILE = Path("tv247tr.m3u")

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json, text/plain, */*",
}


def fetch_channel_links() -> dict[str, str]:
    response = requests.get(API_URL, headers=HEADERS, timeout=15)
    response.raise_for_status()

    data = response.json()
    channels = data.get("channels", [])

    updates: dict[str, str] = {}
    for ch in channels:
        raw_name = (ch.get("name") or "").strip()
        m3u8_url = (ch.get("m3u8_url") or "").strip()

        if not raw_name or not m3u8_url:
            continue

        target_name = raw_name if raw_name.endswith("-Mİ") else f"{raw_name}-Mİ"
        updates[target_name] = m3u8_url

    return updates


def extract_extinf_channel_name(extinf_line: str) -> str:
    if "," not in extinf_line:
        return ""
    return extinf_line.split(",", 1)[1].strip()


def update_m3u(file_path: Path, updates: dict[str, str]) -> int:
    if not file_path.exists():
        raise FileNotFoundError(f"{file_path} bulunamadı.")

    lines = file_path.read_text(encoding="utf-8").splitlines()
    new_lines: list[str] = []
    updated_count = 0

    i = 0
    while i < len(lines):
        line = lines[i]
        new_lines.append(line)

        if line.startswith("#EXTINF:") and i + 1 < len(lines):
            channel_name = extract_extinf_channel_name(line)
            stream_line = lines[i + 1]

            if channel_name in updates:
                new_lines.append(updates[channel_name])
                if stream_line.strip() != updates[channel_name]:
                    updated_count += 1
            else:
                new_lines.append(stream_line)

            i += 2
            continue

        i += 1

    trailing_newline = "\n" if file_path.read_text(encoding="utf-8").endswith("\n") else ""
    file_path.write_text("\n".join(new_lines) + trailing_newline, encoding="utf-8")
    return updated_count


def main() -> None:
    updates = fetch_channel_links()
    updated_count = update_m3u(OUTPUT_FILE, updates)
    print(f"{OUTPUT_FILE} işlendi. Güncellenen kanal sayısı: {updated_count}")


if __name__ == "__main__":
    main()
