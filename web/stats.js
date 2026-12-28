/* Statistics for the administrator. Every bar chart is a real table, so it also works with a screen reader. */
"use strict";
function bars(title, rows, note) {
  const highest = Math.max(1, ...rows.map(r => r.value));
  return h("section", {}, h("h2", {}, title), note && h("p", {class: "hint"}, note),
    rows.length ? h("table", {class: "bars"}, h("tbody", {}, rows.map(row => h("tr", {},
      h("th", {scope: "row"}, row.name, row.detail && h("small", {}, row.detail)),
      h("td", {}, h("svg", {viewBox: "0 0 100 16", preserveAspectRatio: "none", "aria-hidden": "true"},
        h("svg:rect", {class: "fill", x: 100 - 100 * row.value / highest, y: 1, width: 100 * row.value / highest, height: 14}))),
      h("td", {}, String(row.value)))))) : h("p", {class: "empty"}, "لا توجد بيانات بعد."));
}

function levelShare(levels) {
  const total = Object.values(levels).reduce((a, b) => a + b, 0) || 1, order = ["Low", "Medium", "High"];
  let x = 0;
  return h("section", {}, h("h2", {}, "توزيع مستويات الخطورة"), h("p", {class: "hint"}, "عدد الحوادث في كل مستوى حسب درجة الأولوية"),
    h("svg", {class: "share", viewBox: "0 0 100 28", preserveAspectRatio: "none", "aria-hidden": "true"}, order.map(name => {
      const width = 100 * (levels[name] || 0) / total, rect = h("svg:rect", {class: "seg " + name, x, y: 0, width: Math.max(0, width - .5), height: 28});
      x += width;
      return rect;
    })),
    h("ul", {class: "legend"}, order.map(name => h("li", {}, h("i", {class: name}), `${LEVEL[name]}: `, h("b", {}, String(levels[name] || 0)),
      ` (${Math.round(100 * (levels[name] || 0) / total)}%)`))));
}

function perDay(days) {
  const W = innerWidth < 600 ? 380 : 900, H = 220, left = 34, bottom = 26, top = Math.max(4, ...days.map(d => d.reports));
  const nice = [4, 8, 12, 20, 40, 60, 100, 200, 400, 1000].find(n => n >= top) || top;
  const x = i => left + i * (W - left - 14) / (days.length - 1), y = v => 10 + (H - bottom - 10) * (1 - v / nice);
  const points = days.map((d, i) => `${x(i).toFixed(1)},${y(d.reports).toFixed(1)}`).join(" L");
  const day = d => new Date(d.date + "T12:00Z").toLocaleDateString("ar-u-nu-latn", {day: "numeric", month: "short"});
  const cross = h("svg:line", {class: "cross", y1: 10, y2: H - bottom, visibility: "hidden"}), dot = h("svg:circle", {class: "dot", r: 5, visibility: "hidden"});
  const tip = h("p", {class: "tip", role: "status"}, "مرّر المؤشر أو المس الرسم لعرض عدد كل يوم.");
  const chart = h("svg", {class: "line", viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: "0", "aria-label": "عدد البلاغات يوميًا خلال آخر 30 يومًا", direction: "ltr"},
    [0, .5, 1].map(part => [h("svg:line", {class: "grid", x1: left, x2: W - 14, y1: y(nice * part), y2: y(nice * part)}),
      h("svg:text", {x: left - 8, y: y(nice * part) + 4, "text-anchor": "end"}, String(nice * part))]),
    days.map((d, i) => i % (W < 600 ? 14 : 7) === 0 && h("svg:text", {x: x(i), y: H - 6, "text-anchor": "middle"}, day(d))),
    h("svg:path", {class: "area", d: `M${left},${y(0)} L${points} L${x(days.length - 1)},${y(0)}Z`}), h("svg:path", {class: "path", d: "M" + points}), cross, dot);
  let at = days.length - 1;
  const point = i => {
    at = Math.max(0, Math.min(days.length - 1, i));
    for (const [node, values] of [[cross, {x1: x(at), x2: x(at)}], [dot, {cx: x(at), cy: y(days[at].reports)}]])
      for (const [key, value] of Object.entries({...values, visibility: "visible"})) node.setAttribute(key, value);
    show(tip, h("b", {}, String(days[at].reports)), " بلاغ، " + day(days[at]));
  };
  chart.addEventListener("pointermove", e => { const box = chart.getBoundingClientRect(); point(Math.round(((e.clientX - box.left) / box.width * W - left) / (W - left - 14) * (days.length - 1))); });
  chart.addEventListener("keydown", e => { if (e.key === "ArrowRight") point(at + 1); if (e.key === "ArrowLeft") point(at - 1); });
  return h("section", {class: "wide"}, h("h2", {}, "البلاغات خلال آخر 30 يومًا"), chart, tip,
    h("details", {}, h("summary", {}, "عرض الأرقام كجدول"), h("div", {class: "scroll"}, h("table", {class: "data"}, h("tbody", {},
      days.filter(d => d.reports).map(d => h("tr", {}, h("th", {scope: "row"}, day(d)), h("td", {}, String(d.reports)))))))));
}

async function loadStats() {
  const box = $("#view");
  show(box, h("p", {class: "hint"}, "جارٍ تحميل الأرقام…"));
  try {
    const data = await api("/admin/dashboard"), k = data.kpis;
    const kpi = (value, label) => h("div", {}, h("b", {}, String(value)), label);
    const area = r => ({name: r.area, detail: r.camp});
    show(box,
      h("div", {class: "kpis"}, kpi(k.reports, "إجمالي البلاغات"), kpi(k.incidents, "الحوادث الفعلية"), kpi(k.active, "حوادث نشطة"), kpi(k.high_priority, "نشطة عالية الأولوية"),
        kpi(k.in_progress, "قيد المعالجة"), kpi(k.resolved, "تمت معالجتها"), kpi(k.completion_rate + "%", "نسبة الإنجاز")),
      h("p", {class: "hint"}, "البلاغ رسالة من مواطن واحد. الحادثة مشكلة فعلية واحدة قد تجمع عدة بلاغات. لا تُحسب البلاغات المرفوضة."),
      h("div", {class: "charts"},
        perDay(data.days),
        bars("مناطق تحتاج اهتمامًا أكبر", data.areas_by_attention.map(r => ({...area(r), value: r.high})), "عدد الحوادث غير المعالجة ذات الأولوية العالية"),
        bars("المناطق الأكثر إبلاغًا", data.areas_by_reports.map(r => ({...area(r), value: r.reports})), "عدد البلاغات"),
        bars("البلاغات حسب المخيم", data.camps.map(r => ({name: r.name, detail: r.governorate, value: r.reports}))),
        levelShare(data.levels), bars("حالة الحوادث", STEPS.map(s => ({name: STATUS[s], value: data.statuses[s] || 0}))),
        bars("الحوادث حسب الفئة", data.categories.map(r => ({name: r.name, value: r.incidents}))),
        bars("الفئات الأعلى خطورة", [...data.categories].sort((a, b) => b.average_priority - a.average_priority)
          .map(r => ({name: r.name, value: r.average_priority})), "متوسط درجة الأولوية من 10")),
      h("p", {class: "hint"}, "آخر تحديث: " + when(data.generated_at)));
  } catch (error) {
    show(box, h("div", {class: "empty"}, h("p", {}, error.message), h("button", {onclick: loadStats}, "إعادة المحاولة")));
  }
}
