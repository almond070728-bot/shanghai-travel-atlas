"""Streamlit bridge for the team's questionnaire_v6 and its original JavaScript scorer."""
from pathlib import Path

import streamlit as st

from demo import format_time, DEFINITIONS, GROUPS, ITEMS, TRANSPORT


ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "survey_assets"
LEVELS = [choice["label"] for choice in DEFINITIONS["choices"]]
PORTRAITS = {p["id"]: p["name"] for p in DEFINITIONS["portraits"]}
DIMENSIONS = {key: (d["name"], PORTRAITS[key]) for key, d in GROUPS.items()}
QUESTIONS = set(ITEMS)
_component = st.components.v2.component(
    "huyou_survey_v6",
    html=(ASSETS / "form.html").read_text(encoding="utf-8"),
    css=(ASSETS / "form.css").read_text(encoding="utf-8"),
    js=(ASSETS / "travel-profile.js").read_text(encoding="utf-8")
       + "\n" + (ASSETS / "form.js").read_text(encoding="utf-8"),
)


def questionnaire(key, previous, prefill=None, context=None):
    result = _component(key=key, data={"previous": previous, "prefill": prefill, "context": context},
                        on_completed_change=lambda: None)
    return result.completed


def valid(result):
    if not isinstance(result, dict) or result.get("source") != "questionnaire_v6":
        return False
    for field, keys in (("answers", QUESTIONS), ("dimension_scores", DIMENSIONS.keys())):
        scores = result.get(field)
        if not isinstance(scores, dict) or set(scores) != keys:
            return False
        if any(type(v) is not int or not 1 <= v <= 5 for v in scores.values()):
            return False
    context = result.get("trip_context")
    if not isinstance(context, dict) or not {"origin", "total_minutes"}.issubset(context):
        return False
    origin, minutes = context.get("origin"), context.get("total_minutes")
    avatar_id = result.get("avatar_id")
    return (isinstance(avatar_id, str) and avatar_id in PORTRAITS and isinstance(result.get("summary"), str)
            and (origin is None or isinstance(origin, str) and len(origin) <= 120)
            and (minutes is None or type(minutes) is int and minutes > 0))


def ranking_preferences(result):
    # A low importance rating is not a preference for the opposite experience.
    return {key: {"direction": "high", "weight": score,
                  "evidence": f"{ITEMS[key]} · {LEVELS[score - 1]}"}
            for key, score in result["answers"].items() if score > 1}


def display(result):
    name = PORTRAITS[result["avatar_id"]]
    with st.container(border=True, key="panel_traveler"):
        left, right = st.columns([1, 1.65], vertical_alignment="center")
        left.image(str(ROOT / "assets" / "出游画像_折面版" / (name + ".gif")), width="stretch")
        with right:
            st.caption("我的旅行人物")
            st.header(name)
            st.text(result["summary"])
            context = result["trip_context"]
            if context["origin"]:
                st.text("出发地　" + context["origin"])
            if context["total_minutes"] is not None:
                st.text(f"往返可用时间　{format_time(context['total_minutes'])}")


def display_dimensions(result):
    with st.expander("查看我的偏好"):
        st.table([{"维度": label, "在意程度": LEVELS[result["dimension_scores"][key] - 1],
                   "得分": result["dimension_scores"][key]}
                  for key, (label, _) in DIMENSIONS.items()])
        st.text("交通细项　" + "、".join(f"{label}（{LEVELS[result['answers'][key] - 1]}）"
                                      for key, label in TRANSPORT.items()))
