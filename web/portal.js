/* Staff portal: one shared incident board. Buttons follow the role, and the server checks every action again. */
"use strict";
let me = null, tab = "", page = 1, filters = {};
const responder = () => ["organization", "municipality"].includes(me.role);
const KIND = {organization: "مؤسسة إنسانية", municipality: "بلدية", response_team: "فريق استجابة"};
const ROLE = {organization: "مؤسسة", municipality: "بلدية", coordinator: "منسق مخيم", admin: "مدير النظام"};

/* ---- One small dialog for every question: reasons, corrections and admin forms ---- */
function ask(title, fields, submitLabel = "تأكيد", note = "") {
  return new Promise(resolve => {
    const box = $("#ask");
    const input = f => {
      if (f.type === "choices") return h("div", {}, h("b", {}, f.label), h("div", {class: "tiles plain"}, f.options.map(([value, text]) =>
        tile("checkbox", f.name, value, f.name === "categories" && value, text, f.value?.includes(value)))));
      const common = {name: f.name, required: f.required !== false};
      if (f.type === "check") return h("label", {}, h("input", {type: "checkbox", name: f.name, checked: f.value}), f.label);
      if (f.type === "select") {
        const select = h("select", common, f.options.map(([value, text]) => h("option", {value}, text)));
        select.value = f.value ?? f.options[0]?.[0] ?? "";
        return h("label", {}, f.label, select);
      }
      if (f.type === "textarea") return h("label", {}, f.label, h("textarea", {...common, rows: 3, maxlength: 300, minlength: common.required ? 3 : null}));
      return h("label", {}, f.label, h("input", {...common, type: f.type || "text", value: f.value ?? "", dir: f.ltr && "ltr", autocomplete: f.type === "password" ? "new-password" : "off"}));
    };
    const done = value => { box.onclose = null; box.close(); resolve(value); };
    const formNode = h("form", {onsubmit: event => {
      event.preventDefault();
      const data = {};
      for (const f of fields) {
        const node = formNode.elements[f.name];
        data[f.name] = f.type === "choices" ? [...formNode.querySelectorAll(`[name=${f.name}]:checked`)].map(n => f.number ? +n.value : n.value)
          : f.type === "check" ? node.checked : f.number ? (node.value ? +node.value : null) : node.value.trim();
      }
      done(data);
    }}, fields.map(input), h("div", {class: "actions"}, h("button", {class: "primary"}, submitLabel), h("button", {type: "button", onclick: () => done(null)}, "إلغاء")));
    show(box, h("h2", {id: "ask-title"}, title), note && h("p", {class: "hint"}, note), formNode);
    box.onclose = () => resolve(null);
    box.showModal();
  });
}
const REASON = {name: "reason", label: "السبب", type: "textarea"}, NOTE = {name: "note", label: "ملاحظة (اختياري)", type: "textarea", required: false};

/* ---- Session ---- */
$("#login-form").onsubmit = event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.target));
  run(event.submitter, async () => {
    token = (await api("/auth/login", {method: "POST", body: data})).access_token;
    sessionStorage.setItem("token", token);
    event.target.reset();
    await openPortal();
  });
};
function endSession(text) {
  token = ""; me = null; tab = ""; sessionStorage.removeItem("token");
  $("#detail").close(); $("#ask").close();
  show($("#view")); $("#portal").hidden = true; $("#login-form").hidden = false;
  $("#portal-link").textContent = "دخول المؤسسات";
  if (text) message(text);
}
window.addEventListener("session-ended", () => endSession("انتهت الجلسة. سجّل الدخول من جديد."));
$("#logout").onclick = event => run(event.currentTarget, async () => { await api("/auth/logout", {method: "POST"}); endSession("تم تسجيل الخروج."); });
$("#my-account").onclick = async () => {
  const data = await ask("حسابي", [{name: "full_name", label: "الاسم", value: me.full_name || ""}, {name: "current_password", label: "كلمة المرور الحالية", type: "password"},
    {name: "new_password", label: "كلمة مرور جديدة (اختياري)", type: "password", required: false}], "حفظ", "كلمة المرور الجديدة: 12 حرفًا على الأقل مع حرف كبير وصغير ورقم ورمز.");
  if (!data) return;
  if (!data.new_password) delete data.new_password;
  run(null, async () => {
    const result = await api("/account", {method: "PUT", body: data});
    result.login_again ? endSession("تغيّرت كلمة المرور. سجّل الدخول بها.") : (message("حُفظت البيانات."), openPortal());
  });
};

