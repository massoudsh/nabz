"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { PageShell } from "../../components/site-shell";

const channels = [
  { id: "all", label: "همه کانال‌ها", count: 24 },
  { id: "whatsapp", label: "واتساپ", count: 9 },
  { id: "instagram", label: "اینستاگرام", count: 8 },
  { id: "sms", label: "پیامک", count: 7 },
];

const actions = [
  { id: 1, channel: "whatsapp", channelLabel: "واتساپ", initial: "م", name: "مریم احمدی", action: "ارسال رایگان", reason: "سبد پس از دیدن هزینه ارسال رها شده", confidence: 82, tone: "gold", time: "امروز، ۱۴:۳۰" },
  { id: 2, channel: "instagram", channelLabel: "اینستاگرام", initial: "آ", name: "آوا کریمی", action: "تخفیف هدفمند", reason: "در مکالمه اخیر قیمت محصول را پرسیده", confidence: 87, tone: "green", time: "امروز، ۱۵:۰۰" },
  { id: 3, channel: "whatsapp", channelLabel: "واتساپ", initial: "ن", name: "نیلوفر رضایی", action: "خرید اقساطی", reason: "سبد باارزش در مرحله پرداخت متوقف شده", confidence: 88, tone: "violet", time: "امروز، ۱۶:۱۵" },
  { id: 4, channel: "sms", channelLabel: "پیامک", initial: "س", name: "سحر اکبری", action: "پیام بازگشت", reason: "از چرخه معمول خرید فاصله گرفته", confidence: 79, tone: "blue", time: "فردا، ۱۰:۰۰" },
];

type Action = (typeof actions)[number];

const guardrailByAction: Record<string, { label: string; tone: string; profit: string }> = {
  "ارسال رایگان": { label: "از محافظ سود عبور کرد", tone: "ok", profit: "۸۸٬۸۰۰ تومان" },
  "تخفیف هدفمند": { label: "به یادآوری تنزل یافت", tone: "warn", profit: "−۹۱٬۱۶۸ تومان" },
  "خرید اقساطی": { label: "بدون هزینهٔ مشوق", tone: "ok", profit: "۴۸۶٬۰۰۰ تومان" },
  "پیام بازگشت": { label: "در سقف بودجه", tone: "ok", profit: "۵۸٬۵۰۰ تومان" },
};

const incrementality = { treated: 312, control: 34, treatedRate: 61, controlRate: 57, lift: 4.2, significant: true };

const insights = [
  { id: 1, segment: "نیازمند توجه", tone: "gold", r: 3, f: 2, m: 2, clv: "۱٫۹M", tier: "برنزی", send: "فردا، ۰۹:۰۰", cross: "کیف و کفش", timeline: [
    { when: "۲۸ روز پیش", kind: "order", label: "سفارش", detail: "۴۱۰٬۰۰۰ تومان · بدون تخفیف" },
    { when: "۷ ساعت پیش", kind: "cart", label: "سبد", detail: "۵۲۰٬۰۰۰ تومان · رهاشده" },
    { when: "همین حالا", kind: "decision", label: "تصمیم", detail: "ارسال رایگان · واتساپ" },
  ] },
  { id: 2, segment: "تازه‌وارد", tone: "green", r: 5, f: 1, m: 1, clv: "۰٫۹M", tier: "برنزی", send: "فردا، ۰۹:۰۰", cross: "پوشاک", timeline: [
    { when: "۴ ساعت پیش", kind: "conversation", label: "مکالمه", detail: "سؤال قیمت در دایرکت" },
    { when: "همین حالا", kind: "decision", label: "تصمیم", detail: "تخفیف هدفمند · اینستاگرام" },
  ] },
  { id: 3, segment: "وفادار", tone: "violet", r: 4, f: 3, m: 3, clv: "۲٫۸M", tier: "نقره‌ای", send: "فردا، ۱۰:۰۰", cross: "مراقبت پوست", timeline: [
    { when: "۱۸ روز پیش", kind: "order", label: "سفارش", detail: "۲۸۰٬۰۰۰ تومان" },
    { when: "۲ ساعت پیش", kind: "cart", label: "سبد", detail: "۱٬۴۵۰٬۰۰۰ تومان · مرحله پرداخت" },
    { when: "همین حالا", kind: "decision", label: "تصمیم", detail: "خرید اقساطی · اینستاگرام" },
  ] },
  { id: 4, segment: "در خطر ریزش", tone: "blue", r: 1, f: 2, m: 2, clv: "۱٫۱M", tier: "برنزی", send: "فردا، ۱۱:۰۰", cross: "لوازم جانبی", timeline: [
    { when: "۱۱۰ روز پیش", kind: "order", label: "سفارش", detail: "۳۹۰٬۰۰۰ تومان" },
    { when: "امروز", kind: "signal", label: "سیگنال", detail: "فاصله از چرخه خرید" },
    { when: "همین حالا", kind: "decision", label: "تصمیم", detail: "پیام بازگشت · پیامک" },
  ] },
];

