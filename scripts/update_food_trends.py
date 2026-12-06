import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta

KST = timezone(timedelta(hours=9))
TODAY_STR = datetime.now(KST).strftime("%Y-%m-%d")

# 5개 메뉴별 RSS 검색 키워드 및 메타 설정
FEEDS_CONFIG = {
    "recipes.json": {
        "default_image": "https://images.unsplash.com/photo-1565299585323-38d6b0865b47?w=800",
        "queries": [
            {"q": "인기 레시피 황금레시피", "hl": "ko", "gl": "KR", "ceid": "KR:ko", "cat": "국내 핫레시피", "tag": "국내 SNS/유튜브"},
            {"q": "viral tiktok recipe trending", "hl": "en-US", "gl": "US", "ceid": "US:en", "cat": "해외 핫레시피", "tag": "글로벌 틱톡/인스타"}
        ]
    },
    "korea_trends.json": {
        "default_image": "https://images.unsplash.com/photo-1571877227200-a0d98ea607e9?w=800",
        "queries": [
            {"q": "한국 음식 트렌드 신상 디저트 맛집", "hl": "ko", "gl": "KR", "ceid": "KR:ko", "cat": "K-푸드/디저트", "tag": "국내 외식 트렌드"}
        ]
    },
    "japan_trends.json": {
        "default_image": "https://images.unsplash.com/photo-1551024601-bec78aea704b?w=800",
        "queries": [
            {"q": "일본 음식 트렌드 도쿄 맛집 디저트", "hl": "ko", "gl": "KR", "ceid": "KR:ko", "cat": "일본 미식/디저트", "tag": "도쿄 · 오사카"},
            {"q": "東京 グルメ トレンド 行列", "hl": "ja", "gl": "JP", "ceid": "JP:ja", "cat": "현지 로컬 트렌드", "tag": "일본 현지 뉴스"}
        ]
    },
    "china_trends.json": {
        "default_image": "https://images.unsplash.com/photo-1552611052-33e04de081de?w=800",
        "queries": [
            {"q": "중국 음식 트렌드 훠궈 밀크티", "hl": "ko", "gl": "KR", "ceid": "KR:ko", "cat": "중식/차음료", "tag": "상하이 · 청두"},
            {"q": "中国 美食 网红 餐饮 趋势", "hl": "zh-CN", "gl": "CN", "ceid": "CN:zh-Hans", "cat": "현지 핫트렌드", "tag": "중국 현지 트렌드"}
        ]
    },
    "korea_pubs.json": {
        "default_image": "https://images.unsplash.com/photo-1555939594-58d7cb561ad1?w=800",
        "queries": [
            {"q": "창원 부산 술집 핫플 이자카야", "hl": "ko", "gl": "KR", "ceid": "KR:ko", "cat": "부산/경남 핫플", "tag": "창원 · 부산"},
            {"q": "서울 을지로 성수 술집 핫플 포차", "hl": "ko", "gl": "KR", "ceid": "KR:ko", "cat": "서울/수도권 핫플", "tag": "을지로 · 성수"}
        ]
    }
}

def clean_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text or "")
    return " ".join(text.split()).strip()

def fetch_google_news(query: str, hl: str, gl: str, ceid: str, limit: int = 5):
    encoded_q = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={encoded_q}&hl={hl}&gl={gl}&ceid={ceid}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    results = []
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            xml_data = resp.read()
        root = ET.fromstring(xml_data)
        for item in root.findall("./channel/item")[:limit]:
            raw_title = clean_html(item.findtext("title", ""))
            link = item.findtext("link", "").strip()
            pub_date = item.findtext("pubDate", "").strip()
            # 언론사명 분리 ("제목 - 언론사" 형태)
            if " - " in raw_title:
                title_part, source_part = raw_title.rsplit(" - ", 1)
            else:
                title_part, source_part = raw_title, "트렌드 뉴스"

            results.append({
                "title": title_part,
                "source": source_part,
                "link": link,
                "pubDate": pub_date[:16] if pub_date else TODAY_STR
            })
    except Exception as e:
        print(f"[WARN] RSS fetch failed for {query}: {e}")
    return results

def update_all():
    for filename, cfg in FEEDS_CONFIG.items():
        # 기존 파일이 있으면 상단 고정/샘플 항목 최대 3개 보존
        existing_items = []
        if os.path.exists(filename):
            try:
                with open(filename, "r", encoding="utf-8") as f:
                    old_data = json.load(f)
                    for it in old_data.get("items", []):
                        if not it.get("id", "").startswith("auto_"):
                            existing_items.append(it)
            except Exception:
                pass

        new_auto_items = []
        seen_titles = {it["title"] for it in existing_items}

        for q_idx, q_info in enumerate(cfg["queries"]):
            articles = fetch_google_news(
                query=q_info["q"],
                hl=q_info["hl"],
                gl=q_info["gl"],
                ceid=q_info["ceid"],
                limit=4
            )
            for a_idx, art in enumerate(articles):
                if art["title"] in seen_titles:
                    continue
                seen_titles.add(art["title"])

                item_id = f"auto_{filename.split('.')[0]}_{TODAY_STR}_{q_idx}_{a_idx}"
                new_auto_items.append({
                    "id": item_id,
                    "title": art["title"],
                    "subtitle": f"{art['source']} · {TODAY_STR} 자동 수집 트렌드",
                    "category": q_info["cat"],
                    "cookTime": "최신 이슈",
                    "difficulty": "자동수집",
                    "regionOrTag": q_info["tag"],
                    "imageUrl": cfg["default_image"],
                    "summary": f"[{art['source']}] {art['title']} 관련 최신 트렌드 소식입니다. 아래 원본 보기 버튼을 눌러 상세 레시피와 매장 정보를 확인하세요.",
                    "ingredients": [
                        f"키워드: {q_info['q']}",
                        f"출처: {art['source']} ({art['pubDate']})"
                    ],
                    "steps": [
                        "하단 '원본 레시피 · 트렌드 영상 보기' 버튼을 눌러 기사 및 상세 내용을 확인합니다.",
                        "마음에 드는 항목은 우측 상단 북마크(저장하기)로 보관할 수 있습니다."
                    ],
                    "sourceUrl": art["link"]
                })

        merged_items = new_auto_items + existing_items[:3]
        output = {
            "updatedAt": TODAY_STR,
            "items": merged_items
        }

        with open(filename, "w", encoding="utf-8") as f:
            json.dump(output, f, ensure_ascii=False, indent=2)
        print(f"[OK] Updated {filename} ({len(merged_items)} items)")

if __name__ == "__main__":
    update_all()
