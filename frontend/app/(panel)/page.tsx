"use client";

import {
  AlertTriangle,
  ArrowLeft,
  CalendarClock,
  CheckCircle2,
  CircleDot,
  Clapperboard,
  Clock3,
  FileVideo2,
  LibraryBig,
  Loader2,
  Mic2,
  PlayCircle,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  Wifi,
  WifiOff,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Badge, Notice, PostBadge, formatDate, formatShortDate } from "@/components/ui";
import { api, errorMessage, mediaUrl } from "@/lib/api";

type Post = {
  id: string;
  status: string;
  scheduled_for: string;
  scheduled_for_local: string;
  display: string;
  caption: string;
  thumbnail_url: string | null;
  video_url: string | null;
  reciter_name: string | null;
  surah_name: string | null;
  ayah_label: string | null;
  is_demo: boolean;
};
type ErrorItem = { id: string; stage: string; code: string; message: string; created_at: string; resolved_at: string | null };
type LogItem = { id: string; level: string; category: string; message: string; created_at: string };
type Dashboard = {
  agent: { online: boolean; heartbeat: string | null; state: string; ai_provider: string; embedded_scheduler: boolean };
  stats: Record<string, number>;
  next_publish: Post | null;
  latest_errors: ErrorItem[];
  recent_logs: LogItem[];
  report: { summary: string; recommendation: string; provider: string; generated_at: string };
  settings: { daily_count: number; publish_time: string; timezone: string; publishing_mode: string; min_duration: number; max_duration: number };
  tiktok: { eligible: boolean; connected: boolean; reasons: string[]; connection: { display_name: string; scope: string[] } | null };
};

const categoryLabels: Record<string, string> = {
  discovery: "الاكتشاف",
  processing: "المعالجة",
  scheduling: "الجدولة",
  publish: "النشر",
  agent: "الوكيل",
  auth: "الدخول",
  rights: "الحقوق",
  settings: "الإعدادات",
  reciters: "القراء",
  tiktok: "TikTok",
  selection: "الاختيار",
  ai: "الذكاء الاصطناعي",
  scheduler: "المجدول",
  error: "خطأ",
};

