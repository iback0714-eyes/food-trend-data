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
CUTOFF_DT = NOW_KST - timedelta(days=14)

# 제목에 최소한 하나 이상 포함되어야 하는 실제 음식/요리/주점 키워드 (방송·잡담·광고 차단용)
FOOD_MUST_KEYWORDS = [
    # 한국어 음식·레시피·주점 키워드
    "레시피", "요리", "만들기", "황금레시피", "반찬", "안주", "국물", "찌개", "볶음", "구이", "찜", "조림", "무침", "튀김", "면", "파스타", "덮밥", "비빔밥", "김밥", "떡볶이", "라멘", "우동", "소바", "초밥", "스시", "돈까스", "카츠", "야키토리", "오코노미야키", "타코야키", "모츠나베", "징기스칸", "카이센동", "디저트", "케이크", "빵", "베이커리", "타르트", "푸딩", "빙수", "아이스크림", "초콜릿", "쿠키", "휘낭시에", "소금빵", "두바이", "말차", "마라", "훠궈", "딤섬", "마파두부", "동파육", "탕수육", "깐풍기", "유린기", "양꼬치", "짬뽕", "짜장", "우육면", "탄탄면", "사천", "광동", "맛집", "신메뉴", "편의점", "신상", "술집", "포차", "이자카야", "와인바", "펍", "호프", "막걸리", "하이볼", "소주", "맥주", "사케", "육회", "전", "보쌈", "족발", "곱창", "막창", "닭발", "오뎅탕", "꼬치", "회", "해산물",
    # 일본어 음식·레시피 키워드
    "レシピ", "料理", "作り方", "グルメ", "ラーメン", "うどん", "寿司", "焼肉", "居酒屋", "スイーツ", "パン", "カフェ", "定食", "丼", "鍋", "もつ鍋", "海鮮", "麺", "カレー", "ハンバーグ", "唐揚げ", "餃子", "デザート", "抹茶",
    # 중국어 음식·요리 키워드
    "菜", "美食", "食谱", "做法", "川菜", "粤菜", "点心", "烧腊", "火锅", "面", "小吃", "海鲜", "烤肉", "饺子", "甜品", "茶饮",
    # 영어 음식·레시피 키워드
    "recipe", "cooking", "dish", "food", "ramen", "sushi", "dim sum", "sichuan", "cantonese", "dessert", "pasta", "noodle", "chicken", "beef", "pork", "seafood", "bakery", "izakaya", "pub", "menu",
]

# 무조건 제외할 잡음 패턴 (X 답글, 방송 프로그램, 백화점 일반 공지 등)
NOISE_PATTERNS = [
    r"^replies by",
    r"^rt\s",
    r"テレビ千鳥",
    r"百貨店",
    r"주식",
    r"주가",
    r"채용",
    r"공고",
    r"날씨",
    r"선거",
    r"대통령",
    r"사건",
    r"사고",
]

