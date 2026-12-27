"use client";

import {
  BadgeCheck,
  Bot,
  CheckCircle2,
  Clock3,
  Cloud,
  Image as ImageIcon,
  Link2,
  Loader2,
  Mic2,
  Plus,
  Save,
  Settings2,
  ShieldCheck,
  Sparkles,
  Unlink,
  Video,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Badge, Notice, Toggle } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";

type Values = {
  daily_count: number;
  min_duration: number;
  max_duration: number;
  publish_time: string;
  timezone: string;
  preferred_reciter_ids: string[];
  discovery_surahs: number[];
  video_quality: "high" | "medium" | "low";
  background_style: "emerald" | "midnight" | "sand" | "mosque";
  publishing_mode: "manual" | "direct";
  tiktok_privacy_level: string;
  discovery_enabled: boolean;
  auto_prepare: boolean;
  prep_lead_minutes: number;
  processing_max_attempts: number;
  show_ayah_text: boolean;
};
type Eligibility = {
  eligible: boolean;
  reasons: string[];
  connected: boolean;
  connection: { display_name: string; open_id_masked: string; scope: string[]; connected_at: string } | null;
};
type SettingsResponse = {
  values: Values;
  tiktok: Eligibility;
  storage_provider: string;
  ai: { configured: boolean; provider: string };
};
type Reciter = { id: string; name_ar: string; is_active: boolean; discovery_supported: boolean };
type Surah = { number: number; name: string; ayah_count: number };

const backgrounds: { key: Values["background_style"]; label: string }[] = [
  { key: "emerald", label: "زمردي داكن" },
  { key: "midnight", label: "أزرق ليلي" },
  { key: "sand", label: "رملي هادئ" },
  { key: "mosque", label: "مسجد عند الغروب" },
];

