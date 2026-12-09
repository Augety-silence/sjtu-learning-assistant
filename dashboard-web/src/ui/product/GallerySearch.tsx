import { ChevronDown, ChevronUp, Search } from "lucide-react";
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  filterGalleryScenes,
  galleryMatchParts,
  normalizeGalleryQuery,
} from "./gallerySearchModel";
import type { GalleryScene } from "./productGalleryScenes";
import "./GallerySearch.css";

export interface GallerySearchProps {
  scenes: readonly GalleryScene[];
  query: string;
  onQueryChange: (query: string) => void;
  selectedId: string;
  onSelect: (id: string) => void;
}

type SearchLocation = { query: string; id: string | null };

export function GallerySearch({
  scenes,
  query,
  onQueryChange,
  selectedId,
  onSelect,
}: GallerySearchProps) {
  const keyword = normalizeGalleryQuery(query);
  const matches = useMemo(
    () => filterGalleryScenes(scenes, query),
    [scenes, query],
  );
  const navigation = useRef<SearchLocation>({ query: keyword, id: null });
  const [location, setLocation] = useState<SearchLocation>(navigation.current);
  const previousSelected = useRef(selectedId);

  useLayoutEffect(() => {
    const queryChanged = navigation.current.query !== keyword;
    const selectionChanged = previousSelected.current !== selectedId;
    previousSelected.current = selectedId;
    let next = navigation.current;
    if (queryChanged) next = { query: keyword, id: null };
    else if (selectionChanged)
      next = {
        query: keyword,
        id: matches.some((scene) => scene.id === selectedId)
          ? selectedId
          : null,
      };
    else if (next.id && !matches.some((scene) => scene.id === next.id))
      next = { query: keyword, id: null };
    if (next !== navigation.current) {
      navigation.current = next;
      setLocation(next);
    }
  }, [keyword, matches, selectedId]);

  const index =
    location.query === keyword
      ? matches.findIndex((scene) => scene.id === location.id)
      : -1;
  const current = index >= 0 ? matches[index] : null;
  const disabled = !keyword || matches.length === 0;

  const navigate = (direction: 1 | -1) => {
    if (disabled) return;
    const previous =
      navigation.current.query === keyword
        ? matches.findIndex((scene) => scene.id === navigation.current.id)
        : -1;
    const nextIndex =
      previous < 0
        ? direction === 1
          ? 0
          : matches.length - 1
        : (previous + direction + matches.length) % matches.length;
    const target = matches[nextIndex];
    const next = { query: keyword, id: target.id };
    // 同步保存游标，让同一批快速点击也逐项前进。
    navigation.current = next;
    setLocation(next);
    onSelect(target.id);
  };

  return (
    <div className="gallery-search" role="search" aria-label="页面目录搜索">
      <label htmlFor="gallery-search">查找页面</label>
      <div className="gallery-search-field">
        <Search size={14} aria-hidden="true" />
        <input
          id="gallery-search"
          type="search"
          placeholder="消息、社区、字幕、MCP…"
          value={query}
          onChange={(event) => {
            const value = event.target.value;
            const next = { query: normalizeGalleryQuery(value), id: null };
            navigation.current = next;
            setLocation(next);
            onQueryChange(value);
          }}
          onKeyDown={(event) => {
            if (event.key !== "Enter" || event.nativeEvent.isComposing) return;
            event.preventDefault();
            navigate(event.shiftKey ? -1 : 1);
          }}
          aria-describedby="gallery-search-result gallery-search-hint"
        />
      </div>
      <div className="gallery-search-nav" aria-label="匹配页面导航">
        <button type="button" onClick={() => navigate(-1)} disabled={disabled}>
          <ChevronUp size={13} aria-hidden="true" />
          上一个
        </button>
        <button type="button" onClick={() => navigate(1)} disabled={disabled}>
          下一个
          <ChevronDown size={13} aria-hidden="true" />
        </button>
      </div>
      <p
        id="gallery-search-result"
        className="gallery-search-result"
        role="status"
        aria-live="polite"
        aria-atomic="true"
      >
        {!keyword ? (
          "输入关键词查找页面"
        ) : matches.length === 0 ? (
          "没有匹配页面，清空关键词后重试。"
        ) : current ? (
          <>
            <span>
              当前 {index + 1} / {matches.length} ·{" "}
            </span>
            <strong>
              {galleryMatchParts(current.name, keyword).map(
                (part, partIndex) =>
                  part.matched ? (
                    <mark key={partIndex}>{part.text}</mark>
                  ) : (
                    <span key={partIndex}>{part.text}</span>
                  ),
              )}
            </strong>
          </>
        ) : (
          <>找到 {matches.length} 个匹配 · 尚未定位</>
        )}
      </p>
      <small id="gallery-search-hint" className="gallery-search-hint">
        Enter 下一项 · Shift + Enter 上一项
      </small>
    </div>
  );
}
