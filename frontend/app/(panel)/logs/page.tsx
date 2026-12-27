"use client";

import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  CircleDot,
  Filter,
  Loader2,
  RefreshCw,
  ScrollText,
  ServerCrash,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Badge, Notice, formatDate } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";

type LogItem = {
  id: string;
  level: string;
  category: string;
  action: string;
  message: string;
  entity_type: string | null;
  entity_id: string | null;
  details: Record<string, unknown>;
  created_at: string;
};
type ErrorItem = {
  id: string;
  stage: string;
  code: string;
  message: string;
  details: Record<string, unknown>;
  resolved_at: string | null;
  created_at: string;
};
type LogsResponse = { items: LogItem[]; total: number; categories: string[]; errors: ErrorItem[] };

const categoryLabels: Record<string, string> = {
  discovery: "عمليات البحث",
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
  error: "الأخطاء",
};

const levelTone: Record<string, string> = {
  info: "bg-emerald-400",
  warning: "bg-amber-400",
  error: "bg-rose-400",
};

const levelLabel: Record<string, string> = { info: "معلومة", warning: "تحذير", error: "خطأ" };

export default function LogsPage() {
  const [data, setData] = useState<LogsResponse | null>(null);
  const [error, setError] = useState("");
  const [category, setCategory] = useState("");
  const [level, setLevel] = useState("");
  const [tab, setTab] = useState<"logs" | "errors">("logs");
  const [expanded, setExpanded] = useState<string | null>(null);
  const [limit, setLimit] = useState(80);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const params = new URLSearchParams();
      if (category) params.set("category", category);
      if (level) params.set("level", level);
      params.set("limit", String(limit));
      const result = await api<LogsResponse>(`logs?${params.toString()}`);
      setData(result);
      setError("");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [category, level, limit]);

  useEffect(() => {
    load();
    const timer = setInterval(() => load(true), 20000);
    return () => clearInterval(timer);
  }, [load]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="mb-1 text-xs font-semibold text-[#d9b46d]">الشفافية</p>
          <h1 className="flex items-center gap-2.5 text-2xl font-extrabold text-white md:text-3xl"><ScrollText size={25} className="text-[#d9b46d]" /> سجل العمليات</h1>
          <p className="mt-2 max-w-3xl text-sm leading-7 text-slate-400">سجل كامل لعمليات البحث والمقاطع المكتشفة والمستبعدة وأسباب الاستبعاد والمعالجة والنشر ونتائجها.</p>
        </div>
        <button onClick={() => load()} className="btn-ghost btn-sm"><RefreshCw size={14} /> تحديث</button>
      </div>

      {error ? <Notice kind="error">{error}</Notice> : null}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex rounded-xl border border-white/[0.08] bg-white/[0.03] p-1">
          <button onClick={() => setTab("logs")} className={`flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${tab === "logs" ? "bg-[#d9b46d]/20 text-[#efd8a9]" : "text-slate-400 hover:text-white"}`}><CircleDot size={14} /> سجل العمليات</button>
          <button onClick={() => setTab("errors")} className={`flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${tab === "errors" ? "bg-rose-400/15 text-rose-200" : "text-slate-400 hover:text-white"}`}><ServerCrash size={14} /> الأخطاء <span className="mr-0.5 rounded-full bg-black/25 px-1.5 text-[10px]">{data?.errors.length || 0}</span></button>
        </div>
      </div>

      {tab === "logs" ? (
        <>
          <div className="card flex flex-wrap items-center gap-2.5 p-4">
            <span className="flex items-center gap-1.5 text-xs font-semibold text-slate-400"><Filter size={14} /> تصفية:</span>
            <select value={category} onChange={(e) => { setCategory(e.target.value); setLimit(80); }} className="input w-auto min-w-[160px]">
              <option value="">كل الفئات</option>
              {data?.categories.map((c) => <option key={c} value={c}>{categoryLabels[c] || c}</option>)}
            </select>
            <select value={level} onChange={(e) => { setLevel(e.target.value); setLimit(80); }} className="input w-auto min-w-[140px]">
              <option value="">كل المستويات</option>
              <option value="info">معلومة</option>
              <option value="warning">تحذير</option>
              <option value="error">خطأ</option>
            </select>
            {(category || level) ? <button onClick={() => { setCategory(""); setLevel(""); }} className="text-xs text-[#d9b46d] hover:underline">مسح التصفية</button> : null}
            <span className="mr-auto text-[11px] text-slate-500">{data?.total || 0} عملية</span>
          </div>

          <section className="card overflow-hidden">
            {loading && !data ? (
              <div className="flex items-center justify-center gap-2 px-5 py-12 text-slate-400"><Loader2 className="animate-spin text-[#d9b46d]" size={20} /> جارٍ تحميل السجل...</div>
            ) : data?.items.length ? (
              <ul className="divide-y divide-white/[0.05]">
                {data.items.map((item) => (
                  <li key={item.id} className="px-4 py-3.5 md:px-5">
                    <button onClick={() => setExpanded(expanded === item.id ? null : item.id)} className="flex w-full items-start gap-3 text-right">
                      <span className={`mt-2 h-2 w-2 shrink-0 rounded-full ${levelTone[item.level] || "bg-slate-500"}`} />
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-center gap-2">
                          <Badge tone="gold">{categoryLabels[item.category] || item.category}</Badge>
                          <span className="text-[10px] font-semibold text-slate-500">{levelLabel[item.level] || item.level} · {item.action}</span>
                        </span>
                        <span className="mt-1.5 block text-[13px] leading-7 text-slate-200">{item.message}</span>
                        <span className="mt-1 block text-[10px] text-slate-500">{formatDate(item.created_at)}</span>
                      </span>
                      {Object.keys(item.details || {}).length ? <span className="mt-1 text-slate-500">{expanded === item.id ? <ChevronUp size={16} /> : <ChevronDown size={16} />}</span> : null}
                    </button>
                    {expanded === item.id ? (
                      <pre dir="ltr" className="mt-3 max-h-72 overflow-auto rounded-xl border border-white/[0.06] bg-black/30 p-3 text-left text-[11px] leading-5 text-slate-300">{JSON.stringify(item.details, null, 2)}</pre>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <div className="px-5 py-12 text-center text-sm text-slate-500">لا توجد عمليات مطابقة للتصفية.</div>
            )}
            {data && data.items.length < data.total ? (
              <div className="flex justify-center border-t border-white/[0.06] p-4">
                <button onClick={() => setLimit((v) => v + 80)} className="btn-ghost btn-sm">عرض المزيد ({data.total - data.items.length} متبقي)</button>
              </div>
            ) : null}
          </section>
        </>
      ) : (
        <section className="card overflow-hidden">
          {data?.errors.length ? (
            <ul className="divide-y divide-white/[0.05]">
              {data.errors.map((item) => (
                <li key={item.id} className="px-4 py-4 md:px-5">
                  <div className="flex items-start gap-3">
                    <span className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ${item.resolved_at ? "bg-emerald-400/10 text-emerald-300" : "bg-rose-400/10 text-rose-300"}`}>
                      {item.resolved_at ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={item.resolved_at ? "green" : "red"}>{item.resolved_at ? "تمت المعالجة" : "غير محلول"}</Badge>
                        <span className="text-[10px] font-semibold text-slate-500" dir="ltr">{item.stage} / {item.code}</span>
                      </div>
                      <p className="mt-1.5 text-[13px] leading-7 text-slate-200">{item.message}</p>
                      <p className="mt-1 text-[10px] text-slate-500">{formatDate(item.created_at)}{item.resolved_at ? ` · أُغلق: ${formatDate(item.resolved_at)}` : ""}</p>
                      {Object.keys(item.details || {}).length ? (
                        <details className="mt-2">
                          <summary className="cursor-pointer text-[11px] text-slate-500 hover:text-slate-300">تفاصيل تقنية</summary>
                          <pre dir="ltr" className="mt-2 max-h-56 overflow-auto rounded-xl border border-white/[0.06] bg-black/30 p-3 text-left text-[11px] leading-5 text-slate-300">{JSON.stringify(item.details, null, 2)}</pre>
                        </details>
                      ) : null}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <div className="flex flex-col items-center px-5 py-14 text-center">
              <CheckCircle2 size={30} className="mb-3 text-emerald-400" />
              <p className="text-sm text-slate-300">لا توجد أخطاء مسجلة.</p>
              <p className="mt-1 text-xs text-slate-500">أي فشل في الاكتشاف أو المعالجة أو النشر سيظهر هنا مع سببه.</p>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
