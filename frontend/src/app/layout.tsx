import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "XFetch — Download X / Twitter Videos & GIFs as MP4",
  description:
    "Download public X and Twitter videos and GIFs as real MP4 files—fast, clean, and ready to share on WhatsApp.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full bg-[#FAFAFA] text-zinc-950 font-sans selection:bg-zinc-900 selection:text-white">
        {children}
      </body>
    </html>
  );
}
