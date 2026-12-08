import hmac
import secrets

import streamlit as st

import demo
import route_ui
import storage
import survey
import travel_ai
import ui

st.set_page_config(page_title="沪游坐标 · 上海出游推荐", page_icon="🧭", layout="wide",
                   initial_sidebar_state="auto", menu_items={})


@st.cache_resource
def ready_with_catalog(version):
    storage.initialize()
    return True


ready_with_catalog(storage.CURRENT_CATALOG.stem)
st.html(ui.stylesheet())
state = st.session_state
if "travel_code" not in state:
    state.travel_code = secrets.token_urlsafe(16)
code = state.travel_code
wish_key = "wish_" + storage.trip_key(code)
trip, last_run = storage.load_trip(code)
trip = trip or {"raw": "", "answered": False, "choices": [], "note": "", "profile": {}}

# Older trips keep their original recommendation snapshots. Reuse only equivalent preferences.
legacy_profile = trip["profile"]
trip["profile"] = {demo.LEGACY_KEYS.get(k, k): v for k, v in legacy_profile.items()
                   if demo.LEGACY_KEYS.get(k, k) in demo.DIMENSIONS}
trip["choices"] = [demo.LEGACY_KEYS.get(k, k) for k in trip["choices"]
                   if demo.LEGACY_KEYS.get(k, k) in demo.DIMENSIONS]


def add_word(word):
    current = state.get(wish_key, trip["raw"]).strip()
    if word not in current:
        state[wish_key] = (current.rstrip("。，、") + "，" if current else "这次想要") + word


def home():
    ui.topline("出游需求")
    with st.container(key="landing"):
        ui.landing()
    main, aside = st.columns([2.35, 1], gap="medium", vertical_alignment="bottom")
    with main.container(border=True, key="panel_input"):
        st.subheader("聊聊你的出游想法")
        if wish_key not in state:
            state[wish_key] = trip["raw"]
        raw = st.text_area("这次想怎么逛？", placeholder="周末想找个自由一点、随手拍也好看的地方……",
                           height=156, max_chars=400, key=wish_key, label_visibility="collapsed")
        submitted = st.button("梳理我的想法", type="primary", icon=":material/arrow_forward:")
        if submitted:
            if not raw.strip():
                st.warning("先写一句想法，或点选一个灵感词。")
            else:
                raw = raw.strip()
                changed = raw != trip["raw"]
                draft = dict(trip)
                if changed:
                    draft.update(raw=raw, recommendation_source="draft", answered=False,
                                 choices=[], profile={}, note="", interpretation=None, replies={}, prefill=None,
                                 survey=None, trip_context=(trip.get("survey") or {}).get("trip_context", trip.get("trip_context")))
                if not draft.get("interpretation"):
                    with st.spinner("正在梳理你的想法…"):
                        reading = travel_ai.local_reading(raw)
                        settings = travel_ai.config()
                        if settings:
                            try:
                                model = travel_ai.clarify(settings, raw)
                                if model["questions"] or not reading["questions"]:
                                    reading = model
                            except travel_ai.ModelError:
                                pass
                        draft["interpretation"] = reading
                if draft != trip:
                    storage.save_trip(code, draft)
                st.switch_page(PAGES["clarify"])
    with aside.container(border=True, key="word_cloud"):
        st.subheader("点个词，找灵感")
        with st.container(horizontal=True, gap="small"):
            for i, word in enumerate(("自由", "出片", "松弛", "开阔", "热闹", "安静", "方便", "慢悠悠")):
                st.button(word, key=f"cloud_{i}", on_click=add_word, args=(word,))
    ui.steps(0)


def clarify_page():
    reading = trip.get("interpretation")
    if not reading:
        st.switch_page(PAGES["home"])
    ui.topline("梳理出游想法")
    st.subheader("你的出游想法")
    st.text(f"你的原话　“{trip['raw']}”")
    if not reading.get("local"):
        st.write(reading["reading"])
    questions = reading["questions"]
    st.subheader("再了解一点你的想法" if questions else "还有什么想补充？")
    with st.form("clarification_" + storage.trip_key(code + trip["raw"])):
        replies = {}
        for question in questions:
            answer = st.text_input(question, value=(trip.get("replies") or {}).get(question, ""),
                                   placeholder="用自己的话回答，也可以直接继续", max_chars=300).strip()
            if answer:
                replies[question] = answer
        note = trip.get("note", "")
        if not questions:
            note = st.text_input("还有哪一点会影响你选地方？", value=note, max_chars=300).strip()
        proceed = st.form_submit_button("确认想法，查看预填问卷", type="primary")
    if proceed:
        if not trip.get("prefill") or replies != (trip.get("replies") or {}) or note != trip.get("note", ""):
            with st.spinner("正在根据你的原话和回答预填问卷…"):
                prefill = travel_ai.full_prefill(trip["raw"], replies, note)
            context = (trip.get("survey") or {}).get("trip_context", trip.get("trip_context"))
            storage.save_trip(code, {**trip, "prefill": prefill, "replies": replies, "note": note,
                                     "survey": None, "trip_context": context, "recommendation_source": "draft"})
        st.switch_page(PAGES["survey"])


