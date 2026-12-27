import { NextResponse } from "next/server";

const backend = () => process.env.BACKEND_URL || "http://127.0.0.1:8000";

export async function POST(request: Request) {
  let body: { email?: string; password?: string };
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "طلب غير صالح" }, { status: 400 });
  }
  try {
    const upstream = await fetch(`${backend()}/api/v1/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: body.email, password: body.password }),
      cache: "no-store",
    });
    const data = await upstream.json().catch(() => ({}));
    if (!upstream.ok) {
      return NextResponse.json({ detail: data.detail || "تعذر تسجيل الدخول" }, { status: upstream.status });
    }
    const response = NextResponse.json({ user: data.user });
    response.cookies.set("qta_session", data.access_token, {
      httpOnly: true,
      sameSite: "lax",
      secure: process.env.NODE_ENV === "production",
      path: "/",
      maxAge: Number(data.expires_in) || 43200,
    });
    return response;
  } catch {
    return NextResponse.json({ detail: "تعذر الاتصال بالخادم الخلفي. تأكد من تشغيله." }, { status: 503 });
  }
}
