import type { VideoPlaybackResult } from "./VideosView";

// 学校最多返回六个候选地址，每次播放最多重新获取一次；地址只保留在内存。
export function playbackCandidates(
  result: VideoPlaybackResult | string | void,
  fallback?: string | null,
): string[] {
  const values =
    typeof result === "string"
      ? [result]
      : result
        ? [result.url, ...(result.urls ?? []), fallback]
        : [fallback];
  return [
    ...new Set(
      values.filter(
        (url): url is string => typeof url === "string" && Boolean(url),
      ),
    ),
  ].slice(0, 6);
}

export type PlaybackRecovery = {
  request: number;
  urls: string[];
  index: number;
  refreshed: boolean;
  busy: boolean;
  position: number;
  resume: boolean;
};

export function playbackFailure(code: number): string {
  if (code === 3) return "录像解码失败：当前播放器无法解码该录像。";
  if (code === 4)
    return "录像源无法播放：地址不可访问或当前播放器不支持此格式。";
  return "录像网络加载失败：备用地址与地址刷新均未恢复播放。";
}
