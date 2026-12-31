import json
import os
import re
import urllib.parse

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

AMAZON_TRACKING_ID = os.environ.get("AMAZON_TRACKING_ID", "yourtrackingid-22")
PENDING_SCENARIO_FILE = "pending_scenario.json"
REFERENCE_BOOK_FILE = "reference_book.txt"
TITLE_FILE = "title.txt"
THUMBNAIL_FILE = "thumbnail.png"
DEFAULT_TITLE = "自動生成雑学ショート"
BASE_DESCRIPTION = "AIが自動生成した雑学ショート動画です。\n#Shorts #雑学 #豆知識"
AFFILIATE_DISCLOSURE = "※この説明欄のAmazonリンクはアフィリエイトリンクを含みます。"


def build_amazon_url(book_title: str) -> str:
    """書籍タイトルからアフィリエイトタグ付きのAmazon検索URLを作る。"""
    encoded_query = urllib.parse.quote(book_title)
    return f"https://www.amazon.co.jp/s?k={encoded_query}&tag={AMAZON_TRACKING_ID}"


def load_reference():
    """参考文献を読み込む。pending_scenario.json を優先し、なければ reference_book.txt を使う。

    戻り値: {"book_title", "hook_comment", "amazon_url"} の辞書。見つからなければ None。
    """
    if os.path.exists(PENDING_SCENARIO_FILE):
        try:
            with open(PENDING_SCENARIO_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            ref = data.get("reference_book") or {}
            title = (ref.get("book_title") or "").strip()
            if title:
                url = (ref.get("amazon_url") or "").strip() or build_amazon_url(title)
                return {
                    "book_title": title,
                    "hook_comment": (ref.get("hook_comment") or "").strip(),
                    "amazon_url": url,
                }
        except Exception as e:
            print(f"⚠️ pending_scenario.json の読み込みに失敗しました ({e})。reference_book.txt を試します。")

    if os.path.exists(REFERENCE_BOOK_FILE):
        try:
            with open(REFERENCE_BOOK_FILE, "r", encoding="utf-8") as f:
                text = f.read()
            m_title = re.search(r"『(.+?)』", text)
            m_url = re.search(r"https?://\S+", text)
            if m_title:
                title = m_title.group(1)
                return {
                    "book_title": title,
                    "hook_comment": "",
                    "amazon_url": m_url.group(0) if m_url else build_amazon_url(title),
                }
        except Exception as e:
            print(f"⚠️ reference_book.txt の読み込みに失敗しました ({e})。")

    return None


def build_reference_text(ref: dict) -> str:
    """説明文・コメント共通の参考文献テキストを作る。"""
    lines = ["【参考文献】", f"📖 『{ref['book_title']}』"]
    if ref.get("hook_comment"):
        lines.append(ref["hook_comment"])
    lines.append(f"👉 {ref['amazon_url']}")
    lines.append(AFFILIATE_DISCLOSURE)
    return "\n".join(lines)


WIKIMEDIA_ATTRIBUTION_FILE = "wikimedia-attribution.json"


def build_attribution_text() -> str:
    """Wikimedia Commons の画像出典セクションを作る。

    build_video.py が書く wikimedia-attribution.json を読む。
    ファイルが無い・空・読めない場合は空文字を返し、説明文は変えない。
    """
    if not os.path.exists(WIKIMEDIA_ATTRIBUTION_FILE):
        return ""
    try:
        with open(WIKIMEDIA_ATTRIBUTION_FILE, "r", encoding="utf-8") as f:
            entries = json.load(f)
    except Exception as e:
        print(f"⚠️ 画像出典ファイルの読み込みに失敗しました ({e})。出典は追記しません。")
        return ""
    if not entries:
        return ""
    lines = ["【画像出典】"]
    for entry in entries:
        title = (entry.get("title") or "").removeprefix("File:")
        artist = (entry.get("artist") or "").strip()
        license_name = (entry.get("license") or "").strip()
        page_url = (entry.get("page_url") or "").strip()
        credit = f"{title}"
        details = "、".join(part for part in (artist, license_name) if part)
        if details:
            credit += f"（{details}）"
        if page_url:
            credit += f" {page_url}"
        lines.append(f"・{credit}")
    return "\n".join(lines)


def build_description(ref: dict | None) -> str:
    """動画の説明文を作る。参考文献と画像出典があればセクションを追加する。"""
    parts = [BASE_DESCRIPTION]
    if ref:
        parts.append(build_reference_text(ref))
    attribution = build_attribution_text()
    if attribution:
        parts.append(attribution)
    return "\n\n".join(parts)


def post_reference_comment(youtube, video_id: str, text: str):
    """参考文献テキストを動画へのコメントとして投稿する。

    失敗時は例外を投げる（呼び出し側で握りつぶし、アップロード成功は維持する）。
    なお commentThreads.insert には youtube.force-ssl スコープが必要。
    既存のOAuth認可にそのスコープが無い場合は 403 になるため、その場合は
    YouTube Studio から手動でコメントする必要がある。
    """
    body = {
        "snippet": {
            "videoId": video_id,
            "topLevelComment": {"snippet": {"textOriginal": text}},
        }
    }
    return youtube.commentThreads().insert(part="snippet", body=body).execute()


def set_thumbnail(youtube, video_id: str, thumbnail_path: str = THUMBNAIL_FILE) -> bool:
    """サムネイルを設定する。成功したら True、失敗時は False を返す。

    thumbnails.set には認証済みの youtube クライアントが必要。
    失敗時は例外を投げず False を返す（呼び出し側で握りつぶし、
    アップロード成功は維持する。コメント投稿と同じ方針）。
    なお Shorts のカスタムサムネイルはチャンネルページや検索では表示されるが、
    Shortsフィード内では基本的に使われない。
    """
    if not os.path.exists(thumbnail_path):
        print(f"⚠️ サムネイルが見つからないため設定しません: {thumbnail_path}")
        return False
    try:
        youtube.thumbnails().set(
            videoId=video_id,
            media_body=MediaFileUpload(thumbnail_path, mimetype="image/png"),
        ).execute()
        print(f"🖼️ サムネイルを設定しました: {thumbnail_path}")
        return True
    except Exception as e:
        print(f"⚠️ サムネイルの設定に失敗しました ({e})。動画自体は公開済みです。")
        return False


def normalize_title(raw: str) -> str:
    """タイトル末尾の "#Shorts" を落とす（呼び出し側で " #Shorts #雑学" を付けるため）。"""
    title = (raw or "").strip()
    title = re.sub(r"\s*#Shorts\s*$", "", title).strip()
    return title


def load_title() -> str:
    """動画タイトルを決める。優先順位は次の通り。

    1. pending_scenario.json の "title"（台本の固有タイトル。末尾に #Shorts を含む）
    2. title.txt があればその内容
    3. デフォルト「自動生成雑学ショート」

    旧形式のJSON（title なし）や読み込み失敗時もデフォルトに落ちる。
    戻り値はハッシュタグを付けていない素のタイトル。
    """
    if os.path.exists(PENDING_SCENARIO_FILE):
        try:
            with open(PENDING_SCENARIO_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            raw = data.get("title") if isinstance(data, dict) else None
            if isinstance(raw, str) and raw.strip():
                title = normalize_title(raw)
                if title:
                    return title
        except Exception as e:
            print(f"⚠️ pending_scenario.json のタイトル読み込みに失敗しました ({e})。title.txt を試します。")

    if os.path.exists(TITLE_FILE):
        try:
            with open(TITLE_FILE, "r", encoding="utf-8") as f:
                raw = f.read().strip()
            if raw:
                title = normalize_title(raw)
                if title:
                    return title
        except Exception as e:
            print(f"⚠️ title.txt の読み込みに失敗しました ({e})。デフォルトタイトルを使います。")

    return DEFAULT_TITLE


def upload_to_youtube(video_path: str):
    # 動画タイトルを決める（台本の固有タイトル > title.txt > デフォルト）
    title = load_title()

    # 参考文献（説明文とコメントに載せる）
    ref = load_reference()
    description = build_description(ref)
    if ref:
        print(f"📚 参考文献: 『{ref['book_title']}』 {ref['amazon_url']}")
    else:
        print("⚠️ 参考文献が見つからないため、説明文にリンクは付けません。")

    # GitHub Secretsから認証情報を取得

    creds = Credentials(
        None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token"
    )

    youtube = build("youtube", "v3", credentials=creds)

    # 読み込んだタイトルを活用
    body = {
        "snippet": {
            "title": f"{title} #Shorts #雑学",
            "description": description,
            "tags": ["Shorts", "雑学", "豆知識"],
            "categoryId": "27"  # 27 = 教育
        },

        "status": {
            "privacyStatus": "public",  # テスト時は "private" に変更してください
            "selfDeclaredMadeForKids": False
        }
    }

    print(f"YouTubeへアップロードを開始します... [タイトル: {title}]")
    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=MediaFileUpload(video_path, chunksize=-1, resumable=True)
    )

    response = request.execute()

    print(f"アップロード完了！ URL: https://youtu.be/{response['id']}")

    # 参考文献コメントを投稿する（副経路。失敗してもアップロード成功は維持する）
    if ref:
        try:
            post_reference_comment(youtube, response["id"], build_reference_text(ref))
            print("💬 参考文献コメントを投稿しました。")
        except Exception as e:
            print(f"⚠️ 参考文献コメントの投稿に失敗しました ({e})。説明文にはリンクが入っています。")
            print("   コメントへの投稿は YouTube Studio から手動で行ってください。")
            print("   （OAuth認可に youtube.force-ssl スコープが無い場合は 403 になります。）")

    # サムネイルを設定する（副経路。失敗してもアップロード成功は維持する）
    try:
        set_thumbnail(youtube, response["id"])
    except Exception as e:
        print(f"⚠️ サムネイルの設定で予期しないエラーが起きました ({e})。動画自体は公開済みです。")

    return response["id"]


if __name__ == "__main__":
    upload_to_youtube("output_shorts.mp4")