const TABS = {
  responder: [["wanted", "مشاكل نتابعها", {interests: true, available: true}], ["areas", "الوضع حسب المنطقة"], ["all", "كل المشاكل", {}], ["mine", "نعمل عليها", {mine: true}]],
  coordinator: [["pending", "بانتظار المراجعة", {status: "pending"}], ["areas", "الوضع في المخيم"], ["active", "الحوادث النشطة", {status: "active"}], ["resolved", "بانتظار الإغلاق", {status: "Resolved"}], ["all", "كل الحوادث", {}]],
  admin: [["requests", "طلبات التسجيل"], ["statistics", "الإحصائيات"], ["areas", "الوضع حسب المنطقة"], ["all", "الحوادث", {}], ["institutions", "المؤسسات"], ["users", "الحسابات"], ["camps", "المخيمات"], ["categories", "الفئات"], ["audit", "سجل التدقيق"]],
};
const myTabs = () => TABS[responder() ? "responder" : me.role];
async function openPortal() {
  if (!token) return;
  me = await api("/account");
  $("#login-form").hidden = true; $("#portal").hidden = false;
  $("#portal-link").textContent = "لوحة العمل";
  $("#who").textContent = me.institution?.name || me.camp || "إدارة النظام";
  $("#who-detail").textContent = `${me.full_name || me.username}، ${me.institution ? KIND[me.institution.kind] : ROLE[me.role]}` +
    (me.institution ? `. النطاق: ${me.institution.camps.length === options.camps.length ? "كل قطاع غزة" : me.institution.camps.map(c => c.name).join("، ")}` : "");
  if (!myTabs().some(([id]) => id === tab)) tab = myTabs()[0][0];
  openTab(tab);
  loadBell();
}
window.addEventListener("page", event => { if (event.detail === "portal" && token) run(null, openPortal); });
function openTab(id, preset = {}) {
  tab = id; page = 1; filters = preset;
  show($("#tabs"), myTabs().map(([key, label]) => h("button", {role: "tab", "aria-selected": String(key === tab), onclick: () => openTab(key)}, label)));
  const base = myTabs().find(([key]) => key === tab)[2];
  run(null, () => base ? board(base) : tab === "areas" ? areas() : ADMIN[tab]());
}

async function loadBell() {
  const data = await api("/notifications").catch(() => null);
  if (!data) return;
  show($("#bell"), icon("bell"), data.unread ? `الإشعارات (${data.unread})` : "الإشعارات");
  $("#bell").onclick = async () => {
    show($("#detail"), head("الإشعارات"), data.items.length ? h("ul", {class: "log"}, data.items.map(n => h("li", {},
      n.incident_id ? h("button", {class: "link", onclick: () => detail(n.incident_id)}, n.message) : n.message, h("time", {}, when(n.at))))) : h("p", {class: "empty"}, "لا توجد إشعارات."));
    if (!$("#detail").open) $("#detail").showModal();
    await api("/notifications/read", {method: "POST"}); loadBell();
  };
}

/* ---- The problems this institution follows ---- */
function interestBar() {
  return h("div", {class: "interests"}, h("b", {}, "نتابع: "), me.institution.categories.map(code => h("span", {class: "tag"}, icon(code), categoryName(code))), h("button", {onclick: chooseInterests}, "تغيير ما نتابعه"));
}
async function chooseInterests() {
  const list = options.categories.filter(c => c.active && (me.role !== "municipality" || c.municipal));
  const data = await ask("ما المشاكل التي تريدون متابعتها؟", [{name: "categories", label: "اختاروا الأنواع التي تستطيع مؤسستكم معالجتها", type: "choices", value: me.institution.categories, options: list.map(c => [c.code, c.name])}],
    "حفظ", "تصلكم إشعارات هذه الأنواع وتظهر أولًا. تستطيعون دائمًا رؤية بقية المشاكل في «كل المشاكل».");
  if (!data) return;
  if (!data.categories.length) return message("اختاروا نوعًا واحدًا على الأقل.", true);
  run(null, async () => { await api("/account/interests", {method: "PUT", body: data}); me.institution.categories = data.categories; message("حُفظت الأنواع التي تتابعونها."); openTab(tab); });
}

