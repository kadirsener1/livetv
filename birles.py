import requests
import re
import os
import base64
from datetime import datetime

# ============================================================
# AYARLAR
# ============================================================

# Kaynaklar: URL veya yerel dosya yolu
SOURCE_URLS = [
    "tv247tr.m3u",
]

# GitHub Ayarları
GITHUB_TOKEN  = os.environ.get("GH_TOKEN")
GITHUB_REPO   = "kadirsener1/avva"
GITHUB_PATH   = "playlist.m3u"
GITHUB_BRANCH = "main"

# Geçici yerel dosya
LOCAL_FILE = "playlist_temp.m3u"


# ============================================================
# KAYNAK OKUMA
# ============================================================

def load_source_content(source):
    """Kaynağı URL ise requests ile, yerel dosya ise diskten oku."""
    if source.startswith("http://") or source.startswith("https://"):
        resp = requests.get(source, timeout=15)
        resp.raise_for_status()
        return resp.text
    else:
        if not os.path.exists(source):
            raise FileNotFoundError(f"Yerel dosya bulunamadı: {source}")
        with open(source, "r", encoding="utf-8") as f:
            return f.read()


# ============================================================
# GITHUB OKUMA / YAZMA
# ============================================================

def github_read():
    """GitHub'dan mevcut playlist.m3u içeriğini ve SHA'sını çek."""
    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{GITHUB_PATH}"
    headers = {
        "Authorization": f"token {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json"
    }
    try:
        resp = requests.get(
            url,
            headers=headers,
            params={"ref": GITHUB_BRANCH},
            timeout=15
        )
        if resp.status_code == 404:
            print("  GitHub'da dosya yok, sıfırdan oluşturulacak.")
            return None, None
        resp.raise_for_status()
        data    = resp.json()
        content = base64.b64decode(data["content"]).decode("utf-8")
        sha     = data["sha"]
        print(f"  GitHub'dan {len(content.splitlines())} satır okundu. SHA: {sha[:8]}...")
        return content, sha
    except Exception as e:
        print(f"  GitHub okuma hatası: {e}")
        return None, None


def github_write(content, sha=None):
    """Güncellenmiş içeriği GitHub'a commit et."""
    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{GITHUB_PATH}"
    headers = {
        "Authorization": f"token {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json"
    }
    now  = datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')
    body = {
        "message": f"🔄 Playlist güncellendi [{now}]",
        "content": base64.b64encode(content.encode("utf-8")).decode("utf-8"),
        "branch":  GITHUB_BRANCH
    }
    if sha:
        body["sha"] = sha

    try:
        resp = requests.put(url, headers=headers, json=body, timeout=30)
        resp.raise_for_status()
        print(f"  ✅ GitHub'a başarıyla yazıldı!")
        return True
    except Exception as e:
        print(f"  ❌ GitHub yazma hatası: {e}")
        if hasattr(e, 'response') and e.response is not None:
            print(f"  Detay: {e.response.text}")
        return False


# ============================================================
# M3U YARDIMCI FONKSİYONLAR
# ============================================================

def m3u_parse(content):
    """M3U içeriğini kanal listesine parse eder."""
    channels     = []
    current_meta = []

    for line in content.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith('#EXTINF'):
            current_meta = [line]
        elif line.startswith('#'):
            if current_meta:
                current_meta.append(line)
        else:
            if current_meta:
                extinf_line  = current_meta[0]
                name_match   = re.search(r',(.+)$', extinf_line)
                channel_name = name_match.group(1).strip() if name_match else extinf_line.strip()
                channels.append({
                    'name': channel_name,
                    'meta': current_meta.copy(),
                    'url':  line
                })
                current_meta = []

    return channels


def channels_to_m3u(channels):
    """Kanal listesini M3U string'e çevirir."""
    lines = ['#EXTM3U']
    for ch in channels:
        for meta_line in ch['meta']:
            lines.append(meta_line)
        lines.append(ch['url'])
    return '\n'.join(lines) + '\n'


# ============================================================
# AŞAMA 1: M3U KAYNAKLARINI BİRLEŞTİR / LİNK GÜNCELLE
# ============================================================

