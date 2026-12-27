import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import Shell from "@/components/Shell";

export const dynamic = "force-dynamic";

type User = { id: string; email: string; full_name: string; role: string };

async function getMe(token: string): Promise<User | null> {
  const backend = process.env.BACKEND_URL || "http://127.0.0.1:8000";
  try {
    const response = await fetch(`${backend}/api/v1/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (!response.ok) return null;
    return (await response.json()) as User;
  } catch {
    return null;
  }
}

export default async function PanelLayout({ children }: { children: ReactNode }) {
  const cookieStore = await cookies();
  const token = cookieStore.get("qta_session")?.value;
  if (!token) redirect("/login");
  const user = await getMe(token);
  if (!user) redirect("/login");
  return <Shell user={user}>{children}</Shell>;
}