/* ---- What is happening in every area, and who is working on what ---- */
async function areas(onlyInterests = false) {
  const data = await api("/incidents/overview" + (onlyInterests ? "?interests=true" : "")), governorates = [...new Set(data.camps.map(c => c.governorate))];
  const count = (value, label, cls = "") => h("span", {class: "count " + cls}, h("b", {}, String(value)), label);
  const camp = c => h("li", {class: "area"}, h("div", {}, h("h3", {}, c.camp), h("div", {class: "counts"}, count(c.active, "مشكلة نشطة"), count(c.high, "أولوية عالية", c.high ? "hot" : ""), count(c.waiting, "بلا جهة تعمل عليها"), count(c.in_progress, "يجري العمل عليها"))),
    h("div", {class: "tags"}, c.categories.slice(0, 6).map(x => h("button", {class: "tag", onclick: () => openTab("all", {camp_id: String(c.camp_id), category: x.code})}, icon(x.code), `${categoryName(x.code)} (${x.count})`))),
    h("button", {onclick: () => openTab("all", {camp_id: String(c.camp_id)})}, "عرض المشاكل"));
  show($("#view"), responder() && h("label", {}, h("input", {type: "checkbox", checked: onlyInterests, onchange: e => run(null, () => areas(e.target.checked))}), "المشاكل التي نتابعها فقط"),
    data.camps.length ? h("div", {class: "areas"}, me.role !== "coordinator" && gazaMap(data.camps, c => openTab("all", {camp_id: String(c.camp_id)})),
      h("div", {}, governorates.map(g => [h("h2", {}, g), h("ul", {class: "incidents"}, data.camps.filter(c => c.governorate === g).map(camp))]))) : h("p", {class: "empty"}, "لا توجد مشاكل نشطة الآن."),
    h("h2", {class: "who"}, responder() ? "ما تعمل عليه مؤسستكم" : "من يعمل على ماذا؟"),
    data.workers.length ? h("div", {class: "workers"}, data.workers.map(w => h("section", {}, h("h3", {}, w.institution), h("p", {class: "hint"}, `${KIND[w.kind]}، تعمل على ${w.incidents.length}`),
      h("ul", {class: "log"}, w.incidents.map(i => h("li", {}, h("button", {class: "link", onclick: () => detail(i.id)}, i.title), h("time", {}, `${i.camp}، ${i.priority_score}/10`))))))) : h("p", {class: "empty"}, responder() ? "لم تبدأ مؤسستكم العمل على أي مشكلة بعد." : "لم تبدأ أي جهة العمل بعد."));
}

