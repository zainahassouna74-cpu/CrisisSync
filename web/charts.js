const Phase5Charts = (() => {
  function panel(title){
    const node=document.createElement("section");
    node.className="panel phase-chart";
    node.append(Object.assign(document.createElement("h2"),{textContent:title}));
    return node;
  }

  function donut(title, rows, key, options, onSelect){
    const counts=new Map();
    for(const row of rows){
      const value=row[key];
      if(value)counts.set(value,(counts.get(value)||0)+1);
    }
    const total=rows.length||1;
    const colors=["#168A80","#E97916","#E8BB18","#D62B39","#526877","#82B366"];
    let cursor=0;
    const segments=[];
    for(const [value,label] of Object.entries(options)){
      const count=counts.get(value)||0;
      const end=cursor+(count/total*100);
      segments.push(`${colors[segments.length%colors.length]} ${cursor}% ${end}%`);
      cursor=end;
    }
    const node=panel(title);
    const visual=document.createElement("div");
    visual.className="donut-layout";
    const ring=document.createElement("div");
    ring.className="donut";
    ring.style.background=segments.length?`conic-gradient(${segments.join(",")})`:"#edf3f3";
    ring.append(Object.assign(document.createElement("bdi"),{textContent:String(rows.length)}));
    const legend=document.createElement("div");
    legend.className="chart-legend";
    for(const [index,[value,label]] of Object.entries(options).entries()){
      const count=counts.get(value)||0;
      const button=document.createElement("button");
      button.type="button";
      button.disabled=!count;
      button.append(Object.assign(document.createElement("i"),{className:"legend-dot"}));
      button.lastChild.style.background=colors[index%colors.length];
      button.append(document.createTextNode(`${label} · ${count}`));
      button.onclick=()=>onSelect(value);
      legend.append(button);
    }
    visual.append(ring,legend);
    node.append(visual);
    return node;
  }

  function timeLine(title, rows, onSelect){
    const counts=new Map();
    for(const row of rows){
      const day=(row.created_at||"").slice(0,10);
      if(day)counts.set(day,(counts.get(day)||0)+1);
    }
    const ordered=[...counts.entries()].sort(([a],[b])=>a.localeCompare(b));
    const node=panel(title);
    if(!ordered.length){node.append(Object.assign(document.createElement("p"),{textContent:"لا توجد تواريخ مسجلة."}));return node;}
    const width=760,height=300;
    const padding={top:24,right:22,bottom:58,left:48};
    const max=Math.max(...ordered.map(([,n])=>n),1);
    const plotWidth=width-padding.left-padding.right;
    const plotHeight=height-padding.top-padding.bottom;
    const step=ordered.length>1?plotWidth/(ordered.length-1):0;
    const points=ordered.map(([day,n],index)=>{
      const x=padding.left+(ordered.length>1?index*step:plotWidth/2);
      const y=padding.top+(1-n/max)*plotHeight;
      return {day,n,x,y};
    });
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("viewBox",`0 0 ${width} ${height}`);
    svg.setAttribute("preserveAspectRatio","xMidYMid meet");
    svg.setAttribute("role","img");
    svg.setAttribute("aria-label","خط زمني لعدد البلاغات عبر الأيام");
    const tickCount=Math.min(max,5);
    for(let tick=0;tick<=tickCount;tick++){
      const value=Math.round(max*tick/tickCount);
      const y=padding.top+(1-value/max)*plotHeight;
      const grid=document.createElementNS(svg.namespaceURI,"line");
      grid.setAttribute("x1",padding.left);grid.setAttribute("x2",width-padding.right);
      grid.setAttribute("y1",y);grid.setAttribute("y2",y);
      grid.setAttribute("class","chart-grid");
      svg.append(grid);
      const label=document.createElementNS(svg.namespaceURI,"text");
      label.setAttribute("x",padding.left-10);label.setAttribute("y",y+4);
      label.setAttribute("class","chart-axis-label");label.setAttribute("text-anchor","end");
      label.textContent=String(value);
      svg.append(label);
    }
    const poly=document.createElementNS(svg.namespaceURI,"polyline");
    poly.setAttribute("points",points.map(p=>`${p.x},${p.y}`).join(" "));
    poly.setAttribute("fill","none");
    poly.setAttribute("stroke","#168A80");
    poly.setAttribute("stroke-width","4");
    poly.setAttribute("vector-effect","non-scaling-stroke");
    svg.append(poly);
    const labelEvery=Math.max(1,Math.ceil(points.length/6));
    for(const [index,point] of points.entries()){
      const hit=document.createElementNS(svg.namespaceURI,"circle");
      hit.setAttribute("cx",point.x);hit.setAttribute("cy",point.y);hit.setAttribute("r","7");
      hit.setAttribute("fill","#142B3D");
      hit.style.cursor="pointer";
      hit.append(Object.assign(document.createElementNS(svg.namespaceURI,"title"),{textContent:`${point.day}: ${point.n}`}));
      hit.addEventListener("click",()=>onSelect(point.day));
      svg.append(hit);
      if(index%labelEvery===0||index===points.length-1){
        const dateLabel=document.createElementNS(svg.namespaceURI,"text");
        dateLabel.setAttribute("x",point.x);dateLabel.setAttribute("y",height-26);
        dateLabel.setAttribute("class","chart-axis-label chart-date");dateLabel.setAttribute("text-anchor","middle");
        dateLabel.textContent=point.day.slice(5);
        svg.append(dateLabel);
      }
      const valueLabel=document.createElementNS(svg.namespaceURI,"text");
      valueLabel.setAttribute("x",point.x);valueLabel.setAttribute("y",point.y-12);
      valueLabel.setAttribute("class","chart-axis-label chart-value");valueLabel.setAttribute("text-anchor","middle");
      valueLabel.textContent=String(point.n);
      svg.append(valueLabel);
    }
    node.append(svg);
    const labels=document.createElement("div");
    labels.className="line-labels";
    for(const point of points)labels.append(Object.assign(document.createElement("button"),{
      textContent:`${point.day.slice(5)} · ${point.n}`,
      onclick:()=>onSelect(point.day),
      type:"button"
    }));
    node.append(labels);
    return node;
  }

  return {donut,timeLine};
})();
if(typeof module!=="undefined")module.exports=Phase5Charts;
