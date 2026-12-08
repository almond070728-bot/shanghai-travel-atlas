import os
from datetime import datetime
from math import ceil

import streamlit as st

from demo import format_time
import routes


def api_key():
    key = os.environ.get("AMAP_WEB_KEY")
    if not key:
        try:
            key = st.secrets.get("AMAP_WEB_KEY")
        except FileNotFoundError:
            pass
    return key.strip() if isinstance(key, str) else ""


@st.cache_data(scope="session", ttl="30m", max_entries=100, show_spinner=False)
def locate(key, query, address):
    return routes.locations(key, query, address)


@st.cache_data(scope="session", ttl="5m", max_entries=100, show_spinner=False)
def route_times(key, start, end, mode, stay, refresh):
    now = datetime.now(routes.SHANGHAI)
    return routes.estimate(key, start, end, mode, stay, now), now.strftime("%m-%d %H:%M")


@st.cache_data(scope="session", ttl="10m", max_entries=30, show_spinner=False)
def weather(key, adcode, refresh):
    data = routes.request(key, "v3/weather/weatherInfo", city=adcode, extensions="base")
    return next(iter(data.get("lives") or []), {})


def route_controls(context, run):
    prefix = f"route_{run}"
    st.subheader("从哪里出发")
    with st.form(prefix, border=True):
        left, right = st.columns([2, 1])
        origin = left.text_input("上海市内出发地", value=context.get("origin") or "",
                                 placeholder="地铁站、地标或详细门牌", max_chars=120)
        mode = right.selectbox("出行方式", list(routes.MODES), format_func=routes.MODES.get)
        left, right = st.columns(2)
        total = context.get("total_minutes") or 0
        left.caption("往返可用时间（留为零表示未定）")
        right.caption("预计停留时间")
        h, m = left.columns(2)
        budget = 60 * h.number_input("可用小时", min_value=0, value=total // 60) + m.number_input("可用分钟", 0, 59, total % 60)
        h, m = right.columns(2)
        stay = 60 * h.number_input("停留小时", min_value=0, value=0) + m.number_input("停留分钟", 0, 59, 0)
        budget = budget or None
        refresh = st.form_submit_button("更新路线估时")
    stamp = prefix + "_refresh"
    if refresh:
        st.session_state[stamp] = st.session_state.get(stamp, 0) + 1
    data = {"key": api_key(), "origin": origin.strip(), "mode": mode, "stay": stay,
            "budget": budget, "refresh": st.session_state.get(stamp, 0), "start": None}
    if not data["origin"]:
        st.info("填写出发地后即可查询路线。")
        return data
    if not data["key"]:
        st.info("站内估时尚待配置高德 Web 服务 Key。可以在下方打开百度地图查看每个地点的路线。")
        return data
    try:
        points = locate(data["key"], data["origin"], False)
    except routes.MapError as error:
        st.warning(str(error))
        return data
    if not points:
        st.warning("没有找到这个上海出发地，请补充行政区、地铁站或具体门牌。")
        return data
    start = st.selectbox("地图匹配的出发点", points, format_func=lambda p: p.get("label", p["name"]),
                         key=f"{prefix}_start_{data['origin']}")
    data["start"] = start
    try:
        obs = weather(data["key"], start["adcode"], data["refresh"])
    except routes.MapError:
        obs = {}
    if isinstance(obs, dict) and obs.get("weather"):
        st.text(f"出发地天气　{obs.get('city', '上海')} · {obs['weather']} · "
                f"{obs.get('temperature', '—')} ℃　观测于 {obs.get('reporttime', '时间未知')}")
        if any(word in obs["weather"] for word in ("雨", "雪", "雾", "冰", "风", "沙", "霾")):
            st.caption("当前天气可能影响步行、候车或行车，可切换出行方式后比较用时。")
    else:
        st.caption("出发地天气暂不可用。")
    st.caption("公交按现在出发及预计离开景点时的班次估算。驾车往返均参考查询时的路况。")
    return data


def card_route(data, place, run):
    if not data["origin"]:
        return
    stop = routes.stop_for(place)
    query = stop["query"]
    mode = data["mode"]
    origin = data["origin"]
    destination = query
    coords = None
    start = data["start"]
    st.caption(f"{stop['kind']} · {query}")
    if start:
        try:
            points = locate(data["key"], query, stop["kind"] == "名录地址")
            if not points:
                raise routes.MapError("终点暂未定位，无法判断用时。")
            if len(points) == 1:
                end = points[0]
                st.caption("地图终点 · " + end["name"])
            else:
                end = st.selectbox("地图匹配的终点", points, format_func=lambda p: p.get("label", p["name"]),
                                   key=f"end_{run}_{place['place_id']}")
            origin, destination = start["name"], end["name"]
            coords = start["location"], end["location"]
            legs, checked = route_times(data["key"], *coords, mode, data["stay"], data["refresh"])
            times = ["未取得估时" if legs[k] is None else f"约 {format_time(ceil(legs[k]/60))}" for k in ("out", "back")]
            st.text(f"{routes.MODES[mode]}　去程 {times[0]} · 返程 {times[1]}")
            st.caption(f"高德估时 · {checked}（上海时间）")
            status, minutes = routes.budget_status(legs, data["stay"], data["budget"])
            if status == "over":
                qualifier = "至少" if legs["back"] is None else "约"
                st.error(f"可能超过预期时间 · 含停留{qualifier} {format_time(minutes)}，预算 {format_time(data['budget'])}。")
            elif status == "complete":
                balance = "" if data["budget"] is None else f"，预算内余量 {format_time(data['budget'] - minutes)}"
                st.text(f"含停留合计约 {format_time(minutes)}{balance}。")
            if legs["issues"]:
                st.caption("　".join(legs["issues"]))
        except routes.MapError as error:
            st.caption(str(error))
    label = "在高德地图查看路线" if coords else "在百度地图查看路线"
    st.link_button(label, routes.navigation(origin, destination, mode, coords))
