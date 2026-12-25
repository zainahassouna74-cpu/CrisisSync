# CrisisSync — Comprehensive Live Website Audit

**تاريخ الفحص:** 25 ديسمبر 2026  
**الموقع المنشور:** https://crisissync-hlsu.onrender.com/  
**Production Commit:** `6c66d533973740920604306b4b2adb9edecc967b`  
**Database Migration:** `0004_account_security`  
**نوع المرحلة:** Audit فقط (قراءة فقط — لم يُنفذ أي تعديل كود أو DB أو Seed أو Migration أو Push أو Deploy)

---

## 1. الملخص التنفيذي

السبب الجذري **المؤكد** لتعطل الموقع الحي هو **خطأ JavaScript قاتل (`Uncaught TypeError`) عند السطر 224 في `web/app.js`**:

```js
$("logout").onclick=async()=>{await logout();message("تم تسجيل الخروج");};
```

تم حذف العنصر `id="logout"` من `web/index.html` عند إضافة قائمة الحساب الشخصي الجديدة (`account-logout` و`org-account-logout`) في Commit `07392db`، لكن السطر القديم بقي في `web/app.js:224`. نتيجة لذلك يتوقف تنفيذ `app.js` بالكامل عند السطر 224، مما يعطل:
- تحميل قائمة المخيمات (`loadCamps()` في السطر 323) رغم أن `GET /api/camps` يرجع **5 مخيمات سليمة**.
- رسم بطاقات أنواع الحوادث (`categories` في السطر 312).
- تحديث مؤشر حالة الخدمة (`api("/health")` في السطر 324).
- ربط نماذج الإرسال والتتبع وتسجيل الدخول (`report-form`، `track-form`، `login-form` في الأسطر 345، 362، 379).
- ربط نافذة إعدادات الحساب وتسجيل الخروج (`account-dialog`، `account-logout`، `org-account-logout` في الأسطر 226–262).

وبسبب عدم وجود `method="post"` على `<form id="login-form">`، يؤدي الضغط على "تسجيل الدخول" إلى إرسال HTML `GET` تقليدي يعيد المستخدم إلى `/` (صفحة تقديم البلاغ) مع **كشف اسم المستخدم وكلمة المرور في شريط العنوان وسجل المتصفح والخادم**.

---

## 2. التكامل السحابي واستجابات API الحية

تم فحص المسارات التالية للقراءة فقط مباشرةً على الموقع المنشور:

| المسار | HTTP | الزمن | المحتوى / النتيجة |
|---|---:|---:|---|
| `GET /` (Cold Start) | **503** | 4,113 ms | `x-render-routing: hibernate-pending-wake` (`Render - Application loading`) |
| `GET /` (Warm) | **200** | 3,432 ms | HTML (`text/html; charset=utf-8`) + أصول ثابتة |
| `GET /api/health` | **200** | 1,037 ms | `{"status":"ok","project":"CrisisSync"}` |
| `GET /api/ready` | **200** | 406 ms | `{"status":"ready","project":"CrisisSync"}` |
| `GET /api/camps` | **200** | 449 ms | يرجع **5 مخيمات** كاملة (`BCH-02`, `NUS-03`, `KNY-04`, `JAB-01`, `RAF-05`) |
| `GET /sw.js` | **200** | 435 ms | `CACHE = "crisissync-pwa-v15"` (1,141 bytes) |
| `GET /app.js?v=12` | **200** | — | `application/javascript; charset=utf-8` (38,617 chars) |
| `GET /style.css?v=6` | **200** | — | `text/css; charset=utf-8` (19,235 chars) |

**توافق المخطط (Neon ↔ Render):**
- قاعدة Neon على `0004_account_security` (`camps=5`, `incidents=153`, `users=20`) وتطابق النماذج المحلية والمنشورة في `6c66d53`.
- `/api/ready` ناجح لكنه **لا يثبت** سلامة الواجهة أو المصادقة (المشكلة في Frontend JS).
- **Render Runtime Logs:** غير متاحة للوكيل (لا يوجد وصول مصرح لحساب Render).

---

## 3. المشاكل المؤكدة (Confirmed Issues)

