/* 独立、可重复挂载的公开问卷试看；不调用原平台提交接口。 */
(function () {
  "use strict";
  const instances = new Map();
  let serial = 0;

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== null && text !== undefined) node.textContent = text;
    return node;
  }

  function isVisible(question, answers) {
    const logic = question.visible_logic;
    if (!logic || !logic.length) return true;
    return logic.some(group => group.every(rule => {
      const answer = answers[rule.question_id];
      if (rule.type === "only_choose") return answer === rule.value;
      if (rule.type === "not_choose") return answer !== rule.value;
      return false;
    }));
  }

  function validateQuestion(question, answer) {
    if (question.type === 3) {
      return question.option.items.some(item => item.value === answer) ? "" : "请选择一项。";
    }
    if (question.type === 10) {
      const rows = question.option.items;
      const columns = question.option.columns;
      return rows.every(row => columns.some(column => answer?.[row.value] === column.value))
        ? "" : "请为每一行选择一项评价。";
    }
    if (question.type === 8) {
      for (const column of question.option.columns) {
        const value = String(answer?.[column.dataIndex] ?? "").trim();
        if (!value) return "请填写全部四个心理价位。";
        if (!new RegExp(column.regex).test(value)) return "心理价位请填写非负金额，例如9.9；金额可以相同。";
      }
      return "";
    }
    const value = String(answer ?? "").trim();
    if (!value) return question.required ? "请填写此题。" : "";
    if (question.option.regex && !new RegExp(question.option.regex).test(value)) {
      if (question.id === 10836480) return "请填写整百金额，例如2000、2500或3000。";
      if (question.id === 10836481) return "请填写0至120的整数。";
      if (question.id === 10836483) return "请填写4及以上的准确整数杯数。";
      if (question.id === 10836485) return "请填写1及以上的整数杯数。";
      if (question.option.regex.includes("[.]")) return "请填写非负金额，例如9.9。";
      return "请填写0及以上的整数杯数。";
    }
    return "";
  }

  function snapshotFor(state) {
    const visible = state.data.questions.filter(q => isVisible(q, state.answers));
    const answers = {};
    visible.forEach(q => {
      if (state.answers[q.id] !== undefined) answers[q.id] = state.answers[q.id];
    });
    return {
      mounted: true, instanceId: state.prefix, instanceCount: instances.size,
      surveyId: state.data.id, questionCount: state.data.questions.length,
      visibleCount: visible.length,
      answeredCount: visible.filter(q => !validateQuestion(q, state.answers[q.id])).length,
      visibleQuestionIds: visible.map(q => q.id),
      hiddenQuestionIds: state.data.questions.filter(q => !isVisible(q, state.answers)).map(q => q.id),
      submitted: state.submitted, submittedAt: state.submittedAt,
      answers: JSON.parse(JSON.stringify(answers)), errors: { ...state.errors },
      sourceUrl: state.data.source_url, submissionScope: "browser-preview"
    };
  }

  function createInput(state, question, key, label) {
    const input = element("input", "sjtu-survey-input");
    input.type = "text";
    input.inputMode = question.option.regex?.includes("[.]") || question.type === 8 ? "decimal" : "numeric";
    input.autocomplete = "off";
    input.dataset.question = String(question.id);
    if (key) input.dataset.answerKey = key;
    input.id = `${state.prefix}-${question.id}${key ? "-" + key : ""}`;
    input.name = input.id;
    input.setAttribute("aria-label", label || question.title);
    input.setAttribute("aria-required", String(question.required));
    input.setAttribute("aria-describedby", `${state.prefix}-${question.id}-description ${state.prefix}-${question.id}-error`);
    input.placeholder = question.hint || "请输入数字";
    return input;
  }

  function radio(state, question, value, title, key) {
    const label = element("label", "sjtu-survey-choice");
    const input = element("input");
    input.type = "radio";
    input.name = `${state.prefix}-${question.id}${key ? "-" + key : ""}`;
    input.value = value;
    input.setAttribute("aria-required", String(question.required));
    input.dataset.question = String(question.id);
    if (key) input.dataset.answerKey = key;
    input.setAttribute("aria-label", key ? `${question.option.items.find(row => row.value === key).title}：${title}` : title);
    input.setAttribute("aria-describedby", `${state.prefix}-${question.id}-error`);
    label.append(input, element("span", "", title));
    return label;
  }

  function createQuestion(state, question) {
    const fieldset = element("fieldset", "sjtu-survey-question");
    fieldset.dataset.surveyQuestion = String(question.id);
    const legend = element("legend", "sjtu-survey-question-title", question.title);
    if (question.required) {
      const mark = element("span", "sjtu-survey-required", " *");
      mark.setAttribute("aria-label", "必填");
      legend.append(mark);
    }
    const description = element("p", "sjtu-survey-description", question.description);
    description.id = `${state.prefix}-${question.id}-description`;
    fieldset.append(legend, description);
    if (question.type === 1) fieldset.append(createInput(state, question));
    if (question.type === 3) {
      const choices = element("div", "sjtu-survey-choices");
      question.option.items.forEach(item => choices.append(radio(state, question, item.value, item.title)));
      fieldset.append(choices);
    }
    if (question.type === 10) {
      const scroll = element("div", "sjtu-survey-matrix-scroll");
      scroll.tabIndex = 0;
      scroll.setAttribute("aria-label", `${question.title}评分表，可横向滚动`);
      const table = element("table", "sjtu-survey-matrix");
      const header = element("tr");
      const subject = element("th", "", "评价项目");
      subject.scope = "col";
      header.append(subject);
      question.option.columns.forEach(column => {
        const th = element("th", "", column.title);
        th.scope = "col";
        header.append(th);
      });
      const head = element("thead");
      head.append(header);
      const body = element("tbody");
      question.option.items.forEach(row => {
        const tr = element("tr");
        const heading = element("th", "", row.title);
        heading.scope = "row";
        tr.append(heading);
        question.option.columns.forEach(column => {
          const td = element("td");
          const choice = radio(state, question, column.value, column.title, row.value);
          choice.classList.add("sjtu-survey-matrix-choice");
          td.append(choice);
          tr.append(td);
        });
        body.append(tr);
      });
      table.append(head, body);
      scroll.append(table);
      fieldset.append(scroll);
    }
    if (question.type === 8) {
      const grid = element("div", "sjtu-survey-price-grid");
      question.option.columns.forEach(column => {
        const label = element("label", "sjtu-survey-price-label", column.title + "（元）");
        label.append(createInput(state, question, column.dataIndex, `${question.title}：${column.title}`));
        grid.append(label);
      });
      fieldset.append(grid);
    }
    const error = element("p", "sjtu-survey-error");
    error.id = `${state.prefix}-${question.id}-error`;
    error.setAttribute("aria-live", "polite");
    fieldset.append(error);
    state.views.set(question.id, { fieldset, error });
    return fieldset;
  }

  function update(state) {
    state.data.questions.forEach(question => {
      const view = state.views.get(question.id);
      const visible = isVisible(question, state.answers);
      view.fieldset.hidden = !visible;
      view.fieldset.disabled = !visible;
      if (!visible) delete state.errors[question.id];
      view.error.textContent = state.errors[question.id] || "";
      view.fieldset.dataset.invalid = state.errors[question.id] ? "true" : "false";
      view.fieldset.querySelectorAll("input").forEach(input => {
        input.setAttribute("aria-invalid", state.errors[question.id] ? "true" : "false");
      });
    });
    const summary = snapshotFor(state);
    state.progress.textContent = `已完成 ${summary.answeredCount} / ${summary.visibleCount} 题`;
    state.progress.setAttribute("aria-label", `${state.data.questions.length}题，根据回答当前显示${summary.visibleCount}题，已完成${summary.answeredCount}题`);
    state.bar.value = summary.answeredCount;
    state.bar.max = summary.visibleCount;
    state.root.dispatchEvent(new CustomEvent("sjtu-survey-change", { bubbles: true, detail: summary }));
  }

  function reset(state) {
    state.form.reset();
    state.answers = {};
    state.errors = {};
    state.submitted = false;
    state.submittedAt = null;
    state.success.hidden = true;
    state.form.hidden = false;
    state.status.textContent = "已重置，可以重新填写。";
    update(state);
    state.root.scrollTop = 0;
  }

  function mount(host, options = {}) {
    if (!host || typeof host.append !== "function") throw new TypeError("问卷试看需要一个有效的DOM容器。");
    cleanup(host);
    const data = window.__SJTU_SURVEY_DATA__;
    if (!data?.questions?.length) throw new Error("问卷数据尚未加载，请先加载survey-data.js。");
    const state = { host, data, prefix: `sjtu-survey-${++serial}`, answers: {}, errors: {}, views: new Map(), submitted: false, submittedAt: null };
    state.root = element("section", "sjtu-survey");
    state.root.dataset.embedded = String(options.embedded === true);
    state.root.setAttribute("aria-label", "问卷填写试看");
    const header = element("header", "sjtu-survey-header");
    header.append(element("span", "sjtu-survey-eyebrow", "填写试看 · 22题"), element("h2", "sjtu-survey-title", data.title));
    const intro = element("div", "sjtu-survey-intro");
    data.description.forEach(text => intro.append(element("p", "", text)));
    header.append(intro);
    const note = element("div", "sjtu-survey-scope");
    note.append(element("p", "", "这里可填写、检查必填项并体验提交反馈。试看结果仅保留在当前页面。"));
    const source = element("a", "sjtu-survey-source", "打开原问卷 ↗");
    source.href = data.source_url;
    source.target = "_blank";
    source.rel = "noopener noreferrer";
    note.append(source);
    header.append(note);
    state.form = element("form", "sjtu-survey-form");
    state.form.noValidate = true;
    data.questions.forEach(question => state.form.append(createQuestion(state, question)));
    const footer = element("footer", "sjtu-survey-footer");
    const meter = element("div", "sjtu-survey-meter");
    state.progress = element("span", "sjtu-survey-progress");
    state.bar = element("progress", "sjtu-survey-progress-bar");
    state.bar.setAttribute("aria-label", "填写进度");
    meter.append(state.progress, state.bar);
    const actions = element("div", "sjtu-survey-actions");
    const resetButton = element("button", "sjtu-survey-button", "重置");
    resetButton.type = "button";
    resetButton.dataset.surveyReset = "true";
    const submit = element("button", "sjtu-survey-button sjtu-survey-button-primary", "提交试看");
    submit.type = "submit";
    actions.append(resetButton, submit);
    state.status = element("p", "sjtu-survey-status");
    state.status.setAttribute("role", "status");
    footer.append(meter, actions, state.status);
    state.form.append(footer);
    state.success = element("div", "sjtu-survey-success");
    state.success.hidden = true;
    state.success.tabIndex = -1;
    state.success.setAttribute("role", "status");
    state.success.append(element("span", "sjtu-survey-success-mark", "✓"), element("h3", "", "试看提交成功"), element("p", "", "已完成当前适用题目的校验。此结果仅在本页面生效，原问卷平台未收到这份回答。"));
    state.receipt = element("p", "sjtu-survey-receipt");
    const successActions = element("div", "sjtu-survey-actions");
    const edit = element("button", "sjtu-survey-button", "继续修改");
    edit.type = "button";
    edit.dataset.surveyEdit = "true";
    const again = element("button", "sjtu-survey-button", "重新填写");
    again.type = "button";
    again.dataset.surveyReset = "true";
    successActions.append(edit, again, source.cloneNode(true));
    state.success.append(state.receipt, successActions);
    state.root.append(header, state.form, state.success);
    state.onInput = event => {
      const input = event.target;
      const id = Number(input.dataset?.question);
      if (!id) return;
      const key = input.dataset.answerKey;
      if (key) state.answers[id] = { ...(state.answers[id] || {}), [key]: input.value };
      else state.answers[id] = input.value;
      if (state.errors[id]) {
        const question = data.questions.find(q => q.id === id);
        const error = validateQuestion(question, state.answers[id]);
        if (error) state.errors[id] = error;
        else delete state.errors[id];
      }
      state.status.textContent = "";
      update(state);
    };
    state.onClick = event => {
      if (event.target.closest("[data-survey-reset]")) reset(state);
      if (event.target.closest("[data-survey-edit]")) {
        state.submitted = false;
        state.submittedAt = null;
        state.success.hidden = true;
        state.form.hidden = false;
        update(state);
        state.root.scrollTop = 0;
      }
    };
    state.onSubmit = event => {
      event.preventDefault();
      state.errors = {};
      data.questions.filter(q => isVisible(q, state.answers)).forEach(question => {
        const error = validateQuestion(question, state.answers[question.id]);
        if (error) state.errors[question.id] = error;
      });
      update(state);
      const invalidIds = Object.keys(state.errors);
      if (invalidIds.length) {
        state.status.textContent = `还有 ${invalidIds.length} 题需要填写或修改，已定位第一题。`;
        const first = state.views.get(Number(invalidIds[0])).fieldset;
        first.scrollIntoView({ block: "center", behavior: "auto" });
        first.querySelector("input")?.focus({ preventScroll: true });
        return;
      }
      state.submitted = true;
      state.submittedAt = new Date().toISOString();
      state.receipt.textContent = `问卷 ${data.id} · 完成 ${snapshotFor(state).visibleCount} 题 · 本浏览器试看`;
      state.form.hidden = true;
      state.success.hidden = false;
      state.root.scrollTop = 0;
      state.success.focus({ preventScroll: true });
      update(state);
    };
    state.root.addEventListener("input", state.onInput);
    state.root.addEventListener("change", state.onInput);
    state.root.addEventListener("click", state.onClick);
    state.form.addEventListener("submit", state.onSubmit);
    instances.set(host, state);
    host.append(state.root);
    update(state);
    return { cleanup: () => cleanup(host), snapshot: () => snapshotFor(state), reset: () => reset(state) };
  }

  function cleanup(host) {
    const targets = host ? [instances.get(host)].filter(Boolean) : Array.from(instances.values());
    targets.forEach(state => {
      state.root.removeEventListener("input", state.onInput);
      state.root.removeEventListener("change", state.onInput);
      state.root.removeEventListener("click", state.onClick);
      state.form.removeEventListener("submit", state.onSubmit);
      state.root.remove();
      instances.delete(state.host);
    });
  }

  function snapshot(host) {
    const state = host ? instances.get(host) : Array.from(instances.values()).at(-1);
    return state ? snapshotFor(state) : { mounted: false, instanceCount: instances.size };
  }

  window.__SJTU_SURVEY_PREVIEW__ = { mount, cleanup, snapshot };
})();
