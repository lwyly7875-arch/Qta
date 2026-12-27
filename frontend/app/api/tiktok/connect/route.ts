import { NextRequest, NextResponse } from "next/server";

const backend = () => process.env.BACKEND_URL || "http://127.0.0.1:8000";

export async function GET(request: NextRequest) {
  const token = request.cookies.get("qta_session")?.value;
  const settingsUrl = new URL("/settings", request.url);
  if (!token) return NextResponse.redirect(new URL("/login", request.url));
  try {
    const upstream = await fetch(`${backend()}/api/v1/tiktok/connect-url`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    const data = await upstream.json().catch(() => ({}));
    if (!upstream.ok || !data.authorization_url) {
      settingsUrl.searchParams.set("tiktok", "error");
      settingsUrl.searchParams.set("reason", data.detail || "config_missing");
      return NextResponse.redirect(settingsUrl);
    }
    return NextResponse.redirect(data.authorization_url);
  } catch {
    settingsUrl.searchParams.set("tiktok", "error");
    settingsUrl.searchParams.set("reason", "backend_unavailable");
    return NextResponse.redirect(settingsUrl);
  }
}
