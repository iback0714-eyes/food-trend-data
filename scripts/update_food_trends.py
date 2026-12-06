import email.utils
import html
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
NOW_KST = datetime.now(KST)
TODAY_STR = NOW_KST.strftime("%Y-%m-%d")
CUTOFF_DT = NOW_KST - timedelta(days=7)

MENU_SOURCES = {
    "recipes.json": {
        "photos": [
            "https://images.unsplash.com/photo-1565299585323-38d6b0865b47?w=800",
            "https://images.unsplash.com/photo-1621996346565-e3dbc646d9a9?w=800",
            "https://images.unsplash.com/photo-1544025162-d76694265947?w=800",
        ],
        "note_prefix": "레시피 노트",
        "queries": [
            {
                "q": "(site:reddit.com OR site:youtube.com OR site:instagram.com) (recipe OR 레시피) viral OR 인기 when:7d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "SNS/레딧/유튜브",
                "tag": "최근 7일 반응",
            },
            {
                "q": "viral recipe tiktok instagram youtube cooking when:7d",
                "hl": "en-US",
                "gl": "US",
                "ceid": "US:en",
                "cat": "글로벌 레시피",
                "tag": "최근 7일 반응",
            },
            {
                "q": "초간단 황금레시피 안주 요리 when:7d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "국내 핫레시피",
                "tag": "최근 7일 반응",
            },
        ],
    },
    "korea_trends.json": {
        "photos": [
            "https://images.unsplash.com/photo-1571877227200-a0d98ea607e9?w=800",
            "https://images.unsplash.com/photo-1512058564366-18510be2db19?w=800",
            "https://images.unsplash.com/photo-1558961363-fa8fdf82db35?w=800",
        ],
        "note_prefix": "트렌드 & 레시피 노트",
        "queries": [
            {
                "q": "(site:instagram.com OR site:youtube.com OR x.com) 한국 음식 트렌드 맛집 디저트 when:7d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "SNS/X/인스타",
                "tag": "한국 트렌드 7일",
            },
            {
                "q": "성수 연남 편의점 신상 디저트 맛집 트렌드 when:7d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "K-푸드/디저트",
                "tag": "한국 트렌드 7일",
            },
            {
                "q": "한식 트렌드 신메뉴 외식 이슈 when:7d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "한식/외식",
                "tag": "한국 트렌드 7일",
            },
        ],
    },
    "japan_trends.json": {
        "photos": [
            "https://images.unsplash.com/photo-1569718212165-3a8278d5f624?w=800",
            "https://images.unsplash.com/photo-1551024601-bec78aea704b?w=800",
            "https://images.unsplash.com/photo-1514933651103-005eec06c04b?w=800",
        ],
        "note_prefix": "로컬 & 레시피 노트",
        "queries": [
            {
                "q": "일본 음식 트렌드 후쿠오카 홋카이도 교토 나고야 도쿄 오사카 맛집 when:7d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "일본 전국 트렌드",
                "tag": "후쿠오카·홋카이도·교토·전국",
            },
            {
                "q": "(site:x.com OR site:youtube.com) (福岡 OR 北海道 OR 京都 OR 名古屋 OR 東京 OR 大阪) グルメ トレンド レシピ when:7d",
                "hl": "ja",
                "gl": "JP",
                "ceid": "JP:ja",
                "cat": "일본 현지 X/유튜브",
                "tag": "일본 각 지역 7일",
            },
            {
                "q": "japan food trend fukuoka hokkaido kyoto food viral when:7d",
                "hl": "en-US",
                "gl": "US",
                "ceid": "US:en",
                "cat": "글로벌/일본 로컬",
                "tag": "일본 각 지역 7일",
            },
        ],
    },
    "china_trends.json": {
        "photos": [
            "https://images.unsplash.com/photo-1552611052-33e04de081de?w=800",
            "https://images.unsplash.com/photo-1525755662778-989d0524087e?w=800",
            "https://images.unsplash.com/photo-1563245372-f21724e3856d?w=800",
        ],
        "note_prefix": "트렌드 & 레시피 노트",
        "queries": [
            {
                "q": "중국 음식 트렌드 사천요리 광동요리 딤섬 볶음요리 로컬 맛집 when:7d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "사천·광동·중식전반",
                "tag": "중국 중식 트렌드 7일",
            },
            {
                "q": "(site:weibo.com OR x.com) (川菜 OR 粤菜 OR 点心 OR 烧腊 OR 地方菜 OR 美食) when:7d",
                "hl": "zh-CN",
                "gl": "CN",
                "ceid": "CN:zh-Hans",
                "cat": "웨이보/X/지역중식",
                "tag": "사천·광동·현지 7일",
            },
            {
                "q": "sichuan cantonese dim sum chinese food trend recipe when:7d",
                "hl": "en-US",
                "gl": "US",
                "ceid": "US:en",
                "cat": "글로벌/사천·광동",
                "tag": "중국 중식 트렌드 7일",
            },
        ],
    },
    "korea_pubs.json": {
        "photos": [
            "https://images.unsplash.com/photo-1514362545857-3bc16c4c7d1b?w=800",
            "https://images.unsplash.com/photo-1555939594-58d7cb561ad1?w=800",
            "https://images.unsplash.com/photo-1532634922-8fe0b757fb13?w=800",
        ],
        "note_prefix": "주점 & 페어링 노트",
        "queries": [
            {
                "q": "전국 술집 핫플 포차 이자카야 와인바 대구 대전 광주 제주 강릉 when:7d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "전국 핫플 술집",
                "tag": "전국 각 지역 7일",
            },
            {
                "q": "서울 을지로 성수 창원 부산 술집 핫플 포차 이자카야 when:7d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "주요 상권 핫플",
                "tag": "수도권·영남·전국 7일",
            },
            {
                "q": "(site:instagram.com OR site:youtube.com) 전국 술집 추천 안주 핫플 when:7d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "SNS 전국 주점",
                "tag": "전국 각 지역 7일",
            },
        ],
    },
}


