let view="overview";
const fields=["from","to","category","priority","status"];
function resetFilters(){
  for(const key of [...fields,"filter"])$(key).value="";
}
function clearBoard(){
  for(const key of ["summary","incidents","charts","performance","roster","empty"])$(key).replaceChildren();
}
function switchView(next){
  view=next;
  $("filter").value="";
  render();
}
for(const b of document.querySelectorAll("[data-view]"))b.onclick=()=>switchView(b.dataset.view);
for(const [key,options] of Object.entries({category:categories,priority:priorities,status:statuses})){
  for(const [k,v] of Object.entries(options))$(key).add(new Option(v,k));
}
for(const key of fields)$(key).onchange=render;
$("filter").oninput=render;
$("clear").onclick=()=>{resetFilters();render();};
$("toggleFilters").onclick=()=>{
  const isExpanded=$("toggleFilters").getAttribute("aria-expanded")==="true";
  const next=!isExpanded;
  $("toggleFilters").setAttribute("aria-expanded",String(next));
  $("toggleFilters").textContent=next?"إخفاء الفلاتر":"إظهار الفلاتر";
  $("filters").classList.toggle("expanded",next);
};
function metric(text,n,cls=""){
  const box=element("div","",cls);
  box.append(element("span",text),element("b",n??"—"));
  return box;
}
function chart(title,rows,key,options){
  const panel=element("div","","panel graph");
  panel.append(element("h2",title));
  const counts=new Map();
  for(const i of rows){
    const value=key==="priority"?Metrics.priority(i):key==="day"?Metrics.day(i):i[key];
    if(value)counts.set(value,(counts.get(value)||0)+1);
  }
  const pairs=options?Object.entries(options):[...counts.keys()].sort().map(k=>[k,k]);
  if(!pairs.length)panel.append(element("p","لا توجد تواريخ مسجلة."));
  const bars=element("div","","bars");
  for(const [value,label] of pairs){
    const n=counts.get(value)||0;
    const button=element("button","",key==="priority"?value:"");
    const bar=element("progress");
    bar.max=rows.length;bar.value=n;bar.setAttribute("aria-label",label);
    button.append(element("bdi",label),bar,element("b",n));
    button.title="عرض البلاغات · "+label+" · "+Math.round(n*100/rows.length)+"%";
    button.disabled=!n;
    button.onclick=()=>{
      if(key==="day")$("from").value=$("to").value=value;
      else $(key).value=value;
      switchView("reports");
    };
    bars.append(button);
  }
  panel.append(bars);
  return panel;
}
function render(){
  const coord=role==="coordinator";
  if(!coord)view="reports";
  $("side").hidden=!coord;
  for(const b of document.querySelectorAll("[data-view]")){
    if(b.dataset.view===view)b.setAttribute("aria-current","page");
    else b.removeAttribute("aria-current");
  }
  const filters=Object.fromEntries(fields.map(k=>[k,$(k).value]));
  const q=$("filter").value.trim().toLowerCase();
  const rows=Metrics.filter(items,filters).filter(i=>[i.title,i.description,categories[i.category],statuses[i.status],i.status].join(" ").toLowerCase().includes(q));
  const s=Metrics.stats(rows);
  const overview=view==="overview", analytics=view==="analytics";
  $("empty").hidden=!!rows.length;
  $("empty").textContent=filters.to&&filters.from>filters.to?"تاريخ البداية بعد النهاية. عدّل الفترة.":"لا توجد بلاغات مطابقة ضمن النطاق المحدد.";
  $("summary").replaceChildren(metric("إجمالي البلاغات",s.total),metric("المفتوحة",s.open),metric("تمت المعالجة",s.resolved),metric("المغلقة",s.closed),metric("خطر فوري نشط",s.danger,s.danger?"hot":""));
  $("performance").hidden=!(overview||analytics);
  $("definitions").hidden=$("performance").hidden;
  const duration=n=>n===null?"—":n+" د";
  $("performance").replaceChildren(metric("نسبة المعالجة",s.rate===null?"—":s.rate+"%"),metric("متوسط الاستجابة",duration(s.response)),metric("متوسط المعالجة",duration(s.resolution)));
  $("charts").replaceChildren();
  $("charts").hidden=!analytics||!rows.length;
  if(analytics&&rows.length){
    const selectCategory=value=>{$("category").value=value;switchView("reports");};
    const selectDay=value=>{$("from").value=value;$("to").value=value;switchView("reports");};
    $("charts").append(element("p","اختر فئة أو يومًا لعرض البلاغات المطابقة. الأولوية المعتمدة تسبق المقترحة. الزمن حسب يوم الإرسال (UTC)."),
      Phase5Charts.donut("توزيع فئات البلاغات",rows,"category",categories,selectCategory),
      Phase5Charts.timeLine("البلاغات عبر الزمن",rows,selectDay),
      chart("الأولوية",rows,"priority",priorities),chart("حالة البلاغ",rows,"status",statuses));
  }
  $("roster").hidden=view!=="teams";
  $("roster").replaceChildren();
  if(view==="teams"){
    for(const [idx,t] of teams.entries()){
      const work=Metrics.stats(rows.filter(i=>i.assigned_to===t.id));
      const completion=(work.resolved+work.closed);
      const percent=work.total?Math.round(completion*100/work.total):0;
      const box=element("article","","panel stack");
      box.append(element("h2","فريق الاستجابة "+(idx+1)),
        element("p","التكليفات · "+work.total+"   |   نشطة · "+work.open+"   |   عولجت · "+completion),
        element("p","نسبة الإنجاز · "+percent+"%"),
        element("progress"));
      box.lastChild.max=100;
      box.lastChild.value=percent;
      box.lastChild.setAttribute("aria-label","نسبة إنجاز فريق الاستجابة "+(idx+1));
      $("roster").append(box);
    }
    if(!teams.length)$("roster").append(element("p","لا توجد فرق مسجّلة."));
  }
  $("listing").hidden=analytics||view==="teams";
  $("listTitle").textContent=overview?"الأولوية الآن":coord?"البلاغات":"مهامي";
  const visible=overview?rows.filter(Metrics.active).slice(0,5):rows;
  $("incidents").replaceChildren(...visible.map(card));
  if(!visible.length)$("incidents").append(element("p",overview?"لا توجد بلاغات نشطة.":"لا توجد نتائج."));
}

