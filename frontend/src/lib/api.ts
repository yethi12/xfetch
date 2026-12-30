export interface VideoVariant {
  label: string;
  url: string;
  width: number | null;
  height: number | null;
  filesize_bytes: number | null;
}

export interface ResolvedMedia {
  tweet_id: string;
  title: string;
  author: string;
  thumbnail: string | null;
  duration: number | null;
  is_gif?: boolean;
  variants: VideoVariant[];
}

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export async function resolveVideo(postUrl: string): Promise<ResolvedMedia> {
  const trimmed = postUrl.trim();
  if (!trimmed) {
    throw new Error("Please paste an X or Twitter post link first.");
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/resolve`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ url: trimmed }),
    });
  } catch {
    throw new Error(
      "We couldn't connect right now. Please check your connection and try again."
    );
  }

  if (!response.ok) {
    let message =
      "We couldn't get that video right now. Please check the link and try again.";
    try {
      const data = (await response.json()) as { detail?: unknown };
      if (typeof data.detail === "string" && data.detail.trim()) {
        message = data.detail.trim();
      }
    } catch {
      // Keep the friendly default message.
    }
    throw new Error(message);
  }

  const media = (await response.json()) as ResolvedMedia;
  if (!media || !Array.isArray(media.variants) || media.variants.length === 0) {
    throw new Error("No downloadable video was found in this post.");
  }

  return media;
}

export function buildCleanFilename(
  author: string,
  tweetId: string,
  label: string
): string {
  const safeAuthor = author
    .replace(/@/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 24);

  const safeQuality = label
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 20);

  const parts = ["xfetch", safeAuthor || "video", tweetId, safeQuality].filter(
    Boolean
  );
  return `${parts.join("-")}.mp4`;
}

export function buildDownloadUrl(
  mediaUrl: string,
  filename: string,
  isGif = false
): string {
  const params = new URLSearchParams({
    url: mediaUrl,
    filename,
  });
  if (isGif) {
    params.set("is_gif", "true");
  }
  return `${API_BASE_URL}/api/download?${params.toString()}`;
}

export function formatFileSize(bytes?: number | null): string | null {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes <= 0) {
    return null;
  }
  const megabytes = bytes / (1024 * 1024);
  if (megabytes < 0.1) {
    return "< 0.1 MB";
  }
  return `${megabytes.toFixed(1)} MB`;
}

export function formatDuration(seconds?: number | null): string | null {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) {
    return null;
  }
  const totalSeconds = Math.round(seconds);
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}
