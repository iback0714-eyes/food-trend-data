import html
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
NOW_KST = datetime.now(KST)
TODAY_STR = NOW_KST.strftime("%Y-%m-%d")

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) FoodTrendBroBot/2.0"


def http_get_json(url: str, timeout: int = 15):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def translate_to_ko(text: str) -> str:
    """간단한 무료 번역 엔드포인트로 영문 레시피/설명을 한국어로 자연스럽게 변환."""
    clean = " ".join((text or "").split()).strip()
    if not clean:
        return ""
    # 이미 한글 비율이 높으면 그대로 반환
    if len(re.findall(r"[가-힣]", clean)) >= 3:
        return clean
    try:
        q = urllib.parse.quote(clean[:1200])
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=ko&dt=t&q={q}"
        data = http_get_json(url, timeout=10)
        translated = "".join(seg[0] for seg in data[0] if seg and seg[0])
        return translated.strip() or clean
    except Exception:
        return clean


def fetch_real_recipes(limit: int = 6) -> list:
    """TheMealDB에서 실제 음식 사진 + 정확한 재료 계량 + 단계별 조리법을 가진 레시피 수집."""
    results = []
    seen_ids = set()
    # 인기 카테고리/키워드 순회로 매번 다채로운 실제 요리 레시피 확보
    seeds = ["chicken", "beef", "pork", "pasta", "seafood", "noodle", "rice", "stew"]
    day_offset = NOW_KST.toordinal() % len(seeds)
    ordered_seeds = seeds[day_offset:] + seeds[:day_offset]

    for kw in ordered_seeds:
        if len(results) >= limit:
            break
        try:
            url = f"https://www.themealdb.com/api/json/v1/1/search.php?s={urllib.parse.quote(kw)}"
            data = http_get_json(url)
            meals = data.get("meals") or []
            for meal in meals:
                if len(results) >= limit:
                    break
                mid = meal.get("idMeal")
                if not mid or mid in seen_ids:
                    continue
                seen_ids.add(mid)

                raw_title = (meal.get("strMeal") or "").strip()
                area = (meal.get("strArea") or "글로벌").strip()
                cat = (meal.get("strCategory") or "메인요리").strip()
                thumb = (meal.get("strMealThumb") or "").strip()
                instructions_raw = (meal.get("strInstructions") or "").strip()
                source_link = (meal.get("strSource") or meal.get("strYoutube") or f"https://www.themealdb.com/meal/{mid}").strip()

                ingredients = []
                for idx in range(1, 21):
                    ing = (meal.get(f"strIngredient{idx}") or "").strip()
                    meas = (meal.get(f"strMeasure{idx}") or "").strip()
                    if ing:
                        line = f"{ing} ({meas})" if meas else ing
                        ingredients.append(translate_to_ko(line))

                raw_steps = [
                    s.strip()
                    for s in re.split(r"\r?\n+", instructions_raw)
                    if len(s.strip()) > 8 and not s.strip().lower().startswith("step ")
                ]
                steps = [translate_to_ko(s) for s in raw_steps[:8]]
                if not steps and instructions_raw:
                    steps = [translate_to_ko(instructions_raw[:800])]

                ko_title = translate_to_ko(raw_title)
                ko_area = translate_to_ko(area)
                ko_cat = translate_to_ko(cat)

                results.append(
                    {
                        "id": f"recipe_{mid}",
                        "title": ko_title,
                        "subtitle": f"{ko_area} 스타일 · {ko_cat} (재료 {len(ingredients)}가지)",
                        "category": ko_cat,
                        "cookTime": f"재료 {len(ingredients)}개",
                        "difficulty": f"{len(steps)}단계 조리",
                        "regionOrTag": f"{ko_area} 레시피",
                        "imageUrl": thumb,
                        "summary": f"{ko_area}식 '{ko_title}' 실전 레시피입니다. 아래 재료 계량표를 체크하며 단계별로 바로 조리할 수 있습니다.",
                        "ingredients": ingredients,
                        "steps": steps,
                        "sourceUrl": source_link,
                    }
                )
        except Exception as exc:
            print(f"[WARN] MealDB fetch failed ({kw}): {exc}")

    return results


def extract_reddit_image(post_data: dict) -> str:
    """Reddit 게시물에서 실제 음식/술집 고화질 사진 추출."""
    # 1. preview 이미지
    preview = post_data.get("preview") or {}
    images = preview.get("images") or []
    if images:
        resolutions = images[0].get("resolutions") or []
        if resolutions:
            best = resolutions[-1].get("url", "")
            if best:
                return html.unescape(best)
        src = (images[0].get("source") or {}).get("url", "")
        if src:
            return html.unescape(src)

    # 2. 갤러리 이미지
    media_meta = post_data.get("media_metadata") or {}
    for _, meta in media_meta.items():
        s = meta.get("s") or {}
        u = s.get("u") or s.get("gif") or ""
        if u:
            return html.unescape(u)

    # 3. 직접 이미지 링크
    url_overridden = (post_data.get("url_overridden_by_dest") or "").strip()
    if any(url_overridden.lower().endswith(ext) for ext in [".jpg", ".jpeg", ".png", ".webp"]):
        return url_overridden

    return ""


