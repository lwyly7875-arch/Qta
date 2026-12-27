"use client";

import { X } from "lucide-react";
import type { ReactNode } from "react";

export type Tone = "gold" | "green" | "red" | "amber" | "slate" | "blue" | "violet";

const toneClasses: Record<Tone, string> = {
  gold: "border-[#d9b46d]/30 bg-[#d9b46d]/10 text-[#ecd3a0]",
  green: "border-emerald-400/25 bg-emerald-400/10 text-emerald-300",
  red: "border-rose-400/25 bg-rose-400/10 text-rose-300",
  amber: "border-amber-400/25 bg-amber-400/10 text-amber-300",
  slate: "border-white/10 bg-white/[0.04] text-slate-300",
  blue: "border-sky-400/25 bg-sky-400/10 text-sky-300",
  violet: "border-violet-400/25 bg-violet-400/10 text-violet-300",
};

export function Badge({ tone = "slate", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`badge ${toneClasses[tone]}`}>{children}</span>;
}

export const rightsLabels: Record<string, { label: string; tone: Tone }> = {
  allowed: { label: "مسموح بالاستخدام", tone: "green" },
  needs_permission: { label: "يحتاج إلى إذن", tone: "amber" },
  not_allowed: { label: "غير مسموح", tone: "red" },
  unknown: { label: "غير معروف", tone: "slate" },
};

export const videoStatusLabels: Record<string, { label: string; tone: Tone }> = {
  discovered: { label: "مكتشف", tone: "slate" },
  eligible: { label: "مؤهل", tone: "green" },
  needs_permission: { label: "بانتظار الحقوق", tone: "amber" },
  rejected: { label: "مستبعد", tone: "red" },
  selected: { label: "مختار", tone: "blue" },
  processing: { label: "قيد المعالجة", tone: "violet" },
  processed: { label: "جاهز", tone: "green" },
  failed: { label: "فشل", tone: "red" },
};

export const postStatusLabels: Record<string, { label: string; tone: Tone }> = {
  awaiting_approval: { label: "بانتظار الموافقة", tone: "amber" },
  approved: { label: "معتمد", tone: "blue" },
  publishing: { label: "جارٍ النشر", tone: "violet" },
  published: { label: "منشور", tone: "green" },
  failed: { label: "فشل", tone: "red" },
  skipped: { label: "متخطى", tone: "slate" },
};

export const processingStatusLabels: Record<string, { label: string; tone: Tone }> = {
  queued: { label: "في الانتظار", tone: "slate" },
  processing: { label: "قيد المعالجة", tone: "violet" },
  ready: { label: "جاهز", tone: "green" },
  failed: { label: "فشل", tone: "red" },
};

export function RightsBadge({ status }: { status: string }) {
  const item = rightsLabels[status] || { label: status, tone: "slate" as Tone };
  return <Badge tone={item.tone}>{item.label}</Badge>;
}

export function PostBadge({ status }: { status: string }) {
  const item = postStatusLabels[status] || { label: status, tone: "slate" as Tone };
  return <Badge tone={item.tone}>{item.label}</Badge>;
}

export function VideoStatusBadge({ status }: { status: string }) {
  const item = videoStatusLabels[status] || { label: status, tone: "slate" as Tone };
  return <Badge tone={item.tone}>{item.label}</Badge>;
}

export function PageHeader({
  title,
  subtitle,
  action,
  icon,
}: {
  title: string;
  subtitle?: string;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <div className="flex items-center gap-2.5">
          {icon ? <span className="text-[#d9b46d]">{icon}</span> : null}
          <h1 className="text-2xl font-extrabold tracking-tight text-white md:text-3xl">{title}</h1>
        </div>
        {subtitle ? <p className="mt-2 max-w-3xl text-sm leading-7 text-slate-400">{subtitle}</p> : null}
      </div>
      {action ? <div className="flex flex-wrap items-center gap-2">{action}</div> : null}
    </div>
  );
}

export function Modal({
  open,
  title,
  onClose,
  children,
  wide = false,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4" role="dialog" aria-modal="true">
      <button aria-label="إغلاق" className="absolute inset-0 cursor-default bg-black/70 backdrop-blur-sm" onClick={onClose} />
      <div className={`card animate-fade-up relative max-h-[90vh] w-full overflow-y-auto p-5 md:p-6 ${wide ? "max-w-3xl" : "max-w-xl"}`}>
        <div className="mb-5 flex items-center justify-between gap-4">
          <h2 className="text-lg font-bold text-white">{title}</h2>
          <button onClick={onClose} className="rounded-lg p-1.5 text-slate-400 transition hover:bg-white/10 hover:text-white" aria-label="إغلاق">
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Notice({ kind = "info", children }: { kind?: "info" | "error" | "success" | "warning"; children: ReactNode }) {
  const classes = {
    info: "border-sky-400/20 bg-sky-400/[0.07] text-sky-100",
    error: "border-rose-400/25 bg-rose-400/[0.08] text-rose-100",
    success: "border-emerald-400/25 bg-emerald-400/[0.08] text-emerald-100",
    warning: "border-amber-400/25 bg-amber-400/[0.08] text-amber-100",
  }[kind];
  return <div className={`rounded-xl border px-4 py-3 text-sm leading-7 ${classes}`}>{children}</div>;
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (value: boolean) => void; label?: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={`relative h-6 w-11 shrink-0 rounded-full border transition ${checked ? "border-emerald-400/40 bg-emerald-500/80" : "border-white/10 bg-white/10"}`}
    >
      <span className="absolute rounded-full bg-white shadow transition-all" style={{ width: 18, height: 18, top: 2, right: checked ? 2 : 22 }} />
    </button>
  );
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("ar-SA-u-ca-gregory", {
    timeZone: "Asia/Riyadh",
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export function formatShortDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("ar-SA-u-ca-gregory", {
    timeZone: "Asia/Riyadh",
    day: "numeric",
    month: "short",
  }).format(date);
}

export function formatBytes(bytes: number | null | undefined): string {
  if (!bytes) return "—";
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} ك.ب`;
  return `${(bytes / 1024 / 1024).toFixed(1)} م.ب`;
}
