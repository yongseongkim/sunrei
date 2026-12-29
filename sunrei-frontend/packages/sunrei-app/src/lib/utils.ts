import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export type LinkKind = "youtube" | "instagram" | "web"

/** 링크 주소의 호스트(하위 도메인 포함)로 어느 서비스 링크인지 정해 라벨을 고른다. */
export function linkKind(url: string): LinkKind {
  let host: string
  try {
    host = new URL(url).hostname
  } catch {
    return "web"
  }
  const on = (domain: string) => host === domain || host.endsWith(`.${domain}`)
  if (on("youtube.com") || on("youtu.be")) return "youtube"
  if (on("instagram.com")) return "instagram"
  return "web"
}

/**
 * React useId()가 포함하는 특수 구분자(«», :)를 제거해
 * 모든 브라우저의 SVG url(#...) 참조에서 안전한 ASCII 식별자를 만든다.
 */
export function sanitizeSvgId(rawId: string, prefix = "brand"): string {
  const cleaned = rawId.replace(/[^a-zA-Z0-9_-]/g, "")
  return cleaned ? `${prefix}-${cleaned}` : prefix
}
