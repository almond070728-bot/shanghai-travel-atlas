"""Shanghai route planning with AMap Web Services. All coordinates here are GCJ-02."""
import json
import re
import time
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from math import ceil
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

SHANGHAI = timezone(timedelta(hours=8))
MODES = {"transit": "公交 / 地铁", "driving": "驾车（避堵）", "walking": "步行"}
STOPS = json.loads((Path(__file__).parent / "data/route_stops.json").read_text(encoding="utf-8"))


class MapError(Exception):
    """Only user-safe diagnostics. Provider URLs contain a private API key."""


def request(key, path, **params):
    url = "https://restapi.amap.com/" + path + "?" + urlencode({**params, "key": key})
    for attempt in range(2):
        try:
            with urlopen(url, timeout=4) as response:
                data = json.load(response)
        except (OSError, HTTPException, ValueError):
            raise MapError("地图服务连接失败，可稍后刷新。") from None
        if not isinstance(data, dict):
            raise MapError("地图服务未返回有效数据。")
        if str(data.get("status")) == "1":
            return data
        code = str(data.get("infocode", ""))
        if code in {"10016", "10019", "10020", "10021"} and attempt == 0:
            time.sleep(1)
            continue
        raise MapError("地图服务未完成查询，请检查服务权限或配额（" +
                       (code if code.isdigit() else "未知状态") + "）。")


def point(row, name_field):
    if not isinstance(row, dict) or not str(row.get("adcode", "")).startswith("31"):
        return None
    if not re.fullmatch(r"\d{1,3}(?:\.\d+)?,\d{1,2}(?:\.\d+)?", str(row.get("location", ""))):
        return None
    name = row.get(name_field)
    if not isinstance(name, str) or not name.strip():
        return None
    lon, lat = map(float, row["location"].split(","))
    return {"name": name, "location": f"{lon:.6f},{lat:.6f}", "adcode": row["adcode"]}


def geocode(key, query):
    data = request(key, "v3/geocode/geo", address=query, city="上海")
    return [p for row in data.get("geocodes") or []
            if isinstance(row, dict) and row.get("level") not in ("省", "市", "区县", "乡镇", "开发区", "未知")
            and (p := point(row, "formatted_address"))]


def locations(key, query, address=False):
    if address or re.search(r"\d+\s*(?:号|弄)", query):
        exact = geocode(key, query)
        if exact or address:
            return exact
    data = request(key, "v5/place/text", keywords=query, region="上海", city_limit="true", page_size=5)
    found = []
    for row in data.get("pois") or []:
        p = point(row, "name")
        if p and not any(p["location"] == other["location"] for other in found):
            addr = row.get("address")
            p["label"] = " · ".join(v for v in [p["name"], row.get("adname"), addr] if isinstance(v, str) and v)
            found.append(p)
    return found or geocode(key, query)


def stop_for(place):
    stop = STOPS.get(place["place_id"])
    if stop and stop["name"] == place["name"]:
        return stop
    return {"kind": "地点名称", "query": place["name"]}


def duration(key, start, end, mode, when):
    params = {"origin": start, "destination": end, "show_fields": "cost"}
    if start == end:
        return 0
    if mode == "transit":
        path = "transit/integrated"
        params.update(city1="021", city2="021", strategy="8", AlternativeRoute=1, nightflag=1,
                      date=when.strftime("%Y-%m-%d"), time=when.strftime("%H-%M"))
    else:
        path = mode
        if mode == "driving":
            params["strategy"] = "33"
    data = request(key, "v5/direction/" + path, **params)
    route = data.get("route")
    options = route.get("transits" if mode == "transit" else "paths") if isinstance(route, dict) else []
    for option in options or []:
        cost = option.get("cost") if isinstance(option, dict) else None
        seconds = cost.get("duration") if isinstance(cost, dict) else None
        if str(seconds).isdigit() and int(seconds) > 0:
            return int(seconds)
    raise MapError("当前出行方式暂无可用路线。")


def estimate(key, start, end, mode, stay, when):
    legs = {"out": None, "back": None, "issues": []}
    try:
        legs["out"] = duration(key, start, end, mode, when)
    except MapError as exc:
        legs["issues"].append("去程：" + str(exc))
        return legs
    back_time = when + timedelta(seconds=legs["out"], minutes=stay)
    try:
        legs["back"] = duration(key, end, start, mode, back_time)
    except MapError as exc:
        legs["issues"].append("返程：" + str(exc))
    return legs


def budget_status(legs, stay, budget):
    known = [s for s in (legs["out"], legs["back"]) if s is not None]
    minutes = ceil(sum(known) / 60) + stay if known else None
    if minutes is not None and budget is not None and minutes > budget:
        return "over", minutes
    return ("complete" if len(known) == 2 else "unknown"), minutes


def navigation(origin, destination, mode, coords=None):
    if coords:
        a, b = coords
        params = {"from": a + "," + origin, "to": b + "," + destination,
                  "mode": {"transit": "bus", "walking": "walk", "driving": "car"}[mode],
                  "coordinate": "gaode", "src": "huyou_atlas"}
        if mode == "driving":
            params["policy"] = "1"
        return "https://uri.amap.com/navigation?" + urlencode(params)
    return "https://api.map.baidu.com/direction?" + urlencode({
        "origin": origin, "destination": destination, "mode": mode, "region": "上海",
        "output": "html", "coord_type": "gcj02", "src": "webapp.huyou.atlas"})
