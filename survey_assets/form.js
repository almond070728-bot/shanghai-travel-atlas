export default function ({parentElement, data, setTriggerValue}) {
  const form = parentElement.querySelector("#survey");
  if (!form || form.dataset.ready) return;
  form.dataset.ready = "1";
  const {dimensions, choices, buildProfile} = window.ShanghaiSurvey;
  const el = id => form.querySelector("#" + id);
  const previous = data.previous;
  const prefill = previous ? null : data.prefill;
  const add = (parent, tag, text = "") => {
    const node = document.createElement(tag);
    node.textContent = text;
    parent.append(node);
    return node;
  };
  if (prefill != null) {
    const count = Object.keys(prefill).length;
    const intro = form.querySelector(".intro");
    intro.querySelector("p").textContent = count
      ? "根据你的描述，我帮你预选了 " + count + " 项出游偏好。每项都可以修改，确认后即可查看画像。"
      : "从目前的描述还无法确定具体偏好。请按这次出游的想法填写下面的题目。";
    form.querySelector(".steps").hidden = true;
  }
  for (const dim of dimensions) {
    for (const [key, prompt] of dim.items) {
      const field = add(el("questions"), "fieldset");
      add(field, "legend", prompt);
      const suggestion = prefill?.[key];
      if (prefill != null) {
        const hint = add(field, "p", "");
        hint.className = "preference-hint";
        const showHint = () => {
          const selected = field.querySelector("input:checked");
          if (!suggestion) {
            hint.textContent = selected ? "已自行填写" : "待你填写";
            return;
          }
          const level = choices.find(choice => choice.score === suggestion.score);
          const prefix = selected && selected.value !== level.id ? "你已修改，原预选为" : "根据你的描述预选为";
          if (suggestion.kind) {
            const type = suggestion.kind === "inferred" ? "按场景推测" : "默认预选";
            hint.textContent = (selected && selected.value !== level.id ? "已修改 · " : "") + type + " · " + suggestion.reason;
            return;
          }
          const source = suggestion.question ? "你回答“" + suggestion.question + "”时说" : "你的原话";
          hint.textContent = prefix + "「" + level.label + "」 · " + source + "：“" + suggestion.evidence + "”";
        };
        showHint();
        field.addEventListener("change", showHint);
      }
      const options = add(field, "div");
      options.className = "options";
      for (const choice of choices) {
        const label = add(options, "label");
        label.className = "choice";
        const radio = add(label, "input");
        radio.type = "radio";
        radio.name = key;
        radio.value = choice.id;
        radio.required = true;
        radio.checked = (previous?.answers[key] ?? suggestion?.score) === choice.score;
        add(label, "span", choice.label);
      }
    }
  }
  const time = el("time-choice");
  const duration = el("duration");
  const context = previous?.trip_context ?? data.context;
  if (context) {
    el("origin").value = context.origin ?? "";
    const minutes = context.total_minutes;
    time.value = minutes == null ? "" : [120, 240, 480].includes(minutes) ? String(minutes) : "custom";
    if (time.value === "custom") { el("hours").value = Math.floor(minutes / 60); el("minutes").value = minutes % 60; }
  }
  function update() {
    const total = el("questions").querySelectorAll("fieldset").length;
    const done = el("questions").querySelectorAll("input:checked").length;
    const responses = Object.fromEntries(new FormData(form));
    const leaders = done === total ? window.ShanghaiSurvey.leadingDimensions(responses, data.prefill ?? {}) : [];
    const tied = leaders.length > 1 && Object.values(responses).some(v => choices.some(c => c.id === v && c.score >= 3));
    const select = el("priority");
    el("priority-box").hidden = !tied;
    select.disabled = !tied;
    select.required = false;
    const signature = leaders.map(d => d.id).join("|");
    if (select.dataset.options !== signature) {
      const prior = select.value || previous?.priority || "";
      select.replaceChildren(new Option("选一项", ""), ...leaders.map(d => new Option(d.name, d.id)), new Option("这几项同样重要", "mixed"));
      select.value = prior && Array.from(select.options).some(o => o.value === prior) ? prior : "mixed";
      select.dataset.options = signature;
    }
    el("meter").max = total;
    el("meter").value = done;
    el("count").textContent = "已答 " + done + " / " + total;
    duration.hidden = time.value !== "custom";
    for (const input of duration.querySelectorAll("input")) input.disabled = duration.hidden;
  }
  update();
  form.addEventListener("change", update);
  form.addEventListener("submit", event => {
    event.preventDefault();
    const minutes = time.value === "custom" ? Number(el("hours").value) * 60 + Number(el("minutes").value) : time.value;
    if (time.value === "custom" && !minutes) { el("minutes").setCustomValidity("请输入大于零的时长"); el("minutes").reportValidity(); el("minutes").setCustomValidity(""); return; }
    const context = {origin: el("origin").value.trim() || null, total_minutes: minutes ? Number(minutes) : null};
    setTriggerValue("completed", buildProfile(Object.fromEntries(new FormData(form)), context, "questionnaire_v6", data.prefill ?? {}, el("priority-box").hidden ? "" : el("priority").value));
  });
}
