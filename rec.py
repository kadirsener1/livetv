import hashlib
import hmac
import json
import os
import re
import sys
import time
from typing import Any
from urllib.parse import urlparse

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

CFG = {
    "id": "rectv",
    "name": "RecTV",
    "bases": [
        "https://a.psrectv80.xyz",
        "https://m.prectv72.lol",
        "https://rectvapkindir34.xyz",
    ],
    "ua": "app okhttp/4.12.0",
    "client_id": "rectv-android",
    "app_version": "22.0.6",
    "hmac_key": "3508611138826751fdf77beaa6f93eb93fd27e6a5acb910e7aad22665513dd6e",
    "k1": "4F5A9C3D9A86FA54EACEDDD635185",
    "k2": "c3c5bd17-e37b-4b94-a944-8a3688a30452",
    "f5": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "max_pages": 15,
    "group_title": "DeaTHLesS",
    "output_dir": "rec",
}

BEIN_SLOTS: list[tuple[str, list[str]]] = [
    ("bs1", ["bein sports 1", "beın sports 1", "bein sport 1", "beın sport 1", "bs1"]),
    ("bs2", ["bein sports 2", "beın sports 2", "bein sport 2", "beın sport 2", "bs2"]),
    ("bs3", ["bein sports 3", "beın sports 3", "bein sport 3", "beın sport 3", "bs3"]),
    ("bs4", ["bein sports 4", "beın sports 4", "bein sport 4", "beın sport 4", "bs4"]),
    ("bs5", ["bein sports 5", "beın sports 5", "bein sport 5", "beın sport 5", "bs5"]),
    ("bsmax1", ["bein sports max 1", "beın sports max 1", "bein max 1", "beın max 1", "bsmax1", "bs max 1"]),
    ("bsmax2", ["bein sports max 2", "beın sports max 2", "bein max 2", "beın max 2", "bsmax2", "bs max 2"]),
]


def get_output_dir() -> str:
    # CI / Linux ortamında doğrudan çalışma dizinine 'rec' klasörü aç
    if os.environ.get("CI") == "true":
        return os.path.abspath(CFG["output_dir"])
    android_storage = "/storage/emulated/0"
    if os.path.isdir(android_storage) and os.access(android_storage, os.W_OK):
        test_dir = os.path.join(android_storage, CFG["output_dir"])
        try:
            os.makedirs(test_dir, exist_ok=True)
            return test_dir
        except Exception:
            pass
    return os.path.abspath(CFG["output_dir"])


def sanitize_filename(name: str) -> str:
    # Dosya adında geçersiz karakterleri temizle
    cleaned = re.sub(r'[\\/*?:"<>|]+', "_", name).strip()
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned or "kanal"


