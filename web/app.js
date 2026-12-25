const $ = id => document.getElementById(id);
const statuses = {Submitted:"مُرسل",Verified:"تم التحقق",Assigned:"تم التكليف","In Progress":"قيد التنفيذ",Resolved:"تمت المعالجة",Closed:"مغلق",Rejected:"مرفوض"};
const priorities = {Low:"منخفضة",Medium:"متوسطة",High:"مرتفعة",Critical:"حرجة"};
const riskFactorLabels={severity:"الشدة",urgency:"الإلحاح",distinct_reporters:"مبلّغون مختلفون معروفون",impact:"التأثير",continuity:"الاستمرار والتصاعد"};
const categories = {Waste:"تراكم النفايات",Sewage:"الصرف الصحي",WaterShortage:"نقص مياه الشرب",WaterContamination:"تلوث المياه",Flooding:"الفيضانات والأمطار",Shelter:"المأوى والخيام",FoodShortage:"نقص الغذاء",MedicalSupplies:"الأدوية والمستلزمات الطبية",HealthEnvironment:"مخاطر صحية وبيئية",Power:"الكهرباء والطاقة",Hygiene:"احتياجات النظافة",Other:"أخرى",Flood:"فيضانات",Water:"مياه"};
const citizenCategories = Object.fromEntries(Object.entries(categories).filter(([value])=>!['Flood','Water'].includes(value)));
const categoryIcons={Waste:"Waste",Sewage:"Sewage",WaterShortage:"WaterShortage",WaterContamination:"WaterContamination",Flooding:"Flooding",Shelter:"Shelter",FoodShortage:"FoodShortage",MedicalSupplies:"MedicalSupplies",HealthEnvironment:"HealthEnvironment",Power:"Power",Hygiene:"Hygiene",Other:"Other"};
const pages = {
  report:["تقديم بلاغ جديد","صف المشكلة ومكانها. يراجع المختصون مستوى الخطورة."],
  track:["تتبّع بلاغ","أدخل رقم التتبع للاطّلاع على حالة البلاغ وآخر تحديث."],
  staff:["بوابة الفريق","لمنسقي المخيمات وفرق الاستجابة المخوّلين."]
};
let token="", role="", teams=[], items=[], duplicateGroups=[], incidentClusters=[], active="report", busy=false;
let orgCategoryFilter="", orgDateFilter="", orgRiskFilter="";
const pendingStateLabels={draft:"مسودة محفوظة",pending:"بانتظار الاتصال",sending:"جارٍ الإرسال",
  sent:"تم الإرسال",failed:"تعذر الإرسال"};

function localId(){
  return (crypto.randomUUID?crypto.randomUUID():Date.now()+"-"+Math.random().toString(36).slice(2)).replace(/-/g,"").slice(0,64);
}

async function pendingReports(){
  return (await CrisisSyncOffline.all()).sort((a,b)=>a.updatedAt-b.updatedAt);
}

async function renderPending(){
  const reports=await pendingReports();
  $("pending-reports").hidden=!reports.length||Boolean(role)||active!=="report";
  $("pending-list").replaceChildren();
  for(const report of reports){
    const card=element("article","","pending-card");
    card.append(element("strong",report.data.title||"مسودة بلاغ"),
      element("p",pendingStateLabels[report.status]||report.status),
      element("small",report.error||""));
    if(report.trackingId)card.append(element("bdi","رقم التتبع: "+report.trackingId));
    const edit=element("button","تعديل");
    edit.onclick=()=>loadDraft(report);
    const remove=element("button","حذف");
    remove.onclick=()=>run(async()=>{await CrisisSyncOffline.remove(report.id);await renderPending();});
    card.append(edit,remove);
    $("pending-list").append(card);
  }
  $("sync-pending").disabled=!navigator.onLine||!reports.length;
  $("pending-reports").querySelector("h2").textContent="بلاغات معلّقة ("+reports.length+")";
}

function loadDraft(report){
  tab("report");
  const form=$("report-form");
  form.elements.camp_id.value=report.data.camp_id;
  form.elements.title.value=report.data.title;
  form.elements.description.value=report.data.description;
  for(const key of ["area","problem_location","occurred_at"])if(form.elements[key])form.elements[key].value=report.data[key]||"";
  form.querySelector('[name=category][value="'+report.data.category+'"]').checked=true;
  form.elements.reporter_name.value="";
  form.elements.reporter_phone.value="";
  form.elements.reporter_residence_area.value="";
  form.dataset.editing=report.id;
}

async function saveDraft(data,status="draft"){
  const id=$("report-form").dataset.editing||localId();
  const safeData={...data};
  for(const key of ["reporter_name","reporter_phone","reporter_demo_id","reporter_residence_area","access_code"])delete safeData[key];
  const report={id,data:safeData,status,attempts:Number(await getAttempts(id)),updatedAt:Date.now()};
  await CrisisSyncOffline.put(report);
  $("report-form").dataset.editing=id;
  await renderPending();
  return report;
}

function collectReportDraft(){
  const form=$("report-form");
  const data=Object.fromEntries(new FormData(form));
  return data;
}

let draftTimer;
async function persistCurrentDraft(){
  if(!Object.values(collectReportDraft()).some(value=>typeof value==="string"?value.trim():true))return;
  await saveDraft(collectReportDraft(),navigator.onLine?"draft":"pending");
}
$("report-form").addEventListener("input",()=>{
  clearTimeout(draftTimer);
  draftTimer=setTimeout(persistCurrentDraft,500);
});
document.addEventListener("visibilitychange",()=>{
  if(document.visibilityState==="hidden")persistCurrentDraft();
});
window.addEventListener("pagehide",persistCurrentDraft);

