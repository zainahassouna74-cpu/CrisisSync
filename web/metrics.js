// Database timestamps are UTC; calendar filters and charts show the viewer's local calendar day.
const Metrics = (() => {
  const active = i => !["Resolved","Closed","Rejected"].includes(i.status);
  const priority = i => i.approved_priority || i.suggested_priority;
  const instant = value => Date.parse(/[Zz]|[+-]\d\d:\d\d$/.test(value)?value:value+"Z");
  const day = i => {
    const timestamp=instant(i.created_at||"");
    if(!Number.isFinite(timestamp))return "";
    const date=new Date(timestamp),pad=value=>String(value).padStart(2,"0");
    return date.getFullYear()+"-"+pad(date.getMonth()+1)+"-"+pad(date.getDate());
  };
  function filter(rows,f){
    return rows.filter(i=>(!f.from||day(i)>=f.from)&&(!f.to||(day(i)&&day(i)<=f.to))&&
      (!f.status||i.status===f.status)&&(!f.category||i.category===f.category)&&
      (!f.priority||priority(i)===f.priority));
  }
  function average(rows,field){
    const values=rows.filter(i=>i.created_at&&i[field]).map(i=>(instant(i[field])-instant(i.created_at))/60000)
      .filter(v=>Number.isFinite(v)&&v>=0);
    return values.length?Math.round(values.reduce((a,b)=>a+b,0)/values.length):null;
  }
  function stats(rows){
    const count=fn=>rows.filter(fn).length;
    const closed=count(i=>i.status==="Closed"),resolved=count(i=>i.status==="Resolved");
    const eligible=count(i=>i.status!=="Rejected");
    return {total:rows.length,open:count(active),closed,resolved,
      danger:count(i=>active(i)&&i.immediate_danger),
      rate:eligible?Math.round(1000*(closed+resolved)/eligible)/10:null,
      response:average(rows,"started_at"),resolution:average(rows,"resolved_at")};
  }
  return {active,priority,day,instant,filter,stats};
})();
if(typeof module!=="undefined")module.exports=Metrics;
