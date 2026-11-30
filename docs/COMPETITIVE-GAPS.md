# شکاف رقابتی و پنج قابلیت افزوده — نبض

این سند مبنای انتخاب پنج قابلیتی است که در نسخه‌ی فعلی به موتور و میز کار اضافه شد.
هدف، هم‌ترازی با انتظارات بازار (رقبای ایرانی باشگاه مشتریان/CRM و پلتفرم‌های
بین‌المللی نگه‌داشت مشتری) بدون از دست دادن تمایز اصلی نبض است: **تصمیم توضیح‌پذیر
با محافظ سودآوری**.

## رقبای بررسی‌شده

### ایرانی
| رقیب | تمرکز | قابلیت شاخص |
|---|---|---|
| Retano | باشگاه مشتریان و تحلیل RFM | سگمنت RFM (VIP، تازه‌وارد، در خطر ریزش) و سناریو برای هر گروه |
| Loyal.id | باشگاه وفاداری و BI | RFM، مدل‌سازی پیش‌بین، گزارش آنلاین |
| Gormic CRM | CRM وفاداری رستوران/خرده‌فروشی | سگمنت پیشرفته بر پایه سلیقه، دستاورد و هزینه |
| MessageFlow | سگمنت‌بندی بلادرنگ و اتوماسیون | سگمنت پویا و کمپین کراس‌سل («A را خرید، B را نه») |
| Letstamp | کارت وفاداری دیجیتال | ژورنال خودکار و سگمنت هوشمند |

### بین‌المللی
| رقیب | تمرکز | قابلیت شاخص |
|---|---|---|
| Braze | تعامل چندکاناله | AI Decisioning، زمان‌بندی هوشمند ارسال |
| Klaviyo | CDP و بازاریابی e-commerce | CDP جاسازی‌شده، سگمنت و گزارش درآمد منتسب |
| Insider One | پلتفرم یکپارچه چندکاناله | CDP بومی، سگمنت مبتنی بر هوش مصنوعی |
| Voyado | NBA برای خرده‌فروشی | تصمیم‌گیری AI و برنامه‌ی وفاداری |
| Replenit | موتور تصمیم‌گیری AI | تصمیم‌گیری روی استک موجود، نه جایگزینی آن |

منابع: صفحات محصول و مقالات مقایسه‌ای هر پلتفرم (Retano، Loyal.id، Gormic،
MessageFlow، Letstamp، Braze، Klaviyo، Insider، Voyado، Replenit).

## پنج شکاف مشترک و قابلیت‌های افزوده

| # | شکاف در نبض | رقبا | پیاده‌سازی |
|---|---|---|---|
| ۱ | **سگمنت RFM و ارزش طول عمر (CLV)** | Retano، Loyal.id، Gormic، Klaviyo | `app/insights.py::rfm_profile` + `POST /insights/segment` |
| ۲ | **زمان ارسال پیشنهادی** | Braze، Klaviyo، Insider | `app/insights.py::recommend_send_time`؛ در `Decision.recommended_send_at` |
| ۳ | **پیشنهاد مکمل (cross-sell)** | MessageFlow، Klaviyo، Voyado | `app/insights.py::recommend_cross_sell`؛ در `Decision.cross_sell_category` |
| ۴ | **نمای ۳۶۰ درجه‌ی مشتری** | CDPهای Klaviyo و Insider | `app/insights.py::build_timeline` + `POST /insights/timeline` و `GET /integrations/customers/{id}/timeline` |
| ۵ | **سطح وفاداری و آمادگی معرفی دوستان** | باشگاه‌های مشتریان ایرانی، Loyoly | `RfmProfile.loyalty_tier` و `referral_eligible` |

## چه چیزی عمداً اضافه نشد

- **کمپین‌ساز و ابزار ارسال پیام:** نبض لایه‌ی تصمیم است؛ رقبایی که این را دارند،
  هدف ادغام هستند نه تقلید.
- **سیستم امتیاز/کیف پول:** نیازمند ledger مالی و تعهد عملیاتی است؛ خارج از دامنه‌ی MVP.
- **اتصال واقعی به Instagram/WhatsApp:** نیازمند credential رسمی است (docs/PRD.md).

## نحوه‌ی استفاده

```bash
# سگمنت یک مشتری
curl -X POST http://127.0.0.1:8000/insights/segment \
  -H "Content-Type: application/json" -d @examples/sample_customers.json

# نمای ۳۶۰ درجه‌ی مشتری همگام‌شده
curl http://127.0.0.1:8000/integrations/customers/c_1/timeline

# سگمنت و زمان ارسال برای سناریوهای دمو
curl http://127.0.0.1:8000/demo/insights
```

پیشنهاد مکمل در MVP یک heuristic مبتنی بر نگاشت دسته‌هاست و برای نسخه‌ی بعد با
داده‌ی هم‌خریدی فروشگاه جایگزین می‌شود.