export default function SettingsPage() {
  const [data, setData] = useState<SettingsResponse | null>(null);
  const [form, setForm] = useState<Values | null>(null);
  const [reciters, setReciters] = useState<Reciter[]>([]);
  const [surahs, setSurahs] = useState<Surah[]>([]);
  const [surahToAdd, setSurahToAdd] = useState("1");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<{ kind: "success" | "warning" | "error"; text: string } | null>(null);
  const [disconnecting, setDisconnecting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [settings, reciterData, surahData] = await Promise.all([
        api<SettingsResponse>("settings"),
        api<{ items: Reciter[] }>("reciters"),
        api<{ items: Surah[] }>("quran/surahs"),
      ]);
      setData(settings);
      setForm(settings.values);
      setReciters(reciterData.items);
      setSurahs(surahData.items);
      setError("");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const params = new URLSearchParams(window.location.search);
    const status = params.get("tiktok");
    if (status === "connected") setNotice({ kind: "success", text: "تم ربط حساب TikTok بنجاح عبر OAuth الرسمي. راجع حالة الأهلية أدناه قبل تفعيل النشر المباشر." });
    else if (status === "error") setNotice({ kind: "error", text: `تعذر ربط TikTok: ${params.get("reason") || "خطأ غير معروف"}. راجع إعدادات التطبيق في .env وسجل العمليات.` });
  }, [load]);

  const selectedSurahObjects = useMemo(
    () => (form?.discovery_surahs || []).map((n) => surahs.find((s) => s.number === n) || { number: n, name: String(n), ayah_count: 0 }),
    [form?.discovery_surahs, surahs],
  );

  function update<K extends keyof Values>(key: K, value: Values[K]) {
    setForm((current) => (current ? { ...current, [key]: value } : current));
  }

  async function save() {
    if (!form) return;
    setNotice(null);
    if (form.min_duration > form.max_duration) {
      setNotice({ kind: "error", text: "الحد الأدنى للمدة يجب ألا يتجاوز الحد الأعلى." });
      return;
    }
    if (form.publishing_mode === "direct" && !data?.tiktok.eligible) {
      setNotice({ kind: "error", text: "لا يمكن تفعيل النشر المباشر قبل استيفاء متطلبات TikTok. استخدم التصدير اليدوي." });
      return;
    }
    setSaving(true);
    try {
      const result = await api<SettingsResponse>("settings", { method: "PATCH", body: JSON.stringify(form) });
      setData(result);
      setForm(result.values);
      setNotice({ kind: "success", text: "تم حفظ إعدادات الوكيل. ستُطبّق على الدورة القادمة." });
    } catch (e) {
      setNotice({ kind: "error", text: errorMessage(e) });
    } finally {
      setSaving(false);
    }
  }

  async function disconnect() {
    setDisconnecting(true);
    setNotice(null);
    try {
      const result = await api<{ ok: boolean; tiktok: Eligibility }>("tiktok/disconnect", { method: "POST" });
      setData((current) => (current ? { ...current, tiktok: result.tiktok, values: { ...current.values, publishing_mode: "manual" } } : current));
      setForm((current) => (current ? { ...current, publishing_mode: "manual" } : current));
      setNotice({ kind: "success", text: "تم فصل حساب TikTok ومسح الرموز المشفرة، وأُعيد وضع النشر إلى التصدير اليدوي." });
    } catch (e) {
      setNotice({ kind: "error", text: errorMessage(e) });
    } finally {
      setDisconnecting(false);
    }
  }

  if (error && !data) return <Notice kind="error">تعذر تحميل الإعدادات: {error}</Notice>;
  if (loading || !form || !data) {
    return <div className="flex min-h-[45vh] items-center justify-center gap-2 text-slate-400"><Loader2 className="animate-spin text-[#d9b46d]" size={20} /> جارٍ تحميل الإعدادات...</div>;
  }

  const tiktok = data.tiktok;
  const directAvailable = tiktok.eligible;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="mb-1 text-xs font-semibold text-[#d9b46d]">التهيئة</p>
          <h1 className="flex items-center gap-2.5 text-2xl font-extrabold text-white md:text-3xl"><Settings2 size={25} className="text-[#d9b46d]" /> إعدادات الوكيل</h1>
          <p className="mt-2 max-w-3xl text-sm leading-7 text-slate-400">تحكم في الجدول اليومي ومدة المقاطع وجودة الفيديو والخلفيات والقراء المفضلين وحالة النشر.</p>
        </div>
        <button onClick={save} disabled={saving} className="btn-gold">
          {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
          {saving ? "جارٍ الحفظ..." : "حفظ الإعدادات"}
        </button>
      </div>

      {notice ? <Notice kind={notice.kind}>{notice.text}</Notice> : null}

      <div className="grid gap-5 xl:grid-cols-[1.15fr_0.85fr]">
        <div className="space-y-5">
          <section className="card p-5 md:p-6">
            <div className="mb-5 flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#d9b46d]/10 text-[#e6c88d]"><Clock3 size={18} /></span>
              <div>
                <h2 className="section-title">الجدولة والنشر اليومي</h2>
                <p className="text-[11px] text-slate-500">الجدول الأساسي: منشور واحد يوميًا في الساعة 8:00 مساءً بتوقيت السعودية.</p>
              </div>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="label" htmlFor="daily-count">عدد المقاطع اليومية</label>
                <select id="daily-count" value={form.daily_count} onChange={(e) => update("daily_count", Number(e.target.value))} className="input">
                  {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n} {n === 1 ? "منشور يوميًا" : "منشورات يوميًا"}</option>)}
                </select>
                <p className="mt-1 text-[10px] text-slate-500">تُجدول المنشورات المتعددة في نفس وقت النشر المحدد.</p>
              </div>
              <div>
                <label className="label" htmlFor="publish-time">وقت النشر (Asia/Riyadh)</label>
                <input id="publish-time" type="time" value={form.publish_time} onChange={(e) => update("publish_time", e.target.value)} className="input" dir="ltr" />
                <p className="mt-1 text-[10px] text-slate-500">الافتراضي 20:00. يحتاج التجهيز التلقائي إلى بدء قبل الموعد بمدة التجهيز.</p>
              </div>
              <div>
                <label className="label" htmlFor="min-duration">الحد الأدنى لمدة المقطع (ثانية)</label>
                <select id="min-duration" value={form.min_duration} onChange={(e) => update("min_duration", Number(e.target.value))} className="input">
                  {Array.from({ length: 16 }, (_, i) => i + 15).map((n) => <option key={n} value={n}>{n} ثانية</option>)}
                </select>
              </div>
              <div>
                <label className="label" htmlFor="max-duration">الحد الأعلى لمدة المقطع (ثانية)</label>
                <select id="max-duration" value={form.max_duration} onChange={(e) => update("max_duration", Number(e.target.value))} className="input">
                  {Array.from({ length: 16 }, (_, i) => i + 15).map((n) => <option key={n} value={n}>{n} ثانية</option>)}
                </select>
              </div>
              <div>
                <label className="label" htmlFor="prep-lead">بدء التجهيز قبل النشر (دقيقة)</label>
                <input id="prep-lead" type="number" min={10} max={240} value={form.prep_lead_minutes} onChange={(e) => update("prep_lead_minutes", Number(e.target.value))} className="input" dir="ltr" />
              </div>
              <div>
                <label className="label" htmlFor="attempts">عدد محاولات معالجة الفيديو</label>
                <select id="attempts" value={form.processing_max_attempts} onChange={(e) => update("processing_max_attempts", Number(e.target.value))} className="input">
                  {[1, 2, 3, 4].map((n) => <option key={n} value={n}>{n} {n === 1 ? "محاولة" : "محاولات"}</option>)}
                </select>
                <p className="mt-1 text-[10px] text-slate-500">لا يُجدول أي ملف فاشل أو تالف مهما تكررت المحاولات.</p>
              </div>
            </div>
            <div className="mt-5 grid gap-3 sm:grid-cols-2">
              <div className="card-soft flex items-center justify-between gap-3 p-3.5">
                <div><p className="text-xs font-semibold text-slate-200">التجهيز التلقائي اليومي</p><p className="mt-0.5 text-[10px] leading-5 text-slate-500">يختار واجهز أفضل مقطع مؤهل قبل موعد النشر.</p></div>
                <Toggle checked={form.auto_prepare} onChange={(v) => update("auto_prepare", v)} label="التجهيز التلقائي" />
              </div>
              <div className="card-soft flex items-center justify-between gap-3 p-3.5">
                <div><p className="text-xs font-semibold text-slate-200">الاكتشاف الدوري</p><p className="mt-0.5 text-[10px] leading-5 text-slate-500">يبحث تلقائيًا في دورتين من السور المختارة كل عدة ساعات.</p></div>
                <Toggle checked={form.discovery_enabled} onChange={(v) => update("discovery_enabled", v)} label="الاكتشاف الدوري" />
              </div>
            </div>
          </section>

          <section className="card p-5 md:p-6">
            <div className="mb-5 flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#d9b46d]/10 text-[#e6c88d]"><Video size={18} /></span>
              <div>
                <h2 className="section-title">الفيديو والخلفيات</h2>
                <p className="text-[11px] text-slate-500">المقاس ثابت 1080×1920 (9:16) · MP4 · H.264/AAC.</p>
              </div>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="label" htmlFor="quality">جودة ترميز الفيديو</label>
                <select id="quality" value={form.video_quality} onChange={(e) => update("video_quality", e.target.value as Values["video_quality"])} className="input">
                  <option value="high">عالية — CRF 18 (موصى بها)</option>
                  <option value="medium">متوسطة — CRF 21</option>
                  <option value="low">موفرة للحجم — CRF 24</option>
                </select>
                <p className="mt-1 text-[10px] leading-5 text-slate-500">الصوت AAC 192kbps بمعدل 48kHz بعد تطبيع الجهارة. كل الخيارات تحافظ على 1080×1920.</p>
              </div>
              <div className="card-soft flex items-center justify-between gap-3 p-3.5 sm:mt-5">
                <div><p className="text-xs font-semibold text-slate-200">عرض النص القرآني على الفيديو</p><p className="mt-0.5 text-[10px] leading-5 text-slate-500">من نسخة quran-uthmani الموثوقة فقط، وليس من الذكاء الاصطناعي.</p></div>
                <Toggle checked={form.show_ayah_text} onChange={(v) => update("show_ayah_text", v)} label="عرض النص القرآني" />
              </div>
            </div>
            <div className="mt-5">
              <label className="label">نمط الخلفية</label>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {backgrounds.map((bg) => (
                  <button
                    key={bg.key}
                    type="button"
                    onClick={() => update("background_style", bg.key)}
                    className={`group overflow-hidden rounded-xl border text-right transition ${form.background_style === bg.key ? "border-[#d9b46d]/70 ring-2 ring-[#d9b46d]/20" : "border-white/[0.08] hover:border-white/25"}`}
                  >
                    <span className="relative block h-32 overflow-hidden bg-black/30">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src={`/backgrounds/${bg.key}.png`} alt={bg.label} className="h-full w-full object-cover object-center transition duration-300 group-hover:scale-105" />
                      {form.background_style === bg.key ? <span className="absolute left-2 top-2 flex h-6 w-6 items-center justify-center rounded-full bg-[#d9b46d] text-[#101a16]"><CheckCircle2 size={14} /></span> : null}
                    </span>
                    <span className="flex items-center gap-1.5 px-2.5 py-2 text-[11px] font-semibold text-slate-200"><ImageIcon size={12} className="text-[#d9b46d]" /> {bg.label}</span>
                  </button>
                ))}
              </div>
              <p className="mt-2 text-[10px] leading-5 text-slate-500">خلفيات إسلامية هادئة مولّدة محليًا دون شعارات أو علامات مائية. تُضاف حركة تقريب بطيئة جدًا وتلاشٍ بسيط عند البداية والنهاية.</p>
            </div>
          </section>

          <section className="card p-5 md:p-6">
            <div className="mb-5 flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#d9b46d]/10 text-[#e6c88d]"><Mic2 size={18} /></span>
              <div>
                <h2 className="section-title">القراء المفضلون وسور الاكتشاف</h2>
                <p className="text-[11px] text-slate-500">إن لم تختر أي قارئ مفضل، يُسمح لجميع القراء المفعّلين.</p>
              </div>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {reciters.filter((r) => r.is_active).map((r) => {
                const checked = form.preferred_reciter_ids.includes(r.id);
                return (
                  <label key={r.id} className={`flex cursor-pointer items-center gap-2.5 rounded-xl border p-3 text-xs transition ${checked ? "border-[#d9b46d]/35 bg-[#d9b46d]/[0.07]" : "border-white/[0.06] bg-white/[0.02] hover:bg-white/[0.04]"}`}>
                    <input
                      type="checkbox"
                      className="h-4 w-4 accent-[#d9b46d]"
                      checked={checked}
                      onChange={(e) => update("preferred_reciter_ids", e.target.checked ? [...form.preferred_reciter_ids, r.id] : form.preferred_reciter_ids.filter((id) => id !== r.id))}
                    />
                    <span className="font-semibold text-slate-200">{r.name_ar}</span>
                    {!r.discovery_supported ? <span className="mr-auto text-[10px] text-amber-300/70">بلا مصدر</span> : null}
                  </label>
                );
              })}
            </div>

            <div className="mt-5">
              <label className="label">سور الاكتشاف التلقائي (12 كحد أقصى)</label>
              <div className="mb-2 flex flex-wrap gap-2">
                {selectedSurahObjects.map((s) => (
                  <span key={s.number} className="inline-flex items-center gap-1.5 rounded-lg border border-[#d9b46d]/25 bg-[#d9b46d]/10 px-2.5 py-1.5 text-xs text-[#efd8a9]">
                    {s.number}. {s.name}
                    <button type="button" onClick={() => update("discovery_surahs", form.discovery_surahs.filter((n) => n !== s.number))} aria-label="إزالة"><X size={12} /></button>
                  </span>
                ))}
                {!form.discovery_surahs.length ? <span className="text-xs text-slate-500">اختر سورة واحدة على الأقل.</span> : null}
              </div>
              <div className="flex gap-2">
                <select value={surahToAdd} onChange={(e) => setSurahToAdd(e.target.value)} className="input flex-1">
                  {surahs.map((s) => <option key={s.number} value={s.number}>{s.number}. سورة {s.name} ({s.ayah_count} آية)</option>)}
                </select>
                <button
                  type="button"
                  onClick={() => { const n = Number(surahToAdd); if (n && !form.discovery_surahs.includes(n) && form.discovery_surahs.length < 12) update("discovery_surahs", [...form.discovery_surahs, n]); }}
                  disabled={form.discovery_surahs.includes(Number(surahToAdd)) || form.discovery_surahs.length >= 12}
                  className="btn-ghost"
                >
                  <Plus size={15} /> إضافة
                </button>
              </div>
            </div>
          </section>
        </div>

        <div className="space-y-5">
          <section className="card p-5 md:p-6">
            <div className="mb-4 flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#d9b46d]/10 text-[#e6c88d]"><ShieldCheck size={18} /></span>
              <div>
                <h2 className="section-title">حالة النشر على TikTok</h2>
                <p className="text-[11px] text-slate-500">رسمي عبر Login Kit وContent Posting API فقط.</p>
              </div>
            </div>

            <div className={`rounded-xl border p-3.5 text-xs leading-6 ${directAvailable ? "border-emerald-400/25 bg-emerald-400/[0.06] text-emerald-100" : "border-amber-400/25 bg-amber-400/[0.06] text-amber-100"}`}>
              <div className="flex items-center gap-2 font-bold">
                {directAvailable ? <BadgeCheck size={16} /> : <ShieldCheck size={16} />}
                {directAvailable ? "النشر المباشر مؤهل" : "النشر المباشر غير مفعّل حاليًا"}
              </div>
              <p className="mt-1 text-[11px] opacity-80">
                {directAvailable
                  ? "التطبيق مفعّل ومعتمد من التدقيق، والحساب مرتبط. لن يُرسل أي منشور قبل موافقتك الصريحة عليه."
                  : "استخدم التصدير اليدوي (ZIP: الفيديو + الوصف). لن يدّعي النظام نجاح نشر لم يؤكده TikTok."}
              </p>
              {!directAvailable && tiktok.reasons.length ? (
                <ul className="mt-2 space-y-1 border-t border-white/10 pt-2 text-[10px] opacity-80">
                  {tiktok.reasons.map((reason) => <li key={reason}>• {reason}</li>)}
                </ul>
              ) : null}
            </div>

            <div className="mt-4 grid gap-2">
              <button
                type="button"
                onClick={() => update("publishing_mode", "manual")}
                className={`rounded-xl border p-3.5 text-right transition ${form.publishing_mode === "manual" ? "border-[#d9b46d]/45 bg-[#d9b46d]/[0.08]" : "border-white/[0.07] bg-white/[0.02] hover:bg-white/[0.04]"}`}
              >
                <span className="flex items-center gap-2 text-sm font-bold text-slate-100"><Cloud size={16} className="text-[#d9b46d]" /> تصدير يدوي (آمن — افتراضي)</span>
                <span className="mt-1 block text-[11px] leading-6 text-slate-400">اعتمد المنشور ثم نزّل حزمة ZIP وارفعها بنفسك على TikTok.</span>
              </button>
              <button
                type="button"
                disabled={!directAvailable}
                onClick={() => update("publishing_mode", "direct")}
                className={`rounded-xl border p-3.5 text-right transition disabled:cursor-not-allowed disabled:opacity-50 ${form.publishing_mode === "direct" ? "border-emerald-400/45 bg-emerald-400/[0.08]" : "border-white/[0.07] bg-white/[0.02] hover:bg-white/[0.04]"}`}
              >
                <span className="flex items-center gap-2 text-sm font-bold text-slate-100"><Sparkles size={16} className="text-emerald-300" /> نشر مباشر رسمي عبر TikTok API</span>
                <span className="mt-1 block text-[11px] leading-6 text-slate-400">يتطلب تفعيل التطبيق وموافقة تدقيق TikTok وربط الحساب عبر OAuth. يُنشر فقط بعد الاعتماد الصريح واستلام تأكيد TikTok.</span>
              </button>
            </div>

            <div className="glass-line my-4" />

            {tiktok.connected && tiktok.connection ? (
              <div className="card-soft p-3.5">
                <div className="flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <span className="flex h-9 w-9 items-center justify-center rounded-full bg-emerald-400/10 text-emerald-300"><Link2 size={17} /></span>
                    <div>
                      <p className="text-xs font-bold text-slate-100">{tiktok.connection.display_name || "حساب TikTok مرتبط"}</p>
                      <p className="mt-0.5 text-[10px] text-slate-500" dir="ltr">{tiktok.connection.open_id_masked}</p>
                    </div>
                  </div>
                  <button onClick={disconnect} disabled={disconnecting} className="btn-danger btn-sm">
                    {disconnecting ? <Loader2 size={13} className="animate-spin" /> : <Unlink size={13} />} فصل
                  </button>
                </div>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {tiktok.connection.scope.map((scope) => <Badge key={scope} tone="green">{scope}</Badge>)}
                </div>
              </div>
            ) : (
              <a href="/api/tiktok/connect" className="btn-gold w-full">
                <Link2 size={16} /> ربط حساب TikTok عبر OAuth الرسمي
              </a>
            )}
            <p className="mt-2 text-[10px] leading-5 text-slate-500">لا نخزن كلمة مرور TikTok، ولا نستخدم متصفحًا آليًا أو واجهات غير رسمية. رموز OAuth مشفرة في قاعدة البيانات.</p>
          </section>

          <section className="card p-5">
            <h2 className="section-title flex items-center gap-2"><Bot size={18} className="text-[#d9b46d]" /> الذكاء الاصطناعي</h2>
            <div className="mt-3 flex items-center justify-between gap-3">
              <p className="text-xs leading-6 text-slate-400">المزوّد الحالي: <b className="text-slate-200">{data.ai.provider}</b></p>
              <Badge tone={data.ai.configured ? "green" : "slate"}>{data.ai.configured ? "متصل" : "محلي"}</Badge>
            </div>
            <p className="mt-2 text-[11px] leading-6 text-slate-500">وكيل الذكاء الاصطناعي يقيّم المقاطع المؤهلة ويقترح الوصف والتقرير اليومي. لا يستطيع تجاوز شروط الحقوق أو اختلاق بيانات المصدر. عند عدم إعداد مزوّد خارجي يعمل المقيّم المحلي الحتمي.</p>
          </section>

          <section className="card p-5">
            <h2 className="section-title flex items-center gap-2"><Cloud size={18} className="text-[#d9b46d]" /> التخزين وقاعدة البيانات</h2>
            <div className="mt-3 space-y-2 text-xs leading-6 text-slate-400">
              <p className="flex items-center justify-between"><span>تخزين الفيديوهات</span><Badge tone={data.storage_provider === "supabase" ? "green" : "amber"}>{data.storage_provider === "supabase" ? "Supabase Storage" : "قرص الخادم (محلي)"}</Badge></p>
              <p className="flex items-center justify-between"><span>قاعدة البيانات</span><Badge tone={form ? "slate" : "slate"}>حسب DATABASE_URL</Badge></p>
            </div>
            <p className="mt-2 text-[11px] leading-6 text-slate-500">في الإنتاج استخدم Supabase PostgreSQL وSupabase Storage. الإعداد المحلي يسمح بـ SQLite وتخزين محلي لتشغيل التجربة بسرعة.</p>
          </section>
        </div>
      </div>

      <div className="flex justify-end">
        <button onClick={save} disabled={saving} className="btn-gold">
          {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />} {saving ? "جارٍ الحفظ..." : "حفظ جميع الإعدادات"}
        </button>
      </div>
    </div>
  );
}
