import json
import time
import requests
from pathlib import Path
from urllib.parse import urljoin

# ==========================================
# 設定區
# ==========================================
OUTPUT_FILE = Path("meta_data.json")
ARAM_MAYHEM_INDEX_URL = "https://arammayhem.com/data/v1/index.json"
DDRAGON_VERSIONS_URL = "https://ddragon.leagueoflegends.com/api/versions.json"
CDRAGON_AUGMENTS_URL = "https://raw.communitydragon.org/latest/cdragon/arena/zh_tw.json"

HEADERS = {
    "User-Agent": "LoL-Hextech-Overlay-Updater/1.0 (Data: arammayhem.com)"
}


# ==========================================
# 工具函式：安全提取多語系字串與數值
# ==========================================
def extract_text(val, prefer_lang: str = "zh", default: str = "") -> str:
    """若欄位是多語系 dict，優先取出繁中或英文；若已是字串則直接回傳"""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, dict):
        # 依優先順序尋找語系鍵值
        if prefer_lang == "zh":
            keys = ("zh-tw", "zh_tw", "zh-TW", "zh_TW", "zh", "tw", "en", "en-us", "en_US")
        else:
            keys = ("en", "en-us", "en_US", "zh-tw", "zh_tw", "zh-TW")

        lower_map = {k.lower(): v for k, v in val.items() if isinstance(v, str) and v.strip()}
        for k in keys:
            if k.lower() in lower_map:
                return lower_map[k.lower()].strip()
        # 若都不符合，回傳第一個非空字串
        for v in val.values():
            if isinstance(v, str) and v.strip():
                return v.strip()
    return str(val).strip() if val is not None else default


def safe_float(val, default: float = 0.0) -> float:
    """安全轉換百分比或浮點數"""
    if val is None:
        return default
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        try:
            return float(val.replace("%", "").strip())
        except ValueError:
            return default
    return default


# ==========================================
# 1. Riot Data Dragon & CommunityDragon (繁中對照表)
# ==========================================
def fetch_latest_patch() -> str:
    resp = requests.get(DDRAGON_VERSIONS_URL, timeout=10)
    resp.raise_for_status()
    return resp.json()[0]


def fetch_ddragon_zh_tw(patch: str) -> tuple[dict, dict]:
    champ_url = f"https://ddragon.leagueoflegends.com/cdn/{patch}/data/zh_TW/champion.json"
    item_url = f"https://ddragon.leagueoflegends.com/cdn/{patch}/data/zh_TW/item.json"

    champs_raw = requests.get(champ_url, timeout=10).json()["data"]
    items_raw = requests.get(item_url, timeout=10).json()["data"]

    champions = {}
    for key, val in champs_raw.items():
        champions[key] = val["name"]
        champions[val["name"]] = val["name"]

    items = {k: v["name"] for k, v in items_raw.items()}
    return champions, items