MENU_SOURCES = {
    "recipes.json": {
        "note_prefix": "핵심 레시피 포인트",
        "queries": [
            {
                "q": "\"황금레시피\" OR \"초간단 레시피\" 요리 만들기 when:14d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "집밥·황금레시피",
                "tag": "따라하기 좋은 레시피",
            },
            {
                "q": "\"안주 레시피\" OR \"야식 레시피\" 만들기 요리 when:14d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "술안주·야식 레시피",
                "tag": "홈술·안주 레시피",
            },
            {
                "q": "\"viral recipe\" OR \"easy dinner recipe\" cooking food when:14d",
                "hl": "en-US",
                "gl": "US",
                "ceid": "US:en",
                "cat": "글로벌 인기 레시피",
                "tag": "해외 화제 레시피",
            },
        ],
    },
    "korea_trends.json": {
        "note_prefix": "K-푸드 트렌드 포인트",
        "queries": [
            {
                "q": "\"음식 트렌드\" OR \"디저트 트렌드\" OR \"편의점 신상\" 맛집 메뉴 when:14d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "디저트·편의점 신상",
                "tag": "국내 최신 유행",
            },
            {
                "q": "성수 연남 한남 요즘 뜨는 맛집 신메뉴 디저트 when:14d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "핫플 미식·신메뉴",
                "tag": "서울·수도권 트렌드",
            },
            {
                "q": "한식 트렌드 외식 신메뉴 인기 음식 when:14d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "한식·외식 트렌드",
                "tag": "국내 외식 이슈",
            },
        ],
    },
    "japan_trends.json": {
        "note_prefix": "일본 미식 포인트",
        "queries": [
            {
                "q": "일본 맛집 추천 메뉴 후쿠오카 홋카이도 교토 오사카 도쿄 라멘 디저트 when:14d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "일본 전역 미식",
                "tag": "후쿠오카·홋카이도·교토·도쿄",
            },
            {
                "q": "(福岡 OR 北海道 OR 京都 OR 名古屋 OR 大阪 OR 東京) (ラーメン OR 寿司 OR スイーツ OR グルメ) 人気 when:14d",
                "hl": "ja",
                "gl": "JP",
                "ceid": "JP:ja",
                "cat": "일본 현지 인기 메뉴",
                "tag": "일본 각 지역 로컬",
            },
            {
                "q": "japan food trend ramen sushi dessert fukuoka hokkaido kyoto when:14d",
                "hl": "en-US",
                "gl": "US",
                "ceid": "US:en",
                "cat": "글로벌 일본 음식",
                "tag": "일본 미식 트렌드",
            },
        ],
    },
    "china_trends.json": {
        "note_prefix": "중식 요리 포인트",
        "queries": [
            {
                "q": "(사천요리 OR 광동요리 OR 딤섬 OR 우육면 OR 동파육 OR 탕수육) 맛집 요리 트렌드 when:14d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "사천·광동·정통중식",
                "tag": "중식 요리 전반",
            },
            {
                "q": "(川菜 OR 粤菜 OR 点心 OR 烧腊 OR 牛肉面 OR 地方美食) 推荐 做法 when:14d",
                "hl": "zh-CN",
                "gl": "CN",
                "ceid": "CN:zh-Hans",
                "cat": "중국 현지 지역요리",
                "tag": "사천·광동·로컬 미식",
            },
            {
                "q": "(sichuan food OR cantonese food OR dim sum OR chinese dish) recipe trend when:14d",
                "hl": "en-US",
                "gl": "US",
                "ceid": "US:en",
                "cat": "글로벌 중식 요리",
                "tag": "중식 미식 트렌드",
            },
        ],
    },
    "korea_pubs.json": {
        "note_prefix": "술집·안주 포인트",
        "queries": [
            {
                "q": "(술집 OR 포차 OR 이자카야 OR 와인바) 안주 맛집 추천 서울 부산 대구 대전 광주 제주 when:14d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "전국 핫플 주점",
                "tag": "전국 각 지역 술집",
            },
            {
                "q": "(창원 OR 부산 OR 대구 OR 강릉 OR 전주) 술집 이자카야 포차 안주 맛집 when:14d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "로컬 성지 술집",
                "tag": "영남·충청·호남·강원",
            },
            {
                "q": "을지로 성수 홍대 종로 술집 포차 야장 안주 맛집 when:14d",
                "hl": "ko",
                "gl": "KR",
                "ceid": "KR:ko",
                "cat": "수도권 핫플 주점",
                "tag": "서울·수도권 술집",
            },
        ],
    },
}


def clean_text(raw: str) -> str:
    unescaped = html.unescape(raw or "")
    no_tags = re.sub(r"<[^>]+>", " ", unescaped)
    return " ".join(no_tags.split()).strip()


def is_valid_food_title(title: str) -> bool:
    if not title or len(title) < 4:
        return False
    lowered = title.lower()
    for pat in NOISE_PATTERNS:
        if re.search(pat, lowered):
            return False
    return any(kw.lower() in lowered for kw in FOOD_MUST_KEYWORDS)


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


