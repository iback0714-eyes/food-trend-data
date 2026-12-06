import html
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

KST = timezone(timedelta(hours=9))
NOW_KST = datetime.now(KST)
TODAY_STR = NOW_KST.strftime("%Y-%m-%d")

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"


def http_get_json(url: str, timeout: int = 15):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def translate_to_ko(text: str) -> str:
    clean = " ".join((text or "").split()).strip()
    if not clean:
        return ""
    if len(re.findall(r"[가-힣]", clean)) >= 3:
        return clean
    try:
        q = urllib.parse.quote(clean[:1000])
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=ko&dt=t&q={q}"
        data = http_get_json(url, timeout=10)
        translated = "".join(seg[0] for seg in data[0] if seg and seg[0])
        return translated.strip() or clean
    except Exception:
        return clean


def fetch_mealdb_detail(meal_id: str, region_tag: str, prefix: str) -> Optional[Dict]:
    try:
        url = f"https://www.themealdb.com/api/json/v1/1/lookup.php?i={meal_id}"
        data = http_get_json(url)
        meals = data.get("meals") or []
        if not meals:
            return None
        meal = meals[0]

        raw_title = (meal.get("strMeal") or "").strip()
        area = (meal.get("strArea") or "글로벌").strip()
        cat = (meal.get("strCategory") or "메인요리").strip()
        thumb = (meal.get("strMealThumb") or "").strip()
        instructions_raw = (meal.get("strInstructions") or "").strip()
        source_link = (
            meal.get("strSource")
            or meal.get("strYoutube")
            or f"https://www.themealdb.com/meal/{meal_id}"
        ).strip()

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
            if len(s.strip()) > 8 and not re.match(r"^step\s*\d+$", s.strip(), re.I)
        ]
        steps = [translate_to_ko(s) for s in raw_steps[:8]]
        if not steps and instructions_raw:
            steps = [translate_to_ko(instructions_raw[:800])]

        ko_title = translate_to_ko(raw_title)
        ko_area = translate_to_ko(area)
        ko_cat = translate_to_ko(cat)

        return {
            "id": f"{prefix}_{meal_id}",
            "title": ko_title,
            "subtitle": f"{ko_area} 대표 레시피 · 재료 {len(ingredients)}가지",
            "category": ko_cat,
            "cookTime": f"재료 {len(ingredients)}개",
            "difficulty": f"{len(steps)}단계 조리",
            "regionOrTag": region_tag,
            "imageUrl": thumb,
            "summary": f"{ko_area}식 '{ko_title}' 실전 레시피입니다. 재료 계량을 체크하고 단계별로 조리해 보세요.",
            "ingredients": ingredients,
            "steps": steps,
            "sourceUrl": source_link,
        }
    except Exception as exc:
        print(f"[WARN] MealDB lookup failed ({meal_id}): {exc}")
        return None


def fetch_area_recipes(area_name: str, region_tag: str, prefix: str, limit: int = 5) -> List[Dict]:
    items = []
    try:
        url = f"https://www.themealdb.com/api/json/v1/1/filter.php?a={urllib.parse.quote(area_name)}"
        data = http_get_json(url)
        meals = data.get("meals") or []
        if not meals:
            return []

        offset = NOW_KST.toordinal() % len(meals)
        rotated = meals[offset:] + meals[:offset]
        for m in rotated:
            if len(items) >= limit:
                break
            mid = m.get("idMeal")
            if not mid:
                continue
            detail = fetch_mealdb_detail(mid, region_tag, prefix)
            if detail:
                items.append(detail)
    except Exception as exc:
        print(f"[WARN] Area recipe failed ({area_name}): {exc}")
    return items


def fetch_global_hot_recipes(limit: int = 6) -> List[Dict]:
    areas = [
        ("Korean", "한국 핫레시피"),
        ("Japanese", "일본 핫레시피"),
        ("Chinese", "중국 핫레시피"),
        ("Italian", "이탈리아 핫레시피"),
        ("American", "아메리칸 핫레시피"),
        ("Thai", "태국 핫레시피"),
    ]
    results = []
    for area, tag in areas:
        if len(results) >= limit:
            break
        picked = fetch_area_recipes(area, tag, f"hot_{area.lower()}", limit=1)
        results.extend(picked)
    return results[:limit]


def extract_reddit_image(post_data: Dict) -> str:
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

    media_meta = post_data.get("media_metadata") or {}
    for _, meta in media_meta.items():
        s = meta.get("s") or {}
        u = s.get("u") or s.get("gif") or ""
        if u:
            return html.unescape(u)

    dest = (post_data.get("url_overridden_by_dest") or "").strip()
    if any(dest.lower().endswith(ext) for ext in [".jpg", ".jpeg", ".png", ".webp"]):
        return dest
    return ""


def fetch_reddit_hot_spots(subreddits: List[str], prefix: str, default_cat: str, region_tag: str, limit: int = 4) -> List[Dict]:
    collected = []
    seen = set()

    for sub in subreddits:
        if len(collected) >= limit:
