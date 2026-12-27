"use client";

import {
  CalendarDays,
  CalendarRange,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Download,
  Loader2,
  Mic2,
  Pencil,
  RefreshCw,
  Send,
  ShieldAlert,
  Trash2,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Badge, Modal, Notice, PostBadge, formatDate, formatShortDate } from "@/components/ui";
import { api, errorMessage, mediaUrl } from "@/lib/api";

type Post = {
  id: string;
  status: string;
  scheduled_for: string;
  local: string;
  date: string;
  time: string;
  display: string;
  timezone: string;
  caption: string;
  privacy_level: string;
  approval_required: boolean;
  approved_at: string | null;
  publish_attempts: number;
  last_error: string | null;
  video_url: string | null;
  thumbnail_url: string | null;
  export_url: string;
  duration_seconds: number | null;
  quality_score: number | null;
  candidate_id: string | null;
  reciter_name: string | null;
  surah_name: string | null;
  ayah_label: string | null;
  ayah_text: string | null;
  rights_status: string | null;
  rights_documented: boolean;
  is_demo: boolean;
  source_url: string | null;
  published: { status: string; external_publish_id: string | null; external_post_id: string | null; published_at: string | null; fail_reason: string | null } | null;
};
type ScheduleResponse = {
  items: Post[];
  today: string;
  timezone: string;
  publishing_mode: string;
  direct_eligible: boolean;
  direct_reasons: string[];
};

const AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"];
const WEEKDAYS = ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"];

function riyadhToday(): { year: number; month: number; day: number } {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Riyadh", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date());
  const get = (type: string) => Number(parts.find((p) => p.type === type)?.value || 0);
  return { year: get("year"), month: get("month"), day: get("day") };
}

const dotByStatus: Record<string, string> = {
  awaiting_approval: "bg-amber-400",
  approved: "bg-sky-400",
  publishing: "bg-violet-400",
  published: "bg-emerald-400",
  failed: "bg-rose-400",
  skipped: "bg-slate-500",
};

const chipByStatus: Record<string, string> = {
  awaiting_approval: "border-amber-400/25 bg-amber-400/10 text-amber-100",
  approved: "border-sky-400/25 bg-sky-400/10 text-sky-100",
  publishing: "border-violet-400/25 bg-violet-400/10 text-violet-100",
  published: "border-emerald-400/25 bg-emerald-400/10 text-emerald-100",
  failed: "border-rose-400/25 bg-rose-400/10 text-rose-100",
  skipped: "border-white/10 bg-white/[0.04] text-slate-400",
};

