import html
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

KST = timezone(timedelta(hours=9))
NOW_KST = datetime.now(KST)
TODAY_STR = NOW_KST.strftime("%Y-%m-%d")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
)


def fetch_json(url: str, timeout: int = 15) -> Optional[Dict[str, Any]]:
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json, text/plain, */*",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else None
    except Exception as exc:
        print(f"[WARN] JSON fetch failed ({url}): {exc}")
        return None


def to_korean(text: str) -> str:
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return ""
    if len(re.findall(r"[가-힣]", cleaned)) >= 3:
        return cleaned
    try:
        encoded = urllib.parse.quote(cleaned[:1000])
        url = (
            "https://translate.googleapis.com/translate_a/single"
            f"?client=gtx&sl=auto&tl=ko&dt=t&q={encoded}"
        )
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        if isinstance(data, list) and data and isinstance(data[0], list):
            parts = [seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0]]
            translated = "".join(parts).strip()
            if translated:
                return translated
    except Exception:
        pass
    return cleaned


def get_meal_detail(meal_id: str, region_tag: str, id_prefix: str) -> Optional[Dict[str, Any]]:
    data = fetch_json(f"https://www.themealdb.com/api/json/v1/1/lookup.php?i={meal_id}")
    if not data:
        return None
    meals = data.get("meals")
    if not isinstance(meals, list) or not meals:
        return None
    meal = meals[0]
    if not isinstance(meal, dict):
        return None

    raw_title = str(meal.get("strMeal") or "").strip()
    raw_area = str(meal.get("strArea") or "글로벌").strip()
    raw_cat = str(meal.get("strCategory") or "메인요리").strip()
    thumb_url = str(meal.get("strMealThumb") or "").strip()
    instructions_raw = str(meal.get("strInstructions") or "").strip()
    source_url = str(
        meal.get("strSource")
        or meal.get("strYoutube")
        or f"https://www.themealdb.com/meal/{meal_id}"
    ).strip()

    ingredients: List[str] = []
    for idx in range(1, 21):
        ing = str(meal.get(f"strIngredient{idx}") or "").strip()
        meas = str(meal.get(f"strMeasure{idx}") or "").strip()
        if ing:
            line = f"{ing} ({meas})" if meas else ing
            ingredients.append(to_korean(line))

    raw_steps = [
        line.strip()
        for line in re.split(r"\r?\n+", instructions_raw)
        if len(line.strip()) > 6 and not re.match(r"^step\s*\d+$", line.strip(), re.I)
    ]
    steps = [to_korean(step) for step in raw_steps[:8]]
    if not steps and instructions_raw:
        steps = [to_korean(instructions_raw[:800])]

    ko_title = to_korean(raw_title) or "추천 요리 레시피"
    ko_area = to_korean(raw_area) or "글로벌"
    ko_cat = to_korean(raw_cat) or "메인요리"

    return {
        "id": f"{id_prefix}_{meal_id}",
        "title": ko_title,
        "subtitle": f"{ko_area} 레시피 · 재료 {len(ingredients)}가지",
        "category": ko_cat,
        "cookTime": f"재료 {len(ingredients)}개",
        "difficulty": f"{len(steps)}단계 조리",
        "regionOrTag": region_tag,
        "imageUrl": thumb_url,
        "summary": f"{ko_area} 스타일 '{ko_title}' 레시피입니다. 재료를 체크하고 순서대로 조리해 보세요.",
        "ingredients": ingredients,
        "steps": steps,
        "sourceUrl": source_url,
    }


def get_area_meals(area_name: str, region_tag: str, id_prefix: str, limit: int = 4) -> List[Dict[str, Any]]:
    data = fetch_json(
        f"https://www.themealdb.com/api/json/v1/1/filter.php?a={urllib.parse.quote(area_name)}"
    )
    if not data:
        return []
    meals = data.get("meals")
    if not isinstance(meals, list) or not meals:
        return []

    offset = NOW_KST.toordinal() % len(meals)
    ordered = meals[offset:] + meals[:offset]
    results: List[Dict[str, Any]] = []

    for entry in ordered:
        if len(results) >= limit:
            break
        if not isinstance(entry, dict):
            continue
        meal_id = str(entry.get("idMeal") or "").strip()
        if not meal_id:
            continue
        detail = get_meal_detail(meal_id, region_tag, id_prefix)
        if detail:
            results.append(detail)

    return results


def get_hot_recipes(limit: int = 6) -> List[Dict[str, Any]]:
    area_targets = [
        ("Korean", "한국 핫레시피"),
        ("Japanese", "일본 핫레시피"),
        ("Chinese", "중국 핫레시피"),
        ("Italian", "이탈리아 핫레시피"),
        ("American", "아메리칸 핫레시피"),
        ("Thai", "태국 핫레시피"),
    ]
    items: List[Dict[str, Any]] = []
    for area, tag in area_targets:
        if len(items) >= limit:
            break
        picked = get_area_meals(area, tag, f"hot_{area.lower()}", limit=1)
        items.extend(picked)
    return items[:limit]


def extract_post_image(post: Dict[str, Any]) -> str:
    preview = post.get("preview")
    if isinstance(preview, dict):
        images = preview.get("images")
        if isinstance(images, list) and images and isinstance(images[0], dict):
            resolutions = images[0].get("resolutions")
            if isinstance(resolutions, list) and resolutions:
                last_res = resolutions[-1]
                if isinstance(last_res, dict) and last_res.get("url"):
                    return html.unescape(str(last_res.get("url")))
            source_obj = images[0].get("source")
            if isinstance(source_obj, dict) and source_obj.get("url"):
                return html.unescape(str(source_obj.get("url")))

    media_meta = post.get("media_metadata")
    if isinstance(media_meta, dict):
        for _, meta in media_meta.items():
            if isinstance(meta, dict):
                s_obj = meta.get("s")
                if isinstance(s_obj, dict):
                    u_val = s_obj.get("u") or s_obj.get("gif")
                    if u_val:
                        return html.unescape(str(u_val))

    dest_url = str(post.get("url_overridden_by_dest") or "").strip()
    if any(dest_url.lower().endswith(ext) for ext in [".jpg", ".jpeg", ".png", ".webp"]):
        return dest_url
    return ""


def get_reddit_items(
    subreddits: List[str],
    id_prefix: str,
    default_category: str,
    region_tag: str,
    limit: int = 3,
) -> List[Dict[str, Any]]:
    collected: List[Dict[str, Any]] = []
    seen_ids = set()

    for sub in subreddits:
        if len(collected) >= limit:
            break
        data = fetch_json(f"https://www.reddit.com/r/{sub}/hot.json?limit=25")
        if not data:
            continue
        data_obj = data.get("data")
        if not isinstance(data_obj, dict):
            continue
        children = data_obj.get("children")
        if not isinstance(children, list):
            continue

        for child in children:
            if len(collected) >= limit:
                break
            if not isinstance(child, dict):
                continue
            post = child.get("data")
            if not isinstance(post, dict):
                continue
            if post.get("stickied") or post.get("over_18"):
                continue

            post_id = str(post.get("id") or "").strip()
            if not post_id or post_id in seen_ids:
                continue

            image_url = extract_post_image(post)
            if not image_url:
                continue

            raw_title = str(post.get("title") or "").strip()
            selftext = str(post.get("selftext") or "").strip()
            permalink = f"https://www.reddit.com{post.get('permalink', '')}"
            score = post.get("score", 0)
            raw_flair = str(post.get("link_flair_text") or default_category).strip()

            seen_ids.add(post_id)
            ko_title = to_korean(raw_title) or "인기 메뉴 피드"
            ko_cat = (to_korean(raw_flair) or default_category)[:16]

            if selftext:
                ko_body = to_korean(selftext[:900])
                lines = [ln.strip() for ln in ko_body.splitlines() if ln.strip()]
                summary_text = lines[0] if lines else ko_title
                ingredient_notes = lines[1:5] if len(lines) > 1 else [f"추천 메뉴: {ko_title}"]
            else:
                summary_text = f"r/{sub} 커뮤니티에서 주목받은 '{ko_title}' 메뉴입니다."
                ingredient_notes = [
                    f"대표 메뉴: {ko_title}",
                    f"분류: {ko_cat} · 추천 {score}",
                ]

            collected.append(
                {
                    "id": f"{id_prefix}_{post_id}",
                    "title": ko_title,
                    "subtitle": f"r/{sub} · 추천 {score}",
                    "category": ko_cat,
                    "cookTime": f"추천 {score}",
                    "difficulty": "실사 트렌드",
                    "regionOrTag": region_tag,
                    "imageUrl": image_url,
                    "summary": summary_text,
                    "ingredients": ingredient_notes,
                    "steps": [
                        "출처 원문에서 상세 레시피 및 커뮤니티 후기를 확인하세요.",
                        "관심 항목은 북마크로 저장해 따로 모아볼 수 있습니다.",
                    ],
                    "sourceUrl": permalink,
                }
            )

    return collected


def get_pub_items() -> List[Dict[str, Any]]:
    pub_list: List[Dict[str, Any]] = []
    drink_keywords = ["highball", "mojito", "margarita", "whiskey"]

    for kw in drink_keywords:
        if len(pub_list) >= 3:
            break
        data = fetch_json(f"https://www.thecocktaildb.com/api/json/v1/1/search.php?s={kw}")
        if not data:
            continue
        drinks = data.get("drinks")
        if not isinstance(drinks, list) or not drinks:
            continue
        drink = drinks[NOW_KST.toordinal() % len(drinks)]
        if not isinstance(drink, dict):
            continue

        drink_id = str(drink.get("idDrink") or "").strip()
        drink_name = to_korean(str(drink.get("strDrink") or "")) or "시그니처 드링크"
        drink_thumb = str(drink.get("strDrinkThumb") or "").strip()
        drink_inst = to_korean(str(drink.get("strInstructions") or ""))

        drink_ings: List[str] = []
        for i in range(1, 10):
            ing_val = str(drink.get(f"strIngredient{i}") or "").strip()
            meas_val = str(drink.get(f"strMeasure{i}") or "").strip()
            if ing_val:
                line = f"{ing_val} ({meas_val})" if meas_val else ing_val
                drink_ings.append(to_korean(line))

        pub_list.append(
            {
                "id": f"pub_drink_{drink_id}",
                "title": f"핫플 바 드링크: {drink_name}",
                "subtitle": f"주점·바 인기 레시피 · 재료 {len(drink_ings)}가지",
                "category": "하이볼·바 드링크",
                "cookTime": "주점 페어링",
                "difficulty": "시그니처",
                "regionOrTag": "전국 핫플 술집·바",
                "imageUrl": drink_thumb,
                "summary": f"주점·바에서 인기 있는 '{drink_name}' 제조 레시피와 안주 페어링 안내입니다.",
                "ingredients": drink_ings,
                "steps": [
                    drink_inst or "얼음을 채운 잔에 재료를 넣고 가볍게 저어 완성합니다.",
                    "구이·튀김·전 등 술안주와 함께 곁들이기 좋습니다.",
                ],
                "sourceUrl": f"https://www.thecocktaildb.com/drink/{drink_id}",
            }
        )

    snacks = get_area_meals("Japanese", "술집·이자카야 안주", "pub_snack", limit=3)
    pub_list.extend(snacks)
    return pub_list


def write_feed_json(filename: str, items: List[Dict[str, Any]]) -> None:
    if not items:
        print(f"[SKIP] {filename}: no items fetched, keeping current file")
        return
    payload = {
        "updatedAt": f"{TODAY_STR} (월·수·금 15:00 KST 업데이트)",
        "items": items,
    }
    with open(filename, "w", encoding="utf-8") as fp:
        json.dump(payload, fp, ensure_ascii=False, indent=2)
    print(f"[OK] {filename}: {len(items)} items written")


def main() -> None:
    recipes = get_hot_recipes(limit=6)
    write_feed_json("recipes.json", recipes)

    korea_items = get_area_meals("Korean", "한식 레시피", "kr_meal", limit=4) + get_reddit_items(
        ["KoreanFood"], "kr_hot", "K-푸드 트렌드", "한국 음식 트렌드", limit=2
    )
    write_feed_json("korea_trends.json", korea_items)

    japan_items = get_area_meals("Japanese", "일식 레시피", "jp_meal", limit=4) + get_reddit_items(
        ["JapaneseFood", "ramen", "sushi"], "jp_hot", "일본 로컬 미식", "일본 음식 트렌드", limit=2
    )
    write_feed_json("japan_trends.json", japan_items)

    china_items = get_area_meals("Chinese", "중식 레시피", "cn_meal", limit=4) + get_reddit_items(
        ["chinesefood", "SichuanFood", "dimsum"], "cn_hot", "중식 트렌드", "중국 음식 트렌드", limit=2
    )
    write_feed_json("china_trends.json", china_items)

    pub_items = get_pub_items() + get_reddit_items(
        ["Izakaya", "drunkencookery"], "pub_hot", "안주·주점 핫플", "핫플 술집·안주", limit=2
    )
    write_feed_json("korea_pubs.json", pub_items)


if __name__ == "__main__":
    main()
