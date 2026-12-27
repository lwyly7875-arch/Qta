"use client";

import { Eye, EyeOff, LockKeyhole, Mail, Sparkles } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      const response = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(typeof data.detail === "string" ? data.detail : "البريد الإلكتروني أو كلمة المرور غير صحيحة");
        return;
      }
      router.replace("/");
      router.refresh();
    } catch {
      setError("تعذر الاتصال بالخدمة. حاول مرة أخرى.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="pattern-bg relative flex min-h-screen items-center justify-center overflow-hidden px-4 py-10">
      <div className="pointer-events-none absolute -top-40 right-1/4 h-[420px] w-[420px] rounded-full bg-emerald-500/10 blur-[110px]" />
      <div className="pointer-events-none absolute -bottom-44 left-1/4 h-[420px] w-[420px] rounded-full bg-[#d9b46d]/10 blur-[120px]" />

      <div className="animate-fade-up relative w-full max-w-md">
        <div className="mb-7 text-center">
          <div className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-2xl border border-[#d9b46d]/35 bg-gradient-to-br from-[#173c33] to-[#0a1b18] text-[#e6c88d] shadow-[0_18px_50px_rgba(0,0,0,0.4)]">
            <Sparkles size={30} />
          </div>
          <h1 className="quran text-4xl font-bold gold-text">Quran TikTok Agent</h1>
          <p className="mt-2 text-sm leading-7 text-slate-400">وكيل ذكي لاكتشاف التلاوات وتجهيزها وجدولتها</p>
        </div>

        <form onSubmit={submit} className="card p-6 md:p-8">
          <div className="mb-5">
            <h2 className="text-xl font-bold text-white">تسجيل الدخول</h2>
            <p className="mt-1 text-xs leading-6 text-slate-500">لوحة التحكم محمية. استخدم حساب المدير.</p>
          </div>

          {error ? (
            <div className="mb-4 rounded-xl border border-rose-400/25 bg-rose-400/10 px-4 py-3 text-sm leading-6 text-rose-200" role="alert">
              {error}
            </div>
          ) : null}

          <label className="label" htmlFor="email">البريد الإلكتروني</label>
          <div className="relative mb-4">
            <Mail size={17} className="pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-slate-500" />
            <input
              id="email"
              type="email"
              dir="ltr"
              autoComplete="username"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="input pr-10 text-left"
              placeholder="admin@example.com"
            />
          </div>

          <label className="label" htmlFor="password">كلمة المرور</label>
          <div className="relative mb-6">
            <LockKeyhole size={17} className="pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-slate-500" />
            <input
              id="password"
              type={showPassword ? "text" : "password"}
              dir="ltr"
              autoComplete="current-password"
              required
              minLength={6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="input px-10 text-left"
              placeholder="••••••••••"
            />
            <button
              type="button"
              onClick={() => setShowPassword((v) => !v)}
              className="absolute left-3 top-1/2 -translate-y-1/2 rounded-md p-1 text-slate-500 transition hover:text-slate-200"
              aria-label={showPassword ? "إخفاء كلمة المرور" : "إظهار كلمة المرور"}
            >
              {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
            </button>
          </div>

          <button type="submit" disabled={loading} className="btn-gold w-full py-3">
            {loading ? "جارٍ التحقق..." : "دخول إلى لوحة التحكم"}
          </button>

          <div className="mt-6 rounded-xl border border-white/[0.06] bg-white/[0.025] px-4 py-3 text-[11px] leading-6 text-slate-500">
            لا يتم تخزين كلمات مرور TikTok هنا. النشر الرسمي يتم فقط عبر TikTok Login Kit وContent Posting API بعد موافقة صريحة على كل منشور.
          </div>
        </form>

        <p className="mt-5 text-center text-[11px] text-slate-600">
          Quran TikTok Agent · إدارة محتوى قرآنية مسؤولة
        </p>
      </div>
    </main>
  );
}
