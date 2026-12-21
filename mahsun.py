import concurrent.futures
import os
import re
import warnings
import requests
import urllib3

# Sertifika uyarılarını kapatmak için
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
warnings.filterwarnings('ignore')

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML,"
        " like Gecko) Chrome/121.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8"
    ),
}

# Hedef klasör adı
OUTPUT_DIR = "mahsun"


def get_andro_content():
    """Çalışan yayın linklerini yakalar ve {Kanal Adı: URL} sözlüğü döner."""
    print("--- Andro Panel Taraması Başlatıldı ---")
    channel_streams = {}
    base_pattern = "https://mahsunsports{}.xyz"
    headers = HEADERS.copy()

    channels = [
        ("androstreamlivebiraz1", 'BEIN SPORTS 1-M'),
        ("androstreamlivebs1", 'BEIN SPORTS 1-M2'),
        ("androstreamlivebs2", 'BEIN SPORTS 2-M'),
        ("androstreamlivebs3", 'BEIN SPORTS 3-M'),
        ("androstreamlivebs4", 'BEIN SPORTS 4-M'),
        ("androstreamlivebs5", 'BEIN SPORTS 5-M'),
        ("androstreamlivebsm1", 'BEIN SPORTS MAX 1-M'),
        ("androstreamlivebsm2", 'BEIN SPORTS MAX 2-M'),
        ("androstreamlivess1", 'S SPORT 1-M'),
        ("androstreamlivess2", 'S SPORT 2-M'),
        ("androstreamlivets", 'TİVİBU SPOR-M'),
        ("androstreamlivets1", 'TİVİBU SPOR 1-M'),
        ("androstreamlivets2", 'TİVİBU SPOR 2-M'),
        ("androstreamlivets3", 'TİVİBU SPOR 3-M'),
        ("androstreamlivets4", 'TİVİBU SPOR 4-M'),
        ("androstreamlivesm1", 'SMART SPOR 1-M'),
        ("androstreamlivesm2", 'SMART SPOR 2-M'),
        ("androstreamlivees1", 'EURO SPORT 1-M'),
        ("androstreamlivees2", 'EURO SPORT 2-M'),
        ("androstreamlivetb", 'TABİİ SPOR-M'),
        ("androstreamlivetb1", 'TABİİ SPOR 1-M'),
        ("androstreamlivetb2", 'TABİİ SPOR 2-M'),
        ("androstreamlivetb3", 'TABİİ SPOR 3-M'),
        ("androstreamlivetb4", 'TABİİ SPOR 4-M'),
        ("androstreamlivetb5", 'TABİİ SPOR 5-M'),
        ("androstreamlivetb6", 'TABİİ SPOR 6-M'),
        ("androstreamlivetb7", 'TABİİ SPOR 7-M'),
        ("androstreamlivetb8", 'TABİİ SPOR 8-M'),
        ("androstreamliveexn", 'EXXEN-M'),
        ("androstreamliveexn1", 'EXXEN 1-M'),
        ("androstreamliveexn2", 'EXXEN 2-M'),
        ("androstreamliveexn3", 'EXXEN 3-M'),
        ("androstreamliveexn4", 'EXXEN 4-M'),
        ("androstreamliveexn5", 'EXXEN 5-M'),
        ("androstreamliveexn6", 'EXXEN 6-M'),
        ("androstreamliveexn7", 'EXXEN 7-M'),
        ("androstreamliveexn8", 'EXXEN 8-M'),
    ]

    def check_domain(index):
        url = base_pattern.format(index)
        try:
            response = requests.get(
                url, headers=headers, timeout=5, verify=False
            )
            if response.status_code == 200:
                return url
        except:
            return None
        return None

    print("Aktif domain aranıyor (10-99)...")
    active_site = None
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
        futures = [executor.submit(check_domain, i) for i in range(10, 100)]
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            if result:
                active_site = result
                break

    if not active_site:
        print("Aktif site bulunamadı.")
        return channel_streams

    print(f"Bulunan Domain: {active_site}")
    event_url = f"{active_site}/event.html?id=androstreamlivebs1"

    try:
        r2 = requests.get(event_url, headers=headers, verify=False, timeout=10)
        h2_text = r2.text
    except Exception as e:
        print(f"Event sayfası hatası: {e}")
        return channel_streams

    baseurl_match = re.search(
        r'baseurls\s*=\s*\[(.*?)\]', h2_text, re.DOTALL | re.IGNORECASE
    )
    if not baseurl_match:
        print("Sunucu adresleri bulunamadı.")
        return channel_streams

    urls_text = (
        baseurl_match.group(1)
        .replace('"', '')
        .replace("'", "")
        .replace("\n", "")
        .replace("\r", "")
    )
    servers = [
        url.strip()
        for url in urls_text.split(',')
        if url.strip().startswith("http")
    ]
    servers = list(set(servers))

    active_servers = []
    test_id = "androstreamlivebs1"
    for server in servers:
        server = server.rstrip('/')
        test_url = (
            f"{server}/{test_id}.m3u8"
            if "checklist" in server
            else f"{server}/checklist/{test_id}.m3u8"
        )
        test_url = test_url.replace("checklist//", "checklist/")
        try:
            temp_response = requests.get(
                test_url,
                headers={'Referer': active_site + "/"},
                verify=False,
                timeout=5,
            )
            if temp_response.status_code == 200:
                active_servers.append(server)
        except:
            continue

    # Çalışan sunuculardan kanal linklerini sözlüğe ekle
    for server in active_servers:
        server = server.rstrip('/')
        for cid, cname in channels:
            final_url = (
                f"{server}/{cid}.m3u8"
                if "checklist" in server
                else f"{server}/checklist/{cid}.m3u8"
            )
            final_url = final_url.replace("checklist//", "checklist/")

            # İlk yakalanan aktif linki sakla
            if cname not in channel_streams:
                channel_streams[cname] = final_url

    return channel_streams


def save_channels_to_m3u8(output_dir, channel_streams):
    """Her kanal için hedef klasör altında ayrı bir .m3u8 dosyası oluşturur."""
    if not channel_streams:
        print("[-] Kaydedilecek aktif yayın linki bulunamadı.")
        return

    os.makedirs(output_dir, exist_ok=True)
    created_count = 0

    for cname, stream_url in channel_streams.items():
        # Dosya adı için geçersiz karakterleri temizle
        safe_name = re.sub(r'[\\/*?:"<>|]', "", cname).strip()
        file_path = os.path.join(output_dir, f"{safe_name}.m3u8")

        with open(file_path, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")
            f.write("#EXT-X-VERSION:3\n")
            f.write(
                '#EXT-X-STREAM-INF:BANDWIDTH=2254921,FRAME-RATE=50,RESOLUTION=1280x720,CODECS="avc1.640020,mp4a.40.2"\n'
            )
            f.write(f"{stream_url.strip()}\n")

        created_count += 1

    print(
        f"\n[✓] Başarılı! '{output_dir}' klasörüne {created_count} adet .m3u8 dosyası oluşturuldu."
    )


def main():
    print("İşlem Başladı...")
    channel_streams = get_andro_content()

    # Her kanalı mahsun klasörüne ayrı .m3u8 olarak kaydet
    save_channels_to_m3u8(OUTPUT_DIR, channel_streams)


if __name__ == "__main__":
    main()