/* ---- Incident board ---- */
async function board(base) {
  const select = (name, label, list) => {
    const node = h("select", {onchange: () => { filters[name] = node.value; page = 1; run(null, load); }}, h("option", {value: ""}, "الكل"), list.map(([v, t]) => h("option", {value: v}, t)));
    if (filters[name]) node.value = filters[name];
    return h("label", {}, label, node);
  };
  let typing;
  const search = h("label", {}, "بحث", h("input", {type: "search", placeholder: "مثال: صرف صحي، جباليا", value: filters.q || "", maxlength: 100,
    oninput: e => { clearTimeout(typing); typing = setTimeout(() => { filters.q = e.target.value.trim(); page = 1; run(null, load); }, 400); }}));
  const camps = options.camps.filter(c => !me.institution || me.institution.camps.some(m => m.id === c.id)), owners = new Map();
  const list = h("div", {}), ownerSelect = select("institution_id", "الجهة المسؤولة", []);
  show($("#view"), base.interests && interestBar(), h("details", {open: innerWidth > 700}, h("summary", {}, "بحث وتصفية"), h("div", {class: "filters"}, search,
    me.role !== "coordinator" && [select("governorate", "المحافظة", [...new Set(camps.map(c => c.governorate))].map(g => [g, g])), select("camp_id", "المخيم", camps.map(c => [c.id, c.name]))],
    select("category", "الفئة", options.categories.map(c => [c.code, c.name])), select("level", "مستوى الخطورة", Object.entries(LEVEL)),
    select("min_score", "الأولوية من", [3, 5, 6, 7, 8, 9, 10].map(n => [n, n + " فأكثر"])),
    !base.status && !base.available && select("status", "الحالة", Object.entries(STATUS)), !responder() && ownerSelect,
    me.role === "coordinator" && select("needs_review", "مراجعة التصنيف", [["true", "يحتاج مراجعة"]]))), list);
  async function load() {
    const query = new URLSearchParams({page, page_size: 15});
    for (const [key, value] of Object.entries({...filters, ...base})) if (value !== "") query.set(key, value);
    if (!list.children.length) show(list, h("p", {class: "hint"}, "جارٍ التحميل…"));
    const data = await api("/incidents?" + query);
    for (const row of data.items) if (row.institution_id && !owners.has(row.institution_id)) {
      owners.set(row.institution_id, row.institution);
      ownerSelect.querySelector("select").append(h("option", {value: row.institution_id}, row.institution));
    }
    const pages = Math.max(1, Math.ceil(data.total / data.page_size));
    show(list, h("p", {class: "hint"}, `${data.total} مشكلة، الأعلى أولوية أولًا`),
      data.items.length ? h("ul", {class: "incidents"}, data.items.map(row)) : h("p", {class: "empty"}, base.interests ? "لا توجد مشاكل جديدة في الأنواع التي تتابعونها. راجعوا «كل المشاكل» أو أضيفوا أنواعًا أخرى." : "لا توجد مشاكل هنا الآن."),
      pages > 1 && h("div", {class: "pager"}, h("button", {disabled: page <= 1, onclick: () => { page--; run(null, load); }}, "السابق"), `${page} من ${pages}`,
        h("button", {disabled: page >= pages, onclick: () => { page++; run(null, load); }}, "التالي")));
  }
  refresh = load;
  await load();
}
let refresh = async () => {};
function row(i) {
  return h("li", {class: "incident " + i.priority_level + (i.taken && !i.mine && responder() ? " taken" : "")}, h("span", {class: "picture"}, icon(i.category)),
    h("div", {class: "what"}, h("h2", {}, h("button", {onclick: () => detail(i.id)}, i.title)),
      h("p", {class: "with-icon"}, icon("pin"), h("span", {}, `${i.camp}، ${i.neighborhood}، ${i.landmark}`)),
      h("p", {class: "with-icon"}, icon("people"), h("span", {}, `${categoryName(i.category)}: ${i.report_count} بلاغ من ${i.distinct_reporters} مواطن. أول بلاغ ${when(i.created_at)}`)), tags(i)),
    h("div", {class: "decide"}, scale(i.priority_score), h("div", {class: "actions"}, i.can_claim && h("button", {class: "primary", onclick: e => act(e.currentTarget, i.id, "claim")}, "سنعمل عليها"),
      h("button", {onclick: () => detail(i.id)}, "التفاصيل"))));
}
const ownerText = i => { const done = ["Resolved", "Closed"].includes(i.status); return i.mine ? (done ? "عالجتموها" : "تعملون عليها") : i.institution ? (done ? "عالجتها: " : "تعمل عليها: ") + i.institution : done ? "عالجتها جهة أخرى" : "تعمل عليها جهة أخرى"; };
const tags = i => h("div", {class: "tags"}, i.immediate_danger && h("span", {class: "tag alarm"}, "خطر فوري"), levelTag(i.priority_score), h("span", {class: "tag"}, STATUS[i.status]),
  i.taken && h("span", {class: "tag owner"}, ownerText(i)), !i.verified && i.status !== "Rejected" && h("span", {class: "tag"}, "لم يتحقق منها المنسق بعد"), i.status === "In Progress" && i.started && h("span", {class: "tag"}, "بدأ التنفيذ"),
  i.claim_status === "ReleaseRequested" && h("span", {class: "tag level Medium"}, "طلب تحرير معلّق"), i.needs_review && me.role === "coordinator" && h("span", {class: "tag level Medium"}, "راجع التصنيف"));

async function act(button, id, action, body) {
  await run(button, async () => { await api(`/incidents/${id}/${action}`, {method: "POST", body}); message("تم الحفظ."); });
  loadBell(); await run(null, refresh);
  if ($("#detail").open) run(null, () => detail(id));
}

