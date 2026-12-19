"""food-trend-data 피드 검증 스크립트

사용법 (저장소 최상단에서):
    python scripts/validate_feeds.py            # 형식·스키마·id 중복 검사
    python scripts/validate_feeds.py --base HEAD~1   # + 이전 커밋보다 항목이 줄었는지(삭제 금지 규칙) 검사

문제가 하나라도 있으면 종료 코드 1로 끝난다. 피클이 푸시 전에 실행해도 되고,
GitHub Actions(.github/workflows/validate_feeds.yml)가 푸시마다 자동 실행한다.
"""
import json
import re
import subprocess
import sys

FILES = [
    "recipes.json",
    "korea_trends.json",
    "japan_trends.json",
    "korea_pubs.json",
    "china_trends.json",
]
STRING_FIELDS = [
    "id", "title", "subtitle", "category", "cookTime", "difficulty",
    "regionOrTag", "imageUrl", "summary", "sourceUrl",
]
LIST_FIELDS = ["ingredients", "steps"]
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-")


def load(text, name, errors):
    try:
        data = json.loads(text.lstrip("\ufeff"))
    except json.JSONDecodeError as e:
        errors.append(f"{name}: JSON 문법 오류 - {e}")
        return None
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        errors.append(f"{name}: 최상위는 {{'updatedAt': ..., 'items': [...]}} 형태여야 함")
        return None
    return data


def check_file(name, errors, warnings):
    try:
        with open(name, encoding="utf-8") as f:
            data = load(f.read(), name, errors)
    except FileNotFoundError:
        errors.append(f"{name}: 파일 없음")
        return None
    if data is None:
        return None

    if not DATE_RE.match(str(data.get("updatedAt", ""))):
        errors.append(f"{name}: updatedAt은 YYYY-MM-DD 형식이어야 함 (현재: {data.get('updatedAt')!r})")

    seen = set()
    for idx, item in enumerate(data["items"]):
        where = f"{name} items[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{where}: 객체가 아님")
            continue
        for key in STRING_FIELDS:
            if not isinstance(item.get(key), str):
                errors.append(f"{where}: '{key}' 문자열 필드 없음 또는 형식 오류")
        for key in LIST_FIELDS:
            value = item.get(key)
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                errors.append(f"{where}: '{key}'는 문자열 배열이어야 함")
            elif len(value) == 0:
                warnings.append(f"{where}: '{key}' 비어 있음")

        item_id = item.get("id", "")
        if isinstance(item_id, str):
            if not item_id.strip():
                errors.append(f"{where}: id 비어 있음")
            elif item_id in seen:
                errors.append(f"{where}: id 중복 '{item_id}'")
            elif not ID_RE.match(item_id):
                warnings.append(f"{where}: id가 YYYY-MM-DD-로 시작하지 않음 '{item_id}' (앱의 최신/NEW 표시에서 빠짐)")
            seen.add(item_id)

        for key in ("imageUrl", "sourceUrl"):
            url = item.get(key)
            if isinstance(url, str) and url and not url.startswith("https://"):
                errors.append(f"{where}: {key}는 https:// 또는 빈 문자열이어야 함")
    return data


def check_not_shrunk(name, data, base, errors):
    try:
        old_text = subprocess.run(
            ["git", "show", f"{base}:{name}"],
            capture_output=True, text=True, encoding="utf-8", check=True,
        ).stdout
    except subprocess.CalledProcessError:
        return  # 이전 커밋에 파일이 없으면 비교 생략
    old = load(old_text, f"{name}@{base}", [])
    if old is None:
        return
    new_ids = {i.get("id") for i in data["items"] if isinstance(i, dict)}
    removed = [i.get("id") for i in old["items"] if isinstance(i, dict) and i.get("id") not in new_ids]
    if removed:
        errors.append(f"{name}: 기존 항목이 삭제됨 (누적 규칙 위반) {removed}")


def main():
    base = None
    if "--base" in sys.argv:
        base = sys.argv[sys.argv.index("--base") + 1]

    errors, warnings = [], []
    for name in FILES:
        data = check_file(name, errors, warnings)
        if data is not None:
            if base:
                check_not_shrunk(name, data, base, errors)
            print(f"OK: {name} ({len(data['items'])} items, updatedAt={data.get('updatedAt')})")

    for w in warnings:
        print(f"경고: {w}")
    for e in errors:
        print(f"오류: {e}")
    if errors:
        print(f"\n검증 실패: 오류 {len(errors)}건")
        sys.exit(1)
    print("\n검증 통과")


if __name__ == "__main__":
    main()