async function getAttempts(id){
  const reports=await CrisisSyncOffline.all();
  return reports.find(report=>report.id===id)?.attempts||0;
}

async function submissionFailure(response){
  if(response.status===403)return "تعذر اعتماد المخيم المختار. أعد تحميل قائمة المخيمات وحاول مجددًا.";
  if(response.status===409)return "تعارض في مفتاح منع التكرار. قد تكون محاولة سابقة وصلت ببيانات مختلفة؛ تحقق من البلاغ قبل إعادة الإرسال.";
  if(response.status===413)return "حجم البلاغ أكبر من الحد المسموح. اختصر الوصف ثم راجع البلاغ قبل إعادة الإرسال.";
  if(response.status===429){
    const retryAfter=Number(response.headers.get("Retry-After"))||60;
    return "طلبات كثيرة. انتظر "+retryAfter+" ثانية ثم أعد المحاولة.";
  }
  if(response.status===422){
    const body=await response.json().catch(()=>null);
    if(body?.detail==="Invalid Idempotency-Key")return "تعذر إنشاء مفتاح الإرسال. احفظ البلاغ كمسودة ثم أعد المحاولة.";
    const fieldNames={camp_id:"المخيم",category:"نوع الحادث",title:"عنوان البلاغ",
      description:"وصف الحادث",area:"المنطقة",problem_location:"موقع المشكلة",reporter_name:"الاسم",reporter_phone:"رقم الجوال",
      reporter_demo_id:"المعرّف التجريبي",reporter_residence_area:"منطقة السكن"};
    const fields=[...new Set((Array.isArray(body?.detail)?body.detail:[])
      .map(item=>Array.isArray(item.loc)?fieldNames[item.loc[item.loc.length-1]]:null).filter(Boolean))];
    return fields.length?"تحقق من الحقول التالية: "+fields.join("، ")+".":"بيانات البلاغ غير صالحة أو غير مكتملة. راجع الحقول المطلوبة.";
  }
  if(response.status>=500)return "حدث خطأ في الخادم أثناء حفظ البلاغ. بقي محفوظًا محليًا؛ تحقق من حالته قبل تكرار الإرسال.";
  return "رفض الخادم البلاغ (HTTP "+response.status+"). بقي محفوظًا محليًا.";
}

async function sendPending(report,payload=report.data){
  if(!navigator.onLine)return;
  report.status="sending";report.attempts=(report.attempts||0)+1;await CrisisSyncOffline.put(report);
  await renderPending();
  try{
    const headers={"Content-Type":"application/json","Idempotency-Key":report.id};
    const response=await fetch("/api/incidents",{method:"POST",headers,body:JSON.stringify(payload),
      signal:AbortSignal.timeout(20000)});
    if(!response.ok){
      report.status="failed";
      report.error=await submissionFailure(response);
      if(response.status===429){
        const retryAfter=Number(response.headers.get("Retry-After"))||Math.min(60,2**Math.min(report.attempts,6));
        report.nextAttempt=Date.now()+retryAfter*1000;
      }
      await CrisisSyncOffline.put(report);await renderPending();return;
    }
    const created=await response.json();
    await CrisisSyncOffline.remove(report.id);
    reference(created.tracking_id);
    if(created.reference_code){$("submission-reference").textContent="رقم البلاغ: "+created.reference_code+" · رمز التتبع محفوظ في هذه الجلسة.";$("submission-reference").hidden=false;}
    await renderPending();
    message("تم إرسال البلاغ وتأكيد الخادم.");
  }catch(error){
    report.status="failed";
    report.error=error?.name==="TimeoutError"?"انتهت مهلة الاتصال. بقي البلاغ محليًا؛ تحقق من حالته قبل إعادة الإرسال.":"تعذر الاتصال بخادم البلاغات. تحقق من الشبكة؛ بقي البلاغ محليًا.";
    report.updatedAt=Date.now();
    await CrisisSyncOffline.put(report);await renderPending();
  }
}

async function syncPending(){
  if(role||active!=="report")return;
  for(const report of await pendingReports()){
    if(report.nextAttempt&&report.nextAttempt>Date.now())continue;
    await sendPending(report);
  }
}

