/* A simplified drawing of the Gaza Strip. Areas that an administrator adds later appear in the list only. */
"use strict";
const AREA_AT = {                            // longitude, latitude, side of the label
  "بيت لاهيا": [34.502, 31.556, "east"], "مخيم جباليا": [34.492, 31.526, "east"], "مخيم الشاطئ": [34.444, 31.534, "sea"], "مدينة غزة": [34.452, 31.498, "east"],
  "مخيم النصيرات": [34.386, 31.452, "sea"], "مخيم البريج": [34.414, 31.434, "east"], "مخيم المغازي": [34.386, 31.411, "east"], "دير البلح": [34.346, 31.418, "sea"],
  "خان يونس": [34.306, 31.342, "east"], "مواصي خان يونس": [34.272, 31.368, "sea"], "مواصي رفح": [34.238, 31.318, "sea"], "رفح": [34.254, 31.28, "east"],
};
const BORDER = [[34.49, 31.594], [34.545, 31.562], [34.566, 31.54], [34.526, 31.5], [34.47, 31.455], [34.39, 31.395], [34.366, 31.35], [34.362, 31.295], [34.268, 31.218], [34.217, 31.323], [34.29, 31.39], [34.37, 31.468], [34.43, 31.54]];
const mapX = longitude => 100 + (longitude - 34.21) * 854, mapY = latitude => 20 + (31.6 - latitude) * 1000;

function gazaMap(camps, open) {
  const byName = new Map(camps.map(c => [c.camp, c]));
  const shape = BORDER.map(([a, b]) => `${mapX(a).toFixed(0)} ${mapY(b).toFixed(0)}`).join("L");
  const area = ([name, [longitude, latitude, side]]) => {
    const c = byName.get(name), x = mapX(longitude), y = mapY(latitude), r = c ? Math.min(16, 10 + Math.sqrt(c.active)) : 4;
    const kind = !c ? "none" : c.high * 2 >= c.active ? "High" : c.high ? "Medium" : "Low";
    const label = h("svg:text", {class: "place", x: side === "sea" ? x - r - 5 : x + r + 5, y: y + 4, "text-anchor": side === "sea" ? "end" : "start"}, name);
    if (!c) return h("svg:g", {class: "none"}, h("svg:circle", {cx: x, cy: y, r}), label);
    return h("svg:g", {class: "spot " + kind, role: "button", tabindex: "0", "aria-label": `${name}: ${c.active} مشكلة نشطة، منها ${c.high} عالية الأولوية`,
      onclick: () => open(c), onkeydown: e => { if (["Enter", " "].includes(e.key)) { e.preventDefault(); open(c); } }},
      h("svg:circle", {cx: x, cy: y, r}), h("svg:text", {class: "number", x, y: y + 4.5, "text-anchor": "middle"}, String(c.active)), label);
  };
  return h("figure", {class: "map"}, h("svg", {viewBox: "0 0 480 420", direction: "ltr", role: "group", "aria-label": "المشاكل النشطة على رسم مبسط لقطاع غزة"},
    h("svg:path", {class: "land", d: `M${shape}Z`}), h("svg:text", {class: "sea", x: 95, y: 95, "text-anchor": "middle"}, "البحر المتوسط"),
    Object.entries(AREA_AT).filter(([name]) => byName.has(name) || options.camps.some(o => o.name === name)).map(area)),
    h("figcaption", {}, h("ul", {class: "legend"}, [["High", "نصف المشاكل أو أكثر عالي الأولوية"], ["Medium", "بعضها عالي الأولوية"], ["Low", "لا أولوية عالية"]].map(([k, t]) => h("li", {}, h("i", {class: k}), t))),
      h("p", {class: "hint"}, "الرقم هو عدد المشاكل النشطة. اضغط منطقة لعرض مشاكلها. الرسم تقريبي.")));
}
