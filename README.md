# Quran TikTok Agent

وكيل ذكي عربي لإدارة محتوى حساب TikTok متخصص في تلاوات القرآن الكريم. يكتشف التلاوات من مصادر صوتية عامة وموثقة، ويتحقق من حقوق الاستخدام، ويختار مقطعًا كامل الآيات مدته 15–30 ثانية، ويجهّز فيديو عموديًا 1080×1920 بجودة عالية، ثم يجدوله ويطلبه للموافقة الصريحة قبل النشر الرسمي عبر TikTok API أو تصديره للنشر اليدوي.

> **المبدأ الأساسي:** لا كشط لـ TikTok، ولا تسجيل دخول آلي، ولا Playwright/Selenium للنشر، ولا اختلاق نتائج بحث أو أذونات. النشر المباشر يُفعّل فقط بعد استيفاء متطلبات TikTok الرسمية، ولا يُسجّل «منشورًا» إلا بعد استلام حالة `PUBLISH_COMPLETE` من TikTok.

---

## 1. ما الذي تم بناؤه؟

| الوحدة | الوصف |
|---|---|
| **لوحة تحكم عربية RTL** | Next.js 16 + TypeScript + Tailwind CSS 4، تصميم داكن أنيق: الرئيسية، المكتبة، جدول النشر (شهري/أسبوعي)، القراء، الإعدادات، السجل. |
| **FastAPI Backend** | مصادقة JWT، أدوار مستخدمين، إدارة القراء والمصادر والإعدادات والحقوق والجدولة والتصدير، وتوثيق OpenAPI تلقائي على `/docs`. |
| **قاعدة البيانات** | PostgreSQL عبر Supabase في الإنتاج (SQLAlchemy + Alembic-style SQL migration)، وSQLite للتشغيل المحلي والاختبارات فقط. 13 جدولًا منها الجداول الـ12 المطلوبة + `tiktok_connections`. |
| **Discovery Engine** | بحث حقيقي من AlQuran Cloud API وتسجيلات EveryAyah العامة. يجلب نص `quran-uthmani`، ويقيس مدة كل آية، ويجمع آيات كاملة متتالية 15–30 ثانية دون قطع آية أو كلمة، ويكتشف التكرار ببصمة SHA-256. |
| **Rights Manager** | أربع حالات: `allowed` / `needs_permission` / `not_allowed` / `unknown`. حالة «مسموح» تتطلب اسم صاحب التسجيل + تاريخ الإذن + نوع الترخيص + رابط دليل `http(s)` صالح. مجرد ذكر الاسم ليس إذنًا. |
| **لجنة الاختيار + AI Agent** | تقييم حتمي محلي (جودة الصوت، المدة، القارئ المفضل، اكتمال الآيات) + إعادة ترتيب اختيارية عبر نموذج متوافق مع OpenAI (BytePlus ModelArk). الوكيل لا يستطيع تغيير الحقوق أو اختلاق المصادر. تقرير يومي تلقائي. |
| **Video Processing Engine** | Python + Pillow + FFmpeg: دمج الآيات كاملة، تطبيع الصوت AAC 192kbps، تقريب بطيء وتلاشٍ بسيط، خلفيات إسلامية مولدة محليًا (زمردي/ليلي/رملي/مسجد)، نص قرآني من المصدر الموثوق فقط، اسم السورة والقارئ، 1080×1920، H.264، MP4، فحص كامل للفيديو قبل الجدولة. |
| **Scheduler / Worker دائم** | APScheduler في عملية مستقلة `python -m app.worker`: تجهيز يومي قبل موعد النشر، نشر للمعتمدين عند الموعد، متابعة حالة النشر، اكتشاف دوري، تقرير يومي. |
| **TikTok Publishing Module** | Login Kit (OAuth 2.0) + Content Posting API الرسمي: `creator_info/query`، `video/init` بطريقة `FILE_UPLOAD` مع أجزاء `Content-Range`، ثم `status/fetch`. رموز OAuth مشفرة بـ Fernet. |
| **التصدير اليدوي** | زر تنزيل ZIP يحتوي `video.mp4` + `description.txt` + `publish-info.txt` لكل منشور جاهز، ويعمل دائمًا بغض النظر عن حالة TikTok. |
| **الاختبارات** | 41 اختبار pytest تغطي الاكتشاف، الحقوق، منع التكرار والتداخل، المدة، الجودة الفعلية للفيديو، دقة السورة، الأخطاء وإعادة المحاولة، الجدولة، OAuth، التحقق من نتيجة النشر، تسلسل المكتبة والجدول وتصدير ZIP، وصلاحيات API. |

---

## 2. المعمارية

