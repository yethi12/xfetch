"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  ResolvedMedia,
  buildCleanFilename,
  buildDownloadUrl,
  formatDuration,
  formatFileSize,
  resolveVideo,
} from "@/lib/api";

export default function HomePage() {
  const [url, setUrl] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hint, setHint] = useState<string | null>(null);
  const [media, setMedia] = useState<ResolvedMedia | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const resetViewState = useCallback(() => {
    setUrl("");
    setMedia(null);
    setError(null);
    setHint(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
    setTimeout(() => {
      inputRef.current?.focus();
    }, 100);
  }, []);

  useEffect(() => {
    function handlePopState(event: PopStateEvent) {
      if (event.state?.xfetchView !== "result") {
        resetViewState();
      }
    }

    window.addEventListener("popstate", handlePopState);
    return () => {
      window.removeEventListener("popstate", handlePopState);
    };
  }, [resetViewState]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setHint(null);
    setError(null);

    const trimmed = url.trim();
    if (!trimmed) {
      setError("Please paste an X or Twitter post link first.");
      inputRef.current?.focus();
      return;
    }

    setIsLoading(true);
    setMedia(null);

    try {
      const result = await resolveVideo(trimmed);
      setMedia(result);
      if (window.history.state?.xfetchView !== "result") {
        window.history.pushState(
          { xfetchView: "result" },
          "",
          window.location.pathname
        );
      }
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : "We couldn't get that video right now. Please try again.";
      setError(message);
    } finally {
      setIsLoading(false);
    }
  }

  async function handlePaste() {
    setError(null);
    setHint(null);

    try {
      if (navigator.clipboard && navigator.clipboard.readText) {
        const text = await navigator.clipboard.readText();
        if (text.trim()) {
          setUrl(text.trim());
          inputRef.current?.focus();
          return;
        }
        setHint("Your clipboard looks empty. Copy a post link first.");
        inputRef.current?.focus();
        return;
      }
    } catch {
      // Clipboard access denied or unavailable; fall through to friendly hint.
    }

    inputRef.current?.focus();
    setHint("Tap the link box and paste with Ctrl+V or long-press.");
  }

  function handleClear() {
    setUrl("");
    setError(null);
    setHint(null);
    inputRef.current?.focus();
  }

  function handleReset() {
    if (window.history.state?.xfetchView === "result") {
      window.history.back();
      return;
    }
    resetViewState();
  }

  const bestVariant = media?.variants[0] ?? null;
  const durationText = formatDuration(media?.duration);

  return (
    <div className="min-h-screen flex flex-col">
      {/* Minimal Navbar */}
      <header className="w-full">
        <div className="mx-auto max-w-4xl px-5 sm:px-6 h-16 flex items-center justify-between">
          <Link
            href="/"
            onClick={(e) => {
              if (media || error || url) {
                e.preventDefault();
                handleReset();
              }
            }}
            className="inline-flex items-center gap-2.5 text-zinc-950 font-semibold tracking-tight text-lg"
          >
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-zinc-950 text-white shadow-sm">
              <svg
                aria-hidden="true"
                viewBox="0 0 24 24"
                className="h-4 w-4"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.4"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M12 4v11" />
                <path d="m7 11 5 5 5-5" />
                <path d="M5 20h14" />
              </svg>
            </span>
            <span>XFetch</span>
          </Link>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 w-full">
        {/* Hero */}
        <section className="mx-auto max-w-2xl px-5 sm:px-6 pt-12 sm:pt-20 pb-12 sm:pb-16 text-center">
          <h1 className="text-3xl sm:text-5xl font-bold tracking-tight text-zinc-950 leading-[1.12]">
            Download X / Twitter Videos &amp; GIFs
          </h1>
          <p className="mt-4 text-base sm:text-lg text-zinc-600">
            Saves as real MP4 files—ready to share on WhatsApp.
          </p>

          {/* Input Form */}
          <form onSubmit={handleSubmit} className="mt-8 sm:mt-10" noValidate>
            <div className="flex flex-col sm:flex-row sm:items-center gap-2.5 rounded-2xl bg-white p-2 border border-zinc-200/90 shadow-[0_8px_30px_rgb(0,0,0,0.04)] focus-within:border-zinc-400 focus-within:ring-4 focus-within:ring-zinc-950/5 transition">
              <div className="relative flex-1 flex items-center min-w-0">
                <input
                  ref={inputRef}
                  type="url"
                  inputMode="url"
                  autoComplete="off"
                  spellCheck={false}
                  value={url}
                  onChange={(e) => {
                    setUrl(e.target.value);
                    if (error) setError(null);
                    if (hint) setHint(null);
                  }}
                  placeholder="Paste an X or Twitter post link..."
                  aria-label="X or Twitter post link"
                  disabled={isLoading}
                  className="w-full h-12 sm:h-13 pl-3.5 pr-28 bg-transparent text-zinc-950 placeholder:text-zinc-400 text-[15px] sm:text-base focus:outline-none disabled:opacity-60"
                />

                <div className="absolute right-1.5 flex items-center gap-1">
                  {url && !isLoading && (
                    <button
                      type="button"
                      onClick={handleClear}
                      aria-label="Clear link"
                      className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-zinc-400 hover:text-zinc-700 hover:bg-zinc-100 transition cursor-pointer"
                    >
                      <svg
                        aria-hidden="true"
                        viewBox="0 0 24 24"
                        className="h-4 w-4"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2.2"
                        strokeLinecap="round"
                      >
                        <path d="M18 6 6 18" />
                        <path d="m6 6 12 12" />
                      </svg>
                    </button>
                  )}

                  <button
                    type="button"
                    onClick={handlePaste}
                    disabled={isLoading}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium text-zinc-700 bg-zinc-100 hover:bg-zinc-200/80 active:scale-[0.98] transition cursor-pointer disabled:opacity-50"
                  >
                    <svg
                      aria-hidden="true"
                      viewBox="0 0 24 24"
                      className="h-3.5 w-3.5"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    >
                      <rect x="9" y="9" width="13" height="13" rx="2" />
                      <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
                    </svg>
                    Paste
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={isLoading}
                className="h-12 sm:h-13 px-6 sm:px-7 rounded-xl bg-zinc-950 text-white text-[15px] font-semibold hover:bg-zinc-800 active:scale-[0.99] transition whitespace-nowrap inline-flex items-center justify-center gap-2 cursor-pointer disabled:opacity-70 disabled:cursor-not-allowed"
              >
                {isLoading ? (
                  <>
                    <span className="h-4 w-4 rounded-full border-2 border-white/30 border-t-white animate-spin" />
                    <span>Getting...</span>
                  </>
                ) : (
                  "Get Video"
                )}
              </button>
            </div>
          </form>

          {/* Clipboard hint */}
          {hint && !error && (
            <p className="mt-3 text-sm text-zinc-500">{hint}</p>
          )}

          {/* Friendly Error */}
          {error && (
            <div
              role="alert"
              className="mt-4 inline-flex items-center gap-2 rounded-xl bg-red-50 border border-red-200/80 px-4 py-2.5 text-sm text-red-700 text-left"
            >
              <svg
                aria-hidden="true"
                viewBox="0 0 24 24"
                className="h-4 w-4 shrink-0"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <circle cx="12" cy="12" r="10" />
                <path d="M12 8v4" />
                <path d="M12 16h.01" />
              </svg>
              <span>{error}</span>
            </div>
          )}

          {/* Loading Skeleton */}
          {isLoading && (
            <div className="mt-10 text-left">
              <div className="flex items-center justify-center gap-2 mb-4 text-sm font-medium text-zinc-600">
                <span className="h-3.5 w-3.5 rounded-full border-2 border-zinc-300 border-t-zinc-800 animate-spin" />
                <span>Getting your video...</span>
              </div>
              <div className="rounded-2xl bg-white border border-zinc-200 overflow-hidden shadow-[0_8px_30px_rgb(0,0,0,0.04)]">
                <div className="w-full aspect-video skeleton-shimmer" />
                <div className="p-5 sm:p-6 space-y-4">
                  <div className="flex items-center justify-between gap-4">
                    <div className="h-4 w-36 rounded-md skeleton-shimmer" />
                    <div className="h-5 w-12 rounded-full skeleton-shimmer" />
                  </div>
                  <div className="space-y-2">
                    <div className="h-3.5 w-full rounded-md skeleton-shimmer" />
                    <div className="h-3.5 w-3/4 rounded-md skeleton-shimmer" />
                  </div>
                  <div className="pt-2 space-y-2.5">
                    <div className="h-12 w-full rounded-xl skeleton-shimmer" />
                    <div className="h-11 w-full rounded-xl skeleton-shimmer" />
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Result Card */}
          {media && bestVariant && !isLoading && (
            <div className="mt-10 text-left">
              <div className="rounded-2xl bg-white border border-zinc-200 overflow-hidden shadow-[0_12px_40px_rgb(0,0,0,0.06)]">
                {/* Inline Video Preview */}
                <div className="bg-black flex items-center justify-center">
                  <video
                    controls
                    playsInline
                    preload="metadata"
                    poster={media.thumbnail ?? undefined}
                    src={bestVariant.url}
                    className="w-full max-h-[420px] object-contain"
                  />
                </div>

                {/* Details + Downloads */}
                <div className="p-5 sm:p-6">
                  <div className="flex items-start justify-between gap-3">
                    <p className="text-sm font-semibold text-zinc-950 truncate">
                      {media.author}
                    </p>
                    {durationText && (
                      <span className="shrink-0 rounded-full bg-zinc-100 px-2.5 py-0.5 text-xs font-medium text-zinc-600 tabular-nums">
                        {durationText}
                      </span>
                    )}
                  </div>

                  {media.title && (
                    <p className="mt-1.5 text-sm text-zinc-600 leading-relaxed line-clamp-2">
                      {media.title}
                    </p>
                  )}

                  {/* Quality Download Buttons */}
                  <div className="mt-5 flex flex-col gap-2.5">
                    {media.variants.map((variant, index) => {
                      const isPrimary = index === 0;
                      const sizeLabel = formatFileSize(variant.filesize_bytes);
                      const cleanName = buildCleanFilename(
                        media.author,
                        media.tweet_id,
                        variant.label
                      );
                      const downloadHref = buildDownloadUrl(
                        variant.url,
                        cleanName,
                        Boolean(media.is_gif)
                      );

                      return (
                        <a
                          key={`${variant.label}-${variant.url}`}
                          href={downloadHref}
                          download={cleanName}
                          className={`w-full h-12 rounded-xl px-4 inline-flex items-center justify-between text-sm font-semibold transition active:scale-[0.99] ${
                            isPrimary
                              ? "bg-zinc-950 text-white hover:bg-zinc-800 shadow-sm"
                              : "bg-white text-zinc-900 border border-zinc-200 hover:bg-zinc-50 hover:border-zinc-300"
                          }`}
                        >
                          <span className="inline-flex items-center gap-2">
                            <svg
                              aria-hidden="true"
                              viewBox="0 0 24 24"
                              className="h-4 w-4 shrink-0"
                              fill="none"
                              stroke="currentColor"
                              strokeWidth="2.2"
                              strokeLinecap="round"
                              strokeLinejoin="round"
                            >
                              <path d="M12 4v11" />
                              <path d="m7 11 5 5 5-5" />
                              <path d="M5 20h14" />
                            </svg>
                            <span>Download {variant.label}</span>
                          </span>
                          {sizeLabel && (
                            <span
                              className={`text-xs font-medium tabular-nums px-2 py-0.5 rounded-md ${
                                isPrimary
                                  ? "bg-white/15 text-white"
                                  : "bg-zinc-100 text-zinc-600"
                              }`}
                            >
                              {sizeLabel}
                            </span>
                          )}
                        </a>
                      );
                    })}
                  </div>

                  {/* WhatsApp Badge */}
                  <div className="mt-4 flex items-center justify-center gap-1.5 text-xs font-medium text-emerald-700">
                    <svg
                      aria-hidden="true"
                      viewBox="0 0 24 24"
                      className="h-3.5 w-3.5"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2.4"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    >
                      <path d="M20 6 9 17l-5-5" />
                    </svg>
                    <span>Ready for WhatsApp (MP4)</span>
                  </div>

                  {/* Reset Action */}
                  <div className="mt-5 pt-4 border-t border-zinc-100 flex justify-center">
                    <button
                      type="button"
                      onClick={handleReset}
                      className="text-sm font-medium text-zinc-500 hover:text-zinc-900 transition cursor-pointer"
                    >
                      Download Another
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}
        </section>

        {/* How It Works (Below the fold) */}
        <section className="mx-auto max-w-3xl px-5 sm:px-6 pt-6 sm:pt-12 pb-16 sm:pb-20">
          <div className="border-t border-zinc-200/80 pt-12 sm:pt-14">
            <h2 className="text-center text-sm font-semibold uppercase tracking-wider text-zinc-400">
              How it works
            </h2>
            <div className="mt-8 grid grid-cols-1 sm:grid-cols-3 gap-4 sm:gap-5">
              <div className="rounded-2xl bg-white border border-zinc-200/80 p-5 text-center sm:text-left">
                <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-zinc-100 text-xs font-bold text-zinc-800">
                  1
                </span>
                <h3 className="mt-3 text-[15px] font-semibold text-zinc-950">
                  Copy the link
                </h3>
                <p className="mt-1 text-sm text-zinc-500">
                  Tap Share on any public X or Twitter video post and copy the
                  link.
                </p>
              </div>

              <div className="rounded-2xl bg-white border border-zinc-200/80 p-5 text-center sm:text-left">
                <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-zinc-100 text-xs font-bold text-zinc-800">
                  2
                </span>
                <h3 className="mt-3 text-[15px] font-semibold text-zinc-950">
                  Paste it above
                </h3>
                <p className="mt-1 text-sm text-zinc-500">
                  Tap Paste and hit Get Video to see your preview and quality
                  options.
                </p>
              </div>

              <div className="rounded-2xl bg-white border border-zinc-200/80 p-5 text-center sm:text-left">
                <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-zinc-100 text-xs font-bold text-zinc-800">
                  3
                </span>
                <h3 className="mt-3 text-[15px] font-semibold text-zinc-950">
                  Save as MP4
                </h3>
                <p className="mt-1 text-sm text-zinc-500">
                  Download your video as a real MP4 file, ready to send on
                  WhatsApp.
                </p>
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Minimal Footer */}
      <footer className="w-full border-t border-zinc-200/70">
        <div className="mx-auto max-w-4xl px-5 sm:px-6 py-6 flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-zinc-400">
          <span className="font-medium text-zinc-500">XFetch</span>
          <span>For public X / Twitter videos &amp; GIFs. Saved as MP4.</span>
        </div>
      </footer>
    </div>
  );
}