def clean_text(raw: str) -> str:
    unescaped = html.unescape(raw or "")
    no_tags = re.sub(r"<[^>]+>", " ", unescaped)
    return " ".join(no_tags.split()).strip()


def parse_pub_date(pub_str: str):
    if not pub_str:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(pub_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(KST)
    except Exception:
        return None


def extract_og_image(article_url: str, fallback_url: str) -> str:
    if not article_url:
        return fallback_url
    try:
        req = urllib.request.Request(
            article_url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            },
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            raw_html = resp.read(120000).decode("utf-8", errors="ignore")
        match = re.search(
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
            raw_html,
            re.IGNORECASE,
        )
        if not match:
            match = re.search(
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
                raw_html,
                re.IGNORECASE,
            )
        if match:
            img_url = html.unescape(match.group(1)).strip()
            # 구글 뉴스 기본 로고 이미지는 제외하고 실제 기사 이미지일 때만 채택
            if img_url.startswith("http") and "googleusercontent.com" not in img_url and "gstatic.com" not in img_url:
                return img_url
    except Exception:
        pass
    return fallback_url


def fetch_rss_candidates(q_cfg: dict):
    encoded = urllib.parse.quote(q_cfg["q"])
    url = f"https://news.google.com/rss/search?q={encoded}&hl={q_cfg['hl']}&gl={q_cfg['gl']}&ceid={q_cfg['ceid']}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        },
    )
    items = []
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
        for node in root.findall("./channel/item"):
            raw_title = clean_text(node.findtext("title", ""))
            link = (node.findtext("link", "") or "").strip()
            pub_date_raw = (node.findtext("pubDate", "") or "").strip()
            dt = parse_pub_date(pub_date_raw)
            if dt is not None and dt < CUTOFF_DT:
                continue

            if " - " in raw_title:
                title, source_name = raw_title.rsplit(" - ", 1)
            else:
                title, source_name = raw_title, "웹/SNS 반응"

            if not title:
                continue

            items.append(
                {
                    "title": title.strip(),
                    "source": source_name.strip(),
                    "link": link,
                    "dt": dt or NOW_KST,
                    "cat": q_cfg["cat"],
                    "tag": q_cfg["tag"],
                }
            )
    except Exception as exc:
        print(f"[WARN] Query failed ({q_cfg['q']}): {exc}")
    return items