```
quran-tiktok-agent/
├── backend/                     # FastAPI + Worker + FFmpeg
│   ├── app/
│   │   ├── main.py              # تطبيق FastAPI (CORS, lifespan, health)
│   │   ├── worker.py            # العامل الدائم المستقل
│   │   ├── config.py            # الإعدادات من متغيرات البيئة
│   │   ├── database.py          # SQLAlchemy engine/session
│   │   ├── models.py            # 13 جدولًا بـ UUID وتواريخ إنشاء/تحديث
│   │   ├── schemas.py           # التحقق من المدخلات (Pydantic)
│   │   ├── security.py          # Argon2, JWT, Fernet, OAuth state
│   │   ├── quran_meta.py        # أسماء السور وعدد الآيات (114 سورة)
│   │   ├── seed.py              # المدير، القراء العشرة، المصادر، بيانات تجريبية
│   │   ├── api/routes.py        # جميع مسارات REST
│   │   ├── api/serializers.py   # تحويل النماذج إلى JSON
│   │   └── services/
│   │       ├── discovery.py     # Discovery Engine
│   │       ├── rights.py        # Rights Manager
│   │       ├── captions.py      # قالب الوصف والتحقق منه
│   │       ├── ai_agent.py      # AI Agent + التقرير اليومي
│   │       ├── selection.py     # أهلية المقاطع ومنع التكرار/التداخل
│   │       ├── backgrounds.py   # خلفيات إسلامية إجرائية
│   │       ├── video_engine.py  # التنزيل، النص العربي، FFmpeg، الفحص
│   │       ├── storage.py       # تخزين محلي أو Supabase Storage
│   │       ├── pipeline.py      # اختيار ← معالجة ← إعادة محاولة ← جدولة
│   │       ├── tiktok.py        # OAuth + Content Posting API الرسمي
│   │       └── scheduler.py     # مهام APScheduler
│   ├── migrations/001_init.sql  # مخطط PostgreSQL/Supabase + RLS
│   ├── assets/                  # خطوط Amiri وNoto Kufi + خلفيات مولدة
│   ├── tests/                   # 41 اختبارًا
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/                    # Next.js App Router (RTL عربي)
│   ├── app/
│   │   ├── login/               # صفحة الدخول
│   │   ├── (panel)/             # الرئيسية، library، schedule، reciters، settings، logs
│   │   └── api/                 # BFF: login/logout, proxy إلى FastAPI, بدء OAuth
│   ├── components/              # Shell + عناصر واجهة
│   ├── lib/api.ts               # عميل fetch موحد
│   └── public/                  # الخطوط والخلفيات
├── .env.example
├── render.yaml                  # API Web Service + Worker على Render
└── README.md
```

**تدفق الطلب:** المتصفح → مسارات Next.js الداخلية `/api/backend/*` (تقرأ كوكي `httpOnly`) → FastAPI مع `Authorization: Bearer` → PostgreSQL. لا يرى المتصفح `JWT` (يبقى في كوكي غير مقروء من JavaScript)، ولا يصل إلى قاعدة البيانات مباشرة، ولا تُرسل أي مفاتيح سرية إلى الواجهة.

---

## 3. التشغيل المحلي السريع

### المتطلبات
- Python 3.12+
- Node.js 20+ (تم التطوير على 24)
- FFmpeg وffprobe في `PATH` (تم التطوير على 7.0)

### أ) الإعداد
```bash
cp .env.example .env
```
عدّل في `.env` على الأقل:
```env
JWT_SECRET=<سلسلة عشوائية طويلة>
ADMIN_PASSWORD=<كلمة مرور قوية>
SEED_DEMO=true            # للتجربة المحلية فقط
EMBEDDED_SCHEDULER=true   # للتجربة المحلية؛ في الإنتاج false
```
لتوليد مفتاح تشفير الرموز (مطلوب لربط TikTok):
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# ضع الناتج في TOKEN_ENCRYPTION_KEY
```

### ب) الخادم الخلفي
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```
- التوثيق التفاعلي: http://localhost:8000/docs
- الفحص الصحي: http://localhost:8000/health
- عند أول تشغيل تُنشأ الجداول (SQLite محليًا) ويُضاف المدير والقراء العشرة والمصادر. مع `SEED_DEMO=true` يُضاف مقطع تجريبي واحد **موسوم بوضوح** بأنه ليس إذنًا حقيقيًا ولا يمكن إرساله إلى TikTok.

### ج) الواجهة
```bash
cd frontend
npm install
npm run dev
# أو للإنتاج المحلي: npm run build && npm run start
```
افتح http://localhost:3000 وسجّل الدخول ببيانات `ADMIN_EMAIL` و`ADMIN_PASSWORD` من `.env`.
القيم الافتراضية للتجربة المحلية: `admin@quran-agent.local` / `ChangeMe123!` — **غيّرها قبل أي نشر.**

### د) العامل الدائم (منفصل)
في الإنتاج يجب ألا يعمل المجدول داخل عملية الويب. شغّل العامل في عملية مستقلة:
```bash
# اجعل EMBEDDED_SCHEDULER=false في .env
cd backend
.venv/bin/python -m app.worker
```
العامل ينفذ:
- كل 20 ثانية: نشر المنشورات المعتمدة المستحقة (في وضع النشر المباشر) ومتابعة حالة ما قيد النشر.
- كل دقيقتين: التحقق من نافذة التجهيز اليومية (قبل موعد النشر بمدة `PREP_LEAD_MINUTES`).
- كل 6 ساعات: دورة اكتشاف لسورتين من `discovery_surahs` (بالتناوب).
- 23:50 بتوقيت الرياض: تقرير يومي في السجل.

