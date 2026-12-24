const priorityFactorLabels={
  severity:"الشدة",urgency:"الإلحاح",impact:"التأثير",
  vulnerability:"الهشاشة",escalation_risk:"خطر التصاعد"
};

function priorityCard(item){
  const data=item.explanation;
  const panel=element("section","","explain");
  const top=element("div","","row");
  const heading=element("h2","كيف حُسبت الأولوية؟");
  heading.prepend(icon("bars"));
  top.append(heading,element("bdi",item.priority_score.toFixed(2)+" / 5","score"));
  const decisions=element("div","","decisions");
  for(const [name,value,fallback] of [
    ["المقترحة",item.suggested_priority],["المعتمدة",item.approved_priority,"بانتظار الاعتماد"],
    ["التشغيلية",data.operational,"غير نشطة"]]){
    const box=element("div",name);
    box.append(element("strong",priorities[value]||fallback));
    decisions.append(box);
  }
  panel.append(top,element("p","دعم قرار بقواعد وأوزان ثابتة. يعتمد المنسّق الأولوية بعد المراجعة."),decisions);
  panel.append(element("p",data.summary_ar||"لا يتوفر تفسير للدرجة الحالية.","priority-summary"));
  if(data.urgent){
    const warning=element("div","الخطر الفوري يرفع المقترح إلى حرجة ويقدّم البلاغ النشط في الطابور حتى لو اعتمد المنسّق أولوية أقل. تبقى الدرجة كما هي.","override");
    warning.prepend(icon("alert"));panel.append(warning);
  }
  const group=element("div","","factors");
  for(const f of data.factors){
    const bar=element("progress");
    bar.max=1.5;bar.value=f.points;
    bar.setAttribute("aria-label","مساهمة "+priorityFactorLabels[f.key]+" بالنقاط");
    const row=element("div","","factor");
    const name=element("strong",priorityFactorLabels[f.key],"factor-name");
    const values=element("div","","factor-values");
    values.append(element("bdi","القيمة "+f.value,"factor-value"),
      element("bdi","الوزن "+f.weight+"%","factor-weight"));
    const contribution=element("div","","factor-contribution");
    contribution.append(bar,element("bdi",f.points.toFixed(2)+" نقطة","factor-points"));
    row.append(name,values,contribution);
    group.append(row);
  }
  const peak=data.factors.find(f=>data.leaders.includes(f.key)).points;
  const names=data.leaders.map(k=>priorityFactorLabels[k]).join(" و");
  panel.append(element("small","المساهمة بالنقاط = الدرجة × الوزن. أطول شريط يمثّل 1.50 نقطة."),group,
    element("p","التصنيف الحسابي "+priorities[data.band]+". أعلى مساهمة من "+names+" ("+peak.toFixed(2)+" نقطة"+(data.leaders.length>1?" لكل عامل":"")+").","insight"));
  return panel;
}
