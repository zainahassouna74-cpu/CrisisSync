/* Shared helpers, page navigation, the citizen report form, offline draft and tracking. */
"use strict";
const $ = selector => document.querySelector(selector);

/* Build an element. Text is always inserted as text, never as HTML, so a report cannot inject code. */
function h(tag, props = {}, ...children) {
  const node = tag === "svg" || tag.startsWith("svg:")
    ? document.createElementNS("http://www.w3.org/2000/svg", tag.replace("svg:", "")) : document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === false || value == null) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "value") node.value = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(Infinity).filter(child => child != null && child !== false));
  return node;
}
const show = (node, ...children) => node.replaceChildren(...children.flat(Infinity).filter(Boolean));

const STATUS = {Submitted: "مُرسل", "Under Review": "قيد المراجعة", Open: "مفتوح للاستجابة", "In Progress": "قيد المعالجة",
  Resolved: "تمت المعالجة", Closed: "مغلق", Rejected: "مرفوض"};
const LEVEL = {Low: "عادي", Medium: "متوسط", High: "خطير"};
let options = {camps: [], categories: []};
const categoryName = code => options.categories.find(c => c.code === code)?.name || code;
const levelOf = score => score >= 7 ? "High" : score >= 4 ? "Medium" : "Low";
const when = value => value ? new Date(value + "Z").toLocaleString("ar-u-nu-latn", {dateStyle: "medium", timeStyle: "short"}) : "";

/* The priority scale: ten cells, partly filled when the score has a fraction. */
function scale(score, label = true) {
  const cells = [];
  for (let i = 0; i < 10; i++) {
    const part = Math.max(0, Math.min(1, score - i)), x = 100 - (i + 1) * 10;        // fills from the right (RTL)
    cells.push(h("svg:rect", {x: x + .5, y: 0, width: 9, height: 10, class: "off"}));
    if (part) cells.push(h("svg:rect", {x: x + .5 + 9 * (1 - part), y: 0, width: 9 * part, height: 10, class: "on"}));
  }
  return h("span", {class: "scale " + levelOf(score), role: "img", "aria-label": `الأولوية ${score} من 10`},
    label && h("b", {}, String(score)), h("svg", {viewBox: "0 0 100 10", preserveAspectRatio: "none"}, cells));
}
const levelTag = score => h("span", {class: "tag level " + levelOf(score)}, LEVEL[levelOf(score)]);

let messageTimer;
function message(text, error = false) {
  const box = $("#message");
  box.textContent = text; box.className = error ? "error" : ""; box.hidden = false;
  clearTimeout(messageTimer);
  messageTimer = setTimeout(() => { box.hidden = true; }, error ? 9000 : 5000);
}

let token = sessionStorage.getItem("token") || "";
async function api(path, {method = "GET", body, headers = {}} = {}) {
  if (token) headers.Authorization = "Bearer " + token;
  if (body) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch("/api" + path, {method, headers, body: body && JSON.stringify(body), signal: AbortSignal.timeout(75000)});
  } catch {
    throw Object.assign(new Error("تعذر الاتصال بالخادم. تحقق من الإنترنت ثم أعد المحاولة."), {offline: true});
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (response.ok) return data;
  if (response.status === 401 && token) window.dispatchEvent(new Event("session-ended"));
  const detail = Array.isArray(data.detail)
    ? "تحقق من الحقول: " + data.detail.map(e => FIELD[e.loc.at(-1)] || e.loc.at(-1)).join("، ") + ". " +
      data.detail.map(e => e.msg).filter(m => /[\u0600-\u06ff]/.test(m)).map(m => m.replace("Value error, ", "")).join(" ")
    : data.detail || "حدث خطأ غير متوقع في الخادم.";
  throw Object.assign(new Error(detail), {status: response.status});
}
const FIELD = {full_name: "الاسم", citizen_id: "المعرّف التجريبي", phone: "رقم الجوال", camp_id: "المخيم", neighborhood: "الحي", location: "الموقع",
  landmark: "أقرب معلم", title: "العنوان", description: "الوصف", occurred_at: "وقت الحادثة", reason: "السبب", code: "الرمز", name: "الاسم",
  username: "اسم المستخدم", password: "كلمة المرور", camp_ids: "المناطق", categories: "أنواع المشاكل", governorate: "المحافظة", about: "النبذة", note: "الملاحظة"};

/* Run an action with its button disabled, and show any error. */
async function run(button, action) {
  if (button) button.disabled = true;
  try { return await action(); }
  catch (error) { message(error.message, true); }
  finally { if (button) button.disabled = false; }
}