def extract_article_image(article_url: str) -> str:
    if not article_url:
        return ""
    try:
        req = urllib.request.Request(
            article_url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            },
        )
        with urllib.request.urlopen(req, timeout=7) as resp:
            raw_html = resp.read(160000).decode("utf-8", errors="ignore")

        patterns = [
            r'<meta[^>]+(?:property|name)=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:image["\']',
            r'<meta[^>]+(?:property|name)=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']twitter:image["\']',
        ]
        for pattern in patterns:
            match = re.search(pattern, raw_html, re.IGNORECASE)
            if match:
                img_url = html.unescape(match.group(1)).strip()
                if (
                    img_url.startswith("http")
                    and "googleusercontent.com" not in img_url
                    and "gstatic.com" not in img_url
                    and "google.com/images" not in img_url
                ):
                    return img_url
    except Exception:
        pass
    return ""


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
                title, source_name = raw_title, "푸드 채널"

            title = title.strip()
            if not is_valid_food_title(title):
                continue

            items.append(
                {
                    "title": title,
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
    photo_url = extract_article_image(cand["link"])

    if file_stem == "recipes":
        summary = (
            f"'{title}' 레시피 핵심 정리입니다. 주재료 손질과 양념 비율, 불 조절 포인트를 확인해 "
            "집밥이나 홈술 안주로 바로 활용할 수 있습니다."
        )
        notes = [
            f"{note_prefix} 1: 주재료와 기본 양념(간장·마늘·설탕/감칠맛 베이스) 비율을 먼저 계량해 준비합니다.",
            f"{note_prefix} 2: 센 불에서 향을 낸 뒤 재료가 눅눅해지지 않게 볶거나 끓여 식감을 살립니다.",
        ]
        steps = [
            "아래 '출처 원문 보기'에서 정확한 재료 계량과 단계별 조리법을 확인합니다.",
            "필요한 재료는 위 체크박스로 체크하면서 장보기·조리 리스트로 활용하세요.",
        ]
    elif file_stem == "korea_pubs":
        summary = (
            f"'{title}' 주점·안주 큐레이션입니다. 대표 안주 메뉴와 주종 페어링, 분위기 및 방문 팁을 "
            "중심으로 정리했습니다."
        )
        notes = [
            f"{note_prefix} 1: 시그니처 안주 메뉴와 어울리는 주종(하이볼·사케·전통주·생맥주) 조합을 확인합니다.",
            f"{note_prefix} 2: 웨이팅 시간대와 대표 테이블 메뉴 구성을 원문에서 미리 체크하세요.",
        ]
        steps = [
            "아래 '출처 원문 보기'에서 매장 위치, 대표 안주 가격, 영업시간을 확인합니다.",
            "가보고 싶은 곳은 우측 상단 북마크로 저장해 두고 방문 리스트로 모아보세요.",
        ]
    else:
        summary = (
            f"'{title}' 음식 트렌드 요약입니다. 요즘 주목받는 메뉴 특징과 맛의 포인트, 현지·로컬 반응을 "
            "한눈에 볼 수 있게 정리했습니다."
        )
        notes = [
            f"{note_prefix} 1: 화제가 된 핵심 식재료와 조리 방식(풍미·식감·비주얼 포인트)을 살펴봅니다.",
            f"{note_prefix} 2: 현지 인기 메뉴와 국내 적용·재현 포인트를 비교해 확인합니다.",
        ]
        steps = [
            "아래 '출처 원문 보기'를 열어 상세 메뉴 구성과 현지 후기를 확인합니다.",
            "관심 있는 메뉴는 북마크로 저장해 레시피·맛집 아이디어를 모아보세요.",
        ]

    return {
        "id": f"food_{file_stem}_{TODAY_STR}_{idx + 1}",
        "title": title,
        "subtitle": f"{source} · {cand['dt'].strftime('%m/%d')}",
        "category": cand["cat"],
        "cookTime": "레시피·메뉴" if file_stem == "recipes" else "트렌드 요약",
        "difficulty": "핵심 정리",
        "regionOrTag": cand["tag"],
        "imageUrl": photo_url,
        "summary": summary,
        "ingredients": notes,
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
        unique_top5 = []
        seen = set()
        for cand in collected:
            norm_key = re.sub(r"\W+", "", cand["title"]).lower()
            if not norm_key or norm_key in seen:
                continue
            seen.add(norm_key)
            unique_top5.append(cand)
            if len(unique_top5) == 5:
                break

        final_items = []
        file_stem = filename.replace(".json", "")
        for idx, cand in enumerate(unique_top5):
            final_items.append(build_entry(idx, file_stem, cand, menu_cfg))

        if len(final_items) < 5 and os.path.exists(filename):
            try:
                with open(filename, "r", encoding="utf-8") as f:
                    prev_items = json.load(f).get("items", [])
                for prev in prev_items:
                    if len(final_items) >= 5:
                        break
                    prev_title = prev.get("title", "")
                    if not is_valid_food_title(prev_title):
                        continue
                    prev_norm = re.sub(r"\W+", "", prev_title).lower()
                    if prev_norm and prev_norm not in seen:
                        seen.add(prev_norm)
                        final_items.append(prev)
            except Exception:
                pass

        payload = {
            "updatedAt": f"{TODAY_STR} (월·수·금 15:00 KST 업데이트)",
            "items": final_items[:5],
        }
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f"[OK] {filename}: {len(payload['items'])} items saved")


if __name__ == "__main__":
    run_update()