def survey_page():
    ui.topline("出游偏好问卷")
    if message := state.pop("prefill_message", None):
        st.info(message)
    submitted = survey.questionnaire("questionnaire_" + storage.trip_key(code + trip["raw"] + str(trip.get("prefill"))), trip.get("survey"),
                                     trip.get("prefill"), trip.get("trip_context"))
    if submitted is None:
        return
    if not survey.valid(submitted):
        st.error("问卷记录不完整，请检查九道题和可用时长后重新提交。")
        return
    results = demo.recommend(survey.ranking_preferences(submitted), storage.catalog())
    previous_results = storage.load_run(code, last_run)[0] if last_run is not None else None
    if (trip.get("survey") != submitted or trip.get("recommendation_source") != "survey"
            or trip.get("catalog_version") != "v6" or results != previous_results):
        storage.save_trip(code, {**trip, "survey": submitted, "recommendation_source": "survey",
                                 "catalog_version": "v6"}, results, ranking_profile=submitted)
    st.switch_page(PAGES["profile"])


def profile_page():
    if trip.get("recommendation_source") == "survey" and trip.get("survey"):
        ui.heading("出游画像", "本次出游画像", "根据这次问卷的九项回答生成。")
        survey.display(trip["survey"])
        with st.container(key="profile_actions"):
            go, edit = st.columns([1.3, 1])
            if go.button("查看推荐去处", type="primary", icon=":material/explore:", width="stretch"):
                st.switch_page(PAGES["results"])
            if edit.button("修改问卷回答", icon=":material/edit:", width="stretch"):
                st.switch_page(PAGES["survey"])
        survey.display_dimensions(trip["survey"])
        return
    ui.heading("出游画像", "确认本次出游画像", "逐项确认方向和重要程度，未确认的偏好会保留为空。")
    ui.steps(1)
    if not trip["answered"]:
        st.info("填写九题问卷可以遇见你的旅行人物，也可以从一句出游想法开始。")
        st.page_link(PAGES["survey"], label="修改出游偏好问卷", icon=":material/assignment:")
        st.page_link(PAGES["home"], label="去填写出游想法", icon=":material/edit:")
        return
    st.text(f"出游原话　“{trip['raw']}”")
    if trip["note"]:
        st.text("补充说明　" + trip["note"])
    st.caption("重要程度 1 为略有偏好，2 为在意，3 为优先考虑。")
    updated = {}
    with st.form("profile_" + storage.trip_key(code), border=False):
        for dim, (label, high, low) in demo.DIMENSIONS.items():
            pref = trip["profile"].get(dim, {})
            old = pref.get("direction", "unknown")
            with st.container(border=True, key=f"panel_dim_{dim}"):
                left, right = st.columns([2, 1])
                direction = left.selectbox(label, ["unknown", "high", "low"],
                                           index=["unknown", "high", "low"].index(old),
                                           format_func={"unknown": "未确认", "high": high, "low": low}.get,
                                           key="direction_" + dim)
                weight = right.radio("重要程度 · " + label, [1, 2, 3], horizontal=True,
                                     index=pref.get("weight", 2) - 1, key="weight_" + dim)
                if pref:
                    st.caption("上次确认依据 · " + pref["evidence"])
                if direction != "unknown":
                    evidence = pref.get("evidence") if old == direction else None
                    updated[dim] = {"direction": direction, "weight": weight,
                                    "evidence": evidence or "在画像页选择了“" + (high if direction == "high" else low) + "”"}
        confirmed = st.form_submit_button("保存画像并推荐", type="primary", icon=":material/explore:")
    if confirmed:
        results = demo.recommend(updated, storage.catalog())
        storage.save_trip(code, {**trip, "profile": updated, "catalog_version": "v6"}, results)
        st.switch_page(PAGES["results"])


def personal_analysis(results):
    st.subheader("这次出游，哪里更适合你？")
    saved = storage.load_analysis(code, last_run)
    if not saved:
        settings = travel_ai.config()
        if not settings:
            st.caption("模型接入后，这里会结合你的原话、问卷和各地点的标注给出分析。")
            return {}
        failure = f"analysis_error_{last_run}"
        if state.get(failure):
            st.warning(state[failure])
            if not st.button("重试地点分析"):
                return {}
        try:
            with st.spinner("正在结合你的偏好解读推荐地点…"):
                saved = travel_ai.explain(settings, trip, results)
            storage.save_analysis(code, last_run, saved)
            state.pop(failure, None)
        except travel_ai.ModelError as exc:
            state[failure] = str(exc)
            st.rerun()
    st.caption("AI 出游分析")
    st.text(saved["overview"])
    return saved["places"]