/* ---- Incident details and actions ---- */
const head = (title, extra, picture) => h("div", {class: "dialog-head"}, h("div", {}, h("h2", {id: "detail-title", class: "with-icon"}, picture && icon(picture), title), extra), h("button", {onclick: () => $("#detail").close()}, "إغلاق"));
async function detail(id) {
  const i = await run(null, () => api("/incidents/" + id));
  if (!i) return;
  const fact = (label, value) => value && h("div", {}, h("dt", {}, label), h("dd", {}, value));
  show($("#detail"), head(i.title, tags(i), i.category), h("div", {class: "big"}, scale(i.priority_score)), h("p", {}, i.risk_explanation),
    h("div", {class: "actions"}, buttons(i)),
    i.release_reason && h("p", {class: "notice"}, "سبب طلب التحرير: " + i.release_reason),
    i.related_incident_id && h("p", {class: "notice"}, "قد تكون هذه المشكلة نفسها في ", h("button", {class: "link", onclick: () => detail(i.related_incident_id)}, "الحادثة " + i.related_incident_id), ". قارن بينهما ثم انقل البلاغ إن لزم."),
    h("dl", {class: "facts"}, fact("رقم الحادثة", String(i.id)), fact("الفئة", categoryName(i.category)), fact("المخيم", i.camp), fact("الحي", i.neighborhood), fact("أقرب معلم", i.landmark),
      fact("البلاغات", String(i.report_count)), fact("مواطنون مختلفون", String(i.distinct_reporters)), fact("الدرجة الأساسية", String(i.base_score)), fact("زيادة التكرار", "+" + i.repetition_bonus),
      fact("الجهة المسؤولة", i.taken && ownerText(i)), fact("آخر تحديث", when(i.updated_at)), fact("وقت المعالجة", when(i.resolved_at))),
    i.reports.length > 0 && [h("h3", {}, "البلاغات"), i.reports.map(r => reportRow(r, i))],
    h("h3", {}, "سجل الحالة"), h("ul", {class: "log"}, i.status_history.map(s => h("li", {}, STATUS[s.status] + (s.note ? ": " + s.note : ""), h("time", {}, when(s.at))))),
    h("h3", {}, "سجل درجة الأولوية"), h("ul", {class: "log"}, i.score_history.map(s => h("li", {}, `${s.score} من 10 (${s.reporters} مواطن): ${s.reason}`, h("time", {}, when(s.at))))));
  if (!$("#detail").open) $("#detail").showModal();
}
function buttons(i) {
  const button = (label, action, kind = "") => h("button", {class: kind, onclick: action}, label), list = [];
  const post = (action, body) => e => act(e.currentTarget, i.id, action, body);
  const askThen = (title, fields, action, make) => async () => { const data = await ask(title, fields); if (data) act(null, i.id, action, make(data)); };
  if (i.can_claim) list.push(button("سنعمل عليها", post("claim"), "primary"));
  if (i.mine && i.claim_status === "Active") {
    if (!i.started) list.push(button("بدء التنفيذ", post("start"), "primary"));
    list.push(button("تمت المعالجة", askThen("تأكيد معالجة الحادثة", [NOTE], "resolve", d => d), i.started ? "primary" : ""),
      button("طلب تحرير أو إعادة إسناد", askThen("طلب تحرير الحادثة", [REASON], "release", d => d)));
  }
  if (me.role === "coordinator" || (i.mine && i.status === "In Progress")) list.push(button("بيانات التواصل", () => run(null, async () => {
    const people = await api(`/incidents/${i.id}/contacts`);
    await ask("بيانات التواصل", [], "تم", people.length ? people.map(p => `${p.name || "غير متاح"}: ${p.phone || "غير متاح"}`).join(" | ") : "لا توجد بيانات تواصل.");
  })));
  if (me.role === "coordinator") {
    const status = (label, action, kind, reason) => button(label, reason ? askThen(label, [REASON], "status", d => ({action, note: d.reason})) : post("status", {action}), kind);
    if (i.status === "Submitted") list.push(status("بدء المراجعة", "review"));
    if (["Submitted", "Under Review"].includes(i.status)) list.push(status("اعتماد وفتح للاستجابة", "approve", "primary"));
    if (["Open", "In Progress"].includes(i.status) && !i.verified) list.push(status("تأكيد صحة الحادثة", "verify", "primary"));
    if (["Submitted", "Under Review", "Open"].includes(i.status)) list.push(status("رفض", "reject", "danger", true));
    if (i.status === "Resolved") list.push(status("إغلاق نهائي", "close", "primary"));
    if (["Resolved", "Closed", "Rejected"].includes(i.status)) list.push(status("إعادة فتح", "reopen", "", true));
    if (i.claim_status === "ReleaseRequested") list.push(button("قبول التحرير", askThen("قبول التحرير وإعادة الفتح", [NOTE], "release/decision", d => ({approve: true, note: d.note})), "primary"),
      button("رفض التحرير", askThen("رفض طلب التحرير", [NOTE], "release/decision", d => ({approve: false, note: d.note}))));
    if (i.claim_status === "Active") list.push(button("سحب الإسناد", askThen("سحب الإسناد من المؤسسة", [REASON], "release/decision", d => ({approve: true, note: d.reason})), "danger"));
    list.push(button("تصحيح البيانات", async () => {
      const data = await ask("تصحيح بيانات الحادثة", [{name: "title", label: "العنوان", value: i.title}, {name: "category", label: "الفئة", type: "select", value: i.category, options: options.categories.map(c => [c.code, c.name])},
        {name: "neighborhood", label: "الحي", value: i.neighborhood}, {name: "landmark", label: "أقرب معلم", value: i.landmark}, REASON], "حفظ", "درجة الأولوية تُحسب تلقائيًا ولا يمكن كتابتها.");
      if (!data) return;
      for (const key of ["title", "category", "neighborhood", "landmark"]) if (data[key] === i[key]) delete data[key];
      await run(null, async () => { await api("/incidents/" + i.id, {method: "PUT", body: data}); message("تم الحفظ."); }); refresh(); detail(i.id);
    }));
  }
  return list;
}
function reportRow(r, incident) {
  const change = async (path, body, options_ = {}) => {
    const result = await run(null, async () => { const answer = await api(`/reports/${r.id}${path}`, {method: "POST", body, ...options_}); message("تم الحفظ."); return answer || {}; });
    if (!result) return;
    await run(null, refresh);
    result.incident_id || incident.report_count > 1 ? detail(result.incident_id || incident.id) : $("#detail").close();
  };
  const level = (l, d) => LEVEL[l] + (d ? " مع خطر فوري" : "");
  return h("article", {class: "report"}, h("b", {}, r.title), h("p", {}, r.description), h("p", {class: "hint"}, `الموقع: ${r.location}، أقرب معلم: ${r.landmark}. ${when(r.created_at)}`),
    me.role === "coordinator" && [
      h("p", {class: "hint"}, `بلاغ رقم ${r.id}. التصنيف التلقائي: ${level(r.predicted_level, r.predicted_danger)}${r.confidence == null ? "" : `، ثقة ${Math.round(r.confidence * 100)}%`}` +
        (r.corrected_level ? `. تصحيح بشري: ${level(r.corrected_level, r.corrected_danger)}` : "") + (r.checks.length ? `. تنبيه: ${r.checks.join("، ")}` : "") + (r.rejected ? ". هذا البلاغ مرفوض." : "")),
      !r.rejected && h("div", {class: "actions"},
        h("button", {onclick: async () => { const d = await ask("مراجعة التصنيف", [{name: "level", label: "المستوى الصحيح", type: "select", value: r.corrected_level || r.predicted_level, options: Object.entries(LEVEL)},
          {name: "immediate_danger", label: "يوجد خطر فوري على الحياة", type: "check", value: r.corrected_danger ?? r.predicted_danger}, REASON], "حفظ", "تبقى نتيجة النظام محفوظة بجانب تصحيحك."); if (d) change("/correction", d); }}, "مراجعة التصنيف"),
        h("button", {onclick: async () => { const d = await ask("نقل البلاغ", [{name: "incident_id", label: "رقم الحادثة الهدف (اتركه فارغًا لفصله في حادثة جديدة)", type: "number", number: true, required: false}, REASON]); if (d) change("/move", d); }}, "نقل أو فصل"),
        h("button", {class: "danger", onclick: async () => { const d = await ask("رفض البلاغ", [REASON]); if (d) change("/reject", d); }}, "رفض البلاغ"),
        h("button", {class: "danger", onclick: async () => { const d = await ask("حذف البلاغ نهائيًا", [REASON], "حذف", "يُحذف البلاغ وبيانات صاحبه، ويبقى قيد في سجل التدقيق."); if (d) change("?reason=" + encodeURIComponent(d.reason), undefined, {method: "DELETE"}); }}, "حذف"))]);
}