function updateConnection(){
  const online=navigator.onLine;
  $("offline-status").textContent=online?"متصل بالإنترنت":"غير متصل بالإنترنت — يمكن حفظ المسودة ولن يُؤكد وصولها";
  $("offline-status").className="offline-status "+(online?"online":"offline");
  $("sync-pending").disabled=!online;
  if(online&&!role&&active==="report")syncPending();
}
window.addEventListener("online",updateConnection);
window.addEventListener("offline",updateConnection);
$("sync-pending").onclick=syncPending;
document.addEventListener("DOMContentLoaded",()=>{
  renderPending();updateConnection();
  if("serviceWorker" in navigator)navigator.serviceWorker.register("/sw.js").catch(()=>{});
});
function element(tag,text="",cls=""){
  const node=document.createElement(tag);
  node.textContent=text;
  node.className=cls;
  return node;
}
function icon(id){
  const ns="http://www.w3.org/2000/svg";
  const svg=document.createElementNS(ns,"svg"), use=document.createElementNS(ns,"use");
  use.setAttribute("href","#"+id);
  svg.setAttribute("aria-hidden","true");
  svg.append(use);
  return svg;
}
function message(text="",error=false){
  $("message").textContent=text;
  $("message").hidden=!text;
  $("message").className=error?"error":"";
}
function tab(name){
  active=name;
  $("pending-reports").hidden=Boolean(role)||name!=="report"||!$("pending-list").children.length;
  if(name==="report"&&!role){
    renderPending();
    if(navigator.onLine)syncPending();
  }
  for(const key of Object.keys(pages)) $(key).hidden=key!==name;
  document.querySelectorAll("[data-tab]").forEach(b=>{
    if(b.dataset.tab===name)b.setAttribute("aria-current","page");
    else b.removeAttribute("aria-current");
  });
  const dashboard=role==="team"?["مهامي","البلاغات المكلّف بها فريق الاستجابة، مرتّبة حسب الأولوية."]:
    role==="humanitarian_org"?["لوحة المؤسسة","راجع البلاغات المتاحة داخل تخصصك ومخيماتك المخولة."]:
    ["لوحة المنسّق","راجِع بلاغات المخيم واعتمد الأولوية وكلّف الفريق المناسب."];
  [$("title").textContent,$("intro").textContent]=name==="staff" && role?dashboard:pages[name];
  message();
  window.scrollTo(0,0);
}
document.querySelectorAll("[data-tab]").forEach(b=>b.onclick=()=>tab(b.dataset.tab));
async function logout(secure=true){
  const activeToken=token;
  if(secure&&activeToken){try{await fetch("/api/logout",{method:"POST",headers:{Authorization:"Bearer "+activeToken},signal:AbortSignal.timeout(3000)});}catch{}}
  token=role="";
  items=[]; teams=[];
  $("login-form").hidden=false;
  $("dashboard").hidden=true;
  $("org-dashboard").hidden=true;
  resetFilters(); clearBoard(); view="overview";
  $("incidents").replaceChildren();
  $("summary").replaceChildren();
  tab("staff");
}

const accountDialog=$("account-dialog");
function showAccountSection(name){
  document.querySelectorAll("[data-account-section]").forEach(section=>section.hidden=section.dataset.accountSection!==name);
  document.querySelectorAll("[data-account-tab]").forEach(button=>button.setAttribute("aria-current",button.dataset.accountTab===name?"page":"false"));
}
async function openAccount(name="profile"){
  try{
    const profile=await api("/account",undefined,"GET",true);
    $("account-identity").textContent=[profile.full_name||"الاسم غير مضاف",profile.username,
      profile.role==="coordinator"?"منسق":profile.role==="team"?"فريق استجابة":"مؤسسة",
      profile.camp||profile.organization||""].filter(Boolean).join(" · ");
    const profileForm=$("account-profile-form");
    profileForm.elements.full_name.value=profile.full_name||"";
    profileForm.elements.username.value=profile.username;
    const notices=await api("/notifications",undefined,"GET",true);
    const rows=(notices.items||[]).slice(0,20).map(item=>{
      const row=element("article",item.title+" · "+new Date(Metrics.instant(item.created_at)).toLocaleString("ar"));
      if(item.body)row.append(element("p",item.body));
      if(!item.read){const read=element("button","تحديد كمقروء");read.onclick=()=>run(async()=>{await api("/notifications/"+item.id+"/read",undefined,"POST",true);await openAccount("notifications");});row.append(read);}
      return row;
    });
    $("account-notifications").replaceChildren(...(rows.length?rows:[element("p","لا توجد إشعارات حالية.")]));
    showAccountSection(name);if(!accountDialog.open)accountDialog.showModal();
  }catch(error){message(error.message,true);}
}
document.querySelectorAll("[data-open-account]").forEach(button=>button.onclick=()=>{button.closest("details")?.removeAttribute("open");openAccount(button.dataset.openAccount);});
document.querySelectorAll("[data-account-tab]").forEach(button=>button.onclick=()=>showAccountSection(button.dataset.accountTab));
$("account-close").onclick=()=>accountDialog.close();
$("account-logout").onclick=$("org-account-logout").onclick=async()=>{accountDialog.close();document.querySelectorAll(".account-menu").forEach(menu=>menu.removeAttribute("open"));await logout();message("تم تسجيل الخروج");};
form("account-profile-form",async data=>{await api("/account",data,"PUT",true);message("تم حفظ بيانات الحساب.");await openAccount("profile");});
form("account-password-form",async data=>{await api("/account/password",data,"POST",true);accountDialog.close();await logout(false);message("تم تغيير كلمة المرور. سجّل الدخول مجددًا.");});
document.querySelectorAll("[data-toggle-password]").forEach(button=>button.onclick=()=>{const input=button.parentElement.querySelector("input");input.type=input.type==="password"?"text":"password";button.textContent=input.type==="password"?"إظهار":"إخفاء";});
$("new-account-password").addEventListener("input",event=>{
  const value=event.target.value,score=[value.length>=12,/[a-z]/.test(value),/[A-Z]/.test(value),/\d/.test(value)&&/[^A-Za-z0-9]/.test(value)].filter(Boolean).length;
  $("password-strength").value=score;
  $("password-strength-text").textContent=["أدخل كلمة مرور جديدة","ضعيفة","متوسطة","جيدة","قوية"][score];
});

