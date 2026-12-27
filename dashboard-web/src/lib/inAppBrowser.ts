export type BuiltInBrowserRequest = {
  url: string;
  title?: string;
  newTab?: boolean;
};

export type BuiltInBrowserHandler = (
  request: BuiltInBrowserRequest,
) => Promise<{ status: string } | null>;

let activeHandler: BuiltInBrowserHandler | null = null;
let systemBrowserDepth = 0;

export function registerBuiltInBrowserHandler(
  handler: BuiltInBrowserHandler,
): () => void {
  activeHandler = handler;
  return () => {
    if (activeHandler === handler) {
      activeHandler = null;
    }
  };
}

export function isBuiltInBrowserRegistered(): boolean {
  return activeHandler !== null;
}

export function isSystemBrowserForced(): boolean {
  return systemBrowserDepth > 0;
}

/**
 * Temporarily bypass the in-app browser interceptor for explicit
 * "open in system browser" buttons without changing `openExternal`'s signature.
 */
export function runWithSystemBrowser<T>(fn: () => T): T {
  systemBrowserDepth += 1;
  try {
    return fn();
  } finally {
    systemBrowserDepth -= 1;
  }
}

export async function openInBuiltInBrowser(
  url: string,
  options?: { title?: string; newTab?: boolean },
): Promise<{ status: string } | null> {
  if (!activeHandler || isSystemBrowserForced()) return null;
  return activeHandler({
    url,
    title: options?.title,
    newTab: options?.newTab ?? true,
  });
}
