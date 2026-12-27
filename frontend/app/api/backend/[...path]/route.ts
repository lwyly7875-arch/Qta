import { NextRequest } from "next/server";

export const dynamic = "force-dynamic";

const backend = () => process.env.BACKEND_URL || "http://127.0.0.1:8000";
const FORWARD_RESPONSE_HEADERS = [
  "content-type",
  "content-disposition",
  "content-length",
  "content-range",
  "accept-ranges",
  "cache-control",
  "etag",
  "last-modified",
];

async function proxy(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  if (!path?.length || path.some((part) => part === ".." || part.includes("/") || part.includes("\\"))) {
    return Response.json({ detail: "مسار غير صالح" }, { status: 400 });
  }
  const token = request.cookies.get("qta_session")?.value;
  if (!token) {
    return Response.json({ detail: "مطلوب تسجيل الدخول" }, { status: 401 });
  }
  const target = new URL(`${backend()}/api/v1/${path.map(encodeURIComponent).join("/")}`);
  target.search = request.nextUrl.search;

  const headers = new Headers();
  headers.set("Authorization", `Bearer ${token}`);
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("Content-Type", contentType);
  const range = request.headers.get("range");
  if (range) headers.set("Range", range);

  let body: ArrayBuffer | undefined;
  if (!["GET", "HEAD"].includes(request.method)) {
    body = await request.arrayBuffer();
  }

  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body: body && body.byteLength > 0 ? body : undefined,
      redirect: "manual",
      cache: "no-store",
    });
    const responseHeaders = new Headers();
    for (const name of FORWARD_RESPONSE_HEADERS) {
      const value = upstream.headers.get(name);
      if (value) responseHeaders.set(name, value);
    }
    if (upstream.status === 204 || request.method === "HEAD") {
      return new Response(null, { status: upstream.status, headers: responseHeaders });
    }
    return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
  } catch {
    return Response.json({ detail: "تعذر الاتصال بالخادم الخلفي. تأكد من تشغيل FastAPI." }, { status: 502 });
  }
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
export const PUT = proxy;
export const DELETE = proxy;