### `ISSUE-001` — انهيار كامل لتنفيذ `web/app.js` عند السطر 224
- **الأولوية:** `Critical` (P0 Outage)
- **الصفحة المتأثرة:** جميع صفحات الموقع (`تقديم بلاغ`، `تتبّع بلاغ`، `لوحة الفريق`، جميع اللوحات).
- **وصف المشكلة:** استدعاء `$("logout").onclick` على عنصر غير موجود في DOM يطلق `TypeError` غير معالج ويوقف بقية السكربت (الأسطر 225–696).
- **خطوات إعادة الإنتاج:**
  1. افتح https://crisissync-hlsu.onrender.com/ في جلسة متصفح نظيفة.
  2. افتح Console.
- **النتيجة الفعلية:**
  - `Uncaught TypeError: Cannot set properties of null (setting 'onclick')` عند `app.js:224`.
  - قائمة المخيمات فارغة (`اختر المخيم` فقط).
  - قسم `نوع الحادث` فارغ تمامًا (0 خيارات).
  - شارة الخدمة عالقة على `فحص الخدمة`.
  - جميع نماذج الإرسال والتتبع وتسجيل الدخول غير مربوطة بـ JS.
- **النتيجة المتوقعة:** تحميل قائمة المخيمات الـ 5، رسم 12 فئة حادث بأيقوناتها، تحديث شارة الخدمة إلى `الخدمة متاحة`، وربط جميع النماذج والأزرار.
- **السبب الجذري (مؤكد):** بقايا ربط زر خروج قديم `id="logout"` حُذف من HTML واستُبدل بـ `id="account-logout"` و`id="org-account-logout"`.
- **الأدلة:** Console error الحي + مطابقة `web/app.js:224` مع `web/index.html:95,115` + لقطة المتصفح المتحقق منها من المضيف: `C:/Users/zaina/.gemini/antigravity/brain/7fbf031a-c152-46a0-a5a2-81c8bc207776/browser_evidence/ad0c60af-1d19-4ff5-a525-a99b37b74df2/final_step_78.png`.
- **الملفات المرتبطة:** [web/app.js](file:///E:/CrisisSync_Enhanced/web/app.js#L224), [web/index.html](file:///E:/CrisisSync_Enhanced/web/index.html#L95), [web/index.html](file:///E:/CrisisSync_Enhanced/web/index.html#L115).
- **الحل المقترح:** حذف السطر 224 (`$("logout").onclick=...`) لأن أزرار الخروج مربوطة أصلًا في السطر 254 (`account-logout` و`org-account-logout`)، وإضافة اختبار smoke يفحص عدم وجود أخطاء Console أو مراجع DOM مفقودة.

---

### `ISSUE-002` — عودة تسجيل الدخول إلى صفحة البلاغ وتسريب بيانات الدخول في URL
- **الأولوية:** `Critical` (Security + Auth)
- **الصفحة المتأثرة:** `بوابة الفريق` (`#login-form`).
- **وصف المشكلة:** عند فشل ربط JS (بسبب `ISSUE-001`)، يُرسَل نموذج تسجيل الدخول بطريقة HTML الافتراضية (`GET`).
- **خطوات إعادة الإنتاج:**
  1. افتح تبويب `لوحة الفريق`.
  2. أدخل أي اسم مستخدم وكلمة مرور واضغط `تسجيل الدخول`.
- **النتيجة الفعلية:** إعادة تحميل المتصفح إلى `/?username=...&password=...` (صفحة تقديم البلاغ الافتراضية)، مع **كشف كلمة المرور** في عنوان URL وسجل المتصفح.
- **النتيجة المتوقعة:** إرسال `POST /api/login` عبر `fetch`، تخزين `access_token` في الذاكرة، وتوجيه المستخدم فورًا للوحة دوره (`coordinator` / `team` / `humanitarian_org`).
- **السبب الجذري (مؤكد):**
  1. `ISSUE-001` منع تنفيذ `form("login-form", ...)` في `web/app.js:379`.
  2. `<form id="login-form">` في `web/index.html:83` لا يحتوي `method="post"`.
- **الملفات المرتبطة:** [web/index.html](file:///E:/CrisisSync_Enhanced/web/index.html#L83), [web/app.js](file:///E:/CrisisSync_Enhanced/web/app.js#L379-L388).
- **الحل المقترح:** إصلاح `ISSUE-001` + إضافة `method="post"` كحماية إضافية تمنع أي إرسال GET للـ credentials في حال تعطل JS.

---

### `ISSUE-003` — وسم `</div>` زائد يغلق `<section id="staff">` مبكرًا
- **الأولوية:** `High`
- **الصفحة المتأثرة:** `لوحة المؤسسات` (`#org-dashboard`) والتنقل بين التبويبات.
- **وصف المشكلة:** يوجد `</div>` زائد في `web/index.html:113` يغلق `<section id="staff">` قبل `<div id="org-dashboard">`.
- **خطوات إعادة الإنتاج:** فحص بنية DOM في `web/index.html:82-125`.
- **النتيجة الفعلية:** `<div id="org-dashboard">` يصبح خارج `<section id="staff">`، مما يكسر إخفاءه التلقائي عند التبديل إلى تبويب `تقديم بلاغ` أو `تتبّع بلاغ` بعد تسجيل دخول مؤسسة.
- **النتيجة المتوقعة:** بقاء `#org-dashboard` داخل `<section id="staff">`.
- **السبب الجذري (مؤكد):** خطأ إغلاق وسوم HTML عند إضافة `#org-dashboard`.
- **الملفات المرتبطة:** [web/index.html](file:///E:/CrisisSync_Enhanced/web/index.html#L109-L125).
- **الحل المقترح:** إزالة `</div>` الزائد في السطر 113.

---

### `ISSUE-004` — استراتيجية Cache-First في Service Worker للأصول الأساسية
- **الأولوية:** `High`
- **الصفحة المتأثرة:** جميع الصفحات عند التحديثات الجديدة.
- **وصف المشكلة:** `web/sw.js` يخدم `/` و`/index.html` وملفات JS/CSS بنمط **cache-first**، رغم أن السكربت يُسجل في `web/app.js:170` قبل الانهيار.
- **النتيجة الفعلية:** المستخدمون العائدون قد يبقون عالقين على نسخة `index.html` أو `app.js` قديمة بعد أي نشر جديد، حتى لو أرسل الخادم `Cache-Control: no-cache`.
- **النتيجة المتوقعة:** استخدام **network-first** لملفات HTML/JS/CSS (مع الرجوع للكاش فقط عند انقطاع الإنترنت)، ورفع رقم `CACHE` في كل إصدار.
- **السبب الجذري (مؤكد):** منطق `fetch` في `web/sw.js:15-26`.
- **الملفات المرتبطة:** [web/sw.js](file:///E:/CrisisSync_Enhanced/web/sw.js#L1-L26).
- **الحل المقترح:** تغيير استراتيجية `/` و`/index.html` و`*.js` و`*.css` إلى network-first ورفع `CACHE` من `crisissync-pwa-v15` إلى `v16` عند الإصلاح.

---

### `ISSUE-005` — التنبيه الأكاديمي كبير ومكرر داخل نموذج البلاغ
- **الأولوية:** `Medium`
- **الصفحة المتأثرة:** `تقديم بلاغ جديد`.
- **وصف المشكلة:** مربع `.privacy-note` داخل النموذج حجمه `743.04×86.4px` على سطح المكتب (`y=1153.66px`) ويكرر نفس رسالة `<footer>`.
- **النتيجة الفعلية:** يشغل مساحة بصرية كبيرة ويزيد طول النموذج ويكرر نفس التنبيه مرتين في الصفحة.
- **النتيجة المتوقعة / التصميم البديل المقترح:**
  - نقل الإشعار الأكاديمي الكامل إلى `<footer>` فقط.
  - استبدال المربع الكبير داخل النموذج بسطر مختصر وهادئ أسفل زر الإرسال أو أيقونة `(i)` بسطر واحد: *«نموذج أكاديمي تجريبي — لا تُدخل بيانات شخصية حقيقية.»*
- **الملفات المرتبطة:** [web/index.html](file:///E:/CrisisSync_Enhanced/web/index.html#L64), [web/index.html](file:///E:/CrisisSync_Enhanced/web/index.html#L134), [web/style.css](file:///E:/CrisisSync_Enhanced/web/style.css#L255).

---

### `ISSUE-006` — اتجاه معكوس لنص العنصر النائب في حقل `datetime-local`
- **الأولوية:** `Medium`
- **الصفحة المتأثرة:** `تقديم بلاغ جديد`.
- **وصف المشكلة:** القاعدة `#report-form input[type="datetime-local"]{direction:ltr;text-align:left}` مع واجهة Chromium العربية تُظهر النص معكوسًا: `"ةنس/رهش/موي --:-- -"`.
- **الملفات المرتبطة:** [web/style.css](file:///E:/CrisisSync_Enhanced/web/style.css#L271).
- **الحل المقترح:** إزالة إجبار `direction: ltr` عن `datetime-local` أو اختبار عرض `lang="en"`/`dir` بما يحافظ على قراءة طبيعية في Chromium العربي.

---

### `ISSUE-007` — تضخم ارتفاع قائمة اختيار المخيم (`#camps`)
- **الأولوية:** `Medium`
- **الصفحة المتأثرة:** `تقديم بلاغ جديد` (Desktop / Tablet / Mobile).
- **النتيجة الفعلية:** سهم القائمة المنسدلة يلتف لسطر ثانٍ فيرفع ارتفاع `<select id="camps">` إلى `69.2px` بدل `46px`.
- **السبب الجذري (محتمل/مؤكد بصريًا):** تداخل تنسيق `select` مع `line-height` أو `min-height`/padding أو وضع عرض `<select>` في Chromium.
- **الملفات المرتبطة:** [web/style.css](file:///E:/CrisisSync_Enhanced/web/style.css#L39).
- **الحل المقترح:** ضبط `height`/`line-height` صريح لـ `select` والتحقق بصريًا على الأحجام الثلاثة.

---

### `ISSUE-008` — تداخل رسم `/camp.svg` مع النص في عرض Tablet (`768×1024`)
- **الأولوية:** `Medium`
- **الصفحة المتأثرة:** `.hero` عند مقاس `768×1024`.
- **النتيجة الفعلية:** بسبب `.hero{background-size:46% auto}` و`.hero div{width:55%}` يتداخل طرف الرسم مع آخر كلمة في النص العربي الفرعي.
- **الملفات المرتبطة:** [web/style.css](file:///E:/CrisisSync_Enhanced/web/style.css#L25-L26), [web/style.css](file:///E:/CrisisSync_Enhanced/web/style.css#L79).
- **الحل المقترح:** توسيع media query أو تقليل `background-size` وإضافة `padding-inline-end` عند مقاس Tablet.

---

### `ISSUE-009` — متغير CSS غير معرّف `var(--ink)`
- **الأولوية:** `Low`
- **الصفحة المتأثرة:** قائمة الحساب الشخصي ونافذة إعدادات الحساب (`.account-menu`, `.account-dialog`).
- **النتيجة الفعلية:** `web/style.css:186` يستخدم `var(--ink)` غير المعرّف في `:root` (المعرّف هو `--navy`).
- **الملفات المرتبطة:** [web/style.css](file:///E:/CrisisSync_Enhanced/web/style.css#L1), [web/style.css](file:///E:/CrisisSync_Enhanced/web/style.css#L186).
- **الحل المقترح:** استبدال `var(--ink)` بـ `var(--navy)`.

---

### `ISSUE-010` — اختلاف نص الوصف الترحيبي بين HTML وJS
- **الأولوية:** `Low`
- **الصفحة المتأثرة:** `تقديم بلاغ جديد`.
- **النتيجة الفعلية:** HTML يعرض `"صف المشكلة ومكانها. يراجع المختصون مستوى الخطورة."` بينما `pages.report` في `web/app.js:9` يغيّره إلى `"صف الحادث وحدّد مستوى الخطر لمساعدة الفريق على الاستجابة."` (وميزة تقييم الخطر لم تعد في نموذج المواطن أصلًا!).
- **الملفات المرتبطة:** [web/index.html](file:///E:/CrisisSync_Enhanced/web/index.html#L44), [web/app.js](file:///E:/CrisisSync_Enhanced/web/app.js#L9).
- **الحل المقترح:** توحيد النص في كلا الملفين ليعكس الإدخال الجديد دون مطالبة المواطن بتحديد مستوى الخطر.

---

### `ISSUE-011` — وميض عرض لوحة المنسّق عند دخول مؤسسة
- **الأولوية:** `Low`
- **الصفحة المتأثرة:** `تسجيل الدخول` لحسابات `humanitarian_org`.
- **النتيجة الفعلية:** `web/app.js:385` يُظهر `#dashboard` مباشرةً قبل أن تخفيه `refresh()` في السطر 397 وتُظهر `#org-dashboard`.
- **الملفات المرتبطة:** [web/app.js](file:///E:/CrisisSync_Enhanced/web/app.js#L384-L398).
- **الحل المقترح:** إظهار `#org-dashboard` أو `#dashboard` مباشرة حسب `role` داخل معالج `login-form`.

---

### `ISSUE-012` — تأخر Cold Start (`HTTP 503`) على خطة Render Free
- **الأولوية:** `Low` (قيود الخطة المجانية)
- **النتيجة الفعلية:** أول طلب بعد خمول الخدمة أرجع `HTTP 503` مع `hibernate-pending-wake` لمدة `4,113 ms` ثم عملت الخدمة بشكل طبيعي.
- **الحل المقترح:** توثيق هذا السلوك للعرض الجامعي وفتح الموقع قبل دقيقة من العرض المباشر.

---

### `ISSUE-013` — قاعدة CSS غير مستخدمة (`.layout`)
- **الأولوية:** `Low`
- **الملفات المرتبطة:** [web/style.css](file:///E:/CrisisSync_Enhanced/web/style.css#L32), [web/style.css](file:///E:/CrisisSync_Enhanced/web/style.css#L266).
- **الحل المقترح:** إزالة التضارب غير المستخدم بعد التحقق البصري.

---

## 4. المشاكل المحتملة وغير المختبرة حيًا (Unverified / Blocked)

1. **لوحات المنسّق والفريق والمؤسسات (حية على الإنتاج):** لم تُختبر بعد تسجيل الدخول بسبب:
   - تعطل `app.js:224` (`ISSUE-001`) الذي يمنع إرسال `POST /api/login` من الواجهة.
   - عدم تنفيذ إعادة تعيين كلمات مرور حسابات عرض مخيم جباليا بعد (بانتظار موافقة المستخدم).
2. **فحص `caches.keys()` و`serviceWorker.getRegistrations()` داخل المتصفح الحي:** أداة المتصفح المعزولة لا تدعم `page.evaluate`.
3. **Render Runtime Logs:** غير متاحة دون وصول مباشر لحساب Render.
4. **اختبارات الكتابة للذكاء والتشفير:**
   - إرسال بلاغ فعلي (`POST /api/incidents`)، التشفير بـ `PII_ENCRYPTION_KEY` و`REPORTER_HASH_KEY`، التجميع (`incident_clusters`)، `risk_score_history`، الإشعارات، وفصل العناقيد، كلها **مُحظور اختبارها كتابيًا على الإنتاج** ويجب اختبارها على قاعدة معزولة.

---

## 5. جدول حالة جميع الوظائف

| المجال | الوظيفة | الحالة | ملاحظات |
|---|---|---|---|
| Cloud | `/api/health` | **PASS** | HTTP 200 (`{"status":"ok"}`) |
| Cloud | `/api/ready` | **PASS** | HTTP 200 (`{"status":"ready"}`) |
| Cloud | `/api/camps` | **PASS** | HTTP 200، يرجع 5 مخيمات |
| Cloud | توافق Neon `0004_account_security` مع `6c66d53` | **PASS** | مطابق |
| Cloud | Render Logs | **NOT TESTED** | لا يوجد وصول مصرح |
| Cloud | Service Worker Update Strategy | **FAIL** | `ISSUE-004` (cache-first على HTML/JS/CSS) |
| Citizen | تحميل الصفحة (Desktop/Tablet/Mobile) | **PASS** | لا يوجد Overflow أفقي |
| Citizen | قائمة المخيمات في الواجهة | **FAIL** | `ISSUE-001` (فارغة) |
| Citizen | فئات الحوادث والأيقونات | **FAIL** | `ISSUE-001` (0 خيارات) |
| Citizen | شارة حالة الخدمة في Header | **FAIL** | `ISSUE-001` (عالقة على "فحص الخدمة") |
| Citizen | التحقق من الحقول المطلوبة (HTML5) | **PASS** | يظهر التحقق دون طلبات شبكة |
| Citizen | إرسال البلاغ وتوليد رقم التتبع | **BLOCKED** | `ISSUE-001` + ممنوع الإرسال للإنتاج |
| Citizen | حفظ المسودات دون اتصال (Offline UI) | **PASS** | منطق حذف PII موجود في `offline.js` و`app.js` |
| Citizen | التنبيه الأكاديمي المختصر | **FAIL** | `ISSUE-005` (كبير ومكرر) |
| Citizen | حقل `datetime-local` RTL | **FAIL** | `ISSUE-006` (placeholder معكوس) |
| Tracking | التحقق من الحقل الفارغ | **PASS** | يعمل عبر HTML5 |
| Tracking | البحث الفعلي عن رمز تتبع | **FAIL** | `ISSUE-001` (`track-form` غير مربوط) |
| Auth | واجهة تسجيل الدخول | **FAIL** | `ISSUE-001` + `ISSUE-002` (HTTP GET!) |
| Auth | التوجيه حسب الدور بعد الدخول | **FAIL** | `ISSUE-001` + `ISSUE-002` + `ISSUE-011` |
| Auth | إبطال الجلسات (`auth_version` / `/api/logout`) | **PASS** (Backend) / **BLOCKED** (Live UI) | متحقق في الكود؛ ينتظر إصلاح الواجهة |
| Coordinator | لوحة المنسق والإحصائيات والفلاتر والأزرار | **BLOCKED** | `ISSUE-001` + انتظار كلمات المرور |
| Team | لوحة الفريق والبلاغات المسندة وتحديث الحالة | **BLOCKED** | `ISSUE-001` + انتظار كلمات المرور |
| Organization | لوحة المؤسسة والتجمعات والخطورة والاستلام | **BLOCKED** | `ISSUE-001` + `ISSUE-003` + انتظار كلمات المرور |
| Intelligence | Arabic NLP / Clustering / Dynamic Risk (كود) | **PASS** (Code) / **NOT TESTED** (Write Live) | يحتاج اختبار كتابي على قاعدة معزولة |
| Account | إعدادات الحساب وتغيير كلمة المرور | **PASS** (Backend) / **FAIL** (Frontend Bind) | `ISSUE-001` يمنع ربط `account-dialog` |
| UX | توافق Tablet Hero | **FAIL** | `ISSUE-008` (تداخل SVG مع النص) |
| UX | ارتفاع `#camps` `<select>` | **FAIL** | `ISSUE-007` (`69.2px` بدل `46px`) |
| UX | متغير `--ink` | **FAIL** | `ISSUE-009` (غير معرّف) |

---

## 6. خطة الإصلاح الموحدة المقترحة (بانتظار موافقتك)

لم يُطبق أي تعديل بعد. عند موافقتك، يمكن تنفيذ حزمة إصلاح صغيرة ومباشرة:
1. **`web/app.js`**:
   - حذف السطر 224 (`$("logout").onclick=...`).
   - إظهار `#org-dashboard` أو `#dashboard` مباشرةً حسب الدور عند تسجيل الدخول.
   - توحيد نص `pages.report` مع HTML.
2. **`web/index.html`**:
   - إضافة `method="post"` إلى `#login-form`.
   - حذف `</div>` الزائد في السطر 113.
   - اختصار التنبيه الأكاديمي داخل النموذج (أو نقله بالكامل لـ `<footer>` مع سطر واحد هادئ).
   - توحيد النص الترحيبي.
3. **`web/style.css`**:
   - تعريف/استبدال `--ink` بـ `--navy`.
   - إصلاح `datetime-local` RTL، ارتفاع `select#camps`، وتداخل `.hero` على مقاس Tablet.
4. **`web/sw.js`**:
   - تحويل HTML/JS/CSS إلى **network-first** ورفع `CACHE` إلى `crisissync-pwa-v16` (مع تحديث `?v=` في `index.html` و`sw.js`).
5. **التحقق المحلي:** فحص `node --check web/app.js` + اختبار تحميل كامل في المتصفح (بلا أخطاء Console، وظهور المخيمات الـ 5، الفئات الـ 12، شارة الخدمة، وتنقل التبويبات).
6. **بعد موافقة منفصلة:** إعادة تعيين كلمات مرور حسابات عرض جباليا (`seed8c5_coord_4`, `seed8c5_team_4_2`, `seed8c5_org_4`) → `git push` → Manual Deploy على Render → اختبار حي لجميع الأدوار الثلاثة على الموقع المنشور.
