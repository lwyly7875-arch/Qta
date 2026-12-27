"use client";

import {
  AlertTriangle,
  BookOpenText,
  CheckCircle2,
  Clapperboard,
  Download,
  ExternalLink,
  FileCheck2,
  Film,
  Globe2,
  Loader2,
  Mic2,
  Play,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Badge, Modal, Notice, RightsBadge, VideoStatusBadge, formatDate, formatBytes } from "@/components/ui";
import { api, errorMessage, mediaUrl } from "@/lib/api";

type Permission = {
  status: string;
  rights_holder_name: string;
  obtained_at: string | null;
  license_type: string;
  evidence_url: string;
  notes: string;
};
type Processed = {
  id: string;
  status: string;
  video_url: string | null;
  thumbnail_url: string | null;
  file_size_bytes: number | null;
  duration_seconds: number | null;
  width: number | null;
  height: number | null;
  video_codec: string | null;
  audio_codec: string | null;
  quality_score: number | null;
  error_message: string | null;
  attempt_count: number;
};
type Video = {
  id: string;
  reciter_name: string;
  provider: string;
  source_url: string;
  source_account_name: string | null;
  source_account_handle: string | null;
  source_account_verified: boolean;
  surah_number: number;
  surah_name: string;
  ayah_from: number;
  ayah_to: number;
  ayah_label: string;
  ayah_text: string;
  text_edition: string;
  duration_seconds: number;
  audio_quality_score: number;
  video_quality_score: number | null;
  source_quality_note: string;
  rights_status: string;
  rights_documented: boolean;
  status: string;
  rejection_reason: string | null;
  is_demo: boolean;
  ai_score: number | null;
  ai_summary: string | null;
  permission: Permission | null;
  processed: Processed | null;
  scheduled_post: { id: string; status: string; scheduled_for?: string; scheduled_for_local?: string } | null;
  discovered_at: string;
};
type LibraryResponse = {
  items: Video[];
  total: number;
  rights_counts: Record<string, number>;
  status_counts: Record<string, number>;
};
type Reciter = { id: string; name_ar: string; is_active: boolean; discovery_supported: boolean; source_label: string };
type Surah = { number: number; name: string; ayah_count: number };

const rightsTabs: { key: string; label: string }[] = [
  { key: "", label: "الكل" },
  { key: "allowed", label: "مسموح" },
  { key: "needs_permission", label: "يحتاج إذنًا" },
  { key: "unknown", label: "غير معروف" },
  { key: "not_allowed", label: "غير مسموح" },
];

const emptyRights: Permission = { status: "needs_permission", rights_holder_name: "", obtained_at: "", license_type: "", evidence_url: "", notes: "" };

