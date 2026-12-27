"use client";

import { AlertTriangle, CheckCircle2, Loader2, Mic2, Plus, Power, RefreshCw, Star, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Badge, Modal, Notice, Toggle } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";

type Reciter = {
  id: string;
  name_ar: string;
  name_en: string;
  slug: string;
  audio_source: string | null;
  source_edition: string | null;
  priority: number;
  is_active: boolean;
  discovery_supported: boolean;
  source_label: string;
  created_at: string;
};

const emptyForm = { name_ar: "", name_en: "", audio_source: "", source_edition: "", priority: 5, is_active: true };

export default function RecitersPage() {
  const [items, setItems] = useState<Reciter[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<{ kind: "success" | "error" | "warning"; text: string } | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [form, setForm] = useState({ ...emptyForm });
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Reciter | null>(null);
  const [busyId, setBusyId] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const result = await api<{ items: Reciter[] }>("reciters");
      setItems(result.items);
      setError("");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function addReciter() {
    setFormError("");
    if (form.name_ar.trim().length < 2) {
      setFormError("اسم القارئ بالعربية مطلوب (حرفان على الأقل).");
      return;
    }
    if (Boolean(form.audio_source) !== Boolean(form.source_edition.trim())) {
      setFormError("حدد نوع المصدر ومعرّف المصدر معًا، أو اتركهما فارغين ليُضاف القارئ دون بحث آلي.");
      return;
    }
    setSaving(true);
    try {
      await api("reciters", {
        method: "POST",
        body: JSON.stringify({
          name_ar: form.name_ar.trim(),
          name_en: form.name_en.trim(),
          audio_source: form.audio_source || null,
          source_edition: form.source_edition.trim() || null,
          priority: Number(form.priority) || 0,
          is_active: form.is_active,
        }),
      });
      setAddOpen(false);
      setForm({ ...emptyForm });
      setNotice({ kind: "success", text: "تمت إضافة القارئ إلى القائمة." });
      await load();
    } catch (e) {
      setFormError(errorMessage(e));
    } finally {
      setSaving(false);
    }
  }

  async function toggleActive(reciter: Reciter, value: boolean) {
    setBusyId(reciter.id);
    setNotice(null);
    try {
      await api(`reciters/${reciter.id}`, { method: "PATCH", body: JSON.stringify({ is_active: value }) });
      setItems((list) => list.map((r) => (r.id === reciter.id ? { ...r, is_active: value } : r)));
      setNotice({ kind: "success", text: `${value ? "تم تفعيل" : "تم تعطيل"} القارئ ${reciter.name_ar}.` });
    } catch (e) {
      setNotice({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusyId("");
    }
  }

  async function updatePriority(reciter: Reciter, priority: number) {
    setBusyId(reciter.id);
    try {
      await api(`reciters/${reciter.id}`, { method: "PATCH", body: JSON.stringify({ priority: Math.max(0, Math.min(100, priority)) }) });
      setItems((list) => list.map((r) => (r.id === reciter.id ? { ...r, priority } : r)));
    } catch (e) {
      setNotice({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusyId("");
    }
  }

  async function deleteReciter() {
    if (!deleteTarget) return;
    setBusyId(deleteTarget.id);
    try {
      await api(`reciters/${deleteTarget.id}`, { method: "DELETE" });
      setNotice({ kind: "success", text: `تم حذف القارئ ${deleteTarget.name_ar} من القائمة.` });
      setDeleteTarget(null);
      await load();
    } catch (e) {
      setNotice({ kind: "error", text: errorMessage(e) });
    } finally {
      setBusyId("");
    }
  }

  const activeCount = items.filter((r) => r.is_active).length;
  const supportedCount = items.filter((r) => r.is_active && r.discovery_supported).length;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="mb-1 text-xs font-semibold text-[#d9b46d]">الإدارة</p>
          <h1 className="flex items-center gap-2.5 text-2xl font-extrabold text-white md:text-3xl"><Mic2 size={25} className="text-[#d9b46d]" /> إدارة القراء</h1>
          <p className="mt-2 max-w-3xl text-sm leading-7 text-slate-400">أضف القراء أو احذفهم أو عطّلهم. يظهر القارئ الذي لا يوجد له مصدر صوتي رسمي مرتبط كغير متاح في البحث بدلًا من اختلاق نتائج.</p>
        </div>
        <div className="flex gap-2">
          <button onClick={load} className="btn-ghost btn-sm"><RefreshCw size={14} /> تحديث</button>
          <button onClick={() => { setForm({ ...emptyForm }); setFormError(""); setAddOpen(true); }} className="btn-gold"><Plus size={17} /> إضافة قارئ</button>
        </div>
      </div>

      {notice ? <Notice kind={notice.kind}>{notice.text}</Notice> : null}
      {error ? <Notice kind="error">{error}</Notice> : null}

      <div className="grid gap-3 sm:grid-cols-3">
        <div className="card p-4"><p className="text-xs text-slate-500">إجمالي القراء</p><p className="mt-1.5 text-2xl font-extrabold text-white">{items.length}</p></div>
        <div className="card p-4"><p className="text-xs text-slate-500">قراء مفعّلون</p><p className="mt-1.5 text-2xl font-extrabold text-emerald-300">{activeCount}</p></div>
        <div className="card p-4"><p className="text-xs text-slate-500">مصادر بحث متاحة للمفعّلين</p><p className="mt-1.5 text-2xl font-extrabold text-[#e6c88d]">{supportedCount}</p></div>
      </div>

      {loading ? (
        <div className="flex min-h-[30vh] items-center justify-center gap-2 text-slate-400"><Loader2 className="animate-spin text-[#d9b46d]" size={20} /> جارٍ التحميل...</div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {items.map((reciter) => (
            <article key={reciter.id} className={`card animate-fade-up p-5 transition ${reciter.is_active ? "" : "opacity-65"}`}>
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-start gap-3">
                  <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-[#d9b46d]/20 bg-[#d9b46d]/[0.07] text-[#e6c88d]"><Mic2 size={20} /></span>
                  <div>
                    <h2 className="text-base font-bold text-white">{reciter.name_ar}</h2>
                    <p className="mt-0.5 text-[11px] text-slate-500" dir="ltr">{reciter.name_en || reciter.slug}</p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  {busyId === reciter.id ? <Loader2 size={15} className="animate-spin text-slate-400" /> : null}
                  <Toggle checked={reciter.is_active} onChange={(value) => toggleActive(reciter, value)} label={`تفعيل ${reciter.name_ar}`} />
                </div>
              </div>

              <div className="mt-4 flex flex-wrap gap-1.5">
                <Badge tone={reciter.is_active ? "green" : "slate"}>{reciter.is_active ? "مفعّل" : "معطّل"}</Badge>
                {reciter.discovery_supported ? <Badge tone="blue">بحث آلي متاح</Badge> : <Badge tone="amber">البحث غير متاح</Badge>}
              </div>

              <div className="card-soft mt-3 p-3 text-[11px] leading-6 text-slate-400">
                <span className="block text-[10px] text-slate-500">مصدر التلاوات</span>
                <span className={reciter.discovery_supported ? "text-slate-200" : "text-amber-200/80"}>{reciter.source_label}</span>
              </div>

              <div className="mt-4 flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <Star size={14} className="text-[#d9b46d]" />
                  <label className="text-[11px] text-slate-400" htmlFor={`priority-${reciter.id}`}>الأولوية</label>
                  <input
                    id={`priority-${reciter.id}`}
                    type="number"
                    min={0}
                    max={100}
                    defaultValue={reciter.priority}
                    onBlur={(e) => { const value = Number(e.target.value); if (value !== reciter.priority) updatePriority(reciter, value); }}
                    className="input w-20 px-2 py-1.5 text-center text-xs"
                    dir="ltr"
                  />
                </div>
                <button onClick={() => setDeleteTarget(reciter)} className="rounded-lg border border-rose-400/20 bg-rose-400/[0.06] p-2 text-rose-300 transition hover:bg-rose-400/15" title="حذف القارئ" aria-label={`حذف ${reciter.name_ar}`}>
                  <Trash2 size={15} />
                </button>
              </div>
            </article>
          ))}
        </div>
      )}

      <Modal open={addOpen} title="إضافة قارئ جديد" onClose={() => !saving && setAddOpen(false)}>
        <div className="space-y-4">
          {formError ? <Notice kind="error">{formError}</Notice> : null}
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="label" htmlFor="reciter-name-ar">الاسم بالعربية *</label>
              <input id="reciter-name-ar" value={form.name_ar} onChange={(e) => setForm((f) => ({ ...f, name_ar: e.target.value }))} className="input" placeholder="مثال: أحمد بن علي العجمي" />
            </div>
            <div>
              <label className="label" htmlFor="reciter-name-en">الاسم بالإنجليزية</label>
              <input id="reciter-name-en" dir="ltr" value={form.name_en} onChange={(e) => setForm((f) => ({ ...f, name_en: e.target.value }))} className="input text-left" placeholder="Ahmed Al-Ajmi" />
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="label" htmlFor="reciter-source">نوع المصدر الصوتي (اختياري)</label>
              <select
                id="reciter-source"
                value={form.audio_source}
                onChange={(e) => setForm((f) => ({ ...f, audio_source: e.target.value }))}
                className="input"
              >
                <option value="">بدون مصدر — البحث غير متاح</option>
                <option value="alquran_cloud">AlQuran Cloud — معرّف النسخة الصوتية</option>
                <option value="everyayah">EveryAyah — اسم مجلد التلاوة</option>
              </select>
            </div>
            <div>
              <label className="label" htmlFor="reciter-edition">معرّف المصدر</label>
              <input
                id="reciter-edition"
                dir="ltr"
                value={form.source_edition}
                onChange={(e) => setForm((f) => ({ ...f, source_edition: e.target.value }))}
                className="input text-left"
                placeholder={form.audio_source === "everyayah" ? "Ahmed_Al_Ajmi_128kbps" : "ar.ahmedajamy"}
                disabled={!form.audio_source}
              />
            </div>
          </div>
          <p className="rounded-xl border border-white/[0.06] bg-white/[0.025] p-3 text-[11px] leading-6 text-slate-500">
            استخدم فقط معرّفات موجودة فعلًا في المصدر (مثل <span dir="ltr">ar.ahmedajamy</span> في AlQuran Cloud أو اسم مجلد موجود في صفحة EveryAyah). إن لم يوجد مصدر رسمي، اترك الحقلين فارغين. لا يخترع النظام نتائج.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="label" htmlFor="reciter-priority">الأولوية (0–100)</label>
              <input id="reciter-priority" type="number" min={0} max={100} value={form.priority} onChange={(e) => setForm((f) => ({ ...f, priority: Number(e.target.value) }))} className="input" dir="ltr" />
            </div>
            <div className="flex items-end pb-2">
              <label className="flex cursor-pointer items-center gap-2.5 text-sm text-slate-300">
                <input type="checkbox" checked={form.is_active} onChange={(e) => setForm((f) => ({ ...f, is_active: e.target.checked }))} className="h-4 w-4 accent-[#d9b46d]" />
                تفعيل القارئ مباشرة
              </label>
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button onClick={() => setAddOpen(false)} disabled={saving} className="btn-ghost">إلغاء</button>
            <button onClick={addReciter} disabled={saving} className="btn-gold">
              {saving ? <Loader2 size={16} className="animate-spin" /> : <Plus size={16} />} {saving ? "جارٍ الحفظ..." : "إضافة القارئ"}
            </button>
          </div>
        </div>
      </Modal>

      <Modal open={!!deleteTarget} title="حذف قارئ من القائمة" onClose={() => !busyId && setDeleteTarget(null)}>
        {deleteTarget ? (
          <div className="space-y-4">
            <Notice kind="warning">
              سيُحذف القارئ <b>{deleteTarget.name_ar}</b> من القائمة. المقاطع المكتشفة سابقًا تبقى في المكتبة بسجلها التاريخي، لكن لن يُبحث تلقائيًا عن تلاوات لهذا القارئ بعد الحذف.
            </Notice>
            <div className="flex justify-end gap-2">
              <button onClick={() => setDeleteTarget(null)} disabled={!!busyId} className="btn-ghost">إلغاء</button>
              <button onClick={deleteReciter} disabled={!!busyId} className="btn-danger">
                {busyId ? <Loader2 size={15} className="animate-spin" /> : <Trash2 size={15} />} تأكيد الحذف
              </button>
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
