import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Wolf Capital | Overview", template: "%s | Wolf Capital" },
  description:
    "Your private investment research and financial planning workspace.",
  robots: { index: false, follow: false },
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en-GB">
      <body>
        {children}
      </body>
    </html>
  );
}