> في التشغيل المحلي يمكن إبقاء `EMBEDDED_SCHEDULER=true` لتشغيل المجدول داخل FastAPI، لكن هذا ليس بديلًا عن العامل المستقل في الإنتاج (خادم Vercel لا يشغّل عمليات دائمة).

---

## 4. إعداد Supabase (قاعدة البيانات + التخزين)

1. أنشئ مشروعًا في [Supabase](https://supabase.com).
2. من **SQL Editor** نفّذ محتوى [`backend/migrations/001_init.sql`](backend/migrations/001_init.sql). يُنشئ 13 جدولًا بـ UUID وتواريخ `created_at`/`updated_at`، وفهارس، ويفعّل RLS ويسحب صلاحيات `anon`/`authenticated` من كل الجداول (الواجهة لا تتصل بـ Supabase مباشرة إطلاقًا).
3. من **Connect** انسخ سلسلة اتصال PostgreSQL واستبدل بادئة `postgresql://` بـ `postgresql+psycopg://`:
   ```env
   DATABASE_URL=postgresql+psycopg://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres?sslmode=require
   ```
4. من **Storage** أنشئ Bucket خاصًا باسم `quran-videos` (أو أي اسم وضعه في `SUPABASE_STORAGE_BUCKET`). لا تجعله عامًا؛ الـ Backend يقرأ الملفات ويقدّمها للمستخدم المصادق عبر مسار الوسائط.
5. من **Project Settings → API** انسخ:
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_ROLE_KEY` (سري جدًا، للخادم فقط)
   - `STORAGE_BACKEND=auto` سيستخدم Supabase تلقائيًا عند توفر الاثنين، وإلا يخزن محليًا.
6. أعد تشغيل الـ API والعامل. تُنشأ الجداول تلقائيًا أيضًا عند بدء التطبيق (`create_all`) لكن تنفيذ ملف SQL هو الطريقة الموصى بها لضبط RLS.

> لا تستخدم `SUPABASE_ANON_KEY` في هذه الواجهة. جميع الطلبات تمر عبر FastAPI.

---

## 5. المصادر والقراء

### القراء العشرة الافتراضيون
| القارئ | مصدر البحث | الحالة |
|---|---|---|
| ياسر الدوسري | EveryAyah `Yasser_Ad-Dussary_128kbps` | بحث آلي متاح |
| ماهر المعيقلي | AlQuran Cloud `ar.mahermuaiqly` | بحث آلي متاح |
| عبدالرحمن السديس | AlQuran Cloud `ar.abdurrahmaansudais` | بحث آلي متاح |
| سعود الشريم | AlQuran Cloud `ar.saoodshuraym` | بحث آلي متاح |
| مشاري العفاسي | AlQuran Cloud `ar.alafasy` | بحث آلي متاح |
| ناصر القطامي | EveryAyah `Nasser_Alqatami_128kbps` | بحث آلي متاح |
| بندر بليلة | — | البحث غير متاح حاليًا (لا مصدر صوتي مؤكد) |
| إدريس أبكر | — | البحث غير متاح حاليًا (لا مصدر صوتي مؤكد) |
| فارس عباد | EveryAyah `Fares_Abbad_64kbps` | بحث آلي متاح (64kbps) |
| عبدالباسط عبدالصمد | AlQuran Cloud `ar.abdulsamad` | بحث آلي متاح |

- جميع القراء قابلون للإضافة والحذف والتعطيل وتعديل الأولوية من صفحة «إدارة القراء».
- القارئ بلا مصدر يظهر في نتائج البحث كـ **«مصدر غير متاح»** مع سبب واضح، ولا تُختلق له نتائج. إذا أضفت قارئًا له نسخة صوتية موجودة فعلًا في AlQuran Cloud أو مجلد موجود في EveryAyah، اربطه من نافذة الإضافة/التعديل.
- **TikTok public search:** موصل `tiktok_public_search` موجود **معطّل دائمًا**، ومحاولة تفعيله تُرفض بـ 409. TikTok لا يوفر واجهة API عامة للبحث في جميع الفيديوهات، ولا يُسمح بالكشط أو تنزيل فيديوهات المستخدمين دون إذن أو استخدام الجلسات للتحايل.
- AlQuran Cloud: https://alquran.cloud/api — نص `quran-uthmani` وصوت آية بآية عبر `cdn.islamic.network`.
- EveryAyah: https://everyayah.com/recitations_ayat.html — ملفات `https://everyayah.com/data/{edition}/{surah:03d}{ayah:03d}.mp3`.

### ماذا يفعل الاكتشاف؟
1. يجلب نص السورة الكامل من `quran-uthmani` ويتحقق من رقم السورة وعدد الآيات.
2. يجلب/يبني روابط الصوت لكل آية ويتحقق من مضيفها.
3. يقيس مدة كل آية عبر `ffprobe` (بالتوازي، دون تنزيل الفيديو كله).
4. يجمع **آيات كاملة متتالية** مجموعها بين `min_duration` و`max_duration` (15–30 ثانية). لا يقطع آية أو كلمة؛ إذا كانت آية أطول من 30 ثانية تُستبعد ولا تُقص.
5. يحسب بصمة `SHA-256` من (القارئ + السورة + النص المطبع) ويمنع إدخال المكرر.
6. يحفظ: رابط المصدر، واجهة الـ API، اسم الجهة المصدرة، القارئ، السورة، نطاق الآيات، النص، نسخة النص، روابط الآيات، مددها، المدة الكلية، درجة جودة الصوت، حالة الحقوق (`needs_permission` افتراضيًا)، وتقييم الوكيل لاحقًا.
7. يسجل كل عملية في `agent_logs`، وكل فشل في `error_logs` مع سببه.

> ملاحظة عن «صاحب الحساب الأصلي»: AlQuran Cloud وEveryAyah جهتان مصدرتان وليستا حساب TikTok شخصيًا. لذلك يُحفظ `source_account_name` فقط، ويبقى `source_account_handle` فارغًا وغير مؤكد. لا يظهر `@` في الوصف إلا إذا أدخلت حسابًا مؤكدًا فعلًا (`source_account_verified=true`) — وهذا متعمد لمنع نسبة التسجيل لشخص غير مؤكد.

---

## 6. سياسة الحقوق (Rights Manager)

لكل مقطع سجل `usage_permissions` يحتوي: حالة الإذن، اسم صاحب التسجيل، تاريخ الحصول على الإذن، نوع الترخيص، رابط الدليل، ملاحظات، ومن وثّقه.

- `allowed` **لا تُقبل** إلا باكتمال: اسم صاحب التسجيل + تاريخ ليس في المستقبل + نوع الترخيص + رابط دليل `http(s)` صالح.
- `needs_permission` / `not_allowed` / `unknown`: تُسجل مع ملاحظات، ولا تدخل قائمة النشر.
- أي مقطع بحقوق غير موثقة يُستبعد من الاختيار ولا يمكن تجهيزه أو جدولته (409).
- الواجهة تعرض تنبيهًا صريحًا: «مجرد ذكر اسم صاحب الفيديو لا يُعد إذنًا».
- عند اختيار «مسموح» لمقطع تجريبي يظل النشر المباشر محجوبًا لأن `is_demo=true`.
- كل تغيير يُسجّل في `agent_logs` مع الحالة والدليل والمستخدم.

> **تنبيه قانوني:** التسجيلات الصوتية للتلاوات قد تكون محمية بحقوق الناشر أو القارئ أو الجهة المنتجة حتى لو كانت متاحة للاستماع العام. توثيق الإذن مسؤوليتك، والنظام يمنع النشر دون دليل.

---

## 7. اختيار المقاطع والذكاء الاصطناعي

**معايير الأهلية:**
- الحقوق `allowed` وموثقة بالكامل.
- المدة بين إعدادات الوكيل (15–30) وداخل النطاق الثابت.
- القارئ مفعّل وضمن المفضّلين إن حُددوا.
- غير مختار سابقًا، ولا يتداخل نطاق آياته مع مقطع سبق اختياره لنفس القارئ والسورة.
- بيانات السورة والنص والمدد صحيحة (يتحقق الوكيل منها).

**التقييم المحلي الحتمي:** جودة الصوت 40% + قرب المدة من 22 ثانية 25% + تفضيل القارئ 15% + استمرارية الآيات 10% + أولوية القارئ 10%.

**مزوّد AI اختياري (BytePlus ModelArk / أي واجهة متوافقة مع OpenAI chat completions):**
```env
ARK_API_KEY=...
ARK_MODEL=...
ARK_BASE_URL=https://ark.volcengine.com/api/v3/chat/completions
```
- عند إعداده يعيد ترتيب المرشحين المؤهلين فقط (وزن 30% لتقييم النموذج + 70% للمحلي)، ويقترح وصفًا يُفحص آليًا (يجب أن يذكر السورة والقارئ والهاشتاقات الإلزامية، ولا يسمح بأي `@` غير مؤكد) وإلا يُستخدم القالب الحتمي.
- عند غيابه أو فشله يعمل المقيّم المحلي تلقائيًا دون توقف الدورة.
- **لا يستطيع الذكاء الاصطناعي** تغيير حالة الحقوق، أو إضافة دليل إذن، أو اختلاق بيانات مصدر، أو توليد النص القرآني. النص القرآني دائمًا من `quran-uthmani`.

**الوصف الافتراضي:**
```
تلاوة خاشعة من سورة [اسم السورة] بصوت القارئ [اسم القارئ].

القارئ: [اسم القارئ]

#القرآن_الكريم #تلاوة_خاشعة #قرآن #تدبر
```
ويُضاف سطر `مصدر التسجيل: @handle` فقط عند وجود حساب مصدر مؤكد.

---

## 8. محرك الفيديو (Video Processing Engine)

- **المواصفات:** 1080×1920 (9:16)، MP4، H.264 High@4.1، `yuv420p`، 30fps، AAC 192kbps، 48kHz، ستيريو، 15–30 ثانية.
- **الصوت:** دمج الآيات كاملة عبر FFmpeg concat ثم PCM، ثم ترميز AAC. لا قطع داخل آية.
- **التصميم:** خلفيات إسلامية إجرائية (بدون شعارات أو علامات مائية): `emerald`، `midnight`، `sand`، `mosque`. إطار ذهبي، زخارف نجمية، اسم السورة، «بصوت القارئ …»، نطاق الآيات، النص القرآني داخل لوحة داكنة، تذييل «تلاوة خاشعة • تدبّر». حركة تقريب بطيئة جدًا (≤ 4.5%) وتلاشٍ داخلي/خارجي بسيط.
- **الخطوط:** Amiri وNoto Kufi Arabic مضمّنة محليًا. يُستخدم تشكيل الحروف عبر Raqm إن توفر، وإلا `arabic-reshaper` + `python-bidi`.
- **التحقق قبل الجدولة:** `ffprobe` للأبعاد والترميز والحاوية والمدة وAAC، ثم فك ترميز كامل عبر `ffmpeg -f null -` للتأكد من عدم التلف. أي فشل ← `processed_videos.status=failed` + `error_logs` + إعادة محاولة وفق `processing_max_attempts` (افتراضي 2) + **لا يُنشأ أي منشور مجدول**.
- **الجودة:** `high` (CRF 18) / `medium` (CRF 21) / `low` (CRF 24) — كلها تحافظ على 1080×1920.
- **الملفات:** تخزين محلي `backend/storage/processed/{uuid}/video.mp4` أو Supabase Storage بنفس البنية، مع صورة مصغرة.
- عند عدم وجود مقطع مستوفٍ للشروط: يُسجّل `no_eligible_clip` وتُتخطى الدورة دون نشر.

---

## 9. الجدولة

- الافتراضي: **منشور واحد يوميًا، الساعة 20:00 بتوقيت السعودية (Asia/Riyadh)**. يمكن تغيير العدد 1–5 والوقت من الإعدادات.
- `next_available_slot` يحسب أول موعد مستقبلي (بفارق 5 دقائق على الأقل) تتوفر فيه سعة اليوم حسب تقويم الرياض.
- قبل الموعد بـ `prep_lead_minutes` (افتراضي 45 دقيقة) يجهّز العامل منشور اليوم/المنشورات المتبقية. إذا أُغلق الخادم خلال النافذة لا يُنشر متأخرًا بشكل مفاجئ؛ تُتخطى الدورة حتى اليوم التالي.
- المنشور الجديد يُنشأ دائمًا بحالة `awaiting_approval` و`approval_required=true`.
- **الاعتماد الصريح إلزامي لكل منشور** (مربع تأكيد + طلب `confirmed=true`). بدونه لا يُرسل شيء إلى TikTok.
- في الوضع اليدوي يبقى المعتمد جاهزًا للتصدير ولا يتصل العامل بـ TikTok.
- في الوضع المباشر يرسل العامل المنشورات المعتمدة المستحقة فقط، ثم يتابع حالتها حتى `PUBLISH_COMPLETE` أو `FAILED`.
- كل العمليات تُسجل، بما فيها التخطي والفشل وإعادة المحاولة.

---

## 10. تكامل TikTok الرسمي

### ما يستخدمه النظام (رسمي فقط)
| الوظيفة | الطلب |
|---|---|
| تفويض الويب | `GET https://www.tiktok.com/v2/auth/authorize/` بمعاملات `client_key, scope, redirect_uri, state, response_type=code, disable_auto_auth=1` |
| تبادل الرمز | `POST https://open.tiktokapis.com/v2/oauth/token/` (`application/x-www-form-urlencoded`) |
| بيانات المنشئ | `POST https://open.tiktokapis.com/v2/post/publish/creator_info/query/` |
| بدء النشر المباشر | `POST https://open.tiktokapis.com/v2/post/publish/video/init/` (`FILE_UPLOAD`) |
| رفع الأجزاء | `PUT upload_url` مع `Content-Range` (206 للأجزاء، 201 للأخير) |
| حالة النشر | `POST https://open.tiktokapis.com/v2/post/publish/status/fetch/` |

- OAuth الويب لا يستخدم PKCE (خاص بتطبيقات الجوال/سطح المكتب حسب وثائق TikTok)؛ الحماية عبر `state` موقّع بـ HMAC/JWT وصلاحية 10 دقائق.
- الرموز تُخزن مشفرة بـ Fernet (`TOKEN_ENCRYPTION_KEY`). لا تُخزن كلمات مرور TikTok أبدًا.
- تحديث الرمز تلقائيًا قبل انتهاء صلاحيته (الوصول ساعتان، والتحديث 180 يومًا) مع تدوير `refresh_token`.
- أجزاء الرفع تتبع قواعد TikTok: أقل من 5MB يُرسل كجزء واحد؛ وإلا 10MB لكل جزء مع ضم الباقي الأقل من 5MB إلى الجزء الأخير.
- **لا يُسجّل `published`** إلا عندما تعيد `status/fetch` الحالة `PUBLISH_COMPLETE`. `PROCESSING_UPLOAD` تبقى `publishing`، و`FAILED` تجعل المنشور `failed` مع `fail_reason`.
- قبل كل نشر: فحص الحقوق، منع المحتوى التجريبي، التحقق من سلامة الفيديو، ومن أن مستوى الخصوصية المختار ضمن `privacy_level_options` التي أعادها TikTok لحسابك.
- لا Playwright/Selenium، ولا واجهات غير رسمية، ولا تسجيل دخول آلي.

### خطوات الحصول على الموافقات
1. سجّل في [TikTok for Developers](https://developers.tiktok.com/) وأنشئ تطبيقًا.
2. أضف منتج **Login Kit** ومنتج **Content Posting API**.
3. أضف الصلاحيات `user.info.basic` و`video.publish` واطلب مراجعتها. الصلاحيات الحساسة تحتاج موافقة TikTok.
4. في إعدادات Content Posting API فعّل **Direct Post** واجتز تدقيق التطبيق المطلوب من TikTok للنشر العام.
5. سجّل رابط إعادة التوجيه (Redirect URI) **مطابقًا حرفيًا** لـ `TIKTOK_REDIRECT_URI`، مثل:
   `https://your-api.onrender.com/api/v1/tiktok/oauth/callback`
   (يجب أن يكون HTTPS عامًا في الإنتاج).
6. ضع في `.env` (أو Secrets على Render):
   ```env
   TIKTOK_CLIENT_KEY=...
   TIKTOK_CLIENT_SECRET=...
   TIKTOK_REDIRECT_URI=https://your-api.onrender.com/api/v1/tiktok/oauth/callback
   TIKTOK_SCOPES=user.info.basic,video.publish
   TOKEN_ENCRYPTION_KEY=<Fernet key>
   ```
7. شغّل الخادم والواجهة، ثم من **الإعدادات → حالة النشر على TikTok** اضغط «ربط حساب TikTok عبر OAuth الرسمي» وأكمل الموافقة على شاشة TikTok.
8. بعد تأكيد موافقة TikTok على التطبيق (Direct Post) اضبط:
   ```env
   TIKTOK_ENABLED=true
   TIKTOK_AUDIT_APPROVED=true
   ```
   وأعد تشغيل الخادم والعامل. ستظهر الحالة «النشر المباشر مؤهل» في الإعدادات، وحينها فقط يمكن اختيار وضع «نشر مباشر».
9. لكل منشور: راجع الفيديو والوصف والحقوق → اختر مستوى الخصوصية → أكّد الموافقة الصريحة. سيرفعه العامل في الموعد ويتابع حتى تأكيد TikTok.

### إذا لم تكن الموافقات جاهزة
- يبقى الوضع الافتراضي **«تصدير يدوي»**.
- كل منشور معتمد (أو حتى بانتظار الموافقة) يمكن تنزيله كملف ZIP من صفحة الجدول: `video.mp4` + `description.txt` + `publish-info.txt` لرفعه يدويًا.
- أي محاولة لتفعيل «نشر مباشر» قبل الأهلية تُرفض برسالة توضح المتطلبات الناقصة. لا يدّعي النظام نجاح نشر لم يحدث.

---

## 11. الأمان

- جميع الأسرار في متغيرات البيئة فقط؛ `.env` مستثنى من Git. الواجهة لا تستخدم أي مفتاح سري.
- كوكي الجلسة `httpOnly` + `SameSite=Lax` + `Secure` في الإنتاج؛ التوثيق JWT HS256 وصلاحية 12 ساعة.
- كلمات مرور المستخدمين بـ Argon2. أدوار: `admin` / `editor` / `viewer`؛ عمليات الإدارة تتطلب admin/editor.
- رموز TikTok مشفرة بـ Fernet؛ مفتاح التشفير غير موجود في قاعدة البيانات.
- RLS مفعّل مع سحب صلاحيات `anon/authenticated` في مخطط Supabase.
- التحقق من المدخلات عبر Pydantic، وتنقية أسماء الملفات (UUID فقط)، وعدم تمرير أي مدخل مستخدم إلى أوامر نظام؛ FFmpeg يُستدعى بقوائم وسائط دون `shell=True`.
- تنزيل الصوت مقيد بقائمة مضيفين (`ALLOWED_MEDIA_HOSTS`)، بلا متابعة تحويلات، مع حد للحجم ونوع المحتوى والتحقق من الملف.
- مسار الوسائط يتطلب مصادقة، ومقصور على `processed/`، ويمنع اجتياز المسارات.
- سجل عمليات شامل + سجل أخطاء مع حالة المعالجة.

---

## 12. الاختبارات

```bash
cd backend
.venv/bin/python -m pytest -q
# النتيجة الحالية: 41 passed
```
تغطي الاختبارات:
- **الاكتشاف:** تجميع الآيات كاملة ضمن 15–30 ثانية، عدم قص الآية الطويلة، بصمة التكرار، روابط EveryAyah، حفظ البيانات الكاملة، رفض المكرر، عدم اختلاق نتائج لقارئ بلا مصدر، رفض مضيف غير مسموح.
- **الحقوق:** اشتراط الحقول والدليل، رفض المستقبل والروابط غير الصالحة، منع «ذكر الاسم فقط»، تغيير الأهلية، وسجل العملية.
- **الاختيار:** استبعاد غير الموثق، منع التداخل والمكرر، تفضيل جودة أعلى، اكتشاف خطأ اسم السورة/نطاق الآيات/المدة.
- **الفيديو:** توليد فعلي بـ FFmpeg والتحقق من 1080×1920 وH.264/AAC والمدة، رفض الملف التالف والقصير، رسم النص العربي.
- **الجدولة:** Asia/Riyadh، السعة اليومية، نافذة التجهيز، تخطي اليوم بلا مرشح، عدم نشر الوضع اليدوي.
- **OAuth والنشر:** توقيع state، تشفير الرموز، عنوان التفويض الرسمي، تبادل الرمز، خطة الأجزاء، رفض `error.code != ok`، عدم اعتبار المنشور منشورًا قبل `PUBLISH_COMPLETE`، فشل TikTok، منع غير المعتمد والمحتوى التجريبي، رفض خصوصية غير متاحة.
- **API:** الدخول والأدوار، CRUD القراء، حماية الحقوق، حظر الوضع المباشر غير المؤهل، حظر تفعيل بحث TikTok، الاعتماد الصريح، إعادة الجدولة، رفض OAuth بحالة سيئة، تسلسل المكتبة والجدول مع فيديو معالج، وتصدير ZIP يدوي.

> الاختبارات لا تستخدم أي حساب TikTok حقيقي ولا تنشر أي محتوى.

---

## 13. النشر في الإنتاج

### الواجهة على Vercel
1. استورد المستودع في Vercel واجعل **Root Directory** هو `frontend`.
2. أضف متغير البيئة (Server-side فقط):
   ```env
   BACKEND_URL=https://your-api.onrender.com
   ```
3. إطار العمل يُكتشف تلقائيًا (Next.js). لا تضع أي مفتاح سري في متغيرات `NEXT_PUBLIC_*`.

### الخادم والعامل على Render (أو أي منصة حاويات تدعم التشغيل الدائم)
يوجد [`render.yaml`](render.yaml) جاهز (Blueprint) ينشئ:
- `quran-agent-api`: خدمة ويب Docker من `backend/Dockerfile` بصحة `/health` مع `EMBEDDED_SCHEDULER=false`.
- `quran-agent-worker`: خدمة عمالة دائمة بنفس الصورة وتنفذ `python -m app.worker`.

أضف في لوحة Render المتغيرات السرية التالية لكلتا الخدمتين (Sync: false):
`DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET`, `JWT_SECRET`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `TOKEN_ENCRYPTION_KEY`, `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_REDIRECT_URI`, `TIKTOK_ENABLED`, `TIKTOK_AUDIT_APPROVED`, واختياريًا `ARK_API_KEY`, `ARK_MODEL`, `ARK_BASE_URL`.

ثوابت مهمة:
```env
APP_ENV=production
FRONTEND_URL=https://your-frontend.vercel.app
CORS_ORIGINS=https://your-frontend.vercel.app
SEED_DEMO=false
EMBEDDED_SCHEDULER=false
STORAGE_BACKEND=auto
TIKTOK_REDIRECT_URI=https://your-api.onrender.com/api/v1/tiktok/oauth/callback
```
- بعد أول نشر، افتح `https://your-api.onrender.com/health` ثم سجّل الدخول إلى الواجهة.
- لا تشغّل أكثر من نسخة من العامل في الوقت نفسه على نفس القاعدة (المهام تستخدم `max_instances=1` داخل العملية، و`idempotency_key` وحالة المنشور يمنعان التكرار).
- الديسك المحلي للـ API/worker مؤقت على المنصات ذات الملفات المؤقتة؛ لذلك **استخدم Supabase Storage** في الإنتاج (يُفعّل تلقائيًا عند ضبط متغيراته).
- بديل: أي منصة Docker دائمة (Fly.io / Railway / VPS) باستخدام `backend/Dockerfile`:
  ```bash
  docker build -t quran-agent ./backend
  docker run --env-file .env -p 8000:8000 quran-agent
  docker run --env-file .env quran-agent python -m app.worker
  ```

### قائمة تحقق قبل الإنتاج
- [ ] `APP_ENV=production` و`SEED_DEMO=false` و`EMBEDDED_SCHEDULER=false`.
- [ ] تغيير كلمة مرور المدير الافتراضية و`JWT_SECRET`.
- [ ] تنفيذ `001_init.sql` على Supabase والتحقق من RLS.
- [ ] Bucket خاص + `SUPABASE_SERVICE_ROLE_KEY` على الخادم فقط.
- [ ] `TOKEN_ENCRYPTION_KEY` ثابت ومحفوظ؛ تغييره يبطل فك تشفير الربط الحالي.
- [ ] `TIKTOK_AUDIT_APPROVED=true` فقط بعد موافقة TikTok الفعلية.
- [ ] نسخ احتياطية دورية لقاعدة البيانات.

---

## 14. مرجع واجهات API (مختصر)

كل المسارات تحت `/api/v1` وتتطلب `Authorization: Bearer <token>` ما عدا الدخول وcallback OAuth و`/health`.

| المجال | المسارات |
|---|---|
| المصادقة | `POST /auth/login`, `GET /auth/me` |
| اللوحة | `GET /dashboard`, `GET /agent/report`, `POST /agent/prepare-next` |
| القراء | `GET/POST /reciters`, `PATCH/DELETE /reciters/{id}` |
| المصادر | `GET /sources`, `PATCH /sources/{provider}` |
| الاكتشاف والمكتبة | `POST /discovery/run`, `GET /library`, `GET /library/{id}`, `PATCH /library/{id}/rights`, `POST /library/{id}/prepare` |
| الجدول | `GET /schedule`, `PATCH /schedule/{id}`, `POST /schedule/{id}/approve`, `POST /schedule/{id}/cancel`, `GET /schedule/{id}/export` |
| الإعدادات | `GET/PATCH /settings`, `GET /quran/surahs` |
| السجلات | `GET /logs` |
| الوسائط | `GET /media/{key}?download=true` |
| TikTok | `GET /tiktok/connect-url`, `GET /tiktok/oauth/callback`, `POST /tiktok/disconnect` |

---

## 15. استكشاف الأخطاء

| المشكلة | الحل |
|---|---|
| «المجدول الخلفي غير متصل» | شغّل `python -m app.worker` أو فعّل `EMBEDDED_SCHEDULER=true` محليًا. |
| «تعذر قياس مدة بعض الآيات» | تحقق من اتصال الإنترنت بالمصدر، أو جرّب سورة/قارئًا آخر؛ قد يكون الملف غير متوفر في المصدر. |
| «مصدر غير متاح» لقارئ | لا يوجد `source_edition` صالح؛ راجع صفحة القراء واربط مصدرًا موجودًا فعلًا. |
| فشل تجهيز الفيديو | راجع «سجل العمليات → الأخطاء»؛ الأسباب الشائعة: انقطاع تنزيل، مدة الصوت خارج النطاق، أو FFmpeg غير مثبت. |
| زر النشر المباشر معطل | اقرأ قائمة الأسباب في الإعدادات: التفعيل، تدقيق TikTok، مفاتيح التطبيق، ربط الحساب. |
| TikTok يرفض الرمز `invalid_grant` | تأكد من تطابق Redirect URI حرفيًا ومن أن `code` لم يُستخدم مسبقًا. |
| الفيديو لا يعمل في المتصفح | تأكد من تشغيل FastAPI وأن `BACKEND_URL` صحيح؛ الوسائط تُقدَّم عبر proxy الواجهة بعد المصادقة. |
| العربية تظهر غير متصلة في الفيديو | ثبّت `arabic-reshaper` و`python-bidi` (ضمن requirements) أو استخدم Pillow مبنيًا مع Raqm. |

---

## 16. حدود معروفة

- **بحث TikTok العام غير متاح** ولا يوجد بديل كشط. الاكتشاف يغطي التلاوات المتوفرة في AlQuran Cloud وEveryAyah فقط؛ القارئان بندر بليلة وإدريس أبكر بلا مصدر صوتي مؤكد في هاتين الواجهتين حاليًا.
- **حساب المصدر الأصلي على TikTok** لا يمكن استخراجه من مصادر الصوت العامة؛ لذلك لا يُذكر `@` في الوصف إلا بعد تأكيده. لا يستخرج النظام أسماء حسابات TikTok من روابط غير مصرح بها.
- **النشر المباشر** مشروط بموافقة TikTok على التطبيق وصلاحية `video.publish` وربط الحساب؛ دون ذلك المتاح هو التصدير اليدوي.
- **حدود TikTok للمنشورات اليومية** قد تفرضها المنصة حسب التطبيق والحساب؛ النظام لا يحاول الالتفاف عليها.
- **الذكاء الاصطناعي الخارجي اختياري**؛ النسخة الحالية تعمل بالكامل بدونه.
- **إشعارات webhooks** من TikTok غير مفعّلة؛ متابعة الحالة تتم بالاستطلاع الدوري (`status/fetch`) وفق الوثائق.
- **المحتوى التجريبي** محلي للعرض والاختبار ولا يُرسل إلى TikTok أبدًا.

---

## 17. الترخيص والاستخدام المسؤول

هذا المشروع أداة إدارة محتوى، ولا يمنح أي حق في تسجيلات أو تلاوات أو فيديوهات الآخرين. التزم بشروط مصادرك، ووثّق إذن صاحب التسجيل قبل النشر، وتأكد من توافق استخدامك مع سياسات TikTok وقوانين حقوق النشر في بلدك.
