const initialIncidents = [
 {id:"INC-024",title:"Water supply disruption",description:"Multiple streets reporting no drinking water supply for the past two days.",area:"Ward 12 · Market Road",department:"Water Supply",reports:46,priority:"Critical",status:"In progress",updated:"12 min ago",eta:"Within 24 hours",icon:"◉",reason:"Repeated phrases 'no water' and 'supply stopped' across the same ward and time window."},
 {id:"INC-021",title:"Garbage not collected",description:"Waste collection missed across residential lanes near the bus stand.",area:"Ward 08 · Bus Stand",department:"Sanitation",reports:31,priority:"High",status:"Awaiting action",updated:"38 min ago",eta:"2 days",icon:"♻",reason:"Same sanitation issue reported by nearby streets; grouped by location and issue similarity."},
 {id:"INC-019",title:"Large pothole on main road",description:"Road damage causing traffic slowdown near the government hospital junction.",area:"Ward 03 · Hospital Road",department:"Roads & Highways",reports:18,priority:"High",status:"In progress",updated:"1 hour ago",eta:"3 days",icon:"⌁",reason:"Reports mention pothole, damaged road and the same junction."},
 {id:"INC-017",title:"Streetlights not working",description:"Several streetlights are not functioning along the park approach road.",area:"Ward 15 · Park Avenue",department:"Electricity",reports:12,priority:"Medium",status:"Awaiting action",updated:"2 hours ago",eta:"4 days",icon:"☼",reason:"Same lighting outage and road segment identified in multiple reports."},
 {id:"INC-015",title:"Drainage overflow",description:"Blocked drain causing overflow after recent rainfall.",area:"Ward 06 · Lake View",department:"Drainage",reports:9,priority:"Critical",status:"In progress",updated:"3 hours ago",eta:"Within 12 hours",icon:"≋",reason:"Reports contain drainage overflow and blocked drain keywords in the same locality."},
 {id:"INC-013",title:"Water pipeline leakage",description:"Continuous leakage reported near the community health centre.",area:"Ward 10 · Clinic Lane",department:"Water Supply",reports:7,priority:"Medium",status:"Resolved",updated:"Yesterday",eta:"Resolved",icon:"◉",reason:"Similar pipeline leakage reports were linked to one field repair."}
];
const initialComplaints = [
 {id:"JS-2026-1042",text:"No water supply in our street since yesterday",area:"Ward 12 · Market Road",language:"English",incident:"INC-024",status:"In progress",name:"Citizen",date:"Today, 09:42"},
 {id:"JS-2026-1041",text:"మా వీధిలో రెండు రోజులుగా నీళ్లు రావడం లేదు",area:"Ward 12 · Market Road",language:"Telugu",incident:"INC-024",status:"In progress",name:"Private citizen",date:"Today, 09:18"},
 {id:"JS-2026-1039",text:"Water supply stopped near market road",area:"Ward 12 · Market Road",language:"English",incident:"INC-024",status:"In progress",name:"Private citizen",date:"Today, 08:54"},
 {id:"JS-2026-1035",text:"Garbage has not been collected for 4 days",area:"Ward 08 · Bus Stand",language:"English",incident:"INC-021",status:"Awaiting action",name:"Private citizen",date:"Yesterday, 18:20"},
 {id:"JS-2026-1031",text:"రోడ్డు మీద పెద్ద గుంత ఉంది",area:"Ward 03 · Hospital Road",language:"Telugu",incident:"INC-019",status:"In progress",name:"Private citizen",date:"Yesterday, 16:05"},
 {id:"JS-2026-1028",text:"Street lights are not working",area:"Ward 15 · Park Avenue",language:"English",incident:"INC-017",status:"Awaiting action",name:"Private citizen",date:"Yesterday, 14:30"},
 {id:"JS-2026-1022",text:"Drain is blocked and water is overflowing",area:"Ward 06 · Lake View",language:"English",incident:"INC-015",status:"In progress",name:"Private citizen",date:"Yesterday, 11:10"}
];
let incidents = JSON.parse(localStorage.getItem("janaseva_incidents") || "null") || initialIncidents;
let complaints = JSON.parse(localStorage.getItem("janaseva_complaints") || "null") || initialComplaints;
let timeline = {};
let toastTimer;
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const save = () => { localStorage.setItem("janaseva_incidents",JSON.stringify(incidents));localStorage.setItem("janaseva_complaints",JSON.stringify(complaints)); };
const esc = s => String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const statusClass = s => s==="Resolved"?"status-resolved":s==="Awaiting action"?"status-pending":"status-progress";
const priorityClass = p => "priority-"+p.toLowerCase();
const statusBadge = s => `<span class="status-pill ${statusClass(s)}">${s==="Resolved"?"✓":"●"} ${esc(s)}</span>`;
const priorityBadge = p => `<span class="priority-pill ${priorityClass(p)}">● ${esc(p)}</span>`;
function toast(title,message){$("#toastTitle").textContent=title;$("#toastMessage").textContent=message;$("#toast").classList.add("show");clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("#toast").classList.remove("show"),3200)}
function navigate(view){$$(".page").forEach(p=>p.classList.toggle("active",p.id==="view-"+view));$$(".nav-item").forEach(n=>n.classList.toggle("active",n.dataset.view===view));$("#crumbTitle").textContent=({overview:"Overview",incidents:"Master incidents",complaints:"All complaints",tracking:"Track a complaint",officer:"Officer workspace",analytics:"Area insights"})[view];$("#sidebar").classList.remove("open");window.scrollTo({top:0,behavior:"smooth"});if(view==="incidents")renderIncidents();if(view==="complaints")renderComplaints();if(view==="officer")renderOfficer()}
$$(".nav-item").forEach(b=>b.addEventListener("click",()=>navigate(b.dataset.view)));
$$("[data-goto]").forEach(b=>b.addEventListener("click",()=>navigate(b.dataset.goto)));
$("#mobileMenu").addEventListener("click",()=>$("#sidebar").classList.toggle("open"));
$("#todayDate").textContent=new Date().toLocaleDateString("en-IN",{day:"numeric",month:"short",year:"numeric"});
function renderOverview(){
 $("#incidentNavCount").textContent=incidents.length;$("#totalComplaints").textContent=(1284+complaints.length-initialComplaints.length).toLocaleString("en-IN");$("#masterCount").textContent=(248+incidents.length-initialIncidents.length).toLocaleString("en-IN");
 $("#priorityIncidentRows").innerHTML=incidents.slice(0,4).map(i=>`<tr><td><div class="issue-cell"><strong class="id-link">${i.id}</strong><small>${esc(i.title)}</small></div></td><td>${esc(i.department)}</td><td><b>${i.reports}</b></td><td>${priorityBadge(i.priority)}</td><td>${statusBadge(i.status)}</td></tr>`).join("");
 $("#activityList").innerHTML=[["✓","green","Water Supply team inspected the main valve","INC-024 · 12 min ago"],["＋","blue","6 similar complaints grouped into one incident","INC-024 · 28 min ago"],["↗","amber","Road repair team assigned for site inspection","INC-019 · 1 hour ago"],["✓","green","Pipeline leakage marked as resolved","INC-013 · Yesterday"]].map(a=>`<div class="activity-item"><span class="activity-dot ${a[1]}">${a[0]}</span><div><strong>${a[2]}</strong><p>${a[3]}</p></div></div>`).join("");
 const depts=[["Water supply",34],["Sanitation",26],["Roads",18],["Drainage & others",22]];$("#departmentBars").innerHTML=depts.map(d=>`<div class="dept-row"><span>${d[0]}</span><div class="bar-track"><span style="width:${d[1]}%"></span></div><b>${d[1]}%</b></div>`).join("");
}
function renderIncidents(){
 const q=($("#incidentSearch")?.value||"").toLowerCase(),st=$("#incidentStatus")?.value||"all",pr=$("#incidentPriority")?.value||"all";
 const list=incidents.filter(i=>(st==="all"||i.status===st)&&(pr==="all"||i.priority===pr)&&[i.id,i.title,i.area,i.department].join(" ").toLowerCase().includes(q));
 $("#incidentGrid").innerHTML=list.length?list.map(i=>`<article class="incident-card"><div class="incident-card-head"><span class="id-link">${i.id}</span>${priorityBadge(i.priority)}</div><h3>${esc(i.title)}</h3><p>${esc(i.description)}</p><div class="incident-meta"><span>⌖ ${esc(i.area)}</span><span>▤ <b>${i.reports}</b> linked reports</span><span>◷ ${esc(i.updated)}</span></div><div class="incident-footer">${statusBadge(i.status)}<button class="small-action" data-incident="${i.id}">View incident →</button></div></article>`).join(""):`<div class="panel empty-row">No incidents match these filters.</div>`;
 $$("[data-incident]").forEach(b=>b.addEventListener("click",()=>showIncident(b.dataset.incident)));
}
function renderComplaints(){
 const q=($("#complaintSearch")?.value||"").toLowerCase(),lang=$("#complaintLanguage")?.value||"all";
 const list=complaints.filter(c=>(lang==="all"||c.language===lang)&&[c.id,c.text,c.area,c.incident].join(" ").toLowerCase().includes(q));
 $("#complaintRows").innerHTML=list.length?list.map(c=>`<tr><td><b class="id-link">${c.id}</b><small class="issue-cell"><small>${c.date}</small></small></td><td style="max-width:260px;white-space:normal">${esc(c.text)}</td><td>${esc(c.area)}</td><td>${esc(c.language)}</td><td><b class="id-link">${c.incident}</b></td><td>${statusBadge(c.status)}</td><td><button class="table-action" data-track="${c.id}">Track →</button></td></tr>`).join(""):`<tr><td colspan="7" class="empty-row">No complaints found.</td></tr>`;
 $$("[data-track]").forEach(b=>b.addEventListener("click",()=>{navigate("tracking");$("#trackIdInput").value=b.dataset.track;trackComplaint()}));
}
function renderOfficer(){
 const assigned=incidents.filter(i=>i.department==="Water Supply"||i.department==="Drainage");
 $("#officerRows").innerHTML=assigned.map(i=>`<tr><td><b class="id-link">${i.id}</b><div class="issue-cell"><small>${esc(i.title)}</small></div></td><td>${esc(i.area)}</td><td>${i.reports}</td><td>${priorityBadge(i.priority)}</td><td>${statusBadge(i.status)}</td><td><button class="table-action" data-update="${i.id}">Update status →</button></td></tr>`).join("");
 $$("[data-update]").forEach(b=>b.addEventListener("click",()=>updateIncident(b.dataset.update)));
}
function showIncident(id){const i=incidents.find(x=>x.id===id);if(!i)return;const linked=complaints.filter(c=>c.incident===id);alert(`${i.id} — ${i.title}\n\n${i.description}\n\nDepartment: ${i.department}\nArea: ${i.area}\nLinked individual complaints: ${linked.length||i.reports}\nPriority: ${i.priority}\nStatus: ${i.status}\nEstimated resolution: ${i.eta}\n\nAI routing explanation: ${i.reason}\n\nPersonal citizen details are not displayed here.`)}
function detectIssue(text){
 const t=text.toLowerCase();let department="General Administration",category="General civic issue",priority="Medium",eta="5 days",keywords=[];
 const rules=[
  {keys:["water","నీళ్లు","నీరు","pipeline","పంపు","tap","leak"],d:"Water Supply",c:"Water supply / pipeline",k:["water","నీళ్లు","pipeline"],p:"High",e:"2 days"},
  {keys:["garbage","గ垃圾","చెత్త","waste","sanitation","కలెక్షన్"],d:"Sanitation",c:"Garbage collection",k:["garbage","చెత్త","waste"],p:"High",e:"2 days"},
  {keys:["pothole","road","రోడ్డు","గుంత","damaged road"],d:"Roads & Highways",c:"Road damage / pothole",k:["pothole","road","గుంత"],p:"High",e:"3 days"},
  {keys:["drain","drainage","మురుగు","overflow","sewage"],d:"Drainage",c:"Drain blockage / overflow",k:["drain","overflow","మురుగు"],p:"Critical",e:"Within 24 hours"},
  {keys:["streetlight","street light","light not","వీధి దీప","lamp"],d:"Electricity",c:"Streetlight failure",k:["streetlight","light","దీప"],p:"Medium",e:"4 days"},
  {keys:["electricity","power cut","current","కరెంట్"],d:"Electricity",c:"Power interruption",k:["electricity","power cut","కరెంట్"],p:"High",e:"1 day"}
 ];
 for(const r of rules){if(r.keys.some(k=>t.includes(k))){department=r.d;category=r.c;priority=r.p;eta=r.e;keywords=r.k;break}}
 if(/injury|accident|danger|contaminat|విష|ప్రమాద|అనారోగ్య/.test(t))priority="Critical";
 return {department,category,priority,eta,keywords};
}
function previewAI(){const text=$("#complaintText").value.trim();if(!text){$("#aiPreview").innerHTML='<span class="ai-preview-icon">✦</span><div><strong>AI routing preview</strong><p>Enter a complaint to see a suggested department and priority.</p></div>';return}const a=detectIssue(text);$("#aiPreview").innerHTML=`<span class="ai-preview-icon">✦</span><div><strong>Suggested: ${a.department} · ${a.priority} priority</strong><p>${a.category}. Matched phrases: ${a.keywords.join(", ")||"general civic terms"}. Demo rule-based routing; verify before official dispatch.</p></div>`}
$("#complaintText").addEventListener("input",previewAI);
function openModal(){ $("#complaintModal").classList.add("open");previewAI()}
function closeModal(){ $("#complaintModal").classList.remove("open");$("#complaintForm").reset();previewAI()}
["newComplaintBtn","incidentCreateBtn","complaintCreateBtn"].forEach(id=>$("#"+id).addEventListener("click",openModal));
$("#closeModal").addEventListener("click",closeModal);$("#cancelModal").addEventListener("click",closeModal);
$("#complaintForm").addEventListener("submit",e=>{
 e.preventDefault();const text=$("#complaintText").value.trim(),area=$("#complaintArea").value.trim();if(!text||!area)return;
 const a=detectIssue(text);const areaKey=area.toLowerCase().replace(/\s+/g," ").trim();
 let match=incidents.find(i=>i.department===a.department&&i.area.toLowerCase().includes(areaKey.split(",")[0])&&i.status!=="Resolved");
 if(!match){const n=incidents.length+25;match={id:"INC-"+String(n).padStart(3,"0"),title:a.category,description:text,area,department:a.department,reports:0,priority:a.priority,status:"Awaiting action",updated:"Just now",eta:a.eta,icon:"✦",reason:`Matched phrases: ${a.keywords.join(", ")||"general issue terms"}. Department suggested from complaint keywords and citizen-selected area.`};incidents.unshift(match)}
 match.reports++;match.updated="Just now";if(a.priority==="Critical"||a.priority==="High")match.priority=a.priority;
 const id="JS-2026-"+(1043+complaints.length-initialComplaints.length);const c={id,text,area,language:$("#complaintLang").value,incident:match.id,status:match.status,name:$("#citizenName").value||"Private citizen",date:"Just now"};complaints.unshift(c);save();closeModal();renderOverview();toast("Complaint registered",`${id} linked to ${match.id}`);navigate("tracking");$("#trackIdInput").value=id;trackComplaint();
});
function trackComplaint(){
 const id=$("#trackIdInput").value.trim().toUpperCase(),c=complaints.find(x=>x.id.toUpperCase()===id),target=$("#trackingResult");
 if(!c){target.innerHTML='<div class="empty-state"><div class="empty-icon">⌁</div><h3>We could not find that complaint</h3><p>Check the ID and try again. Demo IDs include JS-2026-1042.</p></div>';return}
 const i=incidents.find(x=>x.id===c.incident);const steps=[["Complaint received","Your report has been recorded and acknowledged.","Today · 09:42",true],["AI classification & grouping",`Suggested department: ${i.department}. Linked to master incident ${i.id}.`,"Today · 09:43",true],["Department review",i.status==="Awaiting action"?"Waiting for an officer to accept the incident.":"Assigned team is reviewing the issue.",i.updated,true],["Field action & resolution",i.status==="Resolved"?"Work marked complete; awaiting citizen verification.":`Estimated resolution: ${i.eta}. Citizens will be notified when progress changes.`,i.status==="Resolved"?"Completed":"Pending",i.status==="Resolved"]];
 target.innerHTML=`<div class="track-detail"><div class="track-detail-top"><div><span class="id-link">${c.id}</span><h3>${esc(c.text)}</h3><p>${esc(c.area)} · ${esc(c.language)} · Master incident ${i.id}</p><div style="margin-top:10px">${statusBadge(i.status)} ${priorityBadge(i.priority)}</div></div><div class="track-estimate">ESTIMATED RESOLUTION<strong>${esc(i.eta)}</strong></div></div><div class="timeline">${steps.map(s=>`<div class="timeline-step ${s[3]?"":"pending"}"><span class="timeline-mark">${s[3]?"✓":"·"}</span><div><strong>${s[0]}</strong><p>${esc(s[1])}</p><p>${esc(s[2])}</p></div></div>`).join("")}</div><div class="privacy-note">♢ Your individual complaint ${c.id} remains active and linked to shared incident ${i.id}. ETA is a demo estimate, not an official commitment.</div></div>`;
}
$("#trackSearchBtn").addEventListener("click",trackComplaint);$("#trackIdInput").addEventListener("keydown",e=>{if(e.key==="Enter")trackComplaint()});
function updateIncident(id){const i=incidents.find(x=>x.id===id);if(!i)return;const next=prompt(`Update ${id}\nType one status exactly:\nIn progress\nAwaiting action\nResolved`,i.status);if(!next)return;if(!["In progress","Awaiting action","Resolved"].includes(next)){toast("Status not changed","Choose one of the listed status values.");return}i.status=next;i.updated="Just now";complaints.filter(c=>c.incident===id).forEach(c=>c.status=next);save();renderOfficer();renderOverview();toast("Incident updated",`${id} is now ${next}. Linked citizens can see this update.`)}
$("#incidentSearch").addEventListener("input",renderIncidents);$("#incidentStatus").addEventListener("change",renderIncidents);$("#incidentPriority").addEventListener("change",renderIncidents);$("#complaintSearch").addEventListener("input",renderComplaints);$("#complaintLanguage").addEventListener("change",renderComplaints);
$("#notificationsBtn").addEventListener("click",()=>$("#notificationPop").classList.toggle("open"));$("#closeNotifications").addEventListener("click",()=>$("#notificationPop").classList.remove("open"));
$("#howItWorksBtn").addEventListener("click",()=>alert("1. Citizens submit a complaint in English or Telugu.\n2. AI suggests a category, urgency and department.\n3. Similar reports from the same area are linked to one Master Incident.\n4. Each citizen keeps an individual complaint ID.\n5. Officers update progress; linked citizens can track the shared status.\n\nThis VS Code prototype uses sample data and rule-based demo routing. Connect a backend and trained models for production."));
$("#downloadReport").addEventListener("click",()=>{const rows=[["Incident ID","Issue","Department","Area","Reports","Priority","Status"],...incidents.map(i=>[i.id,i.title,i.department,i.area,i.reports,i.priority,i.status])];const csv=rows.map(r=>r.map(v=>`"${String(v).replace(/"/g,'""')}"`).join(",")).join("\n");const blob=new Blob([csv],{type:"text/csv;charset=utf-8"});const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="janaseva-weekly-demo-report.csv";a.click();URL.revokeObjectURL(a.href);toast("Report exported","CSV report downloaded.")});
$("#areaList").innerHTML=[["Ward 12 · Market Road",82],["Ward 08 · Bus Stand",65],["Ward 03 · Hospital Road",49],["Ward 06 · Lake View",34],["Ward 15 · Park Avenue",27]].map(a=>`<div class="area-item"><span>${a[0]}</span><div class="bar-track"><span style="width:${a[1]}%"></span></div><b>${a[1]}</b></div>`).join("");
renderOverview();renderIncidents();renderComplaints();renderOfficer();