def fetch_cdragon_augments_zh_tw() -> dict:
    resp = requests.get(CDRAGON_AUGMENTS_URL, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    rarity_map = {0: "銀階", 1: "金階", 2: "稜鏡"}
    aug_by_key = {}

    for aug in data.get("augments", []):
        info = {
            "id": str(aug.get("id", "")),
            "name": aug.get("name", "未知增幅"),
            "rarity": rarity_map.get(aug.get("rarity", 0), "未知"),
        }
        if info["id"]:
            aug_by_key[info["id"]] = info
        if aug.get("apiName"):
            aug_by_key[aug["apiName"].lower()] = info

    return aug_by_key


# ==========================================
# 2. 解析 arammayhem.com 開放資料索引
# ==========================================
def extract_latest_urls(index_data: dict) -> dict:
    urls = {}
    latest = index_data.get("latest", index_data)

    def find_json_url(obj, keyword: str) -> str | None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if keyword in k.lower():
                    if isinstance(v, str) and v.endswith(".json"):
                        return urljoin(ARAM_MAYHEM_INDEX_URL, v)
                    if isinstance(v, dict) and isinstance(v.get("json"), str):
                        return urljoin(ARAM_MAYHEM_INDEX_URL, v["json"])
                res = find_json_url(v, keyword)
                if res:
                    return res
        elif isinstance(obj, list):
            for item in obj:
                res = find_json_url(item, keyword)
                if res:
                    return res
        return None

    for key in ["champions", "augments", "combos", "items"]:
        found = find_json_url(latest, key)
        if found:
            urls[key] = found
    return urls


def fetch_json_safe(url: str | None) -> list | dict:
    if not url:
        return []
    resp = requests.get(url, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, dict):
        for k in ("data", "items", "augments", "champions", "combos", "rows"):
            if k in data and isinstance(data[k], list):
                return data[k]
    return data


def rank_to_tier(pick_rate: float, rank: int | None = None) -> str:
    if rank is not None and rank > 0:
        if rank <= 10:
            return "S+"
        elif rank <= 25:
            return "S"
        elif rank <= 50:
            return "A"
        elif rank <= 80:
            return "B"
        return "C"

    if pick_rate >= 12.0:
        return "S+"
    elif pick_rate >= 8.0:
        return "S"
    elif pick_rate >= 4.0:
        return "A"
    elif pick_rate >= 1.5:
        return "B"
    return "C"


# ==========================================
# 3. 主流程：下載、繁中化並輸出 meta_data.json
# ==========================================
def main():
    print("1. 取得 Riot 最新版本與繁中對照表...")
    patch = fetch_latest_patch()
    champs_zh, items_zh = fetch_ddragon_zh_tw(patch)
    augments_zh = fetch_cdragon_augments_zh_tw()

    print("2. 讀取 arammayhem.com 開放資料索引...")
    index_resp = requests.get(ARAM_MAYHEM_INDEX_URL, headers=HEADERS, timeout=15)
    index_resp.raise_for_status()
    index_data = index_resp.json()
    urls = extract_latest_urls(index_data)
    print(f"   偵測到的資料網址：{urls}")

    raw_augments = fetch_json_safe(urls.get("augments"))
    raw_combos = fetch_json_safe(urls.get("combos"))
    raw_items = fetch_json_safe(urls.get("items"))

    # 整理全域熱門增幅清單
    global_augments = []
    if isinstance(raw_augments, list):
        for aug in raw_augments:
            if not isinstance(aug, dict):
                continue
            aug_id = str(aug.get("id") or aug.get("augmentId") or "")
            raw_name_field = aug.get("name") or aug.get("augment")

            zh_name = extract_text(raw_name_field, prefer_lang="zh")
            en_name = extract_text(raw_name_field, prefer_lang="en")

            pr = safe_float(aug.get("pickRate") or aug.get("pick_rate"))
            # 若原始選取率是小數（如 0.142），轉為百分比（14.2）
            if 0 < pr <= 1.0:
                pr *= 100.0

            rank_raw = aug.get("pickRateRank") or aug.get("pick_rate_rank")
            rank = int(rank_raw) if isinstance(rank_raw, (int, float)) else None

            zh_info = augments_zh.get(aug_id) or augments_zh.get(en_name.lower())
            display_name = (zh_info["name"] if zh_info else zh_name) or f"Augment #{aug_id}"

            global_augments.append({
                "name": display_name,
                "tier": rank_to_tier(pr, rank),
                "win_rate": f"熱門第 {rank} 名" if rank else "未公開",
                "pick_rate": f"{round(pr, 1)}%",
                "recommended_build": ["依對局陣容調整核心裝"]
            })

    global_augments.sort(key=lambda x: safe_float(x["pick_rate"]), reverse=True)

    # 整理熱門裝備清單
    top_items = []
    if isinstance(raw_items, list):
        for it in raw_items[:5]:
            if isinstance(it, dict):
                it_id = str(it.get("id") or it.get("itemId") or "")
                it_name = items_zh.get(it_id) or extract_text(it.get("name"), prefer_lang="zh") or it_id
                if it_name:
                    top_items.append(it_name)

    # 整理各英雄的特殊套路 (Combos)
    combos_by_champ = {}
    if isinstance(raw_combos, list):
        for cb in raw_combos:
            if not isinstance(cb, dict):
                continue
            champ_key = extract_text(
                cb.get("champion") or cb.get("championId") or cb.get("championName"),
                prefer_lang="en"
            )
            title = extract_text(cb.get("name") or cb.get("title"), prefer_lang="zh", default="推薦套路")
            desc = extract_text(cb.get("description") or cb.get("summary"), prefer_lang="zh")
            aug_list = [extract_text(a, prefer_lang="zh") for a in (cb.get("augments") or [])]

            combo_text = f"【{title}】"
            if aug_list:
                combo_text += " + ".join(aug_list)
            if desc:
                combo_text += f"：{desc}"

            if champ_key:
                combos_by_champ.setdefault(champ_key, []).append(combo_text)

    # 組合最終 JSON
    final_output = {
        "patch": extract_text(index_data.get("latestPatch"), default=patch) or patch,
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "attribution": "Data: arammayhem.com (CC BY 4.0)",
        "champions": {}
    }

    for champ_key, champ_zh in champs_zh.items():
        if not champ_key.isascii():
            continue
        final_output["champions"][champ_key] = {
            "name_zh": champ_zh,
            "augments": global_augments[:6],
            "default_build": top_items if top_items else ["依對局陣容出裝"],
            "special_combos": combos_by_champ.get(champ_key, ["暫無特殊套路紀錄（Data: arammayhem.com）"])
        }

    OUTPUT_FILE.write_text(
        json.dumps(final_output, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    print(f"✅ 完成！已寫入 {len(final_output['champions'])} 位英雄資料至 {OUTPUT_FILE.resolve()}")


if __name__ == "__main__":
    main()
