/* One line-icon for every kind of problem and a few for the interface. Paths only, so nothing is downloaded. */
"use strict";
const ICONS = {
  Flooding: "M4 13 12 5l8 8M12 5v7M3 17q2.25-2 4.5 0t4.5 0 4.5 0 4.5 0M3 21q2.25-2 4.5 0t4.5 0 4.5 0 4.5 0",
  Shelter: "M3 20 12 5l9 15zM12 5v5l-2 3 3 2-1 5",
  Sewage: "M3 4v10M3 6h8a5 5 0 0 1 5 5v2M3 11h6a2 2 0 0 1 2 2M9 13h9M13.5 16.5s-2 2-2 3a2 2 0 0 0 4 0c0-1-2-3-2-3z",
  FoodShortage: "M3 12h18a9 9 0 0 1-18 0zM8 21h8M9 8.5c0-1.5 1.5-1.5 1.5-3M14 8.5c0-1.5 1.5-1.5 1.5-3",
  SkinDisease: "M7 12a5 5 0 1 0 10 0 5 5 0 1 0-10 0M12 7V3M12 21v-4M7 12H3M21 12h-4M8.5 8.5 5.6 5.6M18.4 18.4l-2.9-2.9M15.5 8.5l2.9-2.9M5.6 18.4l2.9-2.9M10.5 11h.01M13.5 13h.01",
  Orphans: "M8 8a4 4 0 1 0 8 0 4 4 0 1 0-8 0M5 21c0-4.5 3-7 7-7s7 2.5 7 7",
  WaterShortage: "M12 3s-6 6.5-6 11a6 6 0 0 0 12 0c0-4.5-6-11-6-11zM4 4l16 17",
  WaterContamination: "M12 3s-6 6.5-6 11a6 6 0 0 0 12 0c0-4.5-6-11-6-11zM12 10v4M12 17h.01",
  HealthEnvironment: "M8 10a4 4 0 0 1 8 0v5a4 4 0 0 1-8 0zM9 6.5 7.5 4M15 6.5 16.5 4M8 12H4M20 12h-4M8.5 17 5 19.5M15.5 17l3.5 2.5M12 10v9",
  Power: "M13 3 5 14h6l-1 7 8-11h-6z",
  Hygiene: "M4 9h10a5 5 0 0 1 5 5v1h-5v-1H4zM9 9V5M6 5h6M16.5 18v.01M16.5 21v.01",
  Waste: "M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6",
  Infrastructure: "M4 21V4h9l-2 5 3 3-2 4 2 5M20 21v-8l-3-2M3 21h18M7 9h1M7 13h1M7 17h1",
  FireHazard: "M12 3c1 4 6 6 6 11a6 6 0 0 1-12 0c0-2 1-3.5 2-4.5 0 2 1 3 2 3 1-3-1-6 2-9.5z",
  MedicalSupplies: "M4 8h16v12H4zM9 8V5h6v3M12 11v6M9 14h6",
  BlockedPath: "M3 8h18v7H3zM6 15v5M18 15v5M9 8l-4 7M14 8l-4 7M19 8l-4 7",
  Other: "M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M8 12h.01M12 12h.01M16 12h.01",
  auto: "M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4M8 12h8M12 8v8",
  report: "M4 20 12 6l8 14zM12 11v4M12 17.5v.01M6 7a8 8 0 0 1 3-3M18 7a8 8 0 0 0-3-3",
  track: "M5 19a2 2 0 1 0 4 0 2 2 0 1 0-4 0M15 5a2 2 0 1 0 4 0 2 2 0 1 0-4 0M9 19h6a3.5 3.5 0 0 0 0-7H9a3.5 3.5 0 0 1 0-7h6",
  register: "M4 21V8l8-5 8 5v13zM12 10v6M9 13h6",
  portal: "M4 4h7v9H4zM13 4h7v5h-7zM13 11h7v9h-7zM4 15h7v5H4z",
  pin: "M12 21s7-6.5 7-12a7 7 0 0 0-14 0c0 5.5 7 12 7 12zM9.5 9a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0",
  people: "M6 8a3 3 0 1 0 6 0 3 3 0 1 0-6 0M3 20c0-4 2.5-6 6-6s6 2 6 6M15.5 5.5a3 3 0 0 1 0 5M18 14.5c2 .8 3 2.7 3 5.5",
  check: "M5 12.5l4.5 4.5L19 7",
  bell: "M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), path = document.createElementNS(svg.namespaceURI, "path");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("class", "icon"); svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", ICONS[name] || ICONS.Other);                     // a category added later gets the general icon
  svg.append(path);
  return svg;
}
for (const node of document.querySelectorAll("[data-icon]")) node.prepend(icon(node.dataset.icon));
