import type { Metadata } from "next";
import Link from "next/link";
import { PageShell } from "../../components/site-shell";
import styles from "./planner.module.css";

export const metadata: Metadata = { title: "برنامه‌ریز مخاطبان | نبض" };

const channels = { whatsapp: "واتساپ", instagram_dm: "اینستاگرام", sms: "پیامک" };
const statuses = { ready: "مجاز به تماس اکنون", later: "فعلاً باید صبر کرد", held: "بدون تماس" };
const filterGroups = [
  { field: "cart_status", label: "وضعیت سبد", options: { abandoned: "رهاشده", active: "فعال", completed: "تکمیل‌شده", none: "بدون سبد" } },
  { field: "segment", label: "گروه مشتری", options: { champion: "قهرمان", loyal: "وفادار", potential: "مستعد", new: "تازه‌وارد", at_risk: "در خطر ریزش", hibernating: "غیرفعال", needs_attention: "نیازمند توجه" } },
  { field: "channel", label: "کانال پیشنهادی", options: channels },
  { field: "status", label: "وضعیت تماس", options: statuses },
  { field: "action", label: "اقدام نهایی", options: { reminder: "یادآوری", free_shipping: "ارسال رایگان", bnpl_offer: "خرید اقساطی", discount_percent: "تخفیف", cashback: "بازگشت وجه", bundle_offer: "پیشنهاد بسته‌ای", vip_no_discount: "ویژه بدون تخفیف", win_back: "بازگشت مشتری", do_not_disturb: "عدم ارسال" } },
];

const presets = [
  { query: "", label: "همهٔ مشتریان" },
  { query: "cart_status=abandoned", label: "سبدهای رهاشده" },
  { query: "action=win_back", label: "بازگشت مشتریان" },
  { query: "status=held", label: "موارد بدون تماس" },
];

type Preview = {
  source_count: number;
  matched_count: number;
  status_counts: Record<keyof typeof statuses, number>;
  channel_counts: Record<keyof typeof channels, number>;
  modeled_incentive_total_toman: number;
  adjusted_count: number;
  members: {
    customer_id: string;
    name: string;
    segment_fa: string;
    action_fa: string;
    channel: keyof typeof channels | null;
    status: keyof typeof statuses;
    earliest_contact_at: string | null;
    suggested_at: string | null;
    timezone: string;
    reasons: string[];
    modeled_incentive_cost_toman: number;
    adjusted_for_margin_or_budget: boolean;
  }[];
};

const number = new Intl.NumberFormat("fa-IR");
const plannerHref = (query: string) => `/audience${query ? `?${query}` : ""}`;

async function getPreview(query: string): Promise<Preview | null> {
  try {
    const base = process.env.NBA_ENGINE_URL || "http://127.0.0.1:8000";
    const url = new URL("/demo/audience", base);
    url.search = query;
    const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(4500) });
    return response.ok ? await response.json() as Preview : null;
  } catch {
    return null;
  }
}

function localDate(value: string, timezone: string) {
  return new Intl.DateTimeFormat("fa-IR-u-ca-persian", {
    dateStyle: "medium", timeStyle: "short", timeZone: timezone,
  }).format(new Date(value));
}