async function api(path,data,method="GET",privateRequest=false){
  const headers={"Content-Type":"application/json"};
  if(privateRequest)headers.Authorization="Bearer "+token;
  let res;
  try{
    res=await fetch("/api"+path,{method,headers,body:data===undefined?undefined:JSON.stringify(data),signal:AbortSignal.timeout(20000)});
  }catch{
    throw Error(method==="GET"?"تعذر الاتصال بالخدمة. تحقق من الشبكة وحاول مجددًا.":"تعذّر تأكيد العملية. تحقق من النتيجة قبل إعادة المحاولة.");
  }
  if(privateRequest && res.status===401){
    logout(false);
    throw Error("انتهت الجلسة. سجّل الدخول مجددًا.");
  }
  if(!res.ok){
    const errors={401:"اسم المستخدم أو كلمة المرور غير صحيحة.",403:privateRequest?"ليست لديك صلاحية لهذا الإجراء.":"تحقق من المخيم ورمز الدخول.",404:"لم يتم العثور على البلاغ.",409:"تعذّر تغيير حالة البلاغ. حدّث القائمة وتحقق من الحالة.",422:"تحقق من الحقول المطلوبة وطول النصوص.",429:"طلبات كثيرة. انتظر دقيقة قبل المحاولة مجددًا."};
    if(path.startsWith("/account")){let detail="";try{const payload=await res.clone().json();if(typeof payload.detail==="string")detail=payload.detail;}catch{}if(detail)throw Error(detail);}
    throw Error(errors[res.status]||"الخدمة غير متاحة حاليًا. حاول لاحقًا.");
  }
  return res.json().catch(()=>{throw Error("تعذّرت قراءة استجابة الخدمة.");});
}
// Serialize mutations and navigation until the current request settles.
async function run(task){
  if(busy)return;
  busy=true;
  message();
  const controls=document.querySelectorAll("button:enabled,input:enabled,select:enabled,textarea:enabled");
  try{
    const pending=task();
    controls.forEach(c=>c.disabled=true);
    await pending;
  }catch(e){message(e.message,true);}
  finally{controls.forEach(c=>c.disabled=false);busy=false;}
}
function form(id,task){
  $(id).onsubmit=e=>{
    e.preventDefault();
    const data=Object.fromEntries(new FormData(e.target));
    run(()=>task(data));
  };
}
function radio(parent,name,value,text,checked=false,iconId=value){
  const label=element("label"), input=element("input");
  Object.assign(input,{type:"radio",name,value,checked,defaultChecked:checked,required:true});
  label.append(input);
  if(name==="category")label.append(icon(iconId));
  label.append(text);
  parent.append(label);
}
for(const [value,text] of Object.entries(citizenCategories))radio($("categories"),"category",value,text,false,categoryIcons[value]);
async function loadCamps(){
  const select=$("camps");
  $("retry").hidden=true;
  select.replaceChildren(new Option("جارٍ تحميل المخيمات…",""));
  select.disabled=true;
  try{
    const camps=await api("/camps");
    if(!Array.isArray(camps)||!camps.length)throw Error("لا توجد مخيمات متاحة حاليًا.");
    select.replaceChildren(new Option("اختر المخيم",""));
    for(const c of camps)select.add(new Option(c.name,c.id));
    select.disabled=false;
    message();
  }catch(e){
    select.replaceChildren(new Option("تعذر تحميل المخيمات",""));
    select.disabled=false;
    $("retry").hidden=false;
    if(active==="report")message((e?.message||"تعذر تحميل قائمة المخيمات.")+" قد يكون الخادم في وضع التشغيل الأولي؛ أعد المحاولة خلال لحظات.",true);
  }
}
$("retry").onclick=loadCamps;
loadCamps();
api("/health").then(()=>{
  $("health").className="ready";
  $("health").textContent="الخدمة متاحة";
}).catch(()=>$("health").textContent="الخدمة غير متاحة");

