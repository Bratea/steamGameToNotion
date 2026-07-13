"""将 Steam 游戏库同步到 Notion 数据库。

默认行为是按 Steam App ID 新建或更新页面，因此可以安全地重复运行。
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

import requests
from dotenv import load_dotenv
from notion_client import Client

# Windows 中文控制台有时仍使用 GBK；游戏名中的 ™ 等字符不应让同步直接中断。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(errors="replace")


STEAM_RETRY_TIMES = 4
NOTION_RETRY_TIMES = 4
REQUEST_TIMEOUT = 30
REQUEST_DELAY = 1.5
MAX_TAGS = 8
MAX_DEVELOPERS = 3

# 不要随意修改这些字段名；已有同名字段会被继续使用。
FIELDS = {
    "appid": ("Steam App ID", "number"),
    "playtime": ("游玩时长（小时）", "number"),
    "last_played": ("最后游玩", "date"),
    "store_url": ("Steam 商店", "url"),
    "cover_url": ("封面链接", "url"),
    "tags": ("标签", "multi_select"),
    "developers": ("开发商", "rich_text"),
    "release_date": ("发售日期", "date"),
    "metacritic": ("Metacritic", "number"),
    "synced_at": ("同步时间", "date"),
}

# 兼容项目早期提供的 Notion 模板。若这些列存在，脚本会与新版字段同时写入，
# 避免用户看到模板列为空，又不破坏已经创建的新字段。
FIELD_ALIASES = {
    "appid": (),
    "playtime": ("游戏时长", "游玩时长"),
    "last_played": (),
    "store_url": ("商店链接",),
    "cover_url": (),
    "tags": (),
    "developers": (),
    "release_date": ("发行日期",),
    "metacritic": ("媒体评分",),
    "synced_at": (),
}


def configure() -> tuple[Client, str, dict[str, str]]:
    """读取环境变量，并在真正请求前给出可操作的错误信息。"""
    load_dotenv()
    required = ("NOTION_TOKEN", "NOTION_DATABASE_ID", "STEAM_API_KEY", "STEAM_ID")
    values = {key: os.getenv(key, "").strip() for key in required}
    missing = [key for key, value in values.items() if not value]
    if missing:
        raise RuntimeError("缺少配置：" + "、".join(missing) + "。请参考 README.md 创建 .env 文件。")
    return Client(auth=values["NOTION_TOKEN"]), values["NOTION_DATABASE_ID"], values


def request_json(session: requests.Session, url: str) -> dict[str, Any]:
    """带退避重试的 Steam 请求；429 时优先遵从服务器的 Retry-After。"""
    last_error: Exception | None = None
    for attempt in range(1, STEAM_RETRY_TIMES + 1):
        try:
            response = session.get(url, timeout=REQUEST_TIMEOUT)
            if response.ok:
                return response.json()
            wait = float(response.headers.get("Retry-After", REQUEST_DELAY * attempt))
            print(f"Steam 返回 HTTP {response.status_code}，{wait:.1f} 秒后重试（{attempt}/{STEAM_RETRY_TIMES}）")
        except (requests.RequestException, ValueError) as error:
            last_error = error
            wait = REQUEST_DELAY * attempt
            print(f"Steam 请求失败：{error}，{wait:.1f} 秒后重试（{attempt}/{STEAM_RETRY_TIMES}）")
        time.sleep(wait)
    raise RuntimeError(f"Steam 请求多次失败：{last_error or '未知错误'}")


def get_owned_games(session: requests.Session, config: dict[str, str]) -> list[dict[str, Any]]:
    response = request_json(
        session,
        "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
        f"?key={config['STEAM_API_KEY']}&steamid={config['STEAM_ID']}&include_appinfo=1&include_played_free_games=1",
    )
    games = response.get("response", {}).get("games", [])
    return sorted(games, key=lambda game: game.get("playtime_forever", 0), reverse=True)


def clean_url(url: str | None) -> str:
    return url.split("?", 1)[0].strip() if url else ""


def parse_steam_date(value: str | None) -> str | None:
    """把 Steam 的中英文发售日期尽量转换成 Notion 可接受的 YYYY-MM-DD。"""
    if not value:
        return None
    value = value.strip()
    for pattern in ("%Y年%m月%d日", "%Y年%m月", "%Y-%m-%d", "%Y.%m.%d", "%d %b, %Y", "%b %d, %Y", "%B %d, %Y", "%b %Y", "%B %Y"):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            pass
    for token in value.split():
        if len(token) == 4 and token.isdigit():
            return f"{token}-01-01"
    return None


def unique(items: list[str]) -> list[str]:
    """保留 Steam 返回的顺序去重，避免 set 导致每次标签顺序随机。"""
    seen: set[str] = set()
    return [item for item in items if item and not (item in seen or seen.add(item))]


def get_game_details(session: requests.Session, appid: int) -> dict[str, Any]:
    payload = request_json(session, f"https://store.steampowered.com/api/appdetails?appids={appid}&l=schinese")
    data = payload.get(str(appid), {}).get("data") or {}
    tags = unique(
        item.get("description", "").strip()
        for group in ("genres", "categories")
        for item in data.get(group, [])
        if item.get("description", "").strip()
    )[:MAX_TAGS]
    return {
        "name": data.get("name", "").strip(),
        "cover_url": clean_url(data.get("header_image")),
        "store_url": f"https://store.steampowered.com/app/{appid}/",
        "tags": tags,
        "developers": unique(data.get("developers", []))[:MAX_DEVELOPERS],
        "release_date": parse_steam_date(data.get("release_date", {}).get("date")),
        "metacritic": data.get("metacritic", {}).get("score"),
    }


def call_notion(action, description: str):
    """对临时网络故障、限流进行统一重试。"""
    last_error: Exception | None = None
    for attempt in range(1, NOTION_RETRY_TIMES + 1):
        try:
            return action()
        except Exception as error:  # Notion SDK 的异常类型会随版本变化。
            last_error = error
            if attempt == NOTION_RETRY_TIMES:
                break
            wait = REQUEST_DELAY * attempt
            print(f"{description}失败：{error}，{wait:.1f} 秒后重试（{attempt}/{NOTION_RETRY_TIMES}）")
            time.sleep(wait)
    raise RuntimeError(f"{description}失败：{last_error}")


def ensure_database_schema(notion: Client, database_id: str) -> tuple[str, dict[str, list[str]], str | None]:
    """新增缺少的字段，并同时兼容旧数据库与新版 Data Source 数据库。"""
    database = call_notion(lambda: notion.databases.retrieve(database_id=database_id), "读取 Notion 数据库")
    data_source_id: str | None = None
    if "properties" in database:
        # Notion API 2022-06-28 及较早版本的数据库结构。
        schema = database
    elif database.get("data_sources") and hasattr(notion, "data_sources"):
        # Notion API 2025-09-03 起，属性属于 database 下的 data source。
        data_source_id = database["data_sources"][0]["id"]
        schema = call_notion(
            lambda: notion.data_sources.retrieve(data_source_id=data_source_id),
            "读取 Notion 数据源",
        )
    else:
        raise RuntimeError("无法读取 Notion 数据库字段。请更新 notion-client，或确认数据库已共享给 integration。")

    existing = schema["properties"]
    title_names = [name for name, field in existing.items() if field["type"] == "title"]
    if not title_names:
        raise RuntimeError("Notion 数据库没有标题（Title）字段，无法同步。")
    appid_name, appid_type = FIELDS["appid"]
    if appid_name in existing and existing[appid_name]["type"] != appid_type:
        raise RuntimeError(f"Notion 字段“{appid_name}”必须是数字（Number）类型，当前是 {existing[appid_name]['type']}。")
    additions: dict[str, dict[str, Any]] = {}
    field_map: dict[str, list[str]] = {}
    for key, (name, field_type) in FIELDS.items():
        candidates = (name, *FIELD_ALIASES[key])
        valid_names = [candidate for candidate in candidates if existing.get(candidate, {}).get("type") == field_type]
        wrong_names = [candidate for candidate in candidates if candidate in existing and candidate not in valid_names]
        if wrong_names:
            print(f"警告：Notion 字段“{wrong_names[0]}”类型不是 {field_type}，将跳过该字段。")
        if not valid_names:
            additions[name] = {field_type: {}}
            valid_names = [name]
        field_map[key] = valid_names
    if additions:
        if data_source_id:
            call_notion(
                lambda: notion.data_sources.update(data_source_id=data_source_id, properties=additions),
                "创建 Notion 字段",
            )
        else:
            call_notion(
                lambda: notion.databases.update(database_id=database_id, properties=additions),
                "创建 Notion 字段",
            )
        print("已新增字段：" + "、".join(additions))
    return title_names[0], field_map, data_source_id


def find_page(
    notion: Client,
    database_id: str,
    data_source_id: str | None,
    appid: int,
    appid_field: str,
) -> dict[str, Any] | None:
    query = (
        lambda: notion.data_sources.query(
            data_source_id=data_source_id,
            filter={"property": appid_field, "number": {"equals": appid}},
            page_size=1,
        )
        if data_source_id
        else lambda: notion.databases.query(
            database_id=database_id,
            filter={"property": appid_field, "number": {"equals": appid}},
            page_size=1,
        )
    )
    result = call_notion(
        query,
        "查询已有游戏",
    )
    return result["results"][0] if result["results"] else None


def make_properties(
    title_field: str,
    field_map: dict[str, list[str]],
    game: dict[str, Any],
    details: dict[str, Any],
) -> dict[str, Any]:
    appid = game["appid"]
    name = details["name"] or game.get("name") or f"Steam 游戏 {appid}"
    properties: dict[str, Any] = {title_field: {"title": [{"text": {"content": name[:2000]}}]}}
    values = {
        "appid": {"number": appid},
        "playtime": {"number": round(game.get("playtime_forever", 0) / 60, 1)},
        "last_played": {"date": {"start": datetime.fromtimestamp(game["rtime_last_played"], tz=timezone.utc).date().isoformat()}} if game.get("rtime_last_played") else {"date": None},
        "store_url": {"url": details["store_url"]},
        "cover_url": {"url": details["cover_url"] or None},
        "tags": {"multi_select": [{"name": tag[:100]} for tag in details["tags"]]},
        "developers": {"rich_text": [{"text": {"content": ", ".join(details["developers"])[:2000]}}]} if details["developers"] else {"rich_text": []},
        "release_date": {"date": {"start": details["release_date"]}} if details["release_date"] else {"date": None},
        "metacritic": {"number": details["metacritic"]} if isinstance(details["metacritic"], (int, float)) else {"number": None},
        "synced_at": {"date": {"start": datetime.now(timezone.utc).isoformat()}},
    }
    for key, value in values.items():
        for property_name in field_map[key]:
            properties[property_name] = value
    return properties


def sync_game(
    notion: Client,
    database_id: str,
    data_source_id: str | None,
    title_field: str,
    field_map: dict[str, list[str]],
    session: requests.Session,
    game: dict[str, Any],
) -> str:
    appid = game["appid"]
    details = get_game_details(session, appid)
    properties = make_properties(title_field, field_map, game, details)
    existing = find_page(notion, database_id, data_source_id, appid, FIELDS["appid"][0])
    cover = {"cover": {"type": "external", "external": {"url": details["cover_url"]}}} if details["cover_url"] else {}
    if existing:
        call_notion(lambda: notion.pages.update(page_id=existing["id"], properties=properties, **cover), "更新 Notion 页面")
        return "已更新"
    parent = {"data_source_id": data_source_id} if data_source_id else {"database_id": database_id}
    call_notion(lambda: notion.pages.create(parent=parent, properties=properties, **cover), "创建 Notion 页面")
    return "已新增"


def select_games(games: list[dict[str, Any]], select_all: bool) -> list[dict[str, Any]]:
    if select_all:
        return games
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for game in games:
        hours = game.get("playtime_forever", 0) / 60
        groups["100+ 小时" if hours >= 100 else "10–100 小时" if hours >= 10 else "1–10 小时" if hours >= 1 else "少于 1 小时"].append(game)
    print("\n游戏库概览：")
    for group, values in groups.items():
        print(f"  {group}：{len(values)} 款")
    for index, game in enumerate(games, 1):
        print(f"{index:>4}. {game.get('name', '未知游戏')}（{game.get('playtime_forever', 0) / 60:.1f} 小时，App ID {game['appid']}）")
    while True:
        print("\n输入 all 同步全部；或输入序号/范围，例如：1 3 8-12。")
        raw = input("选择：").strip().lower()
        if raw == "all":
            return games
        chosen: set[int] = set()
        try:
            for part in raw.split():
                start, _, end = part.partition("-")
                first = int(start)
                last = int(end) if end else first
                if first < 1 or last < first or last > len(games):
                    raise ValueError
                chosen.update(range(first - 1, last))
            if chosen:
                return [games[index] for index in sorted(chosen)]
        except ValueError:
            pass
        print("输入无效，请重试。")


def main() -> int:
    parser = argparse.ArgumentParser(description="同步 Steam 游戏库到 Notion")
    parser.add_argument("--all", action="store_true", help="不询问，直接同步全部游戏")
    parser.add_argument("--dry-run", action="store_true", help="只列出将同步的游戏，不写入 Notion")
    args = parser.parse_args()
    try:
        notion, database_id, config = configure()
        with requests.Session() as session:
            session.headers.update({"User-Agent": "SteamToNotion/2.0"})
            games = get_owned_games(session, config)
            if not games:
                print("没有读取到游戏。请检查 Steam ID、API Key，以及个人资料/游戏详情是否公开。")
                return 1
            selected = select_games(games, args.all)
            print(f"\n将处理 {len(selected)} 款游戏。")
            if args.dry_run:
                print("以下为预览名单；未向 Notion 写入任何内容：\n")
                for index, game in enumerate(selected, 1):
                    hours = game.get("playtime_forever", 0) / 60
                    print(f"{index:>4}. {game.get('name', '未知游戏')}（{hours:.1f} 小时，App ID {game['appid']}）")
                print("\n预览完成。去掉 --dry-run 后才会真正同步到 Notion。")
                return 0
            title_field, field_map, data_source_id = ensure_database_schema(notion, database_id)
            results = defaultdict(int)
            for index, game in enumerate(selected, 1):
                try:
                    state = sync_game(notion, database_id, data_source_id, title_field, field_map, session, game)
                    results[state] += 1
                    print(f"[{index}/{len(selected)}] {state}：{game.get('name', game['appid'])}")
                except Exception as error:
                    results["失败"] += 1
                    print(f"[{index}/{len(selected)}] 失败：{game.get('name', game['appid'])}（{error}）")
                time.sleep(REQUEST_DELAY)
            print("\n同步完成：" + "，".join(f"{key} {value}" for key, value in results.items()))
            return 0 if not results["失败"] else 2
    except Exception as error:
        print(f"\n无法开始同步：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