def results_page():
    ui.heading("推荐去处", "为你找到的去处", "根据你确认的偏好推荐地点。展开卡片可以查看每项标注及其来源。")
    ui.steps(2)
    if last_run is None:
        st.info("完成画像确认后，这里会显示本轮结果。")
        st.page_link(PAGES["profile"] if trip["answered"] else PAGES["home"], label="继续完善出游偏好",
                     icon=":material/arrow_forward:")
        return
    results, votes = storage.load_run(code, last_run)
    from_survey = trip.get("recommendation_source") == "survey" and trip.get("survey")
    legacy_run = trip.get("catalog_version") != "v6"
    if legacy_run:
        st.info("这是先前保存的模拟地点结果。重新提交问卷或画像，即可用新版地点标注推荐。")
    if from_survey:
        st.subheader("本次旅行人物 · " + survey.PORTRAITS[from_survey["avatar_id"]])
        st.text(from_survey["summary"])
        st.page_link(PAGES["survey"], label="修改问卷，重新推荐", icon=":material/tune:")
    else:
        labels = [demo.DIMENSIONS[dim][1 if p["direction"] == "high" else 2] for dim, p in trip["profile"].items()]
        st.text("本轮偏好　" + ("  ·  ".join(labels) if labels else "暂无已确认偏好"))
        st.page_link(PAGES["profile"], label="修改画像，重新推荐", icon=":material/tune:")
    if not results:
        prefs = survey.ranking_preferences(from_survey) if from_survey else trip["profile"]
        if prefs:
            st.info("当前地点标注不足以支持本轮推荐。你关注的项目包括" +
                    "、".join(demo.DIMENSIONS[k][0] for k in prefs) + "。可以返回调整偏好。")
        else:
            st.info("本轮没有选出用于排序的偏好，可以返回选择一项在意的体验。")
        return
    analysis = personal_analysis(results) if not legacy_run else {}
    route = None
    if not legacy_run:
        if trip.get("survey"):
            with st.expander("出发地与路线设置"):
                route = route_ui.route_controls(trip["survey"]["trip_context"], last_run)
        else:
            st.page_link(PAGES["survey"], label="完成出游问卷，启用路线估时", icon=":material/directions:")
    st.caption(f"按偏好推荐 {len(results)} 个地点。超出时间预算的地点会保留并标红。")
    for rank, row in enumerate(results, 1):
        place = row["place"]
        pid = place["place_id"]
        with st.container(border=True, key=f"result_{pid}"):
            # Old recommendations keep their original scores; illustrations are keyed by place ID.
            presentation = {**storage.bundled_catalog(storage.CURRENT_CATALOG).get(pid, {}), **place}
            summary = presentation.get("intro") or place.get("summary", "")
            ui.card_header(place.get("kind") if legacy_run else None, place["name"], summary, rank)
            best = row["details"][0]
            st.markdown("**为什么推荐给你**")
            st.text(f"你希望「{best['label']}」。{best['evidence'].replace('待实地复核','').rstrip('，· ')}")
            ui.place_photos(presentation)
            if route:
                with st.expander("查看交通与往返时间"):
                    route_ui.card_route(route, place, last_run)
            with st.expander("更多匹配理由"):
                if pid in analysis:
                    st.text(analysis[pid])
                for detail in row["details"][1:]:
                    st.text(f"{detail['label']} · {detail['evidence'].replace('待实地复核','').rstrip('，· ')}")
                st.caption("资料来源 · " + place["source"])
            options = ["符合预期", "不太符合"]
            vote = st.pills("这个推荐适合你吗？", options, default=votes.get(pid),
                            key=f"vote_{last_run}_{pid}")
            if vote != votes.get(pid):
                storage.save_feedback(code, last_run, pid, vote or "")
            if vote:
                st.caption("已保存本轮反馈 · " + vote)


