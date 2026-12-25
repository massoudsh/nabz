# nba-engine — موتور تصمیم‌ساز نبض (Next-Best-Action)

سرویس API که با گرفتن داده‌ی یک مشتری (سفارش‌ها، سبد، مکالمات)، بهترین اقدام بعدی
(چه اقدام، چه کانال، چه پیام فارسی) را برمی‌گرداند. جزئیات منطق در `/project/docs/PRD.md`
و `/project/docs/ARCHITECTURE.md`. راهنمای استقرار production: `/project/docs/DEPLOYMENT.md`.

## اجرا

```bash
cd services/nba-engine
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload
```

مستندات تعاملی API: `http://127.0.0.1:8000/docs`
پنل مدیریتی (لیست تصمیم‌ها + تایید/رد): `http://127.0.0.1:8000/admin`

## احراز هویت (API key)

اگر متغیر محیطی `NBA_API_KEYS` تنظیم شده باشد (یک یا چند کلید جدا‌شده با کاما)،
تمام endpointها بجز `/health` به هدر `X-API-Key` نیاز دارند (یا پارامتر Query به
نام `api_key` برای صفحه‌ی مرورگرمحور `/admin`). اگر تنظیم نشود (پیش‌فرض توسعه‌ی
محلی)، سرویس بدون احراز هویت اجرا می‌شود — برای production حتماً تنظیم شود.

```bash
export NBA_API_KEYS="dev-key-1"
curl -X POST http://127.0.0.1:8000/decide -H "X-API-Key: dev-key-1" -d '...'
```

## دیتابیس

آدرس از `DATABASE_URL` خوانده می‌شود (پیش‌فرض SQLite محلی برای توسعه:
`sqlite:///./nba_dev.db`؛ در production باید به Postgres اشاره کند، مثلاً
`postgresql+psycopg2://user:pass@host:5432/nabz`). جدول‌ها (`campaign_history`,
`decisions`) در startup اپ خودکار ساخته می‌شوند.

## تست

```bash
.venv/bin/python -m pytest tests/ -v
```

تست‌ها از یک فایل SQLite موقت جدا از `nba_dev.db` استفاده می‌کنند (`tests/conftest.py`).

## endpointها

| Method/Path | توضیح |
|---|---|
| `GET /health` | بدون نیاز به API key |
| `POST /decide` | تصمیم برای یک مشتری؛ در `decisions` هم لاگ می‌شود |
| `POST /decide/batch` | تصمیم برای لیستی از مشتری‌ها یکجا |
| `POST /feedback` | ثبت نتیجه‌ی واقعی یک اقدام (باز شد/خرید شد) |
| `GET /feedback/{customer_id}` | بازخوانی تاریخچه‌ی بازخورد یک مشتری |
| `POST /integrations/conversations` | دریافت رویداد دایرکت اینستاگرام/واتساپ بیزینس از adapter رسمی و ذخیره در snapshot مشتری |
| `POST /integrations/storefront/orders` | دریافت سفارش از فروشگاه‌ساز و ذخیره در snapshot مشتری |
| `POST /integrations/storefront/cart` | دریافت وضعیت سبد از فروشگاه‌ساز و ذخیره آخرین سبد مشتری |
| `GET /integrations/customers/{customer_id}` | بازخوانی snapshot مشتری ساخته‌شده از داده‌های همگام‌شده |
| `POST /integrations/customers/{customer_id}/decide` | تصمیم‌گیری مستقیم روی snapshot ذخیره‌شده و لاگ تصمیم |
| `GET /reports/campaigns` | گزارش خلاصه تصمیم‌ها، تایید/ردها و نرخ خرید بازخوردها |
| `GET /demo/customers` | ۶ سناریوی ساختگی فارسی برای تست موتور |
| `GET /demo/decisions` | خروجی موتور برای همه سناریوهای دمو |
| `GET /demo/overview` | مشتری‌ها، تصمیم‌ها و شمارش اقدام‌ها برای داشبورد دمو |
| `POST /demo/customers/{customer_id}/decide` | اجرای موتور و ثبت تصمیم برای یک سناریوی دمو |
| `POST /demo/simulations` | پیش‌بینی درآمد، هزینه مشوق و سود کمپین دمو با محافظ سودآوری |
| `GET /demo/audience` | پیش‌نمایش عمومی و فقط‌خواندنی روی شش پروفایل ساختگی، بدون دسترسی به تاریخچهٔ فروشگاه |
| `POST /audiences/preview` | پیش‌نمایش فقط‌خواندنی روی ۱ تا ۱۰۰ پروفایل ارسالی؛ با سیاست معمول API key |
| `POST /insights/segment` | سگمنت RFM، تخمین CLV، سطح وفاداری و آمادگی معرفی برای یک مشتری |
| `POST /insights/timeline` | نمای ۳۶۰ درجه از داده‌ی ارسالی مشتری (سفارش، سبد، مکالمه) |
| `GET /integrations/customers/{customer_id}/timeline` | نمای ۳۶۰ درجه از داده‌ی همگام‌شده + تصمیم‌ها و بازخوردهای ذخیره‌شده |
| `GET /demo/insights` | سگمنت، زمان ارسال و پیشنهاد مکمل برای شش سناریوی دمو |
| `POST /insights/channels` | رتبه‌بندی کانال‌ها بر پایه‌ی رضایت، ترجیح، سابقه و خستگی تماس |
| `GET /reports/incrementality` | نرخ خرید گروه آزمایش/کنترل، افزایش مطلق و نسبی و معناداری |
| `POST /identities/link` | اتصال شماره تلفن/اینستاگرام/ایمیل به یک مشتری |
| `GET /identities/resolve` | یافتن مشتری با یکی از شناسه‌ها |
| `POST /identities/merge` | ادغام کامل تاریخچه‌ی دو مشتری |
| `GET /identities/{customer_id}` | شناسه‌های متصل و مشتریان ادغام‌شده |
| `GET /reports/audit` | سابقه‌ی تصمیم‌ها با نسخه‌ی قوانین، گروه آزمایش و بازبینی |
| `POST /admin/decisions/bulk` | تایید/رد گروهی با بازبین و کد دلیل |
| `GET /admin` | داشبورد HTML — لیست تصمیم‌ها + فیلتر وضعیت |
| `POST /admin/decisions/{id}/approve` | تایید یک تصمیم |
| `POST /admin/decisions/{id}/reject` | رد یک تصمیم |

