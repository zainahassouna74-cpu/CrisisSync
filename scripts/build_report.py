from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

d=Document()
sec=d.sections[0]
sec.header.paragraphs[0].text="CRISISSYNC   /   CLOUD COURSE PROJECT"
sec.top_margin=sec.bottom_margin=Inches(1)
normal=d.styles["Normal"]
normal.font.name="Times New Roman"
normal.font.size=Pt(12)
normal.paragraph_format.space_after=Pt(6)
normal.paragraph_format.line_spacing=1.15
for name in ["Title","Heading 1","Heading 2"]:
    d.styles[name].font.name="Times New Roman"
    d.styles[name].font.color.rgb=RGBColor.from_string("173D45")
foot=sec.footer.paragraphs[0]
foot.alignment=WD_ALIGN_PARAGRAPH.CENTER
field=OxmlElement("w:fldSimple")
field.set(qn("w:instr"),"PAGE")
foot._p.append(field)
d.add_heading("CrisisSync",0)
d.add_paragraph("Cloud-Based Camp Incident Prioritization and Response Coordination", "Subtitle")
d.add_paragraph("Course project report | Working draft")
d.add_paragraph("Zaina Akram Hassouna (220236864)\nFarah Bassam Alzain (220231096)\nBushra Sami Abu Shamala (220231228)")
d.add_paragraph("Draft status: local prototype implemented. Azure deployment, measured cloud costs and live demonstration remain pending.")
d.add_page_break()
sections=[
("1. The problem and its dimensions",[
"Displacement sites in Gaza face incidents such as flooding, sewage overflow, waste accumulation and damaged shelters. A report needs to reach the people who can verify it and coordinate a response. When several reports arrive together, coordinators need a consistent way to decide which to review first.",
"OCHA reported an estimated 1.6 million people across 1,721 displacement sites as of October 2026, citing the Site Management Cluster's verification assessment [1]. These figures describe the assessed displacement landscape and do not represent users of CrisisSync. The report also describes challenges for monitoring and service delivery across dispersed sites.",
"The human dimension is the need for timely information about conditions affecting residents. The economic dimension includes scarce response resources and the cost of mobile connectivity. The technical dimension includes interrupted power and network access. We have not measured the frequency of duplicate reports or response delays. Interviews or a documented assessment would be needed to quantify those problems.",
"Existing humanitarian coordination tools serve broader purposes. Our prototype explores a local incident workflow that could complement those tools. We have not evaluated interoperability or demonstrated a reduction in response time."]),
("2. Constraints",[
"Connectivity and power interruptions can prevent a report from reaching the server. We use a lightweight page without external fonts or large media. The current application requires a network connection to submit and track reports. Offline queuing and later synchronization remain future work.",
"Residents should avoid names, phone numbers and other identifying details. Camp access codes limit submission, while staff accounts control access to incident details. Local legal requirements and organizational data retention rules require review before any real deployment. The prototype uses synthetic data only.",
"Mobile data costs and differing digital skills motivate short forms, clear labels and a limited set of actions. The five priority factors may require training and should be reviewed by a coordinator."]),
("3. Why the cloud",[
"A shared cloud application can make a single current record available to authorized coordinators and response teams in different locations. Managed database backups and a scalable compute service can support continuity and variable demand. These benefits depend on network access and configuration.",
"A traditional local installation may operate on a local network during an internet outage, but sharing data across sites would require additional coordination. Our design chooses cloud hosting for cross-site access. We will evaluate its limitations with local tests and a deployed demonstration."]),
("4. Solution design",[
"Residents submit an incident using a camp access code and receive a unique tracking reference. Coordinators verify the report, approve a priority and assign a response team. The assigned team advances the work to resolved, and the coordinator confirms closure.",
"The cloud provider supplies infrastructure and managed services. The project team owns application configuration and access management. Residents, coordinators and response teams consume the service according to their roles. The proposed deployment uses public cloud infrastructure and a managed application platform with a managed relational database.",
"Priority is a decision aid. The score weights severity at 30%, urgency at 25%, impact at 20%, vulnerability at 15% and escalation risk at 10%. Each factor ranges from 1 to 5. Scores of 2.5, 3.5 and 4.5 begin Medium, High and Critical respectively. An immediate-danger flag suggests Critical. A coordinator approves the final priority."]),
("5. Architecture",[
"Proposed flow: mobile browser → HTTPS ingress → FastAPI application on Azure Container Apps → Azure Database for PostgreSQL Flexible Server. The browser loads the lightweight interface from the same application. The API checks staff tokens and camp scope before accessing protected records.",
"Azure Cost Management will provide budget alerts and usage monitoring. Container Apps scaling rules and managed PostgreSQL backups are planned for the cloud deployment. These services have not yet been provisioned. The local development database is SQLite."]),
("6. Prototype implementation",[
"The application uses FastAPI routes and SQLAlchemy models for camps, users, incidents and incident history. The interface uses HTML, CSS and JavaScript. A synthetic seed creates 50 incidents and two local demonstration staff accounts.",
"POST /api/incidents creates a report. GET /api/incidents lists authorized records. GET, PUT and DELETE /api/incidents/{id} retrieve, update and remove a record within the caller's camp. POST /api/login authenticates staff. GET /api/track/{reference} returns a limited status response.",
"The local workflow supports verification, assignment, progress, resolution and closure. Screenshots of the reporting form and coordinator dashboard should be added after capturing the running application. Cloud deployment screenshots remain pending."]),
("7. Security and privacy",[
"Passwords and camp codes are stored as salted PBKDF2 hashes. Staff tokens are signed and expire after one hour. The API checks roles and camp membership. Response teams can update only their assigned incidents. Tracking references are random and should be treated as confidential.",
"Request limits and security headers are enabled. Static JavaScript is served with an explicit executable MIME type. The rate limiter is local to each application process, so a shared ingress control is required for a multi-replica deployment. Production requires PostgreSQL and a strong session secret. HTTPS must be configured and verified at the cloud ingress. No real personal data is used.",
"Local SQLite backups run at startup and hourly while the application is running, retaining seven copies. Azure PostgreSQL automated backups and restore settings must be verified after provisioning [2]."]),
("8. Cost",[
"Cost estimates for 100 and 10,000 users remain pending. User count alone does not determine cost. The estimate must specify active users, requests per user, average request duration, database capacity, region, storage and outbound traffic.",
"Use the Azure pricing calculator [3] for both scenarios after selecting a region and service configuration. Record the date, currency, assumptions and monthly totals. Include container registry and monitoring charges where applicable. A budget alert is planned and does not itself stop spending."]),
("9. Testing and results",[
"Automated local tests cover the incident lifecycle, invalid credentials and codes, input validation, cross-camp access and role restrictions. Additional tests check rate limiting, request size limits and the integrity of an online SQLite backup. The latest local run passed six tests.",
"These tests use synthetic data and an isolated database. They do not establish performance under real traffic or validate Azure configuration. After deployment, repeat the workflow over HTTPS, verify scaling behavior, inspect usage and test database restoration. Record the environment and actual results."]),
("10. Limitations and future work",[
"The prototype requires connectivity and uses a process-local rate limiter. It does not yet provide offline synchronization, a production identity provider, a full audit review interface or integration with other humanitarian systems. The current test suite does not measure load or accessibility with users.",
"Before public use, review the threat model, deploy shared rate controls, establish retention and incident-response procedures, and test backup restoration. A field assessment with appropriate consent would be needed to evaluate usability and operational impact."]),
("References",[
"[1] OCHA, Humanitarian Situation Report, 10 December 2026. https://www.ochaopt.org/content/humanitarian-situation-report-10-december-2026",
"[2] Microsoft Learn, Backup and Restore in Azure Database for PostgreSQL Flexible Server. https://learn.microsoft.com/en-us/azure/postgresql/backup-restore/concepts-backup-restore",
"[3] Microsoft Azure, Pricing Calculator. https://azure.microsoft.com/en-us/pricing/calculator/",
"[4] CrisisSync Project Proposal and Course Project instructions, course materials. Application implementation and tests in this repository."])
]
for heading,paras in sections:
    d.add_heading(heading,1)
    for para in paras:
        d.add_paragraph(para)
d.save("docs/CrisisSync_Report_Draft.docx")