function Gauge({ value, label, caption, color }: { value: number; label: string; caption: string; color: string }) {
  return <div className="metric-gauge"><div className="gauge-ring" style={{ background: `conic-gradient(${color} ${value * 3.6}deg, rgba(255,255,255,.08) 0deg)` }}><div><strong>{value}%</strong><small>{label}</small></div></div><p>{caption}</p></div>;
}

export default function DashboardPage() {
  const [activeChannel, setActiveChannel] = useState("all");
  const [selectedId, setSelectedId] = useState(1);
  const [queue, setQueue] = useState<Action[]>(actions);
  const [resolved, setResolved] = useState(0);
  const [notice, setNotice] = useState("");
  const selected = queue.find((item) => item.id === selectedId) ?? queue[0] ?? actions[0];
  const visibleActions = useMemo(() => activeChannel === "all" ? queue : queue.filter((item) => item.channel === activeChannel), [activeChannel, queue]);
  const insight = insights.find((item) => item.id === selectedId) ?? insights[0];

  function resolveSelected(decision: "approved" | "rejected") {
    setQueue((current) => current.filter((item) => item.id !== selected.id));
    setResolved((current) => current + 1);
    setNotice(decision === "approved" ? `اقدام ${selected.action} برای ${selected.name} تایید شد.` : `اقدام ${selected.action} برای ${selected.name} رد شد.`);
  }

  function resetDemo() {
    setQueue(actions);
    setResolved(0);
    setSelectedId(1);
    setNotice("داده‌های نمایشی دوباره بارگذاری شد.");
  }

  return <PageShell>
    <section className="dashboard-page"><div className="container dashboard-shell">
      <section className="dashboard-heading"><div><p className="eyebrow">میز کار نبض</p><h1>صبح بخیر، تیم رشد.</h1><p>از یک میز، تمام کانال‌ها و تصمیم‌های امروز را مدیریت کنید.</p></div><div className="dashboard-actions"><span className="live-dot">● همگام‌سازی فعال</span><button type="button" className="button button-ghost button-small" onClick={resetDemo}>بارگذاری دوباره</button><Link className="button button-small" href="/demo">اجرای دمو</Link></div></section>

      <section className="dashboard-metrics"><div className="dashboard-card metric-intro"><p className="eyebrow">نمای امروز</p><h2>{queue.length} تصمیم در صف است.</h2><p>{resolved ? `${resolved} تصمیم در همین نشست بررسی شد.` : "نبض مشتری‌ها را برای اقدام بعدی آماده کرده و از هزینه‌های بی‌اثر جلوگیری کرده است."}</p><Link className="text-link" href="/how-it-works">تصمیم‌ها چطور ساخته می‌شوند؟ ←</Link></div><div className="dashboard-card gauge-card"><Gauge value={Math.min(99, 82 + resolved * 3)} label="اعتماد" caption="میانگین اطمینان تصمیم‌ها" color="#e8b76a" /></div><div className="dashboard-card gauge-card"><Gauge value={Math.min(96, 68 + resolved * 4)} label="خرید" caption="نرخ تبدیل این هفته" color="#7ed7ad" /></div><div className="dashboard-card gauge-card"><Gauge value={Math.min(99, 91 + resolved * 2)} label="سلامت" caption="رعایت حاشیه سود" color="#a99cf4" /></div></section>

      <section className="channel-desk"><div className="desk-heading"><div><p className="eyebrow">کشوی کانال‌ها</p><h2>هر کانال، یک صف روشن.</h2></div><span>آخرین بروزرسانی: همین حالا</span></div><div className="channel-tabs" role="tablist">{channels.map((channel) => <button type="button" role="tab" aria-selected={activeChannel === channel.id} className={activeChannel === channel.id ? "active" : ""} onClick={() => setActiveChannel(channel.id)} key={channel.id}><span>{channel.label}</span><b>{channel.id === "all" ? queue.length : queue.filter((item) => item.channel === channel.id).length}</b></button>)}</div>{notice && <div className="dashboard-notice" role="status">{notice}</div>}<div className="desk-grid">{visibleActions.map((item) => <button type="button" className={`action-card ${selectedId === item.id ? "selected" : ""}`} key={item.id} onClick={() => setSelectedId(item.id)}><div className="action-card-top"><span className={`channel-mark ${item.tone}`}>{item.initial}</span><span className="action-channel">{item.channelLabel}</span><small>{item.time}</small></div><strong>{item.name}</strong><b className="action-pill">{item.action}</b><p>{item.reason}</p><div className="action-confidence"><span>اطمینان</span><b>{item.confidence}%</b><i><em style={{ width: `${item.confidence}%` }} /></i></div></button>)}</div></section>

      <section className="insight-desk"><div className="desk-heading"><div><p className="eyebrow">شناخت مشتری</p><h2>سگمنت، زمان درست و قدم مکمل.</h2></div><span>بر پایه‌ی RFM، رفتار و تعامل</span></div><div className="insight-grid"><div className="insight-panel"><div className="insight-top"><span className={`status-badge tier-${insight.tone}`}>{insight.segment}</span><b>{insight.clv} تومان · CLV</b></div><div className="rfm-bars">{[["تازگی", insight.r], ["تکرار", insight.f], ["ارزش", insight.m]].map(([label, score]) => <div key={label as string}><span>{label}</span><i><em style={{ width: `${(score as number) * 20}%` }} /></i><b>{(score as number) * 20}%</b></div>)}</div><div className="insight-facts"><div><small>ارسال پیشنهادی</small><strong>{insight.send}</strong></div><div><small>سطح وفاداری</small><strong>{insight.tier}</strong></div><div><small>پیشنهاد مکمل</small><strong>{insight.cross}</strong></div></div><p className="insight-note">پیشنهاد مکمل از دسته‌هایی انتخاب می‌شود که مشتری هنوز نخریده است.</p></div><div className="insight-panel c360"><p className="eyebrow">نمای ۳۶۰ درجه</p>{insight.timeline.map((event, index) => <div className={`c360-item kind-${event.kind}`} key={index}><span className="c360-dot" /><div><b>{event.label}</b><p>{event.detail}</p></div><small>{event.when}</small></div>)}</div></div></section>

      <section className="ops-desk">
        <div className="ops-card"><p className="eyebrow">اثر واقعی، نه انتساب</p><h3>گزارش افزایش</h3><div className="ops-split"><div><small>گروه آزمایش</small><b>{incrementality.treatedRate}٪</b><i><em style={{ width: `${incrementality.treatedRate}%` }} /></i><span>{incrementality.treated} مشتری</span></div><div><small>گروه کنترل</small><b>{incrementality.controlRate}٪</b><i><em className="control" style={{ width: `${incrementality.controlRate}%` }} /></i><span>{incrementality.control} مشتری</span></div></div><div className="ops-foot"><span className={incrementality.significant ? "lift-badge" : "lift-badge muted"}>افزایش {incrementality.lift}+ واحد درصد</span><small>گروه کنترل پیام دریافت نمی‌کند.</small></div></div>
        <div className="ops-card"><p className="eyebrow">سیاست تماس</p><h3>کانال، ساعت و سقف</h3><div className="policy-list"><div><span>ساعت سکوت</span><b>۲۱:۰۰ تا ۰۹:۰۰ · وقت تهران</b></div><div><span>سقف کانال</span><b>واتساپ ۲ · پیامک ۱ در هفته</b></div><div><span>رضایت</span><b>واتساپ و دایرکت فعال</b></div></div><p className="ops-note">کانال در لحظه انتخاب می‌شود، نه از یک تنظیم ثابت.</p></div>
        <div className="ops-card"><p className="eyebrow">حاکمیت</p><h3>تصمیم قابل‌حسابرسی</h3><div className="policy-list"><div><span>نسخهٔ قوانین</span><b>v۲ · بازتولیدپذیر</b></div><div><span>بازبینی</span><b>تایید/رد گروهی با کد دلیل</b></div><div><span>سابقه</span><b>بازبین، زمان و دلیل هر تغییر</b></div></div><p className="ops-note">هر تصمیم با نسخهٔ قوانین و گروه آزمایش ثبت می‌شود.</p></div>
      </section>

      <section className="dashboard-bottom"><div className="dashboard-card selected-decision"><div className="selected-header"><div><p className="eyebrow">تصمیم انتخاب‌شده</p><h2>{selected.name}</h2></div><span className="status-badge">{queue.length ? "آماده بررسی" : "صف بررسی خالی است"}</span></div><div className="selected-meta"><span>{selected.channelLabel}</span><b>{selected.action}</b><span>{selected.time}</span></div><blockquote>سلام {selected.name.replace("مریم ", "").replace("آوا ", "").replace("نیلوفر ", "").replace("سحر ", "")} جان، بر اساس رفتار خریدت یک پیشنهاد مناسب برایت آماده کرده‌ایم.</blockquote><div className={`guardrail-line ${guardrailByAction[selected.action]?.tone ?? "ok"}`}><span>محافظ سود</span><b>{guardrailByAction[selected.action]?.label ?? "بررسی شد"}</b><small>سود مورد انتظار: {guardrailByAction[selected.action]?.profit ?? "—"}</small></div><div className="selected-footer"><span>دلیل: {selected.reason}</span><div><button type="button" disabled={!queue.length} className="button button-small button-ghost" onClick={() => resolveSelected("rejected")}>رد کردن</button><button type="button" disabled={!queue.length} className="button button-small" onClick={() => resolveSelected("approved")}>تایید اقدام</button></div></div></div><div className="dashboard-card mini-report"><p className="eyebrow">گزارش سریع</p><h3>اثر تصمیم‌ها</h3><div className="report-row"><span>درآمد منتسب</span><b>۱۲٫۴M</b><i className="up">+۱۸٪</i></div><div className="report-row"><span>هزینه مشوق</span><b>۲٫۱M</b><i className="down">−۹٪</i></div><div className="report-row"><span>مشتری‌های محافظت‌شده</span><b>۳۶</b><i className="up">+۱۲</i></div><Link className="text-link" href="/demo">گزارش کامل کمپین ←</Link></div></section>
    </div></section>
  </PageShell>;
}