function dateKey(year: number, month: number, day: number) {
  return `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

export default function SchedulePage() {
  const [data, setData] = useState<ScheduleResponse | null>(null);
  const [error, setError] = useState("");
  const [view, setView] = useState<"month" | "week">("month");
  const [monthOffset, setMonthOffset] = useState(0);
  const [weekOffset, setWeekOffset] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [confirmChecked, setConfirmChecked] = useState(false);
  const [privacy, setPrivacy] = useState("SELF_ONLY");
  const [editTime, setEditTime] = useState("");
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState<{ kind: "success" | "warning" | "error"; text: string } | null>(null);
  const today = useMemo(riyadhToday, []);

  const load = useCallback(async () => {
    try {
      const result = await api<ScheduleResponse>("schedule");
      setData(result);
      setError("");
    } catch (e) {
      setError(errorMessage(e));
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 25000);
    return () => clearInterval(timer);
  }, [load]);

  const selected = data?.items.find((p) => p.id === selectedId) || null;

  function openPost(post: Post) {
    setSelectedId(post.id);
    setConfirmChecked(false);
    setPrivacy(post.privacy_level || "SELF_ONLY");
    setEditTime(post.local);
    setNotice(null);
  }

  async function act(path: string, method: string, body?: unknown, successText?: string, key = "action") {
    if (!selected) return;
    setBusy(key);
    setNotice(null);
    try {
      await api(path, { method, body: body ? JSON.stringify(body) : undefined });
      if (successText) setNotice({ kind: "success", text: successText });
      await load();
    } catch (e) {
      setNotice({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusy("");
    }
  }

  async function approve() {
    if (!selected) return;
    if (!confirmChecked) {
      setNotice({ kind: "warning", text: "يجب تأكيد الموافقة الصريحة على هذا المنشور أولًا." });
      return;
    }
    const direct = data?.publishing_mode === "direct";
    await act(
      `schedule/${selected.id}/approve`,
      "POST",
      { confirmed: true, privacy_level: privacy },
      direct
        ? "تمت الموافقة. سيُرسل المنشور إلى TikTok في موعده عبر الواجهة الرسمية بعد استيفاء الشروط."
        : "تم اعتماد المنشور. يمكنك الآن تنزيل الملف والوصف للنشر اليدوي.",
      "approve",
    );
    setConfirmChecked(false);
  }

  async function saveTime() {
    if (!selected) return;
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(editTime)) {
      setNotice({ kind: "error", text: "صيغة الموعد غير صالحة." });
      return;
    }
    await act(`schedule/${selected.id}`, "PATCH", { scheduled_for_local: editTime }, "تم تعديل موعد النشر بتوقيت الرياض.", "time");
  }

  async function cancelPost() {
    if (!selected) return;
    await act(`schedule/${selected.id}/cancel`, "POST", undefined, "تم إلغاء المنشور المجدول.", "cancel");
  }

  const calendar = useMemo(() => {
    const base = new Date(Date.UTC(today.year, today.month - 1 + monthOffset, 1));
    const year = base.getUTCFullYear();
    const month = base.getUTCMonth() + 1;
    const firstWeekday = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();
    const daysInMonth = new Date(Date.UTC(year, month, 0)).getUTCDate();
    const cells: { day: number | null; key: string; posts: Post[] }[] = [];
    for (let i = 0; i < firstWeekday; i++) cells.push({ day: null, key: `blank-${i}`, posts: [] });
    for (let d = 1; d <= daysInMonth; d++) {
      const key = dateKey(year, month, d);
      cells.push({ day: d, key, posts: (data?.items || []).filter((p) => p.date === key) });
    }
    return { year, month, cells };
  }, [today, monthOffset, data]);

  const weekDays = useMemo(() => {
    const base = new Date(Date.UTC(today.year, today.month - 1, today.day + weekOffset * 7));
    return Array.from({ length: 7 }, (_, i) => {
      const d = new Date(base.getTime() + i * 86400000);
      const key = d.toISOString().slice(0, 10);
      return {
        key,
        day: d.getUTCDate(),
        month: d.getUTCMonth() + 1,
        weekday: WEEKDAYS[d.getUTCDay()],
        isToday: key === dateKey(today.year, today.month, today.day),
        posts: (data?.items || []).filter((p) => p.date === key),
      };
    });
  }, [today, weekOffset, data]);

  const upcoming = (data?.items || []).filter((p) => ["awaiting_approval", "approved", "publishing", "failed"].includes(p.status));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="mb-1 text-xs font-semibold text-[#d9b46d]">التخطيط</p>
          <h1 className="flex items-center gap-2.5 text-2xl font-extrabold text-white md:text-3xl"><CalendarDays size={25} className="text-[#d9b46d]" /> جدول النشر</h1>
          <p className="mt-2 max-w-3xl text-sm leading-7 text-slate-400">مواعيد النشر بتوقيت السعودية (Asia/Riyadh). لا يُنشر أي محتوى تلقائيًا قبل موافقتك الصريحة على المنشور.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-xl border border-white/[0.08] bg-white/[0.03] p-1">
            <button onClick={() => setView("month")} className={`flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold transition ${view === "month" ? "bg-[#d9b46d]/20 text-[#efd8a9]" : "text-slate-400 hover:text-white"}`}><CalendarRange size={14} /> شهري</button>
            <button onClick={() => setView("week")} className={`flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold transition ${view === "week" ? "bg-[#d9b46d]/20 text-[#efd8a9]" : "text-slate-400 hover:text-white"}`}><CalendarDays size={14} /> أسبوعي</button>
          </div>
          <button onClick={load} className="btn-ghost btn-sm"><RefreshCw size={14} /> تحديث</button>
        </div>
      </div>

      {error ? <Notice kind="error">{error}</Notice> : null}

      {data && data.publishing_mode === "direct" && !data.direct_eligible ? (
        <Notice kind="warning">وضع النشر المباشر محدد في الإعدادات لكن TikTok غير مؤهل حاليًا: {data.direct_reasons.join(" · ")}. لن يُرسل أي منشور؛ استخدم التصدير اليدوي.</Notice>
      ) : null}

      <div className="grid gap-5 xl:grid-cols-[1.65fr_1fr]">
        <section className="card overflow-hidden">
          <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-4">
            <button
              onClick={() => (view === "month" ? setMonthOffset((v) => v - 1) : setWeekOffset((v) => v - 1))}
              className="rounded-lg border border-white/10 p-2 text-slate-400 transition hover:bg-white/[0.06] hover:text-white"
              aria-label="السابق"
            >
              <ChevronRight size={17} />
            </button>
            <div className="text-center">
              <h2 className="text-base font-bold text-white">{view === "month" ? `${AR_MONTHS[calendar.month - 1]} ${calendar.year}` : `أسبوع ${weekDays[0].day} ${AR_MONTHS[weekDays[0].month - 1]} – ${weekDays[6].day} ${AR_MONTHS[weekDays[6].month - 1]}`}</h2>
              <p className="mt-0.5 text-[10px] text-slate-500">Asia/Riyadh · UTC+3</p>
            </div>
            <button
              onClick={() => (view === "month" ? setMonthOffset((v) => v + 1) : setWeekOffset((v) => v + 1))}
              className="rounded-lg border border-white/10 p-2 text-slate-400 transition hover:bg-white/[0.06] hover:text-white"
              aria-label="التالي"
            >
              <ChevronLeft size={17} />
            </button>
          </div>

          {view === "month" ? (
            <div className="p-3 md:p-4">
              <div className="mb-1 grid grid-cols-7 text-center text-[10px] font-semibold text-slate-500">
                {WEEKDAYS.map((d) => <div key={d} className="py-2">{d}</div>)}
              </div>
              <div className="grid grid-cols-7 gap-1.5">
                {calendar.cells.map((cell) => {
                  const isToday = cell.day === today.day && calendar.month === today.month && calendar.year === today.year;
                  return (
                    <div key={cell.key} className={`min-h-[104px] rounded-xl border p-1.5 transition ${cell.day ? (isToday ? "border-[#d9b46d]/45 bg-[#d9b46d]/[0.06]" : "border-white/[0.05] bg-white/[0.018]") : "border-transparent"}`}>
                      {cell.day ? (
                        <>
                          <span className={`inline-flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-bold ${isToday ? "bg-[#d9b46d] text-[#101a16]" : "text-slate-400"}`}>{cell.day}</span>
                          <div className="mt-1 space-y-1">
                            {cell.posts.map((post) => (
                              <button
                                key={post.id}
                                onClick={() => openPost(post)}
                                className={`block w-full truncate rounded-lg border px-1.5 py-1 text-right text-[9px] font-medium leading-4 transition hover:brightness-125 ${chipByStatus[post.status] || chipByStatus.skipped}`}
                                title={`${post.time} · ${post.reciter_name} · سورة ${post.surah_name}`}
                              >
                                <span dir="ltr">{post.time}</span> · {post.surah_name}
                              </button>
                            ))}
                          </div>
                        </>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </div>
          ) : (
            <div className="grid gap-2 p-3 sm:grid-cols-2 lg:grid-cols-4 md:p-4">
              {weekDays.map((day) => (
                <div key={day.key} className={`min-h-[170px] rounded-xl border p-3 ${day.isToday ? "border-[#d9b46d]/45 bg-[#d9b46d]/[0.06]" : "border-white/[0.06] bg-white/[0.018]"}`}>
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-200">{day.weekday}</span>
                    <span className={`flex h-6 min-w-6 items-center justify-center rounded-full px-1.5 text-[11px] font-bold ${day.isToday ? "bg-[#d9b46d] text-[#101a16]" : "text-slate-500"}`}>{day.day}</span>
                  </div>
                  {day.posts.length ? (
                    <div className="space-y-1.5">
                      {day.posts.map((post) => (
                        <button key={post.id} onClick={() => openPost(post)} className={`block w-full rounded-lg border p-2 text-right transition hover:brightness-125 ${chipByStatus[post.status] || chipByStatus.skipped}`}>
                          <span className="block text-[10px] font-bold" dir="ltr">{post.time}</span>
                          <span className="mt-1 block truncate text-[11px]">سورة {post.surah_name}</span>
                          <span className="mt-0.5 block truncate text-[9px] opacity-70">{post.reciter_name}</span>
                        </button>
                      ))}
                    </div>
                  ) : (
                    <p className="pt-5 text-center text-[10px] text-slate-600">لا منشورات</p>
                  )}
                </div>
              ))}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-white/[0.06] px-5 py-3 text-[10px] text-slate-500">
            {Object.entries({ "بانتظار الموافقة": "bg-amber-400", "معتمد": "bg-sky-400", "جارٍ النشر": "bg-violet-400", "منشور": "bg-emerald-400", "فشل": "bg-rose-400", "متخطى": "bg-slate-500" }).map(([label, color]) => (
              <span key={label} className="flex items-center gap-1.5"><span className={`h-2 w-2 rounded-full ${color}`} /> {label}</span>
            ))}
          </div>
        </section>

        <section className="card overflow-hidden">
          <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-4">
            <h2 className="section-title">قائمة المنشورات</h2>
            <Badge tone="gold">{upcoming.length} قيد المتابعة</Badge>
          </div>
          {upcoming.length ? (
            <ul className="max-h-[640px] divide-y divide-white/[0.05] overflow-y-auto">
              {upcoming.map((post) => (
                <li key={post.id}>
                  <button onClick={() => openPost(post)} className="flex w-full items-start gap-3 px-5 py-4 text-right transition hover:bg-white/[0.03]">
                    <span className="relative h-16 w-12 shrink-0 overflow-hidden rounded-lg border border-white/10 bg-black/30">
                      {post.thumbnail_url ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img src={mediaUrl(post.thumbnail_url)} alt="" className="h-full w-full object-cover" />
                      ) : null}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-1.5">
                        <PostBadge status={post.status} />
                        {post.is_demo ? <Badge tone="violet">تجريبي</Badge> : null}
                      </span>
                      <span className="quran mt-1.5 block truncate text-lg font-bold text-white">سورة {post.surah_name}</span>
                      <span className="mt-0.5 flex items-center gap-1.5 text-[11px] text-slate-400"><Mic2 size={12} /> {post.reciter_name}</span>
                      <span className="mt-1.5 flex items-center gap-1.5 text-[11px] font-semibold text-[#e6c88d]"><Clock3 size={12} /><span dir="ltr">{post.local.replace("T", " · ")}</span></span>
                      {post.last_error ? <span className="mt-1 block line-clamp-1 text-[10px] text-rose-300">{post.last_error}</span> : null}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <div className="px-5 py-10 text-center">
              <CalendarDays size={28} className="mx-auto mb-3 text-slate-600" />
              <p className="text-sm text-slate-400">لا توجد منشورات قيد المتابعة.</p>
              <p className="mt-1 text-[11px] leading-6 text-slate-600">المنشورات المنشورة تظهر في التقويم.</p>
            </div>
          )}
        </section>
      </div>

      <Modal open={!!selected} title="تفاصيل المنشور المجدول" onClose={() => !busy && setSelectedId(null)} wide>
        {selected ? (
          <div className="space-y-5">
            {notice ? <Notice kind={notice.kind}>{notice.text}</Notice> : null}
            <div className="flex flex-col gap-5 sm:flex-row">
              <div className="mx-auto w-40 shrink-0 sm:mx-0">
                <div className="overflow-hidden rounded-2xl border border-white/10 bg-black">
                  {selected.video_url ? (
                    // eslint-disable-next-line jsx-a11y/media-has-caption
                    <video key={selected.id} src={mediaUrl(selected.video_url)} poster={mediaUrl(selected.thumbnail_url)} controls playsInline className="aspect-[9/16] w-full" />
                  ) : selected.thumbnail_url ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={mediaUrl(selected.thumbnail_url)} alt="" className="aspect-[9/16] w-full object-cover" />
                  ) : (
                    <div className="flex aspect-[9/16] items-center justify-center text-xs text-slate-600">لا معاينة</div>
                  )}
                </div>
              </div>
              <div className="min-w-0 flex-1 space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <PostBadge status={selected.status} />
                  {selected.is_demo ? <Badge tone="violet">بيانات تجريبية — لا تُنشر على TikTok</Badge> : null}
                  {!selected.rights_documented ? <Badge tone="red">الحقوق غير موثقة</Badge> : <Badge tone="green">الحقوق موثقة</Badge>}
                </div>
                <h3 className="quran text-2xl font-bold text-white">سورة {selected.surah_name} <span className="text-base font-normal text-slate-500">· الآيات {selected.ayah_label}</span></h3>
                <p className="flex items-center gap-1.5 text-sm text-slate-300"><Mic2 size={14} className="text-[#d9b46d]" /> {selected.reciter_name}</p>
                {selected.ayah_text ? <p className="quran line-clamp-3 text-xl leading-[2.1] text-slate-200">{selected.ayah_text}</p> : null}
                <div className="grid grid-cols-2 gap-2 text-[11px]">
                  <div className="card-soft p-2.5"><span className="block text-slate-500">الموعد (الرياض)</span><b className="mt-1 block text-slate-100" dir="ltr">{selected.local.replace("T", " ")}</b></div>
                  <div className="card-soft p-2.5"><span className="block text-slate-500">المدة</span><b className="mt-1 block text-slate-100" dir="ltr">{selected.duration_seconds ? `${selected.duration_seconds.toFixed(1)} ث` : "—"}</b></div>
                  <div className="card-soft p-2.5"><span className="block text-slate-500">الخصوصية</span><b className="mt-1 block text-slate-100" dir="ltr">{selected.privacy_level}</b></div>
                  <div className="card-soft p-2.5"><span className="block text-slate-500">جودة الفيديو</span><b className="mt-1 block text-slate-100" dir="ltr">{selected.quality_score ? `${Math.round(selected.quality_score)}/100` : "—"}</b></div>
                </div>
                {selected.published ? (
                  <div className="rounded-xl border border-emerald-400/20 bg-emerald-400/[0.06] p-3 text-[11px] leading-6 text-emerald-100">
                    <b>تأكيد TikTok:</b> {selected.published.status === "published" ? "تم النشر" : selected.published.status}
                    {selected.published.external_post_id ? <> · معرّف المنشور: <span dir="ltr">{selected.published.external_post_id}</span></> : null}
                    {selected.published.published_at ? <> · {formatDate(selected.published.published_at)}</> : null}
                    {selected.published.fail_reason ? <> · سبب الفشل: {selected.published.fail_reason}</> : null}
                  </div>
                ) : null}
                {selected.last_error ? <Notice kind="error">{selected.last_error}</Notice> : null}
              </div>
            </div>

            <div>
              <p className="mb-1.5 text-xs font-semibold text-slate-300">الوصف الذي سيُنشر</p>
              <pre className="whitespace-pre-wrap rounded-xl border border-white/[0.07] bg-black/25 p-4 font-sans text-sm leading-8 text-slate-200">{selected.caption}</pre>
            </div>

            {["awaiting_approval", "approved"].includes(selected.status) ? (
              <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-4">
                <p className="mb-2 flex items-center gap-2 text-xs font-bold text-slate-200"><Pencil size={14} className="text-[#d9b46d]" /> تعديل موعد النشر (بتوقيت الرياض)</p>
                <div className="flex flex-wrap gap-2">
                  <input type="datetime-local" value={editTime} onChange={(e) => setEditTime(e.target.value)} className="input flex-1" dir="ltr" />
                  <button onClick={saveTime} disabled={busy === "time"} className="btn-ghost">
                    {busy === "time" ? <Loader2 size={15} className="animate-spin" /> : <Clock3 size={15} />} حفظ الموعد
                  </button>
                </div>
                {selected.status === "approved" ? <p className="mt-2 text-[10px] leading-5 text-slate-500">المنشور معتمد حاليًا. سيبقى اعتماده ساريًا عند تغيير الموعد.</p> : null}
              </div>
            ) : null}

            {selected.status === "awaiting_approval" ? (
              <div className="rounded-xl border border-[#d9b46d]/25 bg-[#d9b46d]/[0.06] p-4">
                <p className="mb-2 flex items-center gap-2 text-sm font-bold text-[#efd8a9]"><ShieldAlert size={16} /> الموافقة الصريحة على المنشور</p>
                <p className="mb-3 text-[11px] leading-6 text-slate-400">
                  {data?.publishing_mode === "direct"
                    ? "بعد الاعتماد سيحاول العامل الدائم إرسال هذا الفيديو إلى TikTok في موعده عبر Content Posting API الرسمي. لن يُسجّل النشر إلا بعد استلام حالة PUBLISH_COMPLETE من TikTok."
                    : "وضع النشر الحالي يدوي. الاعتماد يحفظ موافقتك على المحتوى والوصف، ثم تنزيل حزمة ZIP (الفيديو + الوصف) لرفعها بنفسك على TikTok."}
                </p>
                {data?.publishing_mode === "direct" ? (
                  <div className="mb-3">
                    <label className="label" htmlFor="privacy">مستوى الخصوصية المطلوب</label>
                    <select id="privacy" value={privacy} onChange={(e) => setPrivacy(e.target.value)} className="input" dir="ltr">
                      <option value="SELF_ONLY">SELF_ONLY — أنا فقط</option>
                      <option value="MUTUAL_FOLLOW_FRIENDS">MUTUAL_FOLLOW_FRIENDS — الأصدقاء المتبادلون</option>
                      <option value="FOLLOWER_OF_CREATOR">FOLLOWER_OF_CREATOR — متابعو الحساب</option>
                      <option value="PUBLIC_TO_EVERYONE">PUBLIC_TO_EVERYONE — عام</option>
                    </select>
                    <p className="mt-1 text-[10px] text-slate-500">سيتحقق النظام من أن هذا الخيار متاح لحسابك عبر Query Creator Info قبل النشر.</p>
                  </div>
                ) : null}
                {data?.publishing_mode === "direct" && selected.is_demo ? (
                  <Notice kind="warning">المحتوى التجريبي محجوب من النشر المباشر. استخدم التصدير اليدوي للاختبار.</Notice>
                ) : (
                  <>
                    <label className="flex cursor-pointer items-start gap-2.5 rounded-lg bg-black/20 p-3 text-xs leading-6 text-slate-300">
                      <input type="checkbox" checked={confirmChecked} onChange={(e) => setConfirmChecked(e.target.checked)} className="mt-1 h-4 w-4 accent-[#d9b46d]" />
                      <span>أؤكد أن حقوق استخدام هذا التسجيل موثقة، وأنني راجعت الفيديو والوصف، وأوافق صراحةً على نشر هذا المنشور.</span>
                    </label>
                    <button onClick={approve} disabled={!confirmChecked || busy === "approve" || (data?.publishing_mode === "direct" && !data.direct_eligible)} className="btn-gold mt-3 w-full">
                      {busy === "approve" ? <Loader2 size={16} className="animate-spin" /> : <CheckCircle2 size={16} />}
                      {data?.publishing_mode === "direct" ? "اعتماد المنشور للنشر الرسمي" : "اعتماد المنشور للتصدير اليدوي"}
                    </button>
                    {data?.publishing_mode === "direct" && !data.direct_eligible ? <p className="mt-2 text-[10px] leading-5 text-amber-300/80">النشر المباشر غير متاح: {data.direct_reasons.join(" · ")}</p> : null}
                  </>
                )}
              </div>
            ) : null}

            <div className="flex flex-wrap gap-2 border-t border-white/[0.06] pt-4">
              {selected.video_url ? (
                <a href={`/api/backend/schedule/${selected.id}/export`} className="btn-ghost"><Download size={15} /> تصدير ZIP (فيديو + وصف)</a>
              ) : null}
              {["awaiting_approval", "approved"].includes(selected.status) ? (
                <button onClick={cancelPost} disabled={busy === "cancel"} className="btn-danger mr-auto">
                  {busy === "cancel" ? <Loader2 size={15} className="animate-spin" /> : <Trash2 size={15} />} إلغاء المنشور
                </button>
              ) : null}
            </div>

            {selected.status === "published" ? (
              <div className="flex items-center gap-2 text-xs text-emerald-300"><Check size={15} /> تم تأكيد النشر من TikTok.</div>
            ) : selected.status === "failed" ? (
              <div className="flex items-center gap-2 text-xs text-rose-300"><XCircle size={15} /> لم يكتمل النشر. راجع الخطأ، ويمكنك إعادة الجدولة أو التصدير اليدوي.</div>
            ) : null}
            <p className="flex items-center gap-1.5 text-[10px] text-slate-600"><Send size={11} /> النشر الرسمي فقط عبر TikTok API · دون Playwright أو Selenium أو جلسات دخول.</p>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