def build_entry(idx: int, file_stem: str, cand: dict, menu_cfg: dict) -> dict:
    title = cand["title"]
    source = cand["source"]
    note_prefix = menu_cfg["note_prefix"]
    photos = menu_cfg["photos"]
    fallback_photo = photos[idx % len(photos)]
    photo_url = extract_og_image(cand["link"], fallback_photo)

    korean_summary = (
        f"최근 7일간 '{cand['cat']}' 채널({source})에서 주목받은 '{title}' 반응 사례입니다. "
        "지역·메뉴 특성과 화제 포인트를 중심으로 요약했으며, 출처 링크에서 원문과 상세 내용을 확인할 수 있습니다."
    )

    recipe_or_notes = [
        f"{note_prefix} 1: '{title}'의 핵심 재료·대표 요리·지역/매장 포인트를 먼저 확인합니다.",
        f"{note_prefix} 2: 맛의 균형(감칠맛·향신료/양념·식감·페어링)을 맞추고 출처 원문으로 세부 정보를 확인합니다.",
    ]

    steps = [
        "출처 링크를 열어 최근 7일 반응 원문과 상세 레시피·위치·후기를 확인합니다.",
        "저장(북마크) 및 체크리스트 기능을 활용해 나만의 레시피·방문 노트로 기록합니다.",
    ]

    return {
        "id": f"auto_{file_stem}_{TODAY_STR}_{idx + 1}",
        "title": title,
        "subtitle": f"{source} · {cand['dt'].strftime('%m/%d')} 반응 요약",
        "category": cand["cat"],
        "cookTime": "최근 7일",
        "difficulty": "반응 상위",
        "regionOrTag": cand["tag"],
        "imageUrl": photo_url,
        "summary": korean_summary,
        "ingredients": recipe_or_notes,
        "steps": steps,
        "sourceUrl": cand["link"],
    }


def run_update():
    os.makedirs("scripts", exist_ok=True)
    for filename, menu_cfg in MENU_SOURCES.items():
        collected = []
        for q_cfg in menu_cfg["queries"]:
            collected.extend(fetch_rss_candidates(q_cfg))

        collected.sort(key=lambda x: x["dt"], reverse=True)
        unique_top3 = []
        seen = set()
        for cand in collected:
            norm_key = re.sub(r"\W+", "", cand["title"]).lower()
            if not norm_key or norm_key in seen:
                continue
            seen.add(norm_key)
            unique_top3.append(cand)
            if len(unique_top3) == 3:
                break

        final_items = []
        file_stem = filename.replace(".json", "")
        for idx, cand in enumerate(unique_top3):
            final_items.append(build_entry(idx, file_stem, cand, menu_cfg))

        if len(final_items) < 3 and os.path.exists(filename):
            try:
                with open(filename, "r", encoding="utf-8") as f:
                    prev_items = json.load(f).get("items", [])
                for prev in prev_items:
                    if len(final_items) >= 3:
                        break
                    prev_norm = re.sub(r"\W+", "", prev.get("title", "")).lower()
                    if prev_norm and prev_norm not in seen:
                        seen.add(prev_norm)
                        final_items.append(prev)
            except Exception:
                pass

        payload = {
            "updatedAt": f"{TODAY_STR} (월·수·금 15:00 KST 자동수집)",
            "items": final_items[:3],
        }
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f"[OK] {filename}: {len(payload['items'])} items saved")


if __name__ == "__main__":
    run_update()