const tracking=$("track-form").elements.tracking;
function reference(value){
  $("reference").textContent=tracking.value=value;
  $("saved").hidden=!value;
  $("result").hidden=true;
  try{
    if(value)sessionStorage.setItem("lastReport",value);
    else sessionStorage.removeItem("lastReport");
  }catch{/* Storage may be disabled on shared browsers. */}
}
try{reference(sessionStorage.getItem("lastReport")||"");}catch{}
$("forget").onclick=()=>{reference("");message("تم مسح الرقم من الصفحة.");};
$("copy").onclick=async()=>{
  try{await navigator.clipboard.writeText($("reference").textContent);message("تم نسخ الرقم.");}
  catch{tracking.value=$("reference").textContent;tracking.select();message("انسخ الرقم المحدد يدويًا.");}
};
form("report-form",async _submittedData=>{
  const data=collectReportDraft();
  data.camp_id=Number(data.camp_id);
  for(const key of ["area","problem_location","occurred_at","reporter_name","reporter_phone","reporter_residence_area"]){if(!data[key])delete data[key];}
  $("report-form").elements.reporter_name.value="";
  $("report-form").elements.reporter_phone.value="";
  $("report-form").elements.reporter_residence_area.value="";
  $("submission-reference").hidden=true;
  const report=await saveDraft(data,navigator.onLine?"pending":"draft");
  if(navigator.onLine){
    await sendPending(report,data);
  }else{
    report.status="pending";await CrisisSyncOffline.put(report);await renderPending();
    message("حُفظت المسودة غير الحساسة محليًا دون بيانات التواصل. لن يُؤكد وصولها حتى يعود الاتصال والإرسال الناجح.");
  }
});
tracking.oninput=()=>$("result").hidden=true;
form("track-form",async data=>{
  $("result").hidden=true;
  const id=data.tracking.trim();
  if(!/^[\w-]+$/.test(id))throw Error("تحقق من صيغة رقم التتبع.");
  const r=await api("/track/"+encodeURIComponent(id));
  const time=new Date(/Z|[+-]\d\d:\d\d$/.test(r.updated_at)?r.updated_at:r.updated_at+"Z");
  $("result").replaceChildren(element("b",statuses[r.status]),element("p","آخر تحديث بالتوقيت المحلي · "+time.toLocaleString("ar")));
  const list=element("ol","","timeline");
  for(const event of r.timeline||[]){
    const entry=element("li");
    entry.append(element("b",statuses[event.status]),element("time",new Date(Metrics.instant(event.changed_at)).toLocaleString("ar")));
    list.append(entry);
  }
  if(list.children.length)$("result").append(list);
  else $("result").append(element("p","لا توجد انتقالات مسجّلة."));
  $("result").hidden=false;
});
form("login-form",async data=>{
  const user=await api("/login",data,"POST");
  token=user.access_token;
  role=user.role;
  $("login-form").reset();
  $("login-form").hidden=true;
  $("dashboard").hidden=role==="humanitarian_org";
  $("org-dashboard").hidden=role!=="humanitarian_org";
  tab("staff");
  await refresh();
});
async function refresh(){
  if(role==="humanitarian_org"){
    const [data,profile,clusters,notificationData]=await Promise.all([
      api("/org/dashboard",undefined,"GET",true),
      api("/org/me",undefined,"GET",true),
      api("/org/clusters",undefined,"GET",true),
      api("/notifications",undefined,"GET",true),
    ]);
    $("dashboard").hidden=true;
    $("org-dashboard").hidden=false;
    $("org-name").textContent=profile.organization.name;
    $("org-profile").textContent="التخصصات: "+profile.specialties.map(value=>categories[value]||value).join("، ")+" | المخيمات المخولة: "+profile.authorized_camps.map(camp=>camp.name).join("، ");
    renderOrganization(data,clusters,notificationData);
    return;
  }
  const list=await api("/dashboard",undefined,"GET",true);
  teams=role==="coordinator"?await api("/teams",undefined,"GET",true):[];
  duplicateGroups=role==="coordinator"?await api("/duplicates",undefined,"GET",true):[];
  incidentClusters=role==="coordinator"?await api("/coordinator/clusters",undefined,"GET",true):[];
  items=list;
  render();
}
$("refresh").onclick=()=>run(refresh);
$("org-refresh").onclick=()=>run(refresh);

function orgCard(row,available){
  const card=element("article","","panel org-card");
  if(row.immediate_danger)card.append(element("b","تنبيه خطر فوري","org-danger"));
  card.append(element("strong",row.title),
    element("p","المخيم: "+(row.camp_name||"غير محدد")+" · التاريخ: "+(row.created_at?new Date(Metrics.instant(row.created_at)).toLocaleDateString("ar"): "غير محدد")),
    element("p","الفئة: "+categories[row.category]+" · الأولوية: ",""),
    element("span",priorities[row.priority],"chip "+(row.priority||"").replace(" ","")),
    element("p","الحالة: "+statuses[row.status]));
  const details=element("button","عرض التفاصيل");
  details.onclick=()=>run(async()=>{
    const data=await api("/org/incidents/"+row.incident_id,undefined,"GET",true);
    const existing=card.querySelector(".org-details");
    if(existing){existing.remove();details.textContent="عرض التفاصيل";return;}
    const detail=element("div","","org-details");
    detail.append(element("p",data.description),element("p","المخيم: "+data.camp_name+" · الفئة: "+categories[data.category]));
    card.append(detail);details.textContent="إخفاء التفاصيل";
  });
  card.append(details);
  if(!available&&row.claim_id){
    const statusText=row.status;
    if(statusText==="Verified"){
      const start=element("button","بدء المعالجة","primary");
      start.onclick=()=>run(async()=>{await api("/org/claims/"+row.claim_id+"/start",undefined,"POST",true);await refresh();message("تم بدء المعالجة.");});
      card.append(start);
    }else if(statusText==="In Progress"){
      const resolve=element("button","تأكيد المعالجة","primary");
      resolve.onclick=()=>run(async()=>{await api("/org/claims/"+row.claim_id+"/resolve",undefined,"POST",true);await refresh();message("تمت معالجة المهمة وبانتظار إغلاق المنسق.");});
      card.append(resolve);
    }
  }
  if(available){
    const button=element("button","استلام البلاغ","primary");
    button.onclick=()=>run(async()=>{
      await api("/org/incidents/"+row.incident_id+"/claim",undefined,"POST",true);
      await refresh();
      message("تم استلام البلاغ.");
    });
    card.append(button);
  }
  return card;
}

