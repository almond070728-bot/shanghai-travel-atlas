import base64
import json
from functools import lru_cache
from html import escape
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).resolve().parent / "assets"


@lru_cache(maxsize=4)
def picture(name):
    return "data:image/png;base64," + base64.b64encode((ASSETS / f"{name}.png").read_bytes()).decode()


def stylesheet():
    css = (ASSETS / "interface.css").read_text(encoding="utf-8")
    for name in ("travelers", "street", "river", "gallery"):
        css = css.replace(f"asset({name})", f"url({picture(name)})")
    return f"<style>{css}</style>"


def brand():
    st.html('<div class="brand"><span class="compass" aria-hidden="true"></span>'
            '<div><strong>沪游坐标</strong><small>SHANGHAI ATLAS</small></div></div>')


def topline(label):
    st.html(f'<div class="topline"><span>沪游坐标 <i>/</i> <b>{escape(label)}</b></span>'
            '<span class="demo-dot">地点标注 · 12 月 6 日更新</span></div>')


@lru_cache(maxsize=3)
def portrait_src(name):
    data = (ASSETS / "出游画像_折面版" / f"{name}.gif").read_bytes()
    return "data:image/gif;base64," + base64.b64encode(data).decode()


def landing():
    portraits = "".join(
        f'<img src="{portrait_src(name)}" alt="">'
        for name in ("慢游留步客", "远景收集员", "自在漫步者")
    )
    st.html('<div class="landing-row">' '<section class="sky"><div class="locator"><span></span> 上海 · 城市漫游</div>'
            '<h1>下一站，<em>想怎么逛？</em></h1>'
            '<p>从一句想法开始，再到问卷里确认哪些体验最重要。</p></section>'
            f'<div class="landing-portraits" aria-hidden="true">{portraits}</div></div>')


def heading(label, title, description):
    topline(label)
    st.html(f'<header class="page-heading"><h1>{escape(title)}</h1>'
            f'<p>{escape(description)}</p></header>')


def steps(current):
    names = ["说出想法", "修改问卷与确认画像", "发现去处"]
    items = []
    for i, name in enumerate(names):
        state = "now" if i == current else "done" if i < current else ""
        marker = "✓" if i < current else f"0{i + 1}"
        items.append(f'<span class="{state}"><b>{marker}</b>{name}</span>')
    st.html('<div class="steps" aria-label="推荐流程">' + '<i></i>'.join(items) + '</div>')


def card_header(kind, name, summary, rank):
    thumb = f'<img src="{picture(kind)}" alt="">' if kind in {"street", "river", "gallery"} else ""
    st.html(f'<div class="place-head">{thumb}'
            f'<div><small>推荐顺位 {rank:02d}</small><h3>{escape(name)}</h3>'
            f'<p>{escape(summary)}</p></div></div>')


def place_photos(place):
    images = [ASSETS.parent / file for file in place.get("image_files", [])]
    card = place_comments().get(place.get("place_id"))
    if not card:
        if images:
            st.image(images, width=350, output_format="JPEG")
        return
    photo, note = st.columns([1, 1.1], gap="medium", vertical_alignment="center")
    with photo:
        if images:
            st.image(images, width="stretch", output_format="JPEG")
    with note:
        pills = "".join(f"<span>{escape(tag)}</span>" for tag in card["tags"])
        quotation = escape(card["quote"])
        if "原话" in card["kind"]:
            quotation = f"“{quotation}”"
        context = " · ".join(filter(None, (card["kind"], card["location"])))
        st.html(
            f'<div class="atlas-review"><div class="atlas-tags">{pills}</div>'
            f'<blockquote>{quotation}</blockquote>'
            f'<p class="atlas-context">{escape(context)}</p></div>'
        )


@lru_cache(maxsize=1)
def place_comments():
    return json.loads((ASSETS.parent / "data" / "place_comments.json").read_text(encoding="utf-8"))
