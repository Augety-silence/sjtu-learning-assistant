import { type Dispatch, type SetStateAction, useRef, useState } from "react";

export const pageDrafts = new Map<string, unknown>();
export function usePageDraft<T>(
  key: string,
  initial: T,
): [T, Dispatch<SetStateAction<T>>] {
  const [value, setValue] = useState<T>(() =>
    pageDrafts.has(key) ? (pageDrafts.get(key) as T) : initial,
  );
  const current = useRef(value);
  const save: Dispatch<SetStateAction<T>> = (update) => {
    const next =
      typeof update === "function"
        ? (update as (previous: T) => T)(current.current)
        : update;
    current.current = next;
    pageDrafts.set(key, next);
    setValue(next);
  };
  return [value, save];
}
