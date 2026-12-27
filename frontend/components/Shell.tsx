"use client";

import {
  CalendarDays,
  LayoutDashboard,
  LibraryBig,
  LogOut,
  Mic2,
  ScrollText,
  Settings2,
  Sparkles,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

type User = { id: string; email: string; full_name: string; role: string };

const navItems = [
  { href: "/", label: "الرئيسية", icon: LayoutDashboard },
  { href: "/library", label: "مكتبة المقاطع", icon: LibraryBig },
  { href: "/schedule", label: "جدول النشر", icon: CalendarDays },
  { href: "/reciters", label: "إدارة القراء", icon: Mic2 },
  { href: "/settings", label: "الإعدادات", icon: Settings2 },
  { href: "/logs", label: "سجل العمليات", icon: ScrollText },
];

function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname.startsWith(href);
}

export default function Shell({ user, children }: { user: User; children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [loggingOut, setLoggingOut] = useState(false);

  async function logout() {
    setLoggingOut(true);
    try {
      await fetch("/api/auth/logout", { method: "POST" });
    } finally {
      router.replace("/login");
      router.refresh();
    }
  }

  return (
    <div className="min-h-screen lg:flex">
      <aside className="sticky top-0 hidden h-screen w-72 shrink-0 flex-col border-l border-white/[0.06] bg-[#061210]/80 p-5 backdrop-blur-xl lg:flex">
        <Link href="/" className="flex items-center gap-3 px-1 py-2">
          <span className="relative flex h-12 w-12 items-center justify-center rounded-2xl border border-[#d9b46d]/35 bg-gradient-to-br from-[#173c33] to-[#0a1b18] text-[#e6c88d] shadow-[0_8px_24px_rgba(0,0,0,0.3)]">
            <Sparkles size={22} />
          </span>
          <span>
            <span className="quran block text-xl font-bold leading-tight gold-text">Quran TikTok</span>
            <span className="mt-0.5 block text-[10px] font-semibold tracking-[0.2em] text-slate-500">AGENT · وكيل التلاوات</span>
          </span>
        </Link>

        <div className="glass-line my-5" />

        <nav className="flex flex-1 flex-col gap-1.5">
          {navItems.map((item) => {
            const active = isActive(pathname, item.href);
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`group flex items-center gap-3 rounded-xl px-3.5 py-3 text-sm font-medium transition ${
                  active
                    ? "border border-[#d9b46d]/25 bg-gradient-to-l from-[#d9b46d]/15 to-transparent text-[#f0d8a7] shadow-inner"
                    : "border border-transparent text-slate-400 hover:bg-white/[0.04] hover:text-slate-100"
                }`}
              >
                <Icon size={19} className={active ? "text-[#e6c88d]" : "text-slate-500 transition group-hover:text-slate-300"} />
                <span>{item.label}</span>
                {active ? <span className="mr-auto h-1.5 w-1.5 rounded-full bg-[#e6c88d] shadow-[0_0_10px_#e6c88d]" /> : null}
              </Link>
            );
          })}
        </nav>

        <div className="card-soft mt-4 p-3.5">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-[#d9b46d]/25 bg-[#d9b46d]/10 text-sm font-bold text-[#e6c88d]">
              {user.full_name?.trim().charAt(0) || "م"}
            </span>
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-slate-100">{user.full_name || "مدير الوكيل"}</p>
              <p className="truncate text-[11px] text-slate-500" dir="ltr">{user.email}</p>
            </div>
          </div>
          <button onClick={logout} disabled={loggingOut} className="btn-ghost btn-sm mt-3 w-full">
            <LogOut size={14} />
            {loggingOut ? "جارٍ الخروج..." : "تسجيل الخروج"}
          </button>
        </div>
        <p className="mt-3 px-1 text-center text-[10px] leading-5 text-slate-600">نشر رسمي فقط عبر TikTok API · دون كشط أو أتمتة دخول</p>
      </aside>

      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-white/[0.06] bg-[#061210]/85 px-4 py-3 backdrop-blur-xl lg:hidden">
          <Link href="/" className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-[#d9b46d]/30 bg-[#0f2a24] text-[#e6c88d]">
              <Sparkles size={18} />
            </span>
            <span className="quran text-lg font-bold gold-text">Quran TikTok Agent</span>
          </Link>
          <button onClick={logout} className="rounded-lg p-2 text-slate-400 hover:bg-white/10 hover:text-white" aria-label="تسجيل الخروج">
            <LogOut size={18} />
          </button>
        </header>

        <div className="border-b border-white/[0.05] bg-[#061210]/50 px-3 py-2 lg:hidden">
          <div className="flex gap-1 overflow-x-auto pb-1">
            {navItems.map((item) => {
              const active = isActive(pathname, item.href);
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-medium ${
                    active ? "bg-[#d9b46d]/15 text-[#efd8a9]" : "text-slate-400"
                  }`}
                >
                  <Icon size={14} />
                  {item.label}
                </Link>
              );
            })}
          </div>
        </div>

        <main className="mx-auto w-full max-w-[1480px] p-4 pb-14 md:p-7 lg:p-8">{children}</main>
      </div>
    </div>
  );
}
