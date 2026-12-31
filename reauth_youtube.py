#!/usr/bin/env python3
"""YouTube OAuth 再認可スクリプト（shorts-auto-poster 用）

今のトークンは youtube.upload だけしか持っていないので、アナリティクスを
見るための権限を追加した新しいリフレッシュトークンを作る。

使い方（ユーザーの Mac で実行）:
  1. Google Cloud Console (console.cloud.google.com) を開く。
     - 使うプロジェクトで「YouTube Analytics API」をライブラリから有効化する
       （YouTube Data API v3 はアップロードで使っているので有効化済みのはず）。
     - 「APIとサービス > 認証情報 > OAuth 2.0 クライアントID」から、
       パイプライン用のクライアントの JSON をダウンロードし、
       このスクリプトと同じフォルダに client_secrets.json として置く。
       （クライアントが見つからない場合は、新しく「デスクトップアプリ」
       タイプの OAuth クライアントを作り、その JSON を使う。
       その場合は GitHub Secrets の YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET
       も新しい値に入れ直すこと。）
  2. pip install google-auth-oauthlib google-api-python-client
  3. python3 reauth_youtube.py [client_secrets.json のパス]
  4. ブラウザが開くので、チャンネル（好奇心の集まるところ）の
     Google アカウントで認可する。
  5. 表示された新しいリフレッシュトークンを、GitHub リポジトリの
     Settings > Secrets and variables > Actions >
     YOUTUBE_REFRESH_TOKEN に入れ直す。

注意: 新しいトークンには youtube.upload も含めてあるので、
アップロードは今まで通り動く。
"""

import json
import os
import sys

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def main() -> None:
    secrets_path = sys.argv[1] if len(sys.argv) > 1 else "client_secrets.json"
    if not os.path.exists(secrets_path):
        print(f"client_secrets.json が見つかりません: {secrets_path}")
        print("Google Cloud Console から OAuth クライアントの JSON をダウンロードして、")
        print("このスクリプトと同じフォルダに client_secrets.json として置いてください。")
        sys.exit(1)

    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(secrets_path, SCOPES)
    try:
        creds = flow.run_local_server(port=0)
    except Exception as e:
        print(f"ブラウザでの認可に失敗しました: {e}")
        print("OAuth クライアントのタイプが「デスクトップアプリ」になっているか、")
        print("Google Cloud Console の認証情報で確認してください。")
        print("ウェブアプリケーション型の場合は、承認済みのリダイレクト URI に")
        print("http://localhost を追加してからもう一度実行してください。")
        sys.exit(1)

    # --- 権限の確認 ---
    from googleapiclient.discovery import build

    print("認可できました。権限を確認します...")
    print(f"  付与されたスコープ: {sorted(creds.scopes or [])}")

    # Data API 読み取りの確認（youtube.readonly）
    youtube = build("youtube", "v3", credentials=creds)
    try:
        me = youtube.channels().list(mine=True, part="id").execute()
        print(f"  Data API 読み取り: OK（チャンネル {me['items'][0]['id']}）")
    except Exception as e:
        print(f"  Data API 読み取り: 失敗 ({e})")

    # Analytics API の確認（yt-analytics.readonly + API 有効化）
    analytics = build("youtubeAnalytics", "v2", credentials=creds)
    try:
        from datetime import date, timedelta

        end = date.today() - timedelta(days=1)
        start = end - timedelta(days=6)
        analytics.reports().query(
            ids="channel==MINE",
            startDate=start.isoformat(),
            endDate=end.isoformat(),
            metrics="views",
        ).execute()
        print("  Analytics API: OK")
    except Exception as e:
        print(f"  Analytics API: 失敗 ({e})")
        print("  Google Cloud Console のライブラリで「YouTube Analytics API」が")
        print("  有効化されているか確認してください。")

    print()
    print("新しいリフレッシュトークン（この値を GitHub Secrets の")
    print("YOUTUBE_REFRESH_TOKEN に入れてください）:")
    print(creds.refresh_token)


if __name__ == "__main__":
    main()