/* ---- Navigation ---- */
const PAGES = ["report", "track", "register", "portal"];
function openPage() {
  const page = PAGES.includes(location.hash.slice(1)) ? location.hash.slice(1) : "report";
  for (const name of PAGES) {
    $("#page-" + name).hidden = name !== page;
    const link = document.querySelector(`#nav a[href="#${name}"]`);
    name === page ? link.setAttribute("aria-current", "page") : link.removeAttribute("aria-current");
  }
  $("#hero").hidden = page !== "report";
  window.dispatchEvent(new CustomEvent("page", {detail: page}));
}
window.addEventListener("hashchange", () => { openPage(); scrollTo(0, 0); });

/* ---- Report form ---- */
const form = $("#report-form"), field = form.elements;
const option = (value, text) => h("option", {value}, text);
function fillCamps() {
  const list = options.camps.filter(c => !field.governorate.value || c.governorate === field.governorate.value);
  show($("#camp"), option("", "اختر المخيم"), list.map(c => option(c.id, c.name)));
}
function fillPlaces() {
  const places = options.camps.find(c => c.id === +field.camp_id.value)?.places || {};
  const here = places[field.neighborhood.value];
  suggestions.neighborhood = Object.keys(places);
  suggestions.landmark = here || Object.values(places).flat();
}

/* Our own suggestion lists. The browser's built-in ones turn dark on some devices and become unreadable. */
const suggestions = {neighborhood: [], landmark: []};
for (const [name, box] of [["neighborhood", $("#neighborhoods")], ["landmark", $("#landmarks")]]) {
  const input = field[name], close = () => { box.hidden = true; };
  const open = () => {
    const typed = input.value.trim(), all = suggestions[name], found = all.includes(typed) ? all : all.filter(text => text.includes(typed));
    show(box, found.map(text => h("button", {type: "button", tabindex: "-1", onmousedown: event => event.preventDefault(),
      onclick: event => { event.preventDefault(); input.value = text; close(); fillPlaces(); saveDraft(); }}, text)));
    box.hidden = !found.length;
  };
  input.addEventListener("focus", open);
  input.addEventListener("click", open);
  input.addEventListener("input", open);
  input.addEventListener("blur", close);
  input.addEventListener("keydown", event => { if (event.key === "Escape") close(); });
}
/* Kinds of problems as pictures. The most common ones first, the rest under "more". */
const COMMON = ["Flooding", "Shelter", "Sewage", "FoodShortage", "SkinDisease", "Orphans", "WaterShortage"];
const tile = (type, name, value, picture, text, checked) => h("label", {class: "tile"}, h("input", {type, name, value, checked}), picture && icon(picture), h("span", {}, text));
function fillCategories() {
  const usable = options.categories.filter(c => c.active), common = COMMON.map(code => usable.find(c => c.code === code)).filter(Boolean);
  const make = c => tile("radio", "category", c.code, c.code, c.name);
  show($("#category"), common.map(make), tile("radio", "category", "", "auto", "لست متأكدًا، يحددها النظام", true));
  show($("#category-more"), usable.filter(c => !common.includes(c)).map(make));
}

/* Three short steps instead of one long form */
const parts = [...form.querySelectorAll("fieldset")];
let part = 0;
function openPart(index, focus = true) {
  part = index;
  parts.forEach((node, i) => { node.hidden = i !== part; });
  [...$("#progress").children].forEach((node, i) => {
    node.className = i < part ? "done" : i === part ? "now" : "";
    i === part ? node.setAttribute("aria-current", "step") : node.removeAttribute("aria-current");
  });
  $("#back").hidden = part === 0; $("#next").hidden = part === 2; $("#send").hidden = part !== 2;
  const camp = options.camps.find(c => c.id === +field.camp_id.value)?.name;
  show($("#summary"), h("b", {}, field.title.value), h("span", {}, [camp, field.neighborhood.value, field.landmark.value].filter(Boolean).join("، ")));
  if (focus) { parts[part].querySelector("legend").focus({preventScroll: true}); form.scrollIntoView(); }
}
/* The first part before "end" with a missing answer, opened with the cursor on that answer. */
function missing(end) {
  for (let i = 0; i < end; i++) {
    const bad = parts[i].querySelector(":invalid");
    parts[i].classList.toggle("tried", Boolean(bad));
    if (!bad) continue;
    if (i !== part) openPart(i, false);
    bad.focus();
    message("أكمل الحقل: " + (FIELD[bad.name] || "المطلوب"), true);
    return true;
  }
  return false;
}
$("#next").onclick = () => missing(part + 1) || openPart(part + 1);
$("#back").onclick = () => openPart(part - 1);
[...$("#progress").children].forEach((node, i) => { node.firstElementChild.onclick = () => i <= part || !missing(i) ? openPart(i) : null; });