function renderOrganization(data,clusters=[],notificationData={items:[],unread:0}){
  const filtered=clusters.filter(row=>(!orgCategoryFilter||row.category===orgCategoryFilter)&&
    (!orgDateFilter||(row.first_report_at||"").slice(0,10)===orgDateFilter)&&
    (!orgRiskFilter||row.risk_level===orgRiskFilter));
  const available=filtered.filter(row=>row.eligible&&!row.claim_id&&!row.claimed_by_other&&row.status!=="Closed");
  const active=filtered.filter(row=>row.claim_id&&row.claim_status!=="Resolved"&&row.claim_status!=="Released").concat(filtered.filter(row=>row.claimed_by_other));
  const resolved=filtered.filter(row=>row.claim_id&&row.claim_status==="Resolved");
  $("org-metrics").replaceChildren(
    metric("إجمالي الحوادث",clusters.length),
    metric("حرجة",clusters.filter(row=>row.risk_level==="Critical").length),
    metric("غير مستلمة",available.length),
    metric("قيد العمل",active.filter(row=>!row.claimed_by_other).length),
    metric("بلاغات مرتبطة",clusters.reduce((sum,row)=>sum+row.report_count,0)),
  );
  const chartRows=clusters.map(row=>({...row,created_at:row.first_report_at}));
  const riskOptions={Critical:"حرجة",High:"مرتفعة",Medium:"متوسطة",Low:"منخفضة"};
  const clear=element("button",orgCategoryFilter||orgDateFilter||orgRiskFilter?"مسح مرشح الرسم":"عرض كل الحوادث");
  clear.onclick=()=>{orgCategoryFilter="";orgDateFilter="";orgRiskFilter="";renderOrganization(data,clusters,notificationData);};
  $("org-charts").replaceChildren(Phase5Charts.donut("الحوادث حسب النوع",chartRows,"category",categories,value=>{
    orgCategoryFilter=orgCategoryFilter===value?"":value;renderOrganization(data,clusters,notificationData);
  }),Phase5Charts.donut("الحوادث حسب الخطورة",chartRows,"risk_level",riskOptions,value=>{
    orgRiskFilter=orgRiskFilter===value?"":value;renderOrganization(data,clusters,notificationData);
  }),Phase5Charts.timeLine("الحوادث عبر الزمن",chartRows,value=>{
    orgDateFilter=orgDateFilter===value?"":value;renderOrganization(data,clusters,notificationData);
  }),clear);
  $("org-available").replaceChildren(...available.map(row=>clusterCard(row,"available")));
  $("org-active").replaceChildren(...active.map(row=>clusterCard(row,"active")));
  $("org-resolved").replaceChildren(...resolved.map(row=>clusterCard(row,"resolved")));
  if(!available.length)$("org-available").append(element("p","لا توجد حوادث متاحة حاليًا."));
  if(!active.length)$("org-active").append(element("p","لا توجد حوادث نشطة."));
  if(!resolved.length)$("org-resolved").append(element("p","لا توجد حوادث منجزة."));
  $("org-notification-count").textContent=String(notificationData.unread||0);
  $("org-notifications").replaceChildren(...(notificationData.items||[]).slice(0,8).map(item=>{
    const row=element("article","","notification-row"+(item.read?"":" unread"));
    row.append(element("strong",item.title),element("p",item.body),element("small",new Date(Metrics.instant(item.created_at)).toLocaleString("ar")));
    if(!item.read){const read=element("button","تحديد كمقروء");read.onclick=()=>run(async()=>{await api("/notifications/"+item.id+"/read",undefined,"POST",true);await refresh();});row.append(read);}
    return row;
  }));
}

function clusterCard(row,mode){
  const card=element("article","","panel org-card");
  if(row.immediate_danger)card.append(element("b","خطر فوري نشط · مراجعة عاجلة","org-danger"));
  const level=priorities[row.risk_level]||row.risk_level;
  card.append(element("strong",row.title),
    element("p","المخيم: "+row.camp_name+" · المنطقة: "+row.area),
    element("p","النوع: "+(categories[row.category]||row.category)+" · الخطورة: "+level+" ("+row.risk_score+"/100)"),
    element("p",row.report_count+" بلاغ مرتبط · "+row.distinct_reporters+" معرّف تواصل مختلفًا (تقديري)"),
    element("p","من "+new Date(Metrics.instant(row.first_report_at)).toLocaleString("ar")+" إلى "+new Date(Metrics.instant(row.last_report_at)).toLocaleString("ar")));
  const bar=element("div","","risk-bar"), fill=element("span");fill.style.width=Math.max(0,Math.min(100,row.risk_score))+"%";bar.append(fill);card.append(bar);
  const factorList=element("div","","risk-factors");
  for(const factor of row.risk_explanation?.factors||[]){
    const line=element("div","","risk-factor");
    line.append(element("span",riskFactorLabels[factor.key]||factor.key),element("small",String(factor.value)+" · وزن "+factor.weight+"% · مساهمة "+factor.contribution));
    const factorBar=element("div","","risk-bar"),factorFill=element("span");
    factorFill.style.width=Math.max(0,Math.min(100,Number(factor.points)||0))+"%";factorBar.append(factorFill);line.append(factorBar);factorList.append(line);
  }
  if(factorList.children.length)card.append(element("p","الدرجة المقترحة للدعم فقط؛ تُعتمد الاستجابة بعد مراجعة المؤسسة."),factorList);
  if(row.claimed_by_other)card.append(element("p","مستلمة من مؤسسة مخوّلة أخرى."));
  const timeline=element("button","عرض الخط الزمني");timeline.onclick=()=>run(async()=>{
    const events=await api("/org/clusters/"+row.id+"/timeline",undefined,"GET",true);
    let list=card.querySelector(".org-timeline");
    if(list){list.remove();timeline.textContent="عرض الخط الزمني";return;}
    list=element("ol","","org-timeline");
    for(const event of events){const li=element("li",event.label+" · "+new Date(Metrics.instant(event.at)).toLocaleString("ar"));list.append(li);}
    card.append(list);timeline.textContent="إخفاء الخط الزمني";
  });card.append(timeline);
  if(mode==="available"){
    const claim=element("button","استلام الحادثة","primary");
    claim.onclick=()=>run(async()=>{await api("/org/clusters/"+row.id+"/claim",undefined,"POST",true);await refresh();message("تم استلام الحادثة.");});
    card.append(claim);
  } else if(row.claim_id&&mode==="active"){
    if(row.claim_status==="Active"){
      const start=element("button","بدء المعالجة","primary");start.onclick=()=>run(async()=>{await api("/org/claims/"+row.claim_id+"/start",undefined,"POST",true);await refresh();});card.append(start);
      const done=element("button","تأكيد المعالجة");done.onclick=()=>run(async()=>{await api("/org/claims/"+row.claim_id+"/resolve",undefined,"POST",true);await refresh();});card.append(done);
    }
    const contact=element("button","بيانات التواصل المصرح بها");contact.onclick=()=>run(async()=>{
      const data=await api("/org/incidents/"+row.incident_id+"/contact",undefined,"GET",true);
      const detail=card.querySelector(".contact-detail");
      if(detail){detail.remove();return;}
      card.append(element("p",[(data.name||""), (data.phone||""), (data.demo_id||""), (data.residence_area||"")].filter(Boolean).join(" · ")||"لم يقدّم المبلّغ بيانات تواصل.","contact-detail"));
    });card.append(contact);
  }
  return card;
}