export default function DashboardPage() {
  const [data, setData] = useState<Dashboard | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ kind: "success" | "warning" | "error"; text: string } | null>(null);

  const load = useCallback(async (silent = false) => {
    try {
      const result = await api<Dashboard>("dashboard");
      setData(result);
      setError("");
    } catch (e) {
      if (!silent) setError(errorMessage(e));
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(() => load(true), 30000);
    return () => clearInterval(timer);
  }, [load]);

  async function runAgent() {
    setBusy(true);
    setNotice(null);
    try {
      const result = await api<{ status: string; reason?: string; scheduled_for_local?: string; message?: string }>("agent/prepare-next", { method: "POST" });
      if (result.status === "scheduled") {
        setNotice({ kind: "success", text: `تم تجهيز الفيديو وإضافته لقائمة النشر المجدولة بتاريخ ${result.scheduled_for_local}. بانتظار موافقتك الصريحة.` });
      } else if (result.status === "skipped") {
        setNotice({ kind: "warning", text: result.reason || "لم يوجد مقطع مستوفٍ للشروط. تم تخطي الدورة دون نشر." });
      } else {
        setNotice({ kind: "warning", text: result.message || "لم يكتمل تجهيز الفيديو. راجع سجل الأخطاء." });
      }
      await load(true);
    } catch (e) {
      setNotice({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  }

  if (error && !data) {
    return <Notice kind="error">تعذر تحميل لوحة التحكم: {error}</Notice>;
  }
  if (!data) {
    return (
      <div className="flex min-h-[55vh] items-center justify-center gap-3 text-slate-400">
        <Loader2 className="animate-spin text-[#d9b46d]" size={22} />
        جارٍ تحميل حالة الوكيل...
      </div>
    );
  }

  const s = data.stats;
  const cards = [
    { label: "المقاطع المكتشفة", value: s.found, icon: LibraryBig, href: "/library", tone: "text-sky-300", hint: "من المصادر الرسمية" },
    { label: "المقاطع المؤهلة", value: s.eligible, icon: ShieldCheck, href: "/library?rights=allowed", tone: "text-emerald-300", hint: "حقوقها موثقة" },
    { label: "المنشورة على TikTok", value: s.published, icon: Send, href: "/schedule", tone: "text-[#e6c88d]", hint: "بتأكيد رسمي فقط" },
    { label: "بانتظار الموافقة", value: s.awaiting_approval, icon: Clock3, href: "/schedule", tone: "text-amber-300", hint: "موافقة صريحة لكل منشور" },
    { label: "تحتاج توثيق حقوق", value: s.needs_rights, icon: AlertTriangle, href: "/library?rights=needs_permission", tone: "text-amber-300", hint: "لا تُنشر قبل التوثيق" },
    { label: "فيديوهات جاهزة", value: s.processed_ready, icon: FileVideo2, href: "/library", tone: "text-violet-300", hint: "1080×1920 · H.264" },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="mb-1 text-xs font-semibold tracking-wide text-[#d9b46d]">لوحة التحكم</p>
          <h1 className="text-2xl font-extrabold text-white md:text-3xl">مرحبًا بك في وكيل التلاوات</h1>
          <p className="mt-2 text-sm text-slate-400">متابعة الاكتشاف والحقوق والمعالجة والجدولة والنشر الرسمي في مكان واحد.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={() => load()} className="btn-ghost btn-sm" title="تحديث">
            <RefreshCw size={14} />
            تحديث
          </button>
          <button onClick={runAgent} disabled={busy} className="btn-gold">
            {busy ? <Loader2 size={17} className="animate-spin" /> : <PlayCircle size={17} />}
            {busy ? "جارٍ اختيار وتجهيز مقطع..." : "تجهيز أفضل مقطع الآن"}
          </button>
        </div>
      </div>

      {notice ? <Notice kind={notice.kind}>{notice.text}</Notice> : null}

      {!data.agent.online ? (
        <Notice kind="warning">
          المجدول الخلفي غير متصل حاليًا. شغّل العامل الدائم <code className="mx-auto rounded bg-black/30 px-1.5 py-0.5 text-xs" dir="ltr">python -m app.worker</code> ليعمل النشر التلقائي حتى لو أُغلق الموقع. يمكنك مع ذلك تشغيل دورة يدوية من الزر أعلاه.
        </Notice>
      ) : null}

      <div className="grid gap-5 xl:grid-cols-[1.45fr_1fr]">
        <section className="card animate-fade-up relative overflow-hidden p-5 md:p-6">
          <div className="pointer-events-none absolute -left-20 -top-24 h-64 w-64 rounded-full bg-emerald-400/10 blur-3xl" />
          <div className="relative flex flex-wrap items-start justify-between gap-4">
            <div className="flex items-start gap-3.5">
              <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl border border-[#d9b46d]/30 bg-[#d9b46d]/10 text-[#ecd3a0]">
                <Sparkles size={23} />
              </span>
              <div>
                <h2 className="text-lg font-bold text-white">تقرير الوكيل اليومي</h2>
                <p className="mt-1 text-[11px] text-slate-500">آخر تحديث: {formatDate(data.report.generated_at)} · {data.report.provider}</p>
              </div>
            </div>
            <Badge tone={data.agent.online ? "green" : "red"}>
              {data.agent.online ? <Wifi size={12} /> : <WifiOff size={12} />}
              الوكيل {data.agent.state}
            </Badge>
          </div>
          <p className="relative mt-5 text-[15px] leading-8 text-slate-200">{data.report.summary}</p>
          <div className="relative mt-5 flex items-start gap-2.5 rounded-xl border border-[#d9b46d]/15 bg-[#d9b46d]/[0.06] px-4 py-3 text-sm leading-7 text-[#eed9ae]">
            <CircleDot size={16} className="mt-1.5 shrink-0" />
            <span>{data.report.recommendation}</span>
          </div>
          <div className="glass-line my-5" />
          <div className="grid gap-3 text-xs text-slate-400 sm:grid-cols-3">
            <div className="card-soft p-3">
              <p className="text-slate-500">عدد المنشورات اليومية</p>
              <p className="mt-1.5 text-base font-bold text-white">{data.settings.daily_count} <span className="text-xs font-normal text-slate-400">منشور / يوم</span></p>
            </div>
            <div className="card-soft p-3">
              <p className="text-slate-500">وقت النشر</p>
              <p className="mt-1.5 text-base font-bold text-white" dir="ltr">{data.settings.publish_time}</p>
              <p className="text-[10px] text-slate-500">بتوقيت السعودية Asia/Riyadh</p>
            </div>
            <div className="card-soft p-3">
              <p className="text-slate-500">مدة المقطع</p>
              <p className="mt-1.5 text-base font-bold text-white" dir="ltr">{data.settings.min_duration}–{data.settings.max_duration}s</p>
              <p className="text-[10px] text-slate-500">آيات كاملة دون قطع</p>
            </div>
          </div>
        </section>

        <section className="card animate-fade-up flex flex-col overflow-hidden">
          <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-4">
            <div className="flex items-center gap-2">
              <CalendarClock size={18} className="text-[#d9b46d]" />
              <h2 className="section-title">موعد النشر القادم</h2>
            </div>
            <Link href="/schedule" className="flex items-center gap-1 text-xs font-medium text-[#d9b46d] hover:text-[#f0d8a7]">
              الجدول <ArrowLeft size={13} />
            </Link>
          </div>
          {data.next_publish ? (
            <div className="flex flex-1 flex-col">
              <div className="flex gap-4 p-5">
                <div className="relative h-36 w-24 shrink-0 overflow-hidden rounded-xl border border-white/10 bg-black/30">
                  {data.next_publish.thumbnail_url ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={mediaUrl(data.next_publish.thumbnail_url)} alt="مصغرة الفيديو" className="h-full w-full object-cover" />
                  ) : (
                    <div className="flex h-full items-center justify-center text-slate-600"><Clapperboard size={24} /></div>
                  )}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <PostBadge status={data.next_publish.status} />
                    {data.next_publish.is_demo ? <Badge tone="violet">تجريبي</Badge> : null}
                  </div>
                  <h3 className="quran mt-2.5 text-xl font-bold text-white">سورة {data.next_publish.surah_name}</h3>
                  <p className="mt-1 flex items-center gap-1.5 text-xs text-slate-400"><Mic2 size={13} /> {data.next_publish.reciter_name}</p>
                  <p className="mt-2 text-xs text-slate-500">الآيات {data.next_publish.ayah_label}</p>
                  <div className="mt-3 flex items-center gap-2 text-sm font-bold text-[#efd8a9]">
                    <Clock3 size={15} />
                    <span dir="ltr">{data.next_publish.scheduled_for_local.replace("T", " · ")}</span>
                  </div>
                  <p className="mt-0.5 text-[10px] text-slate-500">{formatShortDate(data.next_publish.scheduled_for)} · توقيت الرياض</p>
                </div>
              </div>
              <div className="mt-auto flex gap-2 border-t border-white/[0.06] p-4">
                {data.next_publish.status === "awaiting_approval" ? (
                  <Link href="/schedule" className="btn-gold btn-sm flex-1">
                    <CheckCircle2 size={15} /> مراجعة واعتماد المنشور
                  </Link>
                ) : (
                  <Link href="/schedule" className="btn-ghost btn-sm flex-1">
                    <CalendarClock size={15} /> إدارة موعد النشر
                  </Link>
                )}
              </div>
            </div>
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center px-6 py-10 text-center">
              <span className="mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-white/[0.04] text-slate-500"><CalendarClock size={26} /></span>
              <p className="text-sm font-semibold text-slate-200">لا يوجد منشور مجدول حاليًا</p>
              <p className="mt-2 max-w-xs text-xs leading-6 text-slate-500">وثّق حقوق مقطع من المكتبة، ثم اضغط «تجهيز أفضل مقطع الآن» لإضافته إلى الجدول.</p>
              <Link href="/library" className="btn-ghost btn-sm mt-4">الانتقال إلى المكتبة</Link>
            </div>
          )}
        </section>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {cards.map((card, index) => {
          const Icon = card.icon;
          return (
            <Link
              key={card.label}
              href={card.href}
              className="card group animate-fade-up p-4 transition duration-200 hover:-translate-y-0.5 hover:border-[#d9b46d]/25"
              style={{ animationDelay: `${index * 45}ms` }}
            >
              <div className="flex items-center justify-between">
                <span className={`flex h-9 w-9 items-center justify-center rounded-xl bg-white/[0.05] ${card.tone}`}><Icon size={18} /></span>
                <ArrowLeft size={14} className="text-slate-600 transition group-hover:text-[#d9b46d]" />
              </div>
              <p className="mt-3 text-2xl font-extrabold text-white">{card.value}</p>
              <p className="mt-1 text-[12px] font-medium text-slate-300">{card.label}</p>
              <p className="mt-0.5 text-[10px] text-slate-500">{card.hint}</p>
            </Link>
          );
        })}
      </div>

      <div className="grid gap-5 xl:grid-cols-2">
        <section className="card overflow-hidden">
          <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-4">
            <div className="flex items-center gap-2">
              <AlertTriangle size={17} className="text-rose-300" />
              <h2 className="section-title">آخر الأخطاء</h2>
            </div>
            <Link href="/logs" className="text-xs text-slate-400 hover:text-[#d9b46d]">عرض السجل</Link>
          </div>
          {data.latest_errors.length ? (
            <ul className="divide-y divide-white/[0.05]">
              {data.latest_errors.map((item) => (
                <li key={item.id} className="flex gap-3 px-5 py-3.5">
                  <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${item.resolved_at ? "bg-emerald-400" : "bg-rose-400"}`} />
                  <div className="min-w-0">
                    <p className="text-[13px] leading-6 text-slate-200">{item.message}</p>
                    <p className="mt-1 text-[10px] text-slate-500">{formatDate(item.created_at)} · {item.stage}/{item.code} · {item.resolved_at ? "تمت المعالجة" : "غير محلول"}</p>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <div className="flex items-center gap-3 px-5 py-8 text-sm text-slate-400">
              <CheckCircle2 size={18} className="text-emerald-400" /> لا توجد أخطاء مسجلة. كل العمليات سليمة.
            </div>
          )}
        </section>

        <section className="card overflow-hidden">
          <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-4">
            <div className="flex items-center gap-2">
              <CircleDot size={17} className="text-[#d9b46d]" />
              <h2 className="section-title">آخر العمليات</h2>
            </div>
            <Link href="/logs" className="text-xs text-slate-400 hover:text-[#d9b46d]">كل السجلات</Link>
          </div>
          {data.recent_logs.length ? (
            <ul className="divide-y divide-white/[0.05]">
              {data.recent_logs.slice(0, 6).map((item) => (
                <li key={item.id} className="flex items-start gap-3 px-5 py-3">
                  <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${item.level === "error" ? "bg-rose-400" : item.level === "warning" ? "bg-amber-400" : "bg-emerald-400"}`} />
                  <div className="min-w-0 flex-1">
                    <p className="line-clamp-2 text-[13px] leading-6 text-slate-200">{item.message}</p>
                    <p className="mt-0.5 text-[10px] text-slate-500">{formatDate(item.created_at)} · {categoryLabels[item.category] || item.category}</p>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-5 py-8 text-sm text-slate-500">لا توجد عمليات مسجلة بعد.</p>
          )}
        </section>
      </div>

      <section className="card flex flex-wrap items-center justify-between gap-4 p-5">
        <div className="flex items-start gap-3">
          <span className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${data.tiktok.eligible ? "bg-emerald-400/10 text-emerald-300" : "bg-white/[0.04] text-slate-400"}`}>
            {data.tiktok.eligible ? <ShieldCheck size={20} /> : <AlertTriangle size={20} />}
          </span>
          <div>
            <h3 className="text-sm font-bold text-white">حالة النشر على TikTok: {data.settings.publishing_mode === "direct" ? "نشر مباشر" : "تصدير يدوي"}</h3>
            <p className="mt-1 text-xs leading-6 text-slate-400">
              {data.tiktok.eligible
                ? "التطبيق مؤهل والنشر المباشر متاح للمنشورات المعتمدة صراحةً."
                : "النشر المباشر غير مفعّل. يمكنك تصدير الفيديو والوصف للنشر اليدوي بأمان."}
            </p>
            {!data.tiktok.eligible && data.tiktok.reasons.length ? (
              <p className="mt-1 text-[11px] leading-6 text-slate-500">{data.tiktok.reasons.join(" · ")}</p>
            ) : null}
          </div>
        </div>
        <Link href="/settings" className="btn-ghost btn-sm">إعدادات النشر</Link>
      </section>
    </div>
  );
}