export default async function AudiencePage({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const selected = new URLSearchParams();
  for (const group of filterGroups) {
    const value = params[group.field];
    if (typeof value === "string" && Object.hasOwn(group.options, value)) selected.set(group.field, value);
  }
  const query = selected.toString();
  const preview = await getPreview(query);

  return <PageShell>
    <div className={`container ${styles.planner}`}>
      <header className={styles.hero}>
        <p className="eyebrow">استودیوی کمپین · دادهٔ نمونه</p>
        <h1>قبل از ارسال، <em>مخاطبان را بشناسید.</em></h1>
        <p>مخاطبان را فیلتر کنید و ببینید نبض برای هر نفر چه اقدامی، از کدام کانال و در چه زمانی پیشنهاد می‌دهد. هیچ پیامی ارسال نمی‌شود.</p>
      </header>

      <div className={styles.layout}>
        <aside className={styles.panel} aria-labelledby="filters-title">
          <h2 id="filters-title">مخاطب شما کیست؟</h2>
          <nav className={styles.presets} aria-label="فیلترهای آماده">
            {presets.map((preset) => <Link key={preset.label} href={plannerHref(preset.query)} prefetch={false} aria-current={query === preset.query ? "page" : undefined}>{preset.label}</Link>)}
          </nav>
          <form key={query} action="/audience" method="get" className={styles.filters}>
            {filterGroups.map((group) => <label key={group.field}>{group.label}
              <select name={group.field} defaultValue={selected.get(group.field) ?? ""}>
                <option value="">همه</option>
                {Object.entries(group.options).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>)}
            <button className="button" type="submit">پیش‌نمایش مخاطبان</button>
          </form>
        </aside>

        <section aria-labelledby="preview-title" className={styles.results}>
          <h2 id="preview-title">پیش‌نمایش تصمیم‌ها</h2>
          {preview ? <>
            <p className={styles.muted}>{number.format(preview.matched_count)} از {number.format(preview.source_count)} مشتری با فیلترها مطابقت دارند.</p>
            <dl className={styles.metrics}>
              {(Object.keys(statuses) as (keyof typeof statuses)[]).map((status) => <div key={status}>
                <dt>{statuses[status]}</dt><dd>{number.format(preview.status_counts[status])}</dd>
              </div>)}
            </dl>
            {preview.members.length ? <>
              <div className={styles.exposure}>
                <strong>هزینهٔ مشوق‌های پیشنهادی در صورت استفادهٔ همه: {number.format(preview.modeled_incentive_total_toman)} تومان</strong>
                <p>{number.format(preview.adjusted_count)} پیشنهاد برای حفظ سود یا بودجه تغییر کرد. فقط هزینه‌های مدل‌شده محاسبه شده‌اند؛ بودجه‌ای رزرو نمی‌شود.</p>
              </div>
              <ul className={styles.mix} aria-label="تعداد پیشنهادها به تفکیک کانال">
                {(Object.keys(channels) as (keyof typeof channels)[]).map((channel) => <li key={channel}>{channels[channel]} <b>{number.format(preview.channel_counts[channel])}</b></li>)}
              </ul>
              {preview.members.map((member) => <article className={styles.member} key={member.customer_id}>
                <div className={styles.memberHeading}>
                  <div><h3>{member.name}</h3><p>{member.segment_fa} · {member.action_fa}{member.channel ? ` · ${channels[member.channel]}` : ""}</p></div>
                  <span className={styles.badge} data-status={member.status}>{statuses[member.status]}</span>
                </div>
                {member.status === "later" && member.earliest_contact_at && <div className={styles.timing}>
                  زودترین زمان مجاز: <time dateTime={member.earliest_contact_at}>{localDate(member.earliest_contact_at, member.timezone)} به وقت مشتری</time>
                </div>}
                {member.suggested_at && (member.status !== "later" || member.suggested_at !== member.earliest_contact_at) && <div className={styles.timing}>
                  زمان پیشنهادی: <time dateTime={member.suggested_at}>{localDate(member.suggested_at, member.timezone)} به وقت مشتری</time>
                </div>}
                <details>
                  <summary>{member.adjusted_for_margin_or_budget ? "چرا پیشنهاد اولیه تغییر کرد؟" : "چرا این تصمیم؟"}</summary>
                  <ul>{member.reasons.map((reason, index) => <li key={index}>{reason}</li>)}</ul>
                  {member.modeled_incentive_cost_toman > 0 && <p>هزینهٔ مشوق در صورت استفاده: {number.format(member.modeled_incentive_cost_toman)} تومان</p>}
                </details>
              </article>)}
            </> : <div className={styles.panel}><p>هیچ مشتری‌ای با این ترکیب فیلترها پیدا نشد.</p><Link className="button button-ghost" href="/audience">پاک‌کردن فیلترها</Link></div>}
          </> : <div className={styles.panel} role="status"><p>موتور دمو در دسترس نیست. کمی بعد دوباره پیش‌نمایش را اجرا کنید.</p></div>}
        </section>
      </div>
    </div>
  </PageShell>;
}
