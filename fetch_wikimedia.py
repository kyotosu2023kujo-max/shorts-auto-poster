#!/usr/bin/env python3
"""Wikimedia Commons から画像を取得する小さなヘルパー。

専門的な画像（解剖図・科学図・歴史写真など）は Pexels より Commons のほうが
向いている。Commons API でキーワード検索し、サムネイルURLから画像を落とす。
ライセンス情報（extmetadata）も一緒に返し、帰属表示が必要なものは
attribution.json に記録する（サムネイル自体に帰属文字は入れない）。

使い方:
    python fetch_wikimedia.py "dolphin anatomy" --limit 5 --out ./wikimedia
    python fetch_wikimedia.py "stock market chart" --limit 3 --width 960

注意: Commons API には User-Agent ヘッダーが必須。無しだと 403 になる。
2026-12-23 にこのVMからの動作確認済み（"dolphin anatomy" で5件ヒットし、
Dolphin Anatomy.svg のサムネイルPNG 960x575 を取得できた）。
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

API_URL = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = (
    "shorts-auto-poster/1.0 "
    "(https://github.com/kyotosu2023kujo-max/shorts-auto-poster)"
)


def _get_json(url: str, timeout: int = 30) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def search_commons(query: str, limit: int = 5, width: int = 960) -> list:
    """Commons をキーワード検索し、画像情報のリストを返す。

    各要素: {"title", "page_url", "image_url", "width", "height",
             "license", "license_url", "artist", "credit"}
    """
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": query,
        "gsrnamespace": "6",  # File 名前空間
        "gsrlimit": str(limit),
        "prop": "imageinfo",
        "iiprop": "url|extmetadata|size",
        "iiurlwidth": str(width),
    }
    url = API_URL + "?" + urllib.parse.urlencode(params)
    # Commons の検索は混雑時に cirrussearch-too-busy-error を返すことがあるため、
    # 数回リトライする（2026-12-23 にこのVMから確認）。
    last_error = None
    for attempt in range(4):
        data = _get_json(url)
        if "error" not in data:
            break
        last_error = data["error"]
        print(f"⚠️ Commons 検索が混雑しています ({last_error.get('code')})。再試行します…",
              file=sys.stderr)
        time.sleep(2 * (attempt + 1))
    else:
        print(f"❌ Commons 検索に失敗しました: {last_error}", file=sys.stderr)
        return []
    if "error" in data:
        print(f"❌ Commons 検索に失敗しました: {data['error']}", file=sys.stderr)
        return []
    results = []
    for page in (data.get("query", {}).get("pages", {}) or {}).values():
        info = (page.get("imageinfo") or [{}])[0]
        image_url = info.get("thumburl") or info.get("url")
        if not image_url:
            continue
        meta = info.get("extmetadata") or {}

        def _meta(key: str) -> str:
            return re.sub(r"<[^>]+>", "", (meta.get(key) or {}).get("value", "")).strip()

        results.append({
            "title": page.get("title", ""),
            "page_url": info.get("descriptionurl", ""),
            "image_url": image_url,
            "width": info.get("thumbwidth") or info.get("width"),
            "height": info.get("thumbheight") or info.get("height"),
            "license": _meta("LicenseShortName") or _meta("License"),
            "license_url": _meta("LicenseUrl"),
            "artist": _meta("Artist"),
            "credit": _meta("Credit"),
        })
    return results


def _safe_filename(title: str) -> str:
    name = title.replace("File:", "")
    name = re.sub(r"[^A-Za-z0-9_.\-]+", "_", name)
    return name[:120] or "wikimedia_image"


def download_image(image_url: str, out_path: str, timeout: int = 60) -> int:
    req = urllib.request.Request(image_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    with open(out_path, "wb") as f:
        f.write(data)
    return len(data)


def fetch(query: str, out_dir: str, limit: int = 5, width: int = 960) -> list:
    """検索＋ダウンロードを実行し、attribution.json を書く。

    戻り値: ダウンロードした画像の情報リスト（attribution.json と同じ内容）。
    """
    os.makedirs(out_dir, exist_ok=True)
    results = search_commons(query, limit=limit, width=width)
    downloaded = []
    for item in results:
        filename = _safe_filename(item["title"])
        out_path = os.path.join(out_dir, filename)
        try:
            size = download_image(item["image_url"], out_path)
        except Exception as e:
            print(f"⚠️ ダウンロードに失敗しました: {item['title']} ({e})", file=sys.stderr)
            continue
        item = dict(item)
        item["local_path"] = out_path
        item["size_bytes"] = size
        downloaded.append(item)
        print(f"✅ {filename} ({size} bytes, {item['license'] or 'ライセンス不明'})")

    attribution_path = os.path.join(out_dir, "attribution.json")
    with open(attribution_path, "w", encoding="utf-8") as f:
        json.dump(downloaded, f, ensure_ascii=False, indent=2)
    print(f"📝 帰属情報を {attribution_path} に記録しました（{len(downloaded)}件）。")
    return downloaded


def main() -> int:
    parser = argparse.ArgumentParser(description="Wikimedia Commons から画像を取得する。")
    parser.add_argument("query", help="検索キーワード（例: 'dolphin anatomy'）")
    parser.add_argument("--limit", type=int, default=5, help="取得する件数（既定: 5）")
    parser.add_argument("--width", type=int, default=960, help="サムネイル幅（既定: 960）")
    parser.add_argument("--out", default="./wikimedia", help="保存先ディレクトリ（既定: ./wikimedia）")
    args = parser.parse_args()

    downloaded = fetch(args.query, args.out, limit=args.limit, width=args.width)
    if not downloaded:
        print("❌ 画像を1枚も取得できませんでした。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