def fetch_reddit_food_posts(subreddits: list, file_stem: str, default_cat: str, region_tag: str, limit: int = 6) -> list:
    """실제 음식 사진과 본문 설명/레시피가 포함된 커뮤니티 게시물 수집."""
    collected = []
    seen = set()

    for sub in subreddits:
        if len(collected) >= limit:
            break
        try:
            url = f"https://www.reddit.com/r/{sub}/hot.json?limit=25"
            data = http_get_json(url)
            children = ((data.get("data") or {}).get("children") or [])
            for ch in children:
                if len(collected) >= limit:
                    break
                p = ch.get("data") or {}
                if p.get("stickied") or p.get("over_18"):
                    continue
                pid = p.get("id")
                if not pid or pid in seen:
                    continue

                img_url = extract_reddit_image(p)
                # 사진 없는 텍스트 잡담 글은 제외하여 실제 음식 비주얼 위주로 구성
                if not img_url:
                    continue

                raw_title = (p.get("title") or "").strip()
                selftext = (p.get("selftext") or "").strip()
                permalink = f"https://www.reddit.com{p.get('permalink', '')}"
                score = p.get("score", 0)
                flair = (p.get("link_flair_text") or default_cat).strip()

                seen.add(pid)
                ko_title = translate_to_ko(raw_title)
                ko_flair = translate_to_ko(flair) or default_cat

                # 본문에 유저가 적은 레시피나 가게/메뉴 설명이 있으면 그대로 파싱
                if selftext:
                    ko_body = translate_to_ko(selftext[:900])
                    body_lines = [line.strip() for line in ko_body.splitlines() if line.strip()]
                    summary = body_lines[0] if body_lines else ko_title
                    notes = body_lines[1:5] if len(body_lines) > 1 else [f"커뮤니티 추천 메뉴: {ko_title}"]
                else:
                    summary = f"현재 r/{sub}에서 추천 {score}개를 받은 화제의 메뉴 '{ko_title}'입니다."
                    notes = [
                        f"메뉴명: {ko_title}",
                        f"카테고리/태그: {ko_flair} · 추천수 {score}",
                    ]

                steps = [
                    "원문 게시물에서 작성자의 상세 후기, 식당/레시피 댓글을 확인할 수 있습니다.",
                    "마음에 드는 메뉴는 우측 상단 북마크로 저장해 두고 모아보세요.",
                ]

                collected.append(
                    {
                        "id": f"{file_stem}_{pid}",
                        "title": ko_title,
                        "subtitle": f"r/{sub} · 추천 {score} · {ko_flair}",
                        "category": ko_flair[:16],
                        "cookTime": f"추천 {score}",
                        "difficulty": "실사 피드",
                        "regionOrTag": region_tag,
                        "imageUrl": img_url,
                        "summary": summary,
                        "ingredients": notes,
                        "steps": steps,
                        "sourceUrl": permalink,
                    }
                )
        except Exception as exc:
            print(f"[WARN] Reddit fetch failed (r/{sub}): {exc}")

    return collected


def save_json(filename: str, items: list):
    payload = {
        "updatedAt": f"{TODAY_STR} (월·수·금 15:00 KST 업데이트)",
        "items": items,
    }
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[OK] {filename}: {len(items)} items saved")


def run_update():
    # 1. 핫레시피: 실제 음식 사진 + 계량 재료 + 조리 단계 포함
    recipes = fetch_real_recipes(limit=6)
    if recipes:
        save_json("recipes.json", recipes)

    # 2. 한국 음식 트렌드: 실제 한식/K-푸드 사진 & 유저 레시피/후기
    korea_items = fetch_reddit_food_posts(
        subreddits=["KoreanFood", "kfood"],
        file_stem="korea",
        default_cat="한식·K-푸드",
        region_tag="한국 음식 트렌드",
        limit=6,
    )
    if korea_items:
        save_json("korea_trends.json", korea_items)

    # 3. 일본 음식 트렌드: 실제 일식·로컬 맛집·디저트 사진 & 후기
    japan_items = fetch_reddit_food_posts(
        subreddits=["JapaneseFood", "ramen", "sushi"],
        file_stem="japan",
        default_cat="일식·로컬미식",
        region_tag="일본 음식 트렌드",
        limit=6,
    )
    if japan_items:
        save_json("japan_trends.json", japan_items)

    # 4. 중국 음식 트렌드: 사천·광동·딤섬·면요리 실제 사진 & 레시피/후기
    china_items = fetch_reddit_food_posts(
        subreddits=["chinesefood", "SichuanFood", "dimsum"],
        file_stem="china",
        default_cat="중식·사천·광동",
        region_tag="중국 음식 트렌드",
        limit=6,
    )
    if china_items:
        save_json("china_trends.json", china_items)

    # 5. 국내 핫플 술집 & 안주 페어링: 주점·이자카야·포차 안주·술 페어링 실사
    pub_items = fetch_reddit_food_posts(
        subreddits=["drunkencookery", "cocktails", "Izakaya"],
        file_stem="pubs",
        default_cat="안주·주점페어링",
        region_tag="핫플 술집·안주",
        limit=6,
    )
    if pub_items:
        save_json("korea_pubs.json", pub_items)


if __name__ == "__main__":
    run_update()
