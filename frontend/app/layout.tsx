import type { Metadata, Viewport } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Quran TikTok Agent",
  description: "وكيل ذكي لاكتشاف تلاوات القرآن الكريم وتجهيزها وجدولة نشرها",
};

export const viewport: Viewport = {
  themeColor: "#050d0c",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ar" dir="rtl">
      <body>{children}</body>
    </html>
  );
}