def stage1_merge_sources():
    """
    GitHub'daki mevcut playlist varsa → sadece linkleri güncelle + yeni kanalları ekle.
    Yoksa → tüm kaynaklardan sıfırdan oluştur.
    """
    print("=" * 60)
    print("📋 AŞAMA 1: M3U Kaynakları Birleştirme / Link Güncelleme")
    print("=" * 60)

    # Yerel dosya kontrolü (debug)
    print("\n📂 Yerel dosya kontrolü:")
    for source in SOURCE_URLS:
        if not source.startswith("http"):
            durumu = "✅ VAR" if os.path.exists(source) else "❌ YOK"
            print(f"  {source}: {durumu}")
    print()

    # GitHub'dan oku
    existing_content, sha = github_read()

    if existing_content:
        # ------------------------------------------------------------
        # DOSYA VAR → Linkleri güncelle, yeni kanalları sona ekle
        # ------------------------------------------------------------
        print("Mevcut playlist bulundu. Linkler güncelleniyor...")
        existing_channels = m3u_parse(existing_content)
        print(f"Mevcut {len(existing_channels)} kanal yüklendi.")

        existing_names      = set(ch['name'] for ch in existing_channels)
        source_links        = {}
        new_channels_to_add = []
        new_names_added     = set()

        for source in SOURCE_URLS:
            print(f"Kaynak çekiliyor: {source}")
            try:
                content  = load_source_content(source)
                channels = m3u_parse(content)
                print(f"  {len(channels)} kanal tarandı.")
                for ch in channels:
                    source_links[ch['name']] = ch

                    if ch['name'] not in existing_names and \
                       ch['name'] not in new_names_added:
                        new_channels_to_add.append(ch)
                        new_names_added.add(ch['name'])
            except Exception as e:
                print(f"  HATA: {e}")

        # Mevcut kanalların sadece linklerini güncelle
        updated_count = 0
        for ch in existing_channels:
            if ch['name'] in source_links:
                new_url = source_links[ch['name']]['url']
                if ch['url'] != new_url:
                    print(f"  🔗 Link güncellendi: {ch['name']}")
                    print(f"     Eski: {ch['url'][:80]}")
                    print(f"     Yeni: {new_url[:80]}")
                    ch['url'] = new_url
                    updated_count += 1

        # Yeni kanalları sona ekle
        if new_channels_to_add:
            existing_channels.extend(new_channels_to_add)
            print(f"\n🆕 {len(new_channels_to_add)} yeni kanal listenin sonuna eklendi:")
            for ch in new_channels_to_add:
                print(f"   + {ch['name']}")

        new_content = channels_to_m3u(existing_channels)
        print(f"\n✅ Aşama 1 hazır. {updated_count} link güncellendi, "
              f"toplam {len(existing_channels)} kanal.")

    else:
        # ------------------------------------------------------------
        # DOSYA YOK → Sıfırdan oluştur
        # ------------------------------------------------------------
        print("Playlist bulunamadı. Sıfırdan oluşturuluyor...")
        all_channels  = []
        seen_channels = {}

        for source in SOURCE_URLS:
            print(f"Kaynak çekiliyor: {source}")
            try:
                content  = load_source_content(source)
                channels = m3u_parse(content)
                print(f"  {len(channels)} kanal bulundu.")
                for ch in channels:
                    name = ch['name']
                    if name not in seen_channels:
                        all_channels.append(ch)
                        seen_channels[name] = len(all_channels) - 1
                    else:
                        all_channels[seen_channels[name]]['url'] = ch['url']
            except Exception as e:
                print(f"  HATA: {e}")

        new_content = channels_to_m3u(all_channels)
        sha         = None
        print(f"✅ Aşama 1 hazır. Toplam {len(all_channels)} kanal oluşturuldu.")

    # Yerel geçici dosyaya yaz
    with open(LOCAL_FILE, 'w', encoding='utf-8') as f:
        f.write(new_content)

    # GitHub'a yaz
    print("\n📤 Aşama 1 sonucu GitHub'a yazılıyor...")
    github_write(new_content, sha)
    print()


# ============================================================
# ANA FONKSİYON
# ============================================================

def main():
    # Token kontrolü
    if not GITHUB_TOKEN:
        print("❌ HATA: GH_TOKEN bulunamadı!")
        print("   GitHub Actions → Settings → Secrets → GH_TOKEN ekleyin.")
        exit(1)

    print("🔄 Playlist Güncelleme Başlıyor...")
    print(f"📅 {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"📁 Hedef: https://github.com/{GITHUB_REPO}/blob/{GITHUB_BRANCH}/{GITHUB_PATH}")
    print()

    stage1_merge_sources()

    # Geçici dosyayı temizle
    if os.path.exists(LOCAL_FILE):
        os.remove(LOCAL_FILE)

    print("=" * 60)
    print("🏁 Tüm işlemler tamamlandı!")
    print("=" * 60)


if __name__ == '__main__':
    main()