export default function LibraryPage() {
  const [data, setData] = useState<LibraryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [rights, setRights] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(60);
  const [selected, setSelected] = useState<Video | null>(null);
  const [rightsTarget, setRightsTarget] = useState<Video | null>(null);
  const [rightsForm, setRightsForm] = useState<Permission>(emptyRights);
  const [rightsError, setRightsError] = useState("");
  const [rightsBusy, setRightsBusy] = useState(false);
  const [videoTarget, setVideoTarget] = useState<Video | null>(null);
  const [preparingId, setPreparingId] = useState("");
  const [notice, setNotice] = useState<{ kind: "success" | "warning" | "error"; text: string } | null>(null);

  const [discoverOpen, setDiscoverOpen] = useState(false);
  const [surahs, setSurahs] = useState<Surah[]>([]);
  const [reciters, setReciters] = useState<Reciter[]>([]);
  const [chosenSurahs, setChosenSurahs] = useState<number[]>([1, 55, 67, 93, 99]);
  const [chosenReciters, setChosenReciters] = useState<string[]>([]);
  const [surahToAdd, setSurahToAdd] = useState("55");
  const [discoverBusy, setDiscoverBusy] = useState(false);
  const [discoverResult, setDiscoverResult] = useState<{
    created: number;
    duplicates: number;
    searched: number;
    unavailable: { reciter: string; surah?: number; reason: string }[];
    failed: { reciter: string; surah?: number; reason: string }[];
  } | null>(null);
  const [discoverError, setDiscoverError] = useState("");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const r = params.get("rights");
    if (r) setRights(r);
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (rights) params.set("rights", rights);
      if (statusFilter) params.set("status", statusFilter);
      if (query.trim()) params.set("q", query.trim());
      params.set("limit", String(limit));
      const result = await api<LibraryResponse>(`library?${params.toString()}`);
      setData(result);
      setError("");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [rights, statusFilter, query, limit]);

  useEffect(() => {
    const timer = setTimeout(load, 250);
    return () => clearTimeout(timer);
  }, [load]);

  async function openDiscovery() {
    setDiscoverOpen(true);
    setDiscoverResult(null);
    setDiscoverError("");
    if (!surahs.length) {
      try {
        const [s, r] = await Promise.all([api<{ items: Surah[] }>("quran/surahs"), api<{ items: Reciter[] }>("reciters")]);
        setSurahs(s.items);
        setReciters(r.items);
      } catch (e) {
        setDiscoverError(errorMessage(e));
      }
    }
  }

  async function runDiscovery() {
    if (!chosenSurahs.length) {
      setDiscoverError("اختر سورة واحدة على الأقل.");
      return;
    }
    setDiscoverBusy(true);
    setDiscoverError("");
    setDiscoverResult(null);
    try {
      const result = await api<NonNullable<typeof discoverResult>>("discovery/run", {
        method: "POST",
        body: JSON.stringify({
          surah_numbers: chosenSurahs,
          reciter_ids: chosenReciters.length ? chosenReciters : null,
          trigger: "manual_panel",
        }),
      });
      setDiscoverResult(result);
      await load();
    } catch (e) {
      setDiscoverError(errorMessage(e));
    } finally {
      setDiscoverBusy(false);
    }
  }

  function openRights(video: Video) {
    setRightsTarget(video);
    setRightsError("");
    setRightsForm(video.permission ? { ...video.permission, obtained_at: video.permission.obtained_at || "" } : { ...emptyRights });
  }

  async function saveRights() {
    if (!rightsTarget) return;
    setRightsBusy(true);
    setRightsError("");
    try {
      const payload = { ...rightsForm, obtained_at: rightsForm.obtained_at || null };
      await api(`library/${rightsTarget.id}/rights`, { method: "PATCH", body: JSON.stringify(payload) });
      setRightsTarget(null);
      setNotice({ kind: "success", text: `تم حفظ حالة الحقوق للمقطع «${rightsTarget.surah_name}» بصوت ${rightsTarget.reciter_name}.` });
      await load();
    } catch (e) {
      setRightsError(errorMessage(e));
    } finally {
      setRightsBusy(false);
    }
  }

  async function prepareVideo(video: Video) {
    setPreparingId(video.id);
    setNotice(null);
    try {
      const result = await api<{ status: string; message?: string; scheduled_for_local?: string; reason?: string }>(`library/${video.id}/prepare`, { method: "POST" });
      if (result.status === "scheduled") {
        setNotice({ kind: "success", text: `تم تجهيز الفيديو وإضافته إلى جدول النشر بتاريخ ${result.scheduled_for_local}. بانتظار الموافقة الصريحة.` });
      } else {
        setNotice({ kind: result.status === "failed" ? "error" : "warning", text: result.message || result.reason || "لم يكتمل تجهيز الفيديو." });
      }
      await load();
    } catch (e) {
      setNotice({ kind: "error", text: errorMessage(e) });
    } finally {
      setPreparingId("");
    }
  }

  const statuses = useMemo(
    () => [
      { key: "", label: "كل حالات التجهيز" },
      { key: "discovered", label: "مكتشف" },
      { key: "eligible", label: "مؤهل" },
      { key: "processing", label: "قيد المعالجة" },
      { key: "processed", label: "جاهز" },
      { key: "failed", label: "فشل" },
      { key: "rejected", label: "مستبعد" },
    ],
    [],
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="mb-1 text-xs font-semibold text-[#d9b46d]">المحتوى</p>
          <h1 className="flex items-center gap-2.5 text-2xl font-extrabold text-white md:text-3xl"><LibraryIcon /> مكتبة المقاطع</h1>
          <p className="mt-2 max-w-3xl text-sm leading-7 text-slate-400">اكتشف التلاوات من المصادر الرسمية، ووثّق حقوق كل تسجيل، ثم جهّز الفيديو للنشر. لا يُدرج أي مقطع في الجدول دون حقوق موثقة.</p>
        </div>
        <div className="flex gap-2">
          <button onClick={load} className="btn-ghost btn-sm"><RefreshCw size={14} /> تحديث</button>
          <button onClick={openDiscovery} className="btn-gold"><Search size={16} /> بحث واكتشاف جديد</button>
        </div>
      </div>

      {notice ? <Notice kind={notice.kind}>{notice.text}</Notice> : null}
      {error ? <Notice kind="error">{error}</Notice> : null}

      <div className="card p-4">
        <div className="flex flex-wrap items-center gap-2">
          {rightsTabs.map((tab) => {
            const count = tab.key ? data?.rights_counts[tab.key] || 0 : data ? Object.values(data.rights_counts).reduce((a, b) => a + b, 0) : 0;
            const active = rights === tab.key;
            return (
              <button
                key={tab.key || "all"}
                onClick={() => { setRights(tab.key); setLimit(60); }}
                className={`rounded-xl border px-3.5 py-2 text-xs font-semibold transition ${active ? "border-[#d9b46d]/40 bg-[#d9b46d]/15 text-[#efd8a9]" : "border-white/[0.07] bg-white/[0.02] text-slate-400 hover:text-slate-200"}`}
              >
                {tab.label} <span className="mr-1 opacity-60">({count})</span>
              </button>
            );
          })}
        </div>
        <div className="mt-3 flex flex-wrap gap-2.5">
          <div className="relative min-w-[220px] flex-1">
            <Search size={15} className="absolute right-3.5 top-1/2 -translate-y-1/2 text-slate-500" />
            <input value={query} onChange={(e) => { setQuery(e.target.value); setLimit(60); }} className="input pr-9" placeholder="ابحث باسم القارئ أو السورة..." />
          </div>
          <select value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setLimit(60); }} className="input w-auto min-w-[170px]">
            {statuses.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}
          </select>
        </div>
      </div>

      {loading && !data ? (
        <div className="flex min-h-[35vh] items-center justify-center gap-2 text-slate-400"><Loader2 className="animate-spin text-[#d9b46d]" size={20} /> جارٍ تحميل المكتبة...</div>
      ) : data && data.items.length === 0 ? (
        <div className="card flex flex-col items-center px-6 py-14 text-center">
          <span className="mb-4 flex h-16 w-16 items-center justify-center rounded-2xl border border-[#d9b46d]/20 bg-[#d9b46d]/[0.07] text-[#d9b46d]"><Search size={28} /></span>
          <h3 className="text-base font-bold text-white">لا توجد مقاطع مطابقة</h3>
          <p className="mt-2 max-w-md text-sm leading-7 text-slate-400">ابدأ بحثًا جديدًا لاكتشاف تلاوات من AlQuran Cloud وEveryAyah. ستُضاف المقاطع بحالة «يحتاج إلى إذن» حتى توثّق حقوقها.</p>
          <button onClick={openDiscovery} className="btn-gold mt-5"><Sparkles size={16} /> بدء الاكتشاف</button>
        </div>
      ) : (
        <>
          <div className="grid gap-4 xl:grid-cols-2">
            {data?.items.map((video) => (
              <article key={video.id} className="card animate-fade-up overflow-hidden">
                <div className="flex flex-col sm:flex-row">
                  <div className="relative flex h-52 w-full shrink-0 items-center justify-center overflow-hidden bg-gradient-to-br from-[#0f2c26] to-[#071311] sm:h-auto sm:w-36">
                    {video.processed?.thumbnail_url ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={mediaUrl(video.processed.thumbnail_url)} alt={`سورة ${video.surah_name}`} className="h-full w-full object-cover" />
                    ) : (
                      <div className="flex flex-col items-center gap-2 text-[#d9b46d]/50">
                        <BookOpenText size={34} />
                        <span className="quran text-lg text-slate-400">سورة {video.surah_name}</span>
                      </div>
                    )}
                    <span className="absolute bottom-2 right-2 rounded-lg bg-black/70 px-2 py-1 text-[10px] font-semibold text-white" dir="ltr">{Number(video.duration_seconds).toFixed(1)}s</span>
                    {video.processed?.video_url ? (
                      <button onClick={() => setVideoTarget(video)} className="absolute inset-0 flex items-center justify-center bg-black/30 opacity-0 transition hover:opacity-100" aria-label="تشغيل الفيديو">
                        <span className="flex h-12 w-12 items-center justify-center rounded-full bg-[#d9b46d] text-[#0b1b18] shadow-xl"><Play size={22} fill="currentColor" /></span>
                      </button>
                    ) : null}
                  </div>

                  <div className="min-w-0 flex-1 p-4">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <RightsBadge status={video.rights_status} />
                      <VideoStatusBadge status={video.status} />
                      {video.is_demo ? <Badge tone="violet">تجريبي</Badge> : null}
                      {video.processed ? <Badge tone={video.processed.status === "ready" ? "green" : video.processed.status === "failed" ? "red" : "violet"}>{video.processed.status === "ready" ? "الفيديو جاهز" : video.processed.status === "failed" ? "فشل التجهيز" : "قيد المعالجة"}</Badge> : null}
                    </div>
                    <h2 className="quran mt-2 text-2xl font-bold leading-relaxed text-white">سورة {video.surah_name} <span className="text-base font-normal text-slate-500">· الآيات {video.ayah_label}</span></h2>
                    <p className="mt-1 flex items-center gap-1.5 text-xs text-slate-300"><Mic2 size={13} className="text-[#d9b46d]" /> {video.reciter_name}</p>

                    <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-[11px] text-slate-500">
                      <span className="flex items-center gap-1"><Globe2 size={12} /> {video.source_account_name || video.provider}</span>
                      <span>مدة المصدر: {Number(video.duration_seconds).toFixed(1)} ث</span>
                      <span>جودة الصوت: {Math.round(video.audio_quality_score)}/100</span>
                      {video.ai_score !== null ? <span>تقييم الوكيل: {Math.round(video.ai_score)}/100</span> : null}
                    </div>
                    <p className="quran mt-3 line-clamp-2 text-lg leading-[2.1] text-slate-300">{video.ayah_text}</p>
                    {video.processed?.status === "failed" && video.processed.error_message ? (
                      <p className="mt-2 rounded-lg border border-rose-400/20 bg-rose-400/[0.07] px-3 py-2 text-[11px] leading-5 text-rose-200">آخر خطأ في المعالجة: {video.processed.error_message}</p>
                    ) : null}

                    <div className="mt-4 flex flex-wrap items-center gap-2">
                      <button onClick={() => openRights(video)} className="btn-ghost btn-sm" disabled={!!video.scheduled_post}>
                        {video.rights_status === "allowed" ? <FileCheck2 size={14} /> : <ShieldAlert size={14} />}
                        {video.permission ? "تعديل الحقوق" : "توثيق الحقوق"}
                      </button>
                      {video.rights_status === "allowed" && ["discovered", "eligible"].includes(video.status) ? (
                        <button onClick={() => prepareVideo(video)} disabled={preparingId === video.id} className="btn-emerald btn-sm">
                          {preparingId === video.id ? <Loader2 size={14} className="animate-spin" /> : <Clapperboard size={14} />}
                          {preparingId === video.id ? "جارٍ تجهيز الفيديو..." : "تجهيز للنشر"}
                        </button>
                      ) : null}
                      {video.processed?.video_url ? (
                        <button onClick={() => setVideoTarget(video)} className="btn-ghost btn-sm"><Play size={14} /> مشاهدة</button>
                      ) : null}
                      <button onClick={() => setSelected(video)} className="btn-ghost btn-sm"><BookOpenText size={14} /> التفاصيل</button>
                      <a href={video.source_url} target="_blank" rel="noreferrer" className="mr-auto inline-flex items-center gap-1 rounded-lg p-2 text-[11px] text-slate-500 transition hover:text-[#d9b46d]" title="فتح رابط المصدر الأصلي">
                        <ExternalLink size={13} /> المصدر
                      </a>
                    </div>
                    {video.scheduled_post ? (
                      <p className="mt-2 text-[11px] text-[#d9b46d]">مجدول: {video.scheduled_post.scheduled_for_local ? video.scheduled_post.scheduled_for_local.replace("T", " · ") : formatDate(video.scheduled_post.scheduled_for)} بتوقيت الرياض · بانتظار الاعتماد من صفحة الجدول</p>
                    ) : null}
                  </div>
                </div>
              </article>
            ))}
          </div>
          {data && data.items.length < data.total ? (
            <div className="flex justify-center">
              <button onClick={() => setLimit((v) => v + 60)} className="btn-ghost">عرض المزيد ({data.total - data.items.length} متبقي)</button>
            </div>
          ) : null}
        </>
      )}

      {/* Discovery modal */}
      <Modal open={discoverOpen} title="البحث واكتشاف التلاوات" onClose={() => !discoverBusy && setDiscoverOpen(false)} wide>
        <div className="space-y-5">
          <Notice kind="info">
            البحث يستخدم واجهة AlQuran Cloud وملفات EveryAyah العامة فقط. لا يوجد بحث عام في TikTok ولا كشط. كل مقطع جديد يُسجّل بحالة «يحتاج إلى إذن» حتى توثّق الحقوق.
          </Notice>

          <div>
            <label className="label">السور المطلوبة (حتى 5 سور في البحث اليدوي)</label>
            <div className="mb-2 flex flex-wrap gap-2">
              {chosenSurahs.map((n) => {
                const surah = surahs.find((s) => s.number === n);
                return (
                  <span key={n} className="inline-flex items-center gap-1.5 rounded-lg border border-[#d9b46d]/25 bg-[#d9b46d]/10 px-2.5 py-1.5 text-xs text-[#efd8a9]">
                    {n}. {surah?.name || n}
                    <button onClick={() => setChosenSurahs((list) => list.filter((x) => x !== n))} disabled={discoverBusy} aria-label="إزالة السورة"><X size={12} /></button>
                  </span>
                );
              })}
              {!chosenSurahs.length ? <span className="text-xs text-slate-500">لم تختر سورًا بعد.</span> : null}
            </div>
            <div className="flex gap-2">
              <select value={surahToAdd} onChange={(e) => setSurahToAdd(e.target.value)} className="input flex-1" disabled={discoverBusy}>
                {surahs.map((s) => <option key={s.number} value={s.number}>{s.number}. سورة {s.name} ({s.ayah_count} آية)</option>)}
              </select>
              <button
                type="button"
                onClick={() => {
                  const n = Number(surahToAdd);
                  if (n && !chosenSurahs.includes(n)) setChosenSurahs((list) => [...list, n].slice(0, 5));
                }}
                disabled={discoverBusy || chosenSurahs.length >= 5 || chosenSurahs.includes(Number(surahToAdd))}
                className="btn-ghost"
              >
                <Plus size={15} /> إضافة
              </button>
            </div>
            <p className="mt-1.5 text-[10px] leading-5 text-slate-500">يُفضّل السور ذات الآيات المتوسطة أو الطويلة (مثل الرحمن، الملك، الفاتحة) لأن المدة المطلوبة 15–30 ثانية من آيات كاملة.</p>
          </div>

          <div>
            <label className="label">القراء (اترك الكل فارغًا لاختبار جميع القراء المفعّلين)</label>
            <div className="grid max-h-48 gap-2 overflow-y-auto rounded-xl border border-white/[0.07] bg-black/20 p-3 sm:grid-cols-2">
              {reciters.filter((r) => r.is_active).map((r) => (
                <label key={r.id} className={`flex items-start gap-2 rounded-lg p-2 text-xs ${r.discovery_supported ? "cursor-pointer hover:bg-white/[0.04]" : "opacity-60"}`}>
                  <input
                    type="checkbox"
                    className="mt-1 accent-[#d9b46d]"
                    disabled={!r.discovery_supported || discoverBusy}
                    checked={chosenReciters.includes(r.id)}
                    onChange={(e) => setChosenReciters((list) => (e.target.checked ? [...list, r.id] : list.filter((x) => x !== r.id)))}
                  />
                  <span>
                    <span className="block font-semibold text-slate-200">{r.name_ar}</span>
                    <span className="mt-0.5 block text-[10px] leading-4 text-slate-500">{r.source_label}</span>
                  </span>
                </label>
              ))}
            </div>
            <p className="mt-1.5 text-[10px] leading-5 text-amber-300/80">القراء غير المرتبطين بمصدر رسمي (مثل بندر بليلة وإدريس أبكر حاليًا) يظهرون كغير متاحين في البحث بدلًا من اختلاق نتائج. يمكنك ربط مصدر لهم من صفحة القراء.</p>
          </div>

          {discoverError ? <Notice kind="error">{discoverError}</Notice> : null}
          {discoverResult ? (
            <div className="space-y-3">
              <Notice kind={discoverResult.failed.length ? "warning" : "success"}>
                اكتمل البحث: <b>{discoverResult.created}</b> مقطع جديد، <b>{discoverResult.duplicates}</b> مكرر مستبعد، <b>{discoverResult.failed.length}</b> فشل، <b>{discoverResult.unavailable.length}</b> مصدر غير متاح.
              </Notice>
              {discoverResult.unavailable.length ? (
                <div className="rounded-xl border border-amber-400/20 bg-amber-400/[0.05] p-3">
                  <p className="mb-1.5 text-xs font-semibold text-amber-200">مصادر غير متاحة (لم تُختلق نتائج)</p>
                  <ul className="space-y-1 text-[11px] leading-5 text-slate-400">
                    {discoverResult.unavailable.slice(0, 8).map((u, i) => <li key={i}>• {u.reciter}: {u.reason}</li>)}
                  </ul>
                </div>
              ) : null}
              {discoverResult.failed.length ? (
                <div className="rounded-xl border border-rose-400/20 bg-rose-400/[0.05] p-3">
                  <p className="mb-1.5 text-xs font-semibold text-rose-200">عمليات فشلت</p>
                  <ul className="space-y-1 text-[11px] leading-5 text-slate-400">
                    {discoverResult.failed.slice(0, 6).map((u, i) => <li key={i}>• {u.reciter} {u.surah ? `- سورة ${u.surah}` : ""}: {u.reason}</li>)}
                  </ul>
                </div>
              ) : null}
            </div>
          ) : null}

          <div className="flex justify-end gap-2">
            <button onClick={() => setDiscoverOpen(false)} disabled={discoverBusy} className="btn-ghost">إغلاق</button>
            <button onClick={runDiscovery} disabled={discoverBusy || !chosenSurahs.length} className="btn-gold">
              {discoverBusy ? <Loader2 size={16} className="animate-spin" /> : <Search size={16} />}
              {discoverBusy ? "جارٍ البحث وقياس مدة الآيات..." : "بدء البحث"}
            </button>
          </div>
          {discoverBusy ? <p className="text-center text-[11px] leading-6 text-slate-500">قد يستغرق البحث 20–90 ثانية حسب عدد السور والقراء، لأنه يقيس مدة كل آية من المصدر لضمان عدم قطع الآيات.</p> : null}
        </div>
      </Modal>

      {/* Rights modal */}
      <Modal open={!!rightsTarget} title={`توثيق حقوق الاستخدام — سورة ${rightsTarget?.surah_name || ""}`} onClose={() => !rightsBusy && setRightsTarget(null)}>
        {rightsTarget ? (
          <div className="space-y-4">
            <div className="card-soft p-3 text-xs leading-6 text-slate-400">
              <p><b className="text-slate-200">القارئ:</b> {rightsTarget.reciter_name} · <b className="text-slate-200">المصدر:</b> {rightsTarget.source_account_name || rightsTarget.provider}</p>
              <a href={rightsTarget.source_url} target="_blank" rel="noreferrer" className="mt-1 block truncate text-sky-300 hover:underline" dir="ltr">{rightsTarget.source_url}</a>
            </div>
            <Notice kind="warning">
              مجرد ذكر اسم صاحب الفيديو أو القارئ لا يُعد إذنًا. لا تُوثّق «مسموح بالاستخدام» إلا بدليل إذن حقيقي صالح.
            </Notice>
            {rightsTarget.is_demo ? <Notice kind="info">هذا مقطع تجريبي محلي. حالة «مسموح» فيه للاختبار فقط، ولن يُرسل إلى TikTok مطلقًا.</Notice> : null}

            <div>
              <label className="label">حالة الحقوق</label>
              <div className="grid gap-2 sm:grid-cols-2">
                {[
                  { key: "allowed", label: "مسموح بالاستخدام", hint: "يتطلب إذنًا موثقًا كاملًا", color: "border-emerald-400/40 bg-emerald-400/10 text-emerald-200" },
                  { key: "needs_permission", label: "يحتاج إلى إذن", hint: "لا يدخل قائمة النشر", color: "border-amber-400/40 bg-amber-400/10 text-amber-200" },
                  { key: "not_allowed", label: "غير مسموح", hint: "يُستبعد من النشر", color: "border-rose-400/40 bg-rose-400/10 text-rose-200" },
                  { key: "unknown", label: "غير معروف", hint: "لا يدخل قائمة النشر", color: "border-white/20 bg-white/[0.06] text-slate-200" },
                ].map((opt) => (
                  <button
                    key={opt.key}
                    type="button"
                    onClick={() => setRightsForm((f) => ({ ...f, status: opt.key }))}
                    className={`rounded-xl border p-3 text-right transition ${rightsForm.status === opt.key ? opt.color : "border-white/[0.07] bg-white/[0.02] text-slate-400 hover:bg-white/[0.04]"}`}
                  >
                    <span className="block text-xs font-bold">{opt.label}</span>
                    <span className="mt-0.5 block text-[10px] opacity-70">{opt.hint}</span>
                  </button>
                ))}
              </div>
            </div>

            {rightsForm.status === "allowed" ? (
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="sm:col-span-2">
                  <label className="label" htmlFor="rights-holder">اسم صاحب التسجيل / مالك الحق *</label>
                  <input id="rights-holder" value={rightsForm.rights_holder_name} onChange={(e) => setRightsForm((f) => ({ ...f, rights_holder_name: e.target.value }))} className="input" placeholder="الاسم كما ورد في الإذن الموثق" />
                </div>
                <div>
                  <label className="label" htmlFor="rights-date">تاريخ الحصول على الإذن *</label>
                  <input id="rights-date" type="date" value={rightsForm.obtained_at || ""} max={new Date().toISOString().slice(0, 10)} onChange={(e) => setRightsForm((f) => ({ ...f, obtained_at: e.target.value }))} className="input" />
                </div>
                <div>
                  <label className="label" htmlFor="rights-license">نوع الترخيص *</label>
                  <input id="rights-license" list="license-options" value={rightsForm.license_type} onChange={(e) => setRightsForm((f) => ({ ...f, license_type: e.target.value }))} className="input" placeholder="مثال: إذن كتابي مباشر" />
                  <datalist id="license-options">
                    <option value="إذن كتابي مباشر من مالك التسجيل" />
                    <option value="اتفاقية ترخيص موقعة" />
                    <option value="ترخيص منصة/ناشر موثق" />
                    <option value="محتوى مرخص بإعادة الاستخدام" />
                  </datalist>
                </div>
                <div className="sm:col-span-2">
                  <label className="label" htmlFor="rights-evidence">رابط دليل الإذن (رسالة، عقد، أرشيف موثق) *</label>
                  <input id="rights-evidence" dir="ltr" type="url" value={rightsForm.evidence_url} onChange={(e) => setRightsForm((f) => ({ ...f, evidence_url: e.target.value }))} className="input text-left" placeholder="https://..." />
                  <p className="mt-1 text-[10px] leading-5 text-slate-500">يجب أن يكون رابطًا حقيقيًا يمكن الرجوع إليه لاحقًا. لا تستخدم رابط الفيديو نفسه كدليل إذن.</p>
                </div>
              </div>
            ) : null}

            <div>
              <label className="label" htmlFor="rights-notes">ملاحظات {rightsForm.status === "allowed" ? "" : "(اختياري — سبب الحالة)"}</label>
              <textarea id="rights-notes" rows={2} value={rightsForm.notes} onChange={(e) => setRightsForm((f) => ({ ...f, notes: e.target.value }))} className="input resize-none" placeholder="تفاصيل إضافية عن الإذن أو سبب عدم توفره" />
            </div>

            {rightsError ? <Notice kind="error">{rightsError}</Notice> : null}

            <div className="flex justify-end gap-2">
              <button onClick={() => setRightsTarget(null)} disabled={rightsBusy} className="btn-ghost">إلغاء</button>
              <button onClick={saveRights} disabled={rightsBusy} className="btn-gold">
                {rightsBusy ? <Loader2 size={16} className="animate-spin" /> : <ShieldCheck size={16} />}
                {rightsBusy ? "جارٍ الحفظ..." : "حفظ حالة الحقوق"}
              </button>
            </div>
          </div>
        ) : null}
      </Modal>

      {/* Video modal */}
      <Modal open={!!videoTarget} title={`معاينة الفيديو — سورة ${videoTarget?.surah_name || ""}`} onClose={() => setVideoTarget(null)}>
        {videoTarget?.processed?.video_url ? (
          <div className="space-y-4">
            <div className="mx-auto overflow-hidden rounded-2xl border border-white/10 bg-black" style={{ maxWidth: 340 }}>
              {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
              <video key={videoTarget.id} src={mediaUrl(videoTarget.processed.video_url)} poster={mediaUrl(videoTarget.processed.thumbnail_url)} controls playsInline className="aspect-[9/16] w-full" />
            </div>
            <div className="grid grid-cols-2 gap-2 text-[11px] text-slate-400 sm:grid-cols-4">
              <div className="card-soft p-2.5"><span className="block text-slate-500">المدة</span><b className="text-slate-200" dir="ltr">{videoTarget.processed.duration_seconds?.toFixed(1)} ث</b></div>
              <div className="card-soft p-2.5"><span className="block text-slate-500">الأبعاد</span><b className="text-slate-200" dir="ltr">{videoTarget.processed.width}×{videoTarget.processed.height}</b></div>
              <div className="card-soft p-2.5"><span className="block text-slate-500">الترميز</span><b className="text-slate-200" dir="ltr">{videoTarget.processed.video_codec}/{videoTarget.processed.audio_codec}</b></div>
              <div className="card-soft p-2.5"><span className="block text-slate-500">الحجم</span><b className="text-slate-200">{formatBytes(videoTarget.processed.file_size_bytes)}</b></div>
            </div>
            <a href={`/api/backend/media/${videoTarget.processed.video_url.replace("/api/v1/media/", "")}?download=true`} className="btn-ghost w-full"><Download size={16} /> تنزيل الفيديو</a>
          </div>
        ) : (
          <p className="text-sm text-slate-400">الفيديو غير جاهز بعد.</p>
        )}
      </Modal>

      {/* Details modal */}
      <Modal open={!!selected} title={`تفاصيل المقطع — سورة ${selected?.surah_name || ""}`} onClose={() => setSelected(null)} wide>
        {selected ? (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap gap-2">
              <RightsBadge status={selected.rights_status} />
              <VideoStatusBadge status={selected.status} />
              {selected.is_demo ? <Badge tone="violet">بيانات تجريبية</Badge> : null}
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              {[
                ["القارئ", selected.reciter_name],
                ["السورة", `سورة ${selected.surah_name} (${selected.surah_number})`],
                ["الآيات", selected.ayah_label],
                ["المدة", `${Number(selected.duration_seconds).toFixed(2)} ثانية`],
                ["المصدر", selected.source_account_name || selected.provider],
                ["حساب المصدر المؤكد", selected.source_account_verified && selected.source_account_handle ? `@${selected.source_account_handle}` : "غير مؤكد — لا يُذكر في الوصف"],
                ["نسخة النص", selected.text_edition],
                ["تاريخ الاكتشاف", formatDate(selected.discovered_at)],
              ].map(([k, v]) => (
                <div key={k} className="card-soft p-3">
                  <span className="block text-[10px] text-slate-500">{k}</span>
                  <span className="mt-1 block text-[13px] leading-6 text-slate-200">{v}</span>
                </div>
              ))}
            </div>
            <div className="card-soft p-4">
              <p className="mb-2 text-xs font-semibold text-[#d9b46d]">النص القرآني (من {selected.text_edition})</p>
              <p className="quran text-2xl leading-[2.3] text-slate-100">{selected.ayah_text}</p>
            </div>
            {selected.ai_summary ? (
              <div className="rounded-xl border border-[#d9b46d]/15 bg-[#d9b46d]/[0.05] p-3 text-xs leading-7 text-[#eed9ae]">
                <b>تقييم الوكيل {selected.ai_score ? `(${Math.round(selected.ai_score)}/100)` : ""}:</b> {selected.ai_summary}
              </div>
            ) : null}
            <div className="card-soft p-3 text-xs leading-6 text-slate-400">
              <p><b className="text-slate-200">رابط المقطع الأصلي:</b> <a href={selected.source_url} target="_blank" rel="noreferrer" className="break-all text-sky-300 hover:underline" dir="ltr">{selected.source_url}</a></p>
              {selected.permission ? (
                <div className="mt-2 border-t border-white/[0.06] pt-2">
                  <p><b className="text-slate-200">صاحب التسجيل:</b> {selected.permission.rights_holder_name || "—"}</p>
                  <p><b className="text-slate-200">نوع الترخيص:</b> {selected.permission.license_type || "—"}</p>
                  <p><b className="text-slate-200">تاريخ الإذن:</b> {selected.permission.obtained_at || "—"}</p>
                  <p><b className="text-slate-200">الدليل:</b> {selected.permission.evidence_url ? <a href={selected.permission.evidence_url} target="_blank" rel="noreferrer" className="break-all text-sky-300 hover:underline" dir="ltr">{selected.permission.evidence_url}</a> : "—"}</p>
                  {selected.permission.notes ? <p><b className="text-slate-200">ملاحظات:</b> {selected.permission.notes}</p> : null}
                </div>
              ) : null}
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}

function LibraryIcon() {
  return <Film size={24} className="text-[#d9b46d]" />;
}
