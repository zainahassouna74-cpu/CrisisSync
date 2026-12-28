/* An institution asks for an account. The administrator decides. */
"use strict";
const registerForm = $("#register-form");
function registerChoices() {
  const city = registerForm.elements.kind.value === "municipality";
  show($("#register-categories"), options.categories.filter(c => c.active && (!city || c.municipal)).map(c => tile("checkbox", "categories", c.code, c.code, c.name)));
  show($("#register-camps"), options.camps.map(c => tile("checkbox", "camp_ids", c.id, "", `${c.name} (${c.governorate})`)));
  $("#register-area-hint").textContent = city ? "اختاروا المناطق التابعة للبلدية." : "إذا لم تختاروا أي منطقة، فستشاهدون بلاغات كل قطاع غزة.";
}
registerForm.elements.kind.onchange = registerChoices;
registerForm.onsubmit = event => {
  event.preventDefault();
  registerForm.className = "tried";
  const bad = registerForm.querySelector(":invalid:not(fieldset)"), data = Object.fromEntries(new FormData(registerForm));
  if (bad) { bad.focus(); return message("أكمل الحقل: " + (FIELD[bad.name] || "المطلوب"), true); }
  const picked = name => [...registerForm.querySelectorAll(`[name=${name}]:checked`)].map(node => node.value);
  data.categories = picked("categories"); data.camp_ids = picked("camp_ids").map(Number);
  if (!data.categories.length) return message("اختاروا نوعًا واحدًا على الأقل من المشاكل.", true);
  if (data.kind === "municipality" && !data.camp_ids.length) return message("اختاروا المناطق التابعة للبلدية.", true);
  run(event.submitter, async () => {
    await api("/institutions/register", {method: "POST", body: data});
    registerForm.reset(); registerForm.className = ""; registerForm.hidden = true;
    $("#register-done").hidden = false; $("#register-done").focus();
  });
};
window.addEventListener("page", event => {
  if (event.detail !== "register") return;
  registerForm.hidden = false; $("#register-done").hidden = true;
  if (!$("#register-categories").children.length) registerChoices();
});