def admin_page():
    ui.heading("资料维护", "维护地点标注", "查看七个维度的分值、来源和待核实项，或导入更新后的标注。")
    if not state.get("admin_access"):
        with st.container(border=True, key="panel_unlock"):
            st.subheader("组员维护入口")
            st.caption("本机首次运行时会生成口令，保存在项目的 .runtime/admin_key.txt。")
            with st.form("unlock", border=False):
                password = st.text_input("维护口令", type="password")
                unlock = st.form_submit_button("进入资料维护", type="primary", icon=":material/lock_open:")
            if unlock:
                if hmac.compare_digest(password.encode(), storage.admin_key().encode()):
                    state.admin_access = True
                    st.rerun()
                st.error("口令未匹配，请重新输入。")
        return
    catalog = storage.catalog()
    left, right = st.columns([3, 1])
    left.subheader(f"地点目录 · {len(catalog)} 条")
    if right.button("锁定入口", icon=":material/lock:"):
        state.admin_access = False
        st.rerun()
    st.dataframe([{"地点编号": p["place_id"], "地点": p["name"],
                   "有分值的标注": f"{sum(a['score'] is not None for a in p['attributes'].values())} / 9",
                   "资料来源": p["source"]} for p in catalog], hide_index=True)
    with st.expander("核对单个地点的标注", expanded=True):
        place = st.selectbox("选择地点", catalog, format_func=lambda p: p["name"] + " · " + p["place_id"])
        if place.get("intro"):
            st.text(place["intro"])
        ui.place_photos(place)
        attrs = place["attributes"]
        traffic = [attrs[key]["score"] for key in demo.TRANSPORT if attrs[key]["score"] is not None]
        st.caption("交通便利性取三个子项最高分 · " + (f"{max(traffic)} / 5" if traffic else "未知"))
        rows = []
        for key in demo.ITEMS:
            attr = attrs[key]
            rows.append({"标注项": demo.DIMENSIONS[key][0],
                         "分值": "未知" if attr["score"] is None else f"{attr['score']} / 5",
                         "核实状态": demo.STATUS_LABELS.get(attr.get("status"), "未标注"),
                         "标注依据或待观察内容": attr["evidence"], "来源记录": demo.source_note(place, key),
                         "标注人": attr.get("annotator") or "待填写"})
        st.table(rows)
    with st.container(border=True, key="panel_import"):
        st.subheader("更新地点标注")
        st.caption("使用 UTF-8 JSONL，每行一个地点，未知分值填 null。同编号更新已有记录，有错误时整批保留待修正。")
        st.download_button("下载当前地点标注", data="".join(storage.dump(p) + "\n" for p in catalog).encode("utf-8"),
                           file_name="places_v6.jsonl", mime="application/x-ndjson")
        upload = st.file_uploader("选择 JSONL 标注文件", type=["jsonl"], max_upload_size=2)
        if st.button("校验并导入", type="primary", disabled=upload is None):
            try:
                records, errors = demo.validate_catalog(upload.getvalue().decode("utf-8-sig"))
            except UnicodeDecodeError:
                records, errors = [], ["请选择 UTF-8 编码的文件。"]
            if errors:
                st.error("\n\n".join(errors[:12]))
            else:
                with storage.connection() as db:
                    storage.put_places(db, records)
                state["import_message"] = f"已导入 {len(records)} 条地点标注。"
                st.rerun()
        if message := state.pop("import_message", None):
            st.success(message)


PAGES = {
    "clarify": st.Page(clarify_page, title="澄清出游想法", url_path="clarify"),
    "home": st.Page(home, title="出游需求", icon=":material/edit_location_alt:", default=True),
    "survey": st.Page(survey_page, title="修改出游偏好问卷", icon=":material/assignment:", url_path="survey"),
    "profile": st.Page(profile_page, title="出游画像", icon=":material/tune:", url_path="profile"),
    "results": st.Page(results_page, title="推荐去处", icon=":material/explore:", url_path="results"),
    "admin": st.Page(admin_page, title="资料维护", icon=":material/database:", url_path="catalog"),
}
page = st.navigation(list(PAGES.values()), position="hidden")
with st.sidebar:
    ui.brand()
    st.caption("出游工作台")
    for section in ("home", "survey", "profile", "results"):
        st.page_link(PAGES[section], width="stretch")
    st.divider()
    st.caption("组员工具")
    st.page_link(PAGES["admin"], width="stretch")
    st.divider()
    with st.expander("保存与恢复", icon=":material/bookmark:"):
        st.caption("提交后自动保存。复制专属恢复码，重新打开网站后可继续本次出游。")
        st.code(code, language=None)
        with st.form("recover", border=False, clear_on_submit=True):
            recovery = st.text_input("用恢复码读取记录", max_chars=100)
            restore = st.form_submit_button("恢复记录")
        if restore:
            restored, run_id = storage.load_trip(recovery)
            if restored:
                for key in list(state):
                    if key != "admin_access":
                        del state[key]
                state.travel_code = recovery.strip()
                target = ("profile" if restored.get("recommendation_source") == "survey" else
                          "results" if run_id is not None else "survey" if restored.get("prefill") is not None
                          else "profile" if restored["answered"] else "home")
                st.switch_page(PAGES[target])
            else:
                st.warning("未找到记录，请核对恢复码。")
page.run()