### نمونه درخواست تک‌مشتری

```bash
curl -X POST http://127.0.0.1:8000/decide \
  -H "Content-Type: application/json" \
  -d @examples/sample_customers.json   # (یک پرسونا را جدا انتخاب کنید، فایل شامل چند نمونه است)
```

پاسخ نمونه:

```json
{
  "customer_id": "c_shipping",
  "recommended_action": "free_shipping",
  "channel": "whatsapp",
  "urgency": "medium",
  "message_fa": "سلام مریم جان، سبدت هنوز منتظرته! امروز ارسال رایگانه، دوست داری تکمیلش کنیم؟",
  "reasoning": ["سبد هنگام دیدن هزینه ارسال رها شده و حساسیت به ارسال بالاست (1.0)"],
  "confidence": 0.9,
  "do_not_disturb": false,
  "signals": { "...": "..." }
}
```

### نمونه درخواست دسته‌ای

```bash
curl -X POST http://127.0.0.1:8000/decide/batch \
  -H "Content-Type: application/json" \
  -d '[{"customer_id":"c1"}, {"customer_id":"c2"}]'
```

## پیش‌نمایش مخاطبان

```bash
curl 'http://127.0.0.1:8000/demo/audience?cart_status=abandoned&status=later'

curl 'http://127.0.0.1:8000/audiences/preview' \
  -H 'Content-Type: application/json' -H "X-API-Key: $NBA_KEY" \
  -d '{"customers":[{"customer_id":"shop-1","timezone":"Asia/Tehran"}],"filters":{"channel":"sms"}}'
```

- فیلترهای اختیاری `segment`، `cart_status`، `channel`، `action` و `status` با منطق «و» ترکیب می‌شوند؛ کانال و اقدام پس از اعمال قواعد موتور بررسی می‌شوند. شناسهٔ تکراری یا بیش از ۱۰۰ پروفایل در یک درخواست پذیرفته نمی‌شود.
- `ready`: مانع شناخته‌شده‌ای برای تماس اکنون نیست، اما `suggested_at` می‌تواند در آینده باشد. `later`: ساعت سکوت یا پنجرهٔ پیگیری سبد، تماس را تا `earliest_contact_at` به تعویق انداخته است. `held`: نباید تماس گرفت؛ کانال و زمان در خروجی تهی هستند.
- `modeled_incentive_total_toman` جمع هزینهٔ مشوق‌های مدل‌شده برای اقدامات نهاییِ منطبق است، به فرض استفادهٔ همهٔ مخاطبان واجد شرایط. موارد `held` سهمی ندارند. این عدد پیش‌بینی فروش یا تضمین بودجهٔ جمعی نیست: موتور محافظ بودجه را برای هر تصمیم جداگانه ارزیابی می‌کند.
- پیش‌نمایش تصمیم، ارسال یا بودجه‌ای ثبت نمی‌کند و تخصیص گروه کنترل انجام نمی‌دهد. برای اجرای واقعی باید وضعیت مشتری، سیاست تماس، بودجه و گروه کنترل دوباره بررسی شوند.