/* ---- Administration ---- */
function table(title, addLabel, onAdd, columns, rows, onEdit) {
  show($("#view"), h("div", {class: "portal-head"}, h("h2", {}, title), addLabel && h("button", {class: "primary", onclick: onAdd}, addLabel)),
    h("div", {class: "scroll"}, h("table", {class: "data"}, h("thead", {}, h("tr", {}, columns.map(([label]) => h("th", {}, label)), onEdit && h("th", {}))),
      h("tbody", {}, rows.map(row => h("tr", {}, columns.map(([, get]) => h("td", {}, get(row) ?? "")), onEdit && h("td", {}, h("button", {onclick: () => onEdit(row)}, "تعديل"))))))));
}
async function save(path, id, data, again) {
  await run(null, async () => {
    await api(`/admin/${path}${id == null ? "" : "/" + id}`, {method: id == null ? "POST" : "PUT", body: data});
    options = await api("/public/options"); message("تم الحفظ."); await again();
  });
}
const active = row => row.active ? "مفعّل" : "موقوف", ACTIVE = row => ({name: "active", label: "مفعّل", type: "check", value: row.active ?? true});
const APPROVAL = {Pending: "بانتظار الموافقة", Approved: "مقبولة", Rejected: "مرفوضة"};
const ADMIN = {
  statistics: () => loadStats(),
  async requests() {
    const [rows, camps] = await Promise.all([api("/admin/institutions"), api("/admin/camps")]), waiting = rows.filter(r => r.approval === "Pending");
    const decide = (row, approve) => async () => {
      const d = await ask(approve ? `قبول ${row.name}` : `رفض ${row.name}`, [approve ? NOTE : {...REASON, name: "note"}], approve ? "قبول" : "رفض");
      if (d) await run(null, async () => { await api(`/admin/institutions/${row.id}/decision`, {method: "POST", body: {approve, note: d.note}}); message(approve ? "قُبلت المؤسسة." : "رُفض الطلب."); await ADMIN.requests(); });
    };
    show($("#view"), h("h2", {}, "مؤسسات تنتظر الموافقة"), waiting.length ? waiting.map(row => h("article", {class: "receipt request"}, h("h3", {}, row.name), h("p", {class: "hint"}, KIND[row.kind]), h("p", {}, row.about),
      h("p", {}, "المناطق: " + (row.camp_ids.length === camps.filter(c => c.active).length ? "كل قطاع غزة" : row.camp_ids.map(id => camps.find(c => c.id === id)?.name).join("، "))),
      h("div", {class: "tags"}, row.categories.map(code => h("span", {class: "tag"}, icon(code), categoryName(code)))),
      h("p"), h("div", {class: "actions"}, h("button", {class: "primary", onclick: decide(row, true)}, "قبول المؤسسة"), h("button", {class: "danger", onclick: decide(row, false)}, "رفض")))) : h("p", {class: "empty"}, "لا توجد طلبات تسجيل الآن."));
  },
  async camps() {
    const rows = await api("/admin/camps");
    const edit = async (row = {}) => { const d = await ask(row.id ? "تعديل مخيم" : "مخيم جديد", [{name: "code", label: "الرمز (مثل ABC-01)", value: row.code, ltr: true}, {name: "name", label: "الاسم", value: row.name},
      {name: "governorate", label: "المحافظة", value: row.governorate}, ACTIVE(row)], "حفظ"); if (d) save("camps", row.id, d, ADMIN.camps); };
    table("المخيمات والنطاق الجغرافي", "إضافة مخيم", () => edit(), [["الرمز", r => r.code], ["الاسم", r => r.name], ["المحافظة", r => r.governorate], ["الحالة", active]], rows, edit);
  },
  async categories() {
    const edit = async (row = {}) => { const d = await ask(row.code ? "تعديل فئة" : "فئة جديدة", [!row.code && {name: "code", label: "الرمز بالإنجليزية", ltr: true}, {name: "name", label: "الاسم", value: row.name},
      {name: "municipal", label: "ضمن اختصاص البلديات", type: "check", value: row.municipal}, ACTIVE(row)].filter(Boolean), "حفظ", row.code ? "" : "لا يقترح النظام الفئات الجديدة تلقائيًا، لكن يستطيع المواطن اختيارها.");
      if (d) save("categories", row.code, {...d, code: row.code || d.code}, ADMIN.categories); };
    table("الفئات", "إضافة فئة", () => edit(), [["الاسم", r => r.name], ["الرمز", r => r.code], ["بلدية", r => r.municipal ? "نعم" : "لا"], ["الحالة", active]], options.categories, edit);
  },
  async institutions() {
    const [rows, camps] = await Promise.all([api("/admin/institutions"), api("/admin/camps")]);
    const edit = async (row = {}) => { const d = await ask(row.id ? "تعديل مؤسسة" : "مؤسسة جديدة", [{name: "name", label: "الاسم", value: row.name}, {name: "code", label: "الرمز بالإنجليزية", value: row.code, ltr: true},
      {name: "kind", label: "النوع", type: "select", value: row.kind, options: Object.entries(KIND)}, {name: "camp_ids", label: "المخيمات المخوّلة", type: "choices", number: true, value: row.camp_ids, options: camps.map(c => [c.id, c.name])},
      {name: "categories", label: "المشاكل التي تتابعها", type: "choices", value: row.categories, options: options.categories.map(c => [c.code, c.name + (c.municipal ? " (بلدي)" : "")])}, ACTIVE(row)], "حفظ"); if (d) save("institutions", row.id, d, ADMIN.institutions); };
    table("المؤسسات والبلديات", "إضافة مؤسسة", () => edit(), [["الاسم", r => r.name], ["النوع", r => KIND[r.kind]], ["المخيمات", r => r.camp_ids.map(id => camps.find(c => c.id === id)?.name).join("، ")],
      ["المشاكل التي تتابعها", r => r.categories.map(categoryName).join("، ")], ["التسجيل", r => APPROVAL[r.approval]], ["الحالة", active]], rows, edit);
  },
  async users() {
    const [rows, places, camps] = await Promise.all([api("/admin/users"), api("/admin/institutions"), api("/admin/camps")]);
    const edit = async (row = {}) => { const d = await ask(row.id ? "تعديل حساب" : "حساب جديد", [{name: "username", label: "اسم المستخدم", value: row.username, ltr: true}, {name: "full_name", label: "الاسم", value: row.full_name},
      {name: "role", label: "الدور", type: "select", value: row.role, options: Object.entries(ROLE)}, {name: "institution_id", label: "المؤسسة (لدور مؤسسة أو بلدية)", type: "select", number: true, required: false, value: row.institution_id ?? "", options: [["", "بدون"], ...places.map(p => [p.id, p.name])]},
      {name: "camp_id", label: "المخيم (لدور المنسق)", type: "select", number: true, required: false, value: row.camp_id ?? "", options: [["", "بدون"], ...camps.map(c => [c.id, c.name])]},
      {name: "password", label: row.id ? "كلمة مرور جديدة (اختياري)" : "كلمة المرور", type: "password", required: !row.id}, ACTIVE(row)], "حفظ", "كلمة المرور: 12 حرفًا على الأقل مع حرف كبير وصغير ورقم ورمز.");
      if (d) save("users", row.id, {...d, password: d.password || null}, ADMIN.users); };
    table("الحسابات", "إضافة حساب", () => edit(), [["اسم المستخدم", r => r.username], ["الاسم", r => r.full_name], ["الدور", r => ROLE[r.role]],
      ["النطاق", r => places.find(p => p.id === r.institution_id)?.name || camps.find(c => c.id === r.camp_id)?.name || "كل النظام"], ["الحالة", active]], rows, edit);
  },
  async audit() {
    const data = await api("/admin/audit?page_size=100");
    table("سجل التدقيق", null, null, [["الوقت", r => when(r.at)], ["المستخدم", r => r.user], ["الإجراء", r => r.action], ["العنصر", r => r.entity], ["التفاصيل", r => r.details]], data.items);
  },
};