$("org-read-all").onclick=()=>run(async()=>{await api("/notifications/read-all",undefined,"POST",true);await refresh();});
function card(i){
  const row=element("details"), head=element("summary"), body=element("div","","stack");
  head.append(icon(i.category),element("strong",i.title));
  const active=Metrics.active(i), rank=Metrics.priority(i);
  if(i.immediate_danger&&active){
    const warning=element("span","خطر فوري","chip urgent");
    warning.prepend(icon("alert"));head.append(warning);
    row.classList.add("urgentRow");
  }
  head.append(element("span",priorities[rank],"chip "+(active?rank:"past")),element("span",statuses[i.status],"chip state"));
  body.append(element("b",categories[i.category]),element("p",i.description),priorityCard(i));
  const linkedCluster=incidentClusters.find(cluster=>cluster.members.includes(i.id));
  if(linkedCluster){
    const risk=element("section","","cluster-risk");
    risk.append(element("h3","حادثة مجمّعة · "+linkedCluster.report_count+" بلاغ"),
      element("p","الخطورة المقترحة: "+priorities[linkedCluster.risk_level]+" · "+linkedCluster.risk_score+"/100. القرار النهائي يبقى للمنسق."));
    const factors=element("div","","risk-factors");
    for(const factor of linkedCluster.risk_explanation?.factors||[]){
      const line=element("div","","risk-factor");line.append(element("span",riskFactorLabels[factor.key]||factor.key),element("small","وزن "+factor.weight+"% · مساهمة "+factor.contribution));
      const progress=element("div","","risk-bar"),progressFill=element("span");progressFill.style.width=Math.max(0,Math.min(100,Number(factor.points)||0))+"%";progress.append(progressFill);line.append(progress);factors.append(line);
    }
    if(factors.children.length)risk.append(factors);
    if(linkedCluster.immediate_danger)risk.append(element("b","خطر فوري نشط · تُعرض للمراجعة العاجلة مهما كانت الدرجة المعتمدة.","org-danger"));
    if(linkedCluster.members.length>1){
      const split=element("button","فصل هذا البلاغ عن الحادثة");split.onclick=()=>run(async()=>{
        const reason=prompt("سبب فصل البلاغ (3 أحرف على الأقل):");if(!reason||reason.trim().length<3)return;
        await api("/coordinator/clusters/"+linkedCluster.id+"/split/"+i.id,{reason:reason.trim()},"POST",true);await refresh();message("تم فصل البلاغ مع الاحتفاظ بسجله.");
      });risk.append(split);
    }
    body.append(risk);
  }
  if(i.created_at)body.append(element("p","وقت الإرسال · "+new Date(Metrics.instant(i.created_at)).toLocaleString("ar")));
  const duplicateGroup=duplicateGroups.find(group=>group.incident_id===i.id);
  if(role==="coordinator"&&duplicateGroup){
    const box=element("section","","duplicate-alert");
    box.append(element("h3","تنبيه احتمال ارتباط ببلاغ سابق"));
    for(const candidate of duplicateGroup.candidates){
      if(candidate.review)continue;
      const compare=element("article","","duplicate-compare");
      compare.append(element("strong",candidate.title),
        element("bdi",candidate.similarity+"% · "+candidate.classification,"similarity"),
        element("p","الفئة: "+categories[candidate.category]+" · الحالة: "+statuses[candidate.status]+" · التاريخ: "+new Date(Metrics.instant(candidate.created_at)).toLocaleString("ar")+" · الأولوية: "+priorities[candidate.priority]),
        element("p","الأسباب: "+candidate.reasons.join("؛ ")));
      const reason=element("textarea");
      reason.placeholder="سبب قرار المراجعة";
      reason.maxLength=1000;
      const actions=element("div","","row");
      for(const [decision,text,cls] of [["confirmed","تأكيد ارتباط","primary"],["rejected","رفض الاقتراح","reject"]]){
        const button=element("button",text,cls);
        button.onclick=()=>run(async()=>{
          if(reason.value.trim().length<3)throw Error("أدخل سببًا لا يقل عن 3 أحرف لقرار المراجعة.");
          await api("/incidents/"+i.id+"/duplicate-review",{candidate_id:candidate.id,decision,reason:reason.value.trim()},"POST",true);
          await refresh();
          message(decision==="confirmed"?"تم تأكيد الارتباط داخليًا":"تم رفض اقتراح التشابه.");
        });
        actions.append(button);
      }
      compare.append(reason,actions);
      box.append(compare);
    }
    if(box.children.length>1)body.append(box);
  }
  row.append(head,body);
  const coord=role==="coordinator";
  if(coord&&!["Submitted","Closed","Rejected"].includes(i.status)){
    const previous=i.approved_priority||i.suggested_priority;
    const edit=element("div","","priority-edit");
    edit.append(element("h3","تعديل الأولوية المعتمدة"));
    const transition=element("p","السابقة: "+priorities[previous],"priority-transition");
    const select=element("select");
    for(const [key,text] of Object.entries(priorities))select.add(new Option(text,key,false,key===previous));
    select.setAttribute("aria-label","الأولوية الجديدة");
    const reason=element("textarea");
    reason.maxLength=1000;
    reason.setAttribute("aria-label","سبب تعديل الأولوية");
    reason.placeholder="اكتب سبب تعديل الأولوية";
    const reasonLabel=element("label","سبب التعديل (مطلوب عند الاختلاف)");
    reasonLabel.append(reason);
    const save=element("button","حفظ تعديل الأولوية","primary");
    const refreshEdit=()=>{
      const changed=select.value!==previous;
      transition.textContent="السابقة: "+priorities[previous]+"  ←  الجديدة: "+priorities[select.value];
      transition.classList.toggle("changed",changed);
      reason.required=changed;
      save.disabled=!changed;
    };
    select.onchange=refreshEdit;
    refreshEdit();
    const selectLabel=element("label","الأولوية الجديدة");
    selectLabel.append(select);
    edit.append(transition,selectLabel,reasonLabel,save);
    save.onclick=()=>run(async()=>{
      if(select.value===previous)return;
      if(!reason.value.trim()){reason.focus();throw Error("اكتب سبب تعديل الأولوية قبل الحفظ.");}
      await api("/incidents/"+i.id,{approved_priority:select.value,notes:reason.value.trim()},"PUT",true);
      await refresh();
      message("تم تعديل الأولوية وتوثيق السبب.");
    });
    body.append(edit);
  }
  const next=(coord?{Submitted:"Verified",Verified:"Assigned",Resolved:"Closed"}:{Assigned:"In Progress","In Progress":"Resolved"})[i.status];
  if(!next)return row;
  const select=element("select"), notes=element("textarea"), actions=element("div","","row");
  if(next==="Verified"||next==="Assigned"){
    const label=element("label",next==="Verified"?"اعتماد الأولوية":"فريق الاستجابة");
    if(next==="Verified"){
      for(const [key,text] of Object.entries(priorities))select.add(new Option(text,key,false,key===i.suggested_priority));
    }else{
      select.add(new Option("اختر الفريق",""));
      for(const [idx,t] of teams.entries())select.add(new Option("فريق الاستجابة "+(idx+1)+" · "+t.username,t.id));
    }
    label.append(select);
    body.append(label);
  }
  notes.maxLength=1000;
  const label=element("label","ملاحظة مع التحديث (اختيارية)");
  if(next==="Verified"){
    select.onchange=()=>{
      const required=select.value!==i.suggested_priority;
      label.firstChild.textContent=required?"سبب تعديل الأولوية (مطلوب)":"ملاحظة مع التحديث (اختيارية)";
      notes.required=required;
    };
  }
  label.append(notes);
  body.append(label,actions);
  function action(text,status,cls){
    const button=element("button",text,cls);
    button.onclick=()=>run(async()=>{
      const data={status};
      if(notes.value.trim())data.notes=notes.value.trim();
      if(status==="Verified"){
        data.approved_priority=select.value;
        if(select.value!==i.suggested_priority&&!data.notes){
          notes.focus();
          throw Error("اكتب سبب تغيير الأولوية قبل الاعتماد.");
        }
      }
      if(status==="Assigned"){
        if(!select.value)throw Error("اختر فريق الاستجابة أولًا.");
        data.assigned_to=Number(select.value);
      }
      if(["Rejected","Closed"].includes(status)&&!confirm("تأكيد "+text+"؟ لا يمكن تعديل البلاغ بعد ذلك."))return;
      await api("/incidents/"+i.id,data,"PUT",true);
      try{await refresh();message("تم تحديث البلاغ.");}
      catch(e){if(!role)throw e;clearBoard();items=[];throw Error("حُفظ التغيير. حدّث القائمة لاستعادة البيانات.");}
    });
    actions.append(button);
  }
  action(({Verified:"تحقق واعتماد",Assigned:"تكليف الفريق","In Progress":"بدء العمل",Resolved:"تأكيد المعالجة",Closed:"إغلاق البلاغ"})[next],next,"primary");
  if(["Verified","Assigned"].includes(next))action("رفض البلاغ","Rejected","reject");
  return row;
}