field.governorate.onchange = () => { fillCamps(); fillPlaces(); };
field.camp_id.onchange = () => {
  field.governorate.value ||= options.camps.find(c => c.id === +field.camp_id.value)?.governorate || "";
  fillPlaces();
};
field.neighborhood.onchange = fillPlaces;
const localTime = date => new Date(date - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

$("#fill-demo").onclick = () => {
  const number = String(Math.floor(Math.random() * 899999) + 100000);
  field.full_name.value = "مواطن تجريبي " + number;
  field.citizen_id.value = "DEMO-ID-" + number;
  field.phone.value = "0500" + number;
};

/* Suggest a category once the citizen finishes writing. The server decides again when saving. */
field.description.onblur = async () => {
  suggest("");
  if (field.category.value || field.description.value.trim().length < 10 || !navigator.onLine) return;
  const result = await api("/public/suggest-category", {method: "POST",
    body: {title: field.title.value, description: field.description.value}}).catch(() => null);
  if (result && !field.category.value) suggest(result.category);
};
function suggest(code) { show($("#suggestion"), code && [icon(code), h("span", {}, "الفئة المقترحة: " + categoryName(code))]); $("#suggestion").hidden = !code; }
form.addEventListener("change", event => { if (event.target.name === "category") suggest(""); });

/* Draft: only what happened and where. Name, ID and phone are never written to the device. */
const DRAFT = ["title", "description", "category", "occurred_at", "governorate", "camp_id", "neighborhood", "landmark", "location"];
const storage = {
  get() { try { return JSON.parse(localStorage.getItem("draft")); } catch { return null; } },
  set(value) { try { value ? localStorage.setItem("draft", JSON.stringify(value)) : localStorage.removeItem("draft"); } catch { /* private mode */ } },
};
function saveDraft() {
  if (field.title.value || field.description.value) storage.set(Object.fromEntries(DRAFT.map(name => [name, field[name].value])));
}
function loadDraft() {
  const draft = storage.get();
  if (!draft) return;
  field.governorate.value = draft.governorate || ""; fillCamps();
  for (const name of DRAFT) if (draft[name]) field[name].value = draft[name];
  $("#more-categories").open = Boolean(draft.category) && !COMMON.includes(draft.category);
  fillPlaces();
  draftNote("استعدنا مسودة محفوظة على هذا الجهاز. أدخل الاسم والمعرّف والجوال من جديد ثم أرسل.");
}
function draftNote(text) { $("#draft-text").textContent = text; $("#draft-note").hidden = !text; }
form.addEventListener("input", saveDraft);
$("#draft-clear").onclick = () => { storage.set(null); form.reset(); newForm(); };
function newForm() { field.occurred_at.value = localTime(new Date()); field.occurred_at.max = localTime(new Date(Date.now() + 6e5)); fillCamps(); fillPlaces(); draftNote(""); suggest(""); parts.forEach(node => node.classList.remove("tried")); openPart(0, false); }

let lastBody = "", lastKey = "";
form.onsubmit = event => {
  event.preventDefault();
  if (part < 2) return $("#next").click();
  if (missing(3)) return;
  if (!navigator.onLine) return keepOffline();
  const data = Object.fromEntries(new FormData(form));
  delete data.governorate;
  data.camp_id = +data.camp_id;
  data.occurred_at = new Date(data.occurred_at).toISOString();
  /* The same content keeps the same key, so pressing "send" again after a lost answer never creates two reports. */
  const body = JSON.stringify(data);
  if (body !== lastBody) { lastBody = body; lastKey = Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, "0")).join(""); }
  run($("#send"), async () => {
    $("#send").textContent = "جارٍ الإرسال…";
    try { receipt(await api("/reports", {method: "POST", body: data, headers: {"Idempotency-Key": lastKey}})); }
    catch (error) { if (error.offline && !navigator.onLine) keepOffline(); else throw error; }
    finally { $("#send").textContent = "إرسال البلاغ"; }
  });
};
function keepOffline() {
  saveDraft();
  for (const name of ["full_name", "citizen_id", "phone"]) field[name].value = "";
  draftNote("لم يُرسل البلاغ بعد. حفظنا تفاصيل الحادثة على هذا الجهاز دون بياناتك الشخصية. عند عودة الاتصال أدخل الاسم والمعرّف والجوال ثم اضغط إرسال.");
  $("#draft-note").scrollIntoView();
}
function receipt(saved) {
  storage.set(null); form.reset(); newForm(); form.hidden = true; $("#hero").hidden = true;
  sessionStorage.setItem("reference", saved.tracking_ref);
  const copy = h("button", {type: "button", onclick: () => navigator.clipboard.writeText(saved.tracking_ref).then(() => message("نُسخ رقم التتبع."),
    () => message("انسخ الرقم يدويًا.", true))}, "نسخ الرقم");
  show($("#receipt"),
    h("h2", {class: "with-icon"}, icon("check"), "وصل بلاغك وحُفظ"),
    h("p", {}, "احتفظ برقم التتبع. من يملكه يستطيع رؤية حالة البلاغ."),
    h("div", {class: "reference"}, h("bdi", {dir: "ltr"}, saved.tracking_ref), copy),
    h("div", {class: "big"}, scale(saved.priority_score)),
    h("p", {}, "درجة الأولوية من 10: ", levelTag(saved.priority_score), saved.immediate_danger && h("span", {class: "tag alarm"}, "خطر فوري")),
    h("p", {}, (saved.category_was_suggested ? "الفئة التي حددها النظام: " : "الفئة: ") + categoryName(saved.category) + "."),
    h("p", {}, saved.joined_existing_incident ? "أبلغ آخرون عن المشكلة نفسها، فأضفنا بلاغك إلى الحادثة الموجودة." : "هذا أول بلاغ عن هذه المشكلة، فأنشأنا له حادثة جديدة."),
    saved.immediate_danger && h("p", {class: "notice"}, "هذه منصة تجريبية ولن يصل إليك أحد من خلالها. في الخطر الحقيقي اتصل بالطوارئ فورًا."),
    h("div", {class: "actions"}, h("button", {class: "primary", type: "button", onclick: () => { location.hash = "track"; }}, "تتبع البلاغ"),
      h("button", {type: "button", onclick: () => { $("#receipt").hidden = true; form.hidden = false; $("#hero").hidden = false; }}, "بلاغ آخر")));
  $("#receipt").hidden = false; $("#receipt").focus(); scrollTo(0, 0);
}

