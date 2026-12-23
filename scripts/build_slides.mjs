import fs from "node:fs/promises";
import {createRequire} from "node:module";
import {pathToFileURL} from "node:url";
const root = process.env.ARTIFACT_NODE_MODULES || "C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1221-1159-0_26.1221.1159.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules";
const require = createRequire(root + "/package.json");
const {Presentation,PresentationFile}=await import(pathToFileURL(require.resolve("@oai/artifact-tool")).href);
const slides=[["CrisisSync","Cloud-Based Camp Incident Prioritization and Response Coordination",["Course project","Zaina Hassouna · Farah Alzain · Bushra Abu Shamala"],"Introduce the team and the incident coordination problem."],["Dispersed sites make coordination difficult","OCHA estimated 1.6 million people across 1,721 displacement sites as of October 2026.",["Flooding and sewage overflow need timely attention","Waste and shelter damage also require follow-up","Source: OCHA, 10 December 2026"],"The figures describe displacement sites, not CrisisSync users."],["A shared incident workflow","Residents report incidents. Coordinators review and assign work.",["1  Submit with camp code and receive a tracking reference","2  Verify the report and approve a priority","3  Assign a team, update progress and confirm closure"],"Walk through the lifecycle using a synthetic flooding example."],["Priority remains a human decision","The system provides an explainable suggestion for coordinator review.",["Severity 30%   ·   Urgency 25%   ·   Impact 20%","Vulnerability 15%   ·   Escalation risk 10%","Immediate danger suggests Critical priority"],"Each factor is rated 1–5. Explain the thresholds and human approval."],["A lightweight cloud architecture","Proposed Azure deployment",["Mobile browser → HTTPS ingress → FastAPI","FastAPI → Azure Database for PostgreSQL","Azure monitoring, budget alerts and managed backups"],"The local prototype currently uses SQLite. Azure resources are not provisioned."],["The local prototype supports the core flow","The interface and API are implemented for local testing.",["Mobile-friendly reporting and reference tracking","Coordinator and response-team dashboards","REST endpoints for create, read, update and delete"],"Show the local demo if available. Use synthetic accounts only."],["Access follows the user's role","Staff access is limited to the relevant camp and assignments.",["Salted password and camp-code hashes","Signed, expiring staff tokens and request limits","HTTPS and shared ingress controls must be verified on Azure"],"The local rate limiter is per process. Production needs shared controls."],["Local tests cover the main workflow","Six automated tests passed in the current local test suite.",["Incident lifecycle and role restrictions","Validation, invalid credentials and cross-camp access","Rate limits, request size, backups and web assets"],"Cloud performance and recovery tests are still pending."],["Cost depends on usage and configuration","Azure pricing estimates are pending for both required scenarios.",["100 users: define activity and request assumptions","10,000 users: estimate traffic and database capacity","Record region, monthly prices and budget alert evidence"],"Use the Azure pricing calculator after choosing the deployment region."],["Next steps toward the final demo","Deploy and verify the service when the Azure account is ready.",["Provision PostgreSQL and Container Apps with HTTPS","Verify scaling, backup retention and budget alerts","Capture cloud evidence and rehearse the live workflow"],"Each team member should present a portion of the ten-minute session."]];
const p=Presentation.create({slideSize:{width:1280,height:720}});
function box(slide,x,y,w,h,fill){return slide.shapes.add({geometry:"rect",position:{left:x,top:y,width:w,height:h},fill,line:{style:"solid",fill:"none",width:0}});}
function text(slide,value,x,y,w,h,size,color,bold=false){
 const s=slide.shapes.add({geometry:"textbox",position:{left:x,top:y,width:w,height:h},fill:"none",line:{style:"solid",fill:"none",width:0}});
 s.text=value;s.text.style={fontSize:size,color,bold};return s;
}
for(const [i,[title,sub,items,note]] of slides.entries()){
 const s=p.slides.add();s.background.fill=i===0?"#123C43":"#F1F5F4";
 const dark=i===0;
 box(s,0,0,1280,10,"#58A6A0");
 text(s,"CRISISSYNC  /  CLOUD COURSE PROJECT",72,35,850,32,"15pt",dark?"#A7DED4":"#126C70",true);
 text(s,title,72,105,1130,100,i===0?"54pt":"34pt",dark?"#FFFFFF":"#17343B",true);
 text(s,sub,72,i===0?220:210,1120,95,i===0?"25pt":"21pt",dark?"#C8E7E1":"#526971");
 const y=i===0?380:320;
 for(let j=0;j<items.length;j++){
  box(s,72,y+j*78,8,52,"#58A6A0");
  text(s,items[j],100,y+j*78,1090,58,"20pt",dark?"#FFFFFF":"#17343B",false);
 }
 box(s,72,660,1136,2,"#A9C4C1");
 text(s,String(i+1).padStart(2,"0")+"  /  Working draft",72,670,500,30,"12pt",dark?"#C8E7E1":"#526971");
 s.speakerNotes.text=note+(i===1?"\\nSource: https://www.ochaopt.org/content/humanitarian-situation-report-10-december-2026":"");
}
if(process.env.RENDER_PREVIEWS === "1"){
 await fs.mkdir(".preview-slides",{recursive:true});
 for(const [i,s] of p.slides.items.entries()){
  const png=await p.export({slide:s,format:"png",scale:0.75});
  await fs.writeFile(".preview-slides/slide-"+String(i+1).padStart(2,"0")+".png",new Uint8Array(await png.arrayBuffer()));
 }
}
const file=await PresentationFile.exportPptx(p);
await file.save("docs/CrisisSync_Presentation_Draft.pptx");




