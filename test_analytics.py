#!/usr/bin/env python3
"""YouTube OAuth トークンでアナリティクスが見れるか試す診断スクリプト。

- Data API: channels.list(mine=true) と videos.list で基本統計を取得
- Analytics API: youtubeAnalytics reports.query で過去7日分の視聴データを取得
- さらに tokeninfo でトークンのスコープ一覧を表示（アクセストークン自体は表示しない）

認証情報は環境変数 YOUTUBE_REFRESH_TOKEN / YOUTUBE_CLIENT_ID /
YOUTUBE_CLIENT_SECRET から読む。認証情報を出力に含めないこと。
動画のアップロード・コメント投稿・変更は一切行わない。
"""
import json
import os
import sys
import urllib.request
from datetime import date, timedelta

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

CHANNEL_ID = "UCeAvg2RoNO46JHJpE6D-RNA"
TEST_VIDEO_IDS = "ic_aTBa3OnY,xluVzqekoZw"


def build_creds():
    return Credentials(
        None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
    )


def print_token_scopes(creds):
    """tokeninfo でトークンのスコープを確認する（トークン値は表示しない）。"""
    try:
        creds.refresh(Request())
        url = "https://oauth2.googleapis.com/tokeninfo?access_token=" + creds.token
        with urllib.request.urlopen(url, timeout=30) as resp:
            info = json.loads(resp.read().decode("utf-8"))
        scopes = info.get("scope", "")
        print("[tokeninfo] scopes:", scopes if scopes else "(none reported)")
        print("[tokeninfo] audience:", info.get("aud", "(unknown)"))
        return scopes
    except Exception as e:
        print("[tokeninfo] FAIL:", e)
        return ""


def test_data_api(creds):
    print("\n=== TEST 1: YouTube Data API (v3) ===")
    try:
        yt = build("youtube", "v3", credentials=creds)
        ch = yt.channels().list(mine=True, part="statistics,snippet").execute()
        items = ch.get("items", [])
        if not items:
            print("FAIL: channels.list(mine=true) returned no items")
            return False
        snip = items[0].get("snippet", {})
        stats = items[0].get("statistics", {})
        print("PASS: channels.list mine=true ->", snip.get("title"),
              "| subs:", stats.get("subscriberCount"),
              "| views:", stats.get("viewCount"),
              "| videos:", stats.get("videoCount"))
        vids = yt.videos().list(id=TEST_VIDEO_IDS, part="statistics,snippet").execute()
        for v in vids.get("items", []):
            st = v.get("statistics", {})
            print("PASS: videos.list", v.get("id"), "|",
                  v.get("snippet", {}).get("title", "")[:40],
                  "| views:", st.get("viewCount"),
                  "| likes:", st.get("likeCount"),
                  "| comments:", st.get("commentCount"))
        if not vids.get("items"):
            print("FAIL: videos.list returned no items")
            return False
        print("TEST 1 RESULT: PASS")
        return True
    except HttpError as e:
        print("FAIL: HttpError", e.resp.status, "-", e)
        print("TEST 1 RESULT: FAIL")
        return False
    except Exception as e:
        print("FAIL:", type(e).__name__, "-", e)
        print("TEST 1 RESULT: FAIL")
        return False


def test_analytics_api(creds):
    print("\n=== TEST 2: YouTube Analytics API (v2) ===")
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=6)
    print(f"query: ids=channel==MINE startDate={start} endDate={end} "
          "metrics=views,estimatedMinutesWatched,likes dimensions=day")
    try:
        ya = build("youtubeAnalytics", "v2", credentials=creds)
        res = ya.reports().query(
            ids="channel==MINE",
            startDate=str(start),
            endDate=str(end),
            metrics="views,estimatedMinutesWatched,likes",
            dimensions="day",
        ).execute()
        rows = res.get("rows", [])
        print("PASS: reports.query returned", len(rows), "rows")
        for row in rows:
            print("  ", row)
        print("TEST 2 RESULT: PASS")
        return True
    except HttpError as e:
        print("FAIL: HttpError", e.resp.status, "-", e)
        print("TEST 2 RESULT: FAIL")
        return False
    except Exception as e:
        print("FAIL:", type(e).__name__, "-", e)
        print("TEST 2 RESULT: FAIL")
        return False


def main():
    missing = [k for k in ("YOUTUBE_REFRESH_TOKEN", "YOUTUBE_CLIENT_ID",
                           "YOUTUBE_CLIENT_SECRET") if not os.environ.get(k)]
    if missing:
        print("FAIL: missing env vars:", ", ".join(missing))
        return 1
    creds = build_creds()
    print_token_scopes(creds)
    ok1 = test_data_api(creds)
    ok2 = test_analytics_api(creds)
    print("\n=== SUMMARY ===")
    print("Data API (v3):", "PASS" if ok1 else "FAIL")
    print("Analytics API (v2):", "PASS" if ok2 else "FAIL")
    return 0 if (ok1 and ok2) else 1


if __name__ == "__main__":
    sys.exit(main())
