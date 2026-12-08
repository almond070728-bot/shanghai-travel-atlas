"""Shared v6 questionnaire definitions, annotation validation and place ranking."""
import json
import re
from pathlib import Path

DEFINITIONS = json.loads((Path(__file__).parent / "data/dimension_definitions.json").read_text(encoding="utf-8"))
GROUPS = {d["id"]: d for d in DEFINITIONS["dimensions"]}
ITEMS = {key: label for d in GROUPS.values() for key, _, label in d["items"]}
TRANSPORT = {key: label for key, _, label in GROUPS["transport_convenience"]["items"]}
DIMENSIONS = {
    "one_way_minutes": ("单程用时", "想早点到", "愿意花更长时间在路上"),
    "transfer_count": ("换乘方便", "希望少换乘", "偏好有换乘的路线"),
    "walking_meters": ("少走路", "去景点途中少走路", "喜欢多走一段路"),
    "reservation_flexibility": ("预约灵活度", "少预约，想走就走", "喜欢预约好再出发"),
    "stay_flexibility": ("停留时间自主度", "想走就走，想留就留", "偏好固定场次"),
    "spatial_openness": ("视野开阔度", "想找视野开阔的地方", "喜欢小而有围合感的空间"),
    "quietness": ("环境安静度", "想安静待一会儿", "喜欢有声音、有活力"),
    "low_crowd_interference": ("人群通行顺畅度", "希望通行顺畅", "愿意去人流密集的地方"),
    "trending_checkins": ("热门打卡偏好", "想去热门打卡地", "想找冷门地点"),
}
LEGACY_KEYS = {"reservation": "reservation_flexibility", "duration": "stay_flexibility",
               "openness": "spatial_openness", "quiet": "quietness"}
SCENARIOS = [
    ("street", "临时出发", "临时有空，希望少做准备、能灵活决定何时出发"),
    ("river", "开阔放空", "想找开阔视野、看远景，慢慢走或放空"),
    ("gallery", "安静看展", "想安静看展品，在喜欢的作品前多停留"),
]

STATUS_LABELS = {
    "reference_needs_link": "资料参考 · 来源链接和核查日期待补",
    "inferred_needs_review": "公开资料推断",
}


def team_record(place):
    """Adapt the team's seven dimensions to the nine questionnaire items."""
    groups = place["soft_attribute_annotations"]
    if not isinstance(groups, dict) or set(groups) != GROUPS.keys():
        raise ValueError("补充标注需要完整的七个维度")
    if not all(isinstance(group, dict) and isinstance(group.get("status"), str) and group["status"] in STATUS_LABELS
               for group in groups.values()):
        raise ValueError("七个维度均需提供标注状态")
    traffic = groups["transport_convenience"]
    subs = traffic.get("sub_scores")
    if not isinstance(subs, dict) or set(subs) != TRANSPORT.keys() or not all(
        isinstance(s, dict) for s in subs.values()
    ):
        raise ValueError("交通便利性需要三个子项")
    attrs = {}
    for key in ITEMS:
        group = traffic if key in TRANSPORT else groups[key]
        item = subs[key] if key in TRANSPORT else group
        attrs[key] = {field: item.get(field) for field in ("score", "evidence", "source")}
        attrs[key].update(status=group["status"], annotator=item.get("annotator", ""))
    scores = [s["score"] for k, s in attrs.items() if k in TRANSPORT and s["score"] is not None]
    if any(type(s) is not int for s in scores) or traffic.get("score") != max(scores, default=None):
        raise ValueError("交通便利性汇总应取已知子项最高分")
    return {**{k: v for k, v in place.items() if k != "soft_attribute_annotations"},
            "source": "组内《首版候选集_40地点》补充标注", "attributes": attrs}


def validate_catalog(text):
    records, errors, seen = [], [], set()
    for line_no, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            place = json.loads(line)
            if not isinstance(place, dict) or place.get("is_demo"):
                raise ValueError("需要 v6 地点标注")
            if "soft_attribute_annotations" in place and "attributes" not in place:
                place = team_record(place)
            for field in ("place_id", "name", "source"):
                if not isinstance(place.get(field), str) or not place[field].strip():
                    raise ValueError(f"缺少有效的 {field}")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", place["place_id"]):
                raise ValueError("地点编号格式无效")
            if place["place_id"] in seen:
                raise ValueError("文件内的地点编号重复")
            if "intro" in place and not isinstance(place["intro"], str):
                raise ValueError("地点介绍需要使用文本")
            images = place.get("image_files", [])
            if not isinstance(images, list) or not all(
                isinstance(path, str) and re.fullmatch(r"images/[0-9]{2,}_[1-9][0-9]*\.jpg", path)
                and (Path(__file__).parent / path).is_file() for path in images
            ):
                raise ValueError("照片清单需要使用项目 images 目录里已有的编号 JPG")
            attrs = place.get("attributes")
            if not isinstance(attrs, dict) or set(attrs) != ITEMS.keys():
                raise ValueError("每个地点需要九个标注项，未知分值填 null")
            for key, attr in attrs.items():
                if not isinstance(attr, dict) or "score" not in attr:
                    raise ValueError(f"{key} 缺少分值")
                score = attr["score"]
                if score is not None and (type(score) is not int or not 1 <= score <= 5):
                    raise ValueError(f"{key} 分值应为 1 至 5 或 null")
                for field in ("evidence", "source"):
                    if not isinstance(attr.get(field), str) or not attr[field].strip():
                        raise ValueError(f"{key} 缺少 {field}")
                if not isinstance(attr.get("status", ""), str):
                    raise ValueError(f"{key} 核实状态格式无效")
                if not isinstance(attr.get("annotator", ""), str):
                    raise ValueError(f"{key} 标注人格式无效")
            seen.add(place["place_id"])
            records.append(place)
        except (ValueError, RecursionError) as exc:
            errors.append(f"第 {line_no} 行 · {exc}")
    if not records and not errors:
        errors.append("文件中没有地点记录")
    return records, errors


def source_note(place, key):
    """Resolve 同上 in the original table order, including when a detail is shown alone."""
    previous = ""
    for item in ITEMS:
        source = place["attributes"][item]["source"]
        if source.startswith("同上") and previous:
            source = previous + source[2:]
        if item == key:
            return source
        previous = source


def recommend(profile, places):
    results = []
    for place in places:
        points = known_weight = 0
        details, missing = [], []
        for key, pref in profile.items():
            attr = place["attributes"][key]
            if attr["score"] is None:
                missing.append(DIMENSIONS[key][0])
                continue
            fit = attr["score"] - 1 if pref["direction"] == "high" else 5 - attr["score"]
            weight = pref["weight"]
            points += fit * weight
            known_weight += weight
            details.append({"label": DIMENSIONS[key][1 if pref["direction"] == "high" else 2],
                            "fit": fit, "weight": weight, "evidence": attr["evidence"],
                            "source": source_note(place, key), "rating": attr["score"],
                            "status": STATUS_LABELS.get(attr.get("status"), "核实状态未标注")})
        if points:
            details.sort(key=lambda x: (-x["fit"] * x["weight"], x["label"]))
            results.append({"place": place, "score": points / (4 * known_weight),
                            "details": details, "missing": missing})
    return sorted(results, key=lambda r: (-r["score"], len(r["missing"]), r["place"]["place_id"]))[:5]


def format_time(minutes):
    hours, remainder = divmod(minutes, 60)
    parts = []
    if hours:
        parts.append(f"{hours} 小时")
    if remainder or not hours:
        parts.append(f"{remainder} 分钟")
    return " ".join(parts)