/* ---- Tracking ---- */
const STEPS = ["Submitted", "Under Review", "Open", "In Progress", "Resolved", "Closed"];
function steps(status) {
  if (status === "Rejected") return h("p", {class: "notice"}, "راجع المنسق هذا البلاغ ولم يعتمده.");
  const at = STEPS.indexOf(status);
  return h("ol", {class: "steps"}, STEPS.map((name, i) => h("li", {class: i === at ? "done now" : i < at ? "done" : "", "aria-current": i === at && "step"}, STATUS[name])));
}
$("#track-form").onsubmit = event => {
  event.preventDefault();
  const reference = event.target.elements.reference.value.trim();
  run(event.submitter, async () => {
    show($("#track-result"), h("p", {class: "hint"}, "جارٍ البحث…"));
    try {
      const item = await api("/track/" + encodeURIComponent(reference));
      show($("#track-result"), h("div", {class: "receipt"},
        h("h2", {class: "with-icon"}, icon(item.category), item.title), h("p", {class: "hint"}, `${categoryName(item.category)}، أُرسل ${when(item.submitted_at)}`),
        steps(item.status),
        item.status === "In Progress" && h("p", {}, "تعمل جهة مختصة على هذه المشكلة الآن."),
        item.resolved_at && h("p", {}, "وقت المعالجة: " + when(item.resolved_at)),
        h("h3", {}, "سجل الحالة"),
        h("ul", {class: "log"}, item.timeline.map(row => h("li", {}, STATUS[row.status], h("time", {}, when(row.at)))))));
    } catch (error) { show($("#track-result")); throw error; }
  });
};
window.addEventListener("page", event => {
  if (event.detail === "track") $("#track-form").elements.reference.value ||= sessionStorage.getItem("reference") || "";
});

/* ---- Start ---- */
function connection() {
  $("#offline").hidden = navigator.onLine;
  if (navigator.onLine && !options.camps.length) loadOptions();
}
async function loadOptions() {
  try {
    options = await api("/public/options");
    try { localStorage.setItem("options", JSON.stringify(options)); } catch { /* optional */ }
  } catch (error) {
    try { options = JSON.parse(localStorage.getItem("options")) || options; } catch { /* nothing saved */ }
    if (!options.camps.length) message("تعذر تحميل قائمة المخيمات. " + error.message, true);
  }
  show($("#governorate"), option("", "اختر المحافظة"), [...new Set(options.camps.map(c => c.governorate))].map(g => option(g, g)));
  fillCategories();
  newForm(); loadDraft();
}
window.addEventListener("online", connection);
window.addEventListener("offline", connection);
window.addEventListener("DOMContentLoaded", async () => { $("#offline").hidden = navigator.onLine; await optionsReady; openPage(); });
const optionsReady = loadOptions();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
if ("indexedDB" in window) indexedDB.deleteDatabase("crisissync-offline");     // storage of the previous version