def hmac_sha256_hex(key_str: str, msg: str) -> str:
    return hmac.new(
        key_str.encode("utf-8"),
        msg.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def http_get_text(url: str, headers: dict[str, str] | None = None, timeout: int = 15) -> tuple[int, str]:
    req_headers = headers if headers is not None else {"user-agent": CFG["ua"]}
    try:
        resp = requests.get(url, headers=req_headers, timeout=timeout, verify=True)
        return resp.status_code, resp.text
    except requests.exceptions.SSLError:
        resp = requests.get(url, headers=req_headers, timeout=timeout, verify=False)
        return resp.status_code, resp.text


def nonce_get(base: str) -> str | None:
    try:
        status, text = http_get_text(f"{base}/api/attest/nonce")
        if status != 200:
            return None
        data = json.loads(text)
        return data.get("nonce") or None
    except Exception:
        return None


def signed_get(base: str, path: str) -> tuple[int, str]:
    def attempt(nonce: str) -> tuple[int, str]:
        ts = str(int(time.time()))
        msg = f"GET\n{path}\n{ts}\n{nonce}\n{CFG['f5']}"
        sig = hmac_sha256_hex(CFG["hmac_key"], msg)
        headers = {
            "user-agent": CFG["ua"],
            "X-Signature": sig,
            "X-Timestamp": ts,
            "X-Nonce": nonce,
            "X-Client-Id": CFG["client_id"],
            "X-App-Version": CFG["app_version"],
        }
        return http_get_text(f"{base}{path}", headers=headers)

    nonce = nonce_get(base)
    if not nonce:
        return 0, "[]"

    status, text = attempt(nonce)
    if "nonce_replay" not in text:
        return status, text

    nonce2 = nonce_get(base)
    return attempt(nonce2) if nonce2 else (status, text)


def signed_json_with_base(base: str, path: str) -> Any:
    try:
        status, text = signed_get(base, path)
        if status == 200:
            return json.loads(text)
    except Exception:
        pass
    return None


def pick_working_base() -> str | None:
    probe_path = f"/api/channel/by/filtres/0/0/0/{CFG['k1']}/{CFG['k2']}/"
    for base in CFG["bases"]:
        try:
            status, text = signed_get(base, probe_path)
            if status == 200:
                parsed = json.loads(text)
                if isinstance(parsed, list) and parsed:
                    return base
        except Exception:
            continue
    return None


def norm_tr(text: str) -> str:
    t = text.lower().replace("ı", "i").replace("İ", "i")
    t = re.sub(r"\s+", " ", t).strip()
    return t


def get_valid_urls(item: dict[str, Any]) -> list[str]:
    out: list[str] = []
    sources = item.get("sources") or []
    if not isinstance(sources, list):
        return out
    for src in sources:
        if isinstance(src, dict) and src.get("url"):
            u = str(src["url"]).strip()
            if u:
                out.append(u)
    return out


def find_bein_haber_domain(rows: list[dict[str, Any]]) -> str | None:
    for item in rows:
        if not isinstance(item, dict):
            continue
        title_n = norm_tr(str(item.get("title") or ""))
        urls = get_valid_urls(item)
        if not urls:
            continue
        if "bein haber" in title_n or "bein sports haber" in title_n:
            for u in urls:
                p = urlparse(u)
                if p.scheme and p.netloc:
                    return f"{p.scheme}://{p.netloc}"

    for item in rows:
        if not isinstance(item, dict):
            continue
        for u in get_valid_urls(item):
            if re.search(r"/hls/bs(max)?[1-5]/index\.m3u8", u, re.IGNORECASE):
                p = urlparse(u)
                if p.scheme and p.netloc:
                    return f"{p.scheme}://{p.netloc}"

    return None


def match_bein_slot(title: str) -> str | None:
    t = norm_tr(title)
    for slot, patterns in BEIN_SLOTS:
        for pat in patterns:
            if re.search(rf"(?<![a-z0-9]){re.escape(pat)}(?![a-z0-9])", t):
                return slot
    return None


def fetch_all_live_channels(base: str) -> list[dict[str, Any]]:
    all_rows: list[dict[str, Any]] = []
    seen_items: set[str] = set()

    for page in range(CFG["max_pages"]):
        path = f"/api/channel/by/filtres/0/0/{page}/{CFG['k1']}/{CFG['k2']}/"
        rows = signed_json_with_base(base, path)
        if not isinstance(rows, list) or not rows:
            break

        new_in_page = 0
        for r in rows:
            if not isinstance(r, dict) or not r.get("title"):
                continue
            title = str(r["title"]).strip()
            srcs = r.get("sources") or []
            src_sig = ""
            if isinstance(srcs, list):
                src_sig = "|".join(
                    str(s.get("url") or "").strip()
                    for s in srcs
                    if isinstance(s, dict) and s.get("url")
                )
            key = f"{norm_tr(title)}||{src_sig}"
            if key not in seen_items:
                seen_items.add(key)
                all_rows.append(r)
                new_in_page += 1

        if new_in_page == 0:
            break

    return all_rows


def save_m3u(output_dir: str) -> tuple[str, int]:
    active_base = pick_working_base()
    if not active_base:
        raise RuntimeError("Hiçbir base adresinden geçerli kanal listesi alınamadı.")

    channels = fetch_all_live_channels(active_base)
    if not channels:
        raise RuntimeError(f"{active_base} üzerinde kanal bulunamadı.")

    os.makedirs(output_dir, exist_ok=True)
    bein_domain = find_bein_haber_domain(channels)

    exported = 0

    for item in channels:
        title = str(item.get("title") or "").strip()
        if not title:
            continue

        urls = get_valid_urls(item)
        target_urls: list[str] = []

        if urls:
            target_urls.extend(urls)
        else:
            slot = match_bein_slot(title)
            if slot and bein_domain:
                gen_url = f"{bein_domain}/hls/{slot}/index.m3u8"
                try:
                    st, _ = http_get_text(gen_url, timeout=5)
                    if st == 200:
                        target_urls.append(gen_url)
                except Exception:
                    pass

        if not target_urls:
            continue

        # Kanal adına göre .m3u8 dosya yolunu belirle
        safe_name = sanitize_filename(title)
        file_path = os.path.join(output_dir, f"{safe_name}.m3u8")

        lines: list[str] = [
            "#EXTM3U",
            "#EXT-X-VERSION:3",
        ]
        for u in target_urls:
            lines.append("#EXT-X-STREAM-INF:BANDWIDTH=8000000")
            lines.append(u)
            exported += 1

        with open(file_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    return active_base, exported


if __name__ == "__main__":
    try:
        out_dir = get_output_dir()
        used_base, total_exported = save_m3u(out_dir)
        print(f"Aktif base: {used_base} | Eklenen yayın: {total_exported} | Klasör: {out_dir}")
    except Exception as e:
        print(f"HATA: {e}", file=sys.stderr)
        sys.exit(1)