## سیاست تماس، محافظ سود و اندازه‌گیری

- **سیاست تماس (`policy.py`)**: رضایت هر کانال، سقف پیام هفتگی هر کانال، و ساعت سکوت
  به وقت محلی مشتری (`Customer.timezone`). کانال در لحظه رتبه‌بندی می‌شود (ترجیح +
  نرخ خرید تاریخی + خستگی تماس)، نه از یک تنظیم ثابت.
- **محافظ سود (`guardrails.py`)**: هر تصمیم با اقتصاد فروشگاه سنجیده می‌شود؛ اقدام
  زیان‌ده در زنجیره‌ی تنزل (تخفیف → کش‌بک → یادآوری) جایگزین می‌شود و سقف ماهانه‌ی
  مشوق (`monthly_budget`) رعایت می‌شود.
- **اندازه‌گیری (`experiments.py`)**: با `NBA_HOLDOUT_RATE` درصدی از مشتریان در گروه
  کنترل می‌مانند و پیامی نمی‌گیرند؛ `GET /reports/incrementality` افزایش واقعی را
  جدا از انتساب خام گزارش می‌کند.
- **حاکمیت**: هر تصمیم با `rule_version`، `experiment_arm` و هزینه‌ی مشوق ذخیره
  می‌شود؛ بازبینی گروهی با نام بازبین و کد دلیل در `GET /reports/audit` قابل ردیابی است.

## بازخورد و امتیازدهی تطبیقی (فاز ۲)

نتیجه‌ی واقعی یک اقدام پیشنهادی (باز شد؟ خرید شد؟) با `POST /feedback` ثبت می‌شود
و در جدول `campaign_history` (Postgres/SQLite) پایدار می‌ماند. موتور تصمیم
(`app/engine.py`) از نرخ خرید واقعی هر اقدام (در صورت وجود حداقل ۳ نمونه) برای
تنظیم `confidence` تا سقف `±۰.۱۵` استفاده می‌کند — به‌جای وزن ثابت قبلی.

```bash
curl -X POST http://127.0.0.1:8000/feedback \
  -H "Content-Type: application/json" \
  -d '{"customer_id":"c_shipping","action":"free_shipping","channel":"whatsapp","opened":true,"purchased":true}'
```

## ساختار

```
app/
  models.py           # اسکیمای ورودی/خروجی (Pydantic) + CampaignFeedback
  engine.py           # استخراج سیگنال + قوانین تصمیم + امتیازدهی تطبیقی
  catalog.py          # کاتالوگ اقدام‌ها
  channels.py         # قالب پیام فارسی به تفکیک کانال
  db.py                # اتصال SQLAlchemy (Postgres/SQLite بر اساس DATABASE_URL)
  feedback_store.py   # جدول CampaignHistory (پایدار)
  integration_store.py # ذخیره رویدادهای کانال/فروشگاه‌ساز و ساخت Customer snapshot
  decision_store.py   # لاگ تصمیم‌ها، نسخه‌ی قوانین، گروه آزمایش و بازبینی
  policy.py           # رضایت و سقف هر کانال، ساعت سکوت محلی و رتبه‌بندی کانال
  guardrails.py       # محافظ سود و بودجه‌ی مشوق در لحظه‌ی تصمیم
  experiments.py      # گروه آزمایش/کنترل و گزارش افزایش واقعی
  identity_store.py   # شناسه‌های چندگانه، resolve و ادغام هویت
  auth.py             # احراز هویت API key
  admin.py             # روتر پنل مدیریتی (/admin)
  templates/admin.html # قالب Jinja2 داشبورد
  main.py             # FastAPI app — همه‌ی endpointها
examples/sample_customers.json  # ۶ پرسونای نمونه مطابق PRD
tests/                          # ۶۴ تست (موتور، بازخورد، پنل، ingestion، بینش، سیاست/محافظ، آزمایش/هویت/حاکمیت)
```
