export type ApiError = Error & { status?: number };

function formatDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => (typeof item === "object" && item && "msg" in item ? String((item as { msg: unknown }).msg) : String(item)))
      .join("؛ ");
  }
  if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
  return "حدث خطأ غير متوقع";
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  let response: Response;
  try {
    response = await fetch(`/api/backend/${path.replace(/^\/+/, "")}`, {
      ...options,
      headers,
      cache: "no-store",
    });
  } catch {
    const error = new Error("تعذر الاتصال بالخادم. تأكد من أن الخدمة الخلفية تعمل.") as ApiError;
    error.status = 0;
    throw error;
  }
  if (response.status === 401 && typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
    window.location.href = "/login";
    throw new Error("انتهت الجلسة. سجّل الدخول مرة أخرى.");
  }
  if (!response.ok) {
    let detail: unknown = "";
    try {
      const data = await response.json();
      detail = data.detail ?? data.message ?? data;
    } catch {
      detail = response.statusText;
    }
    const error = new Error(formatDetail(detail)) as ApiError;
    error.status = response.status;
    throw error;
  }
  if (response.status === 204) return undefined as T;
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/json")) return (await response.text()) as T;
  return (await response.json()) as T;
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return "حدث خطأ غير متوقع";
}

export function mediaUrl(path: string | null | undefined): string {
  if (!path) return "";
  return path.startsWith("/api/") ? `/api/backend/${path.replace(/^\/api\/v1\//, "")}` : path;
}
