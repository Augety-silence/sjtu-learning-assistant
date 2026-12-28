import {
  type ComponentType,
  Suspense,
  useEffect,
  useRef,
  useState,
} from "react";
import {
  type BuiltInBrowserHandler,
  registerBuiltInBrowserHandler,
} from "@/lib/inAppBrowser";

type BrowserComponent = ComponentType<{
  onReady?: (handler: BuiltInBrowserHandler) => void;
}>;

let cachedBrowser: BrowserComponent | null = null;
let pendingBrowser: Promise<BrowserComponent> | null = null;

function loadBrowser(): Promise<BrowserComponent> {
  if (cachedBrowser) return Promise.resolve(cachedBrowser);
  if (!pendingBrowser) {
    pendingBrowser = import("./InAppBrowserModal")
      .then(({ InAppBrowserModal }) => {
        cachedBrowser = InAppBrowserModal;
        return InAppBrowserModal;
      })
      .finally(() => {
        pendingBrowser = null;
      });
  }
  return pendingBrowser;
}

export function BrowserLauncher() {
  const [Browser, setBrowser] = useState<BrowserComponent | null>(
    () => cachedBrowser,
  );
  const [ready, setReady] = useState<
    ((handler: BuiltInBrowserHandler) => void) | null
  >(null);
  const browserRef = useRef(Browser);
  browserRef.current = Browser;
  useEffect(() => {
    let alive = true;
    let loading: Promise<BuiltInBrowserHandler> | null = null;
    let finish: ((handler: BuiltInBrowserHandler) => void) | null = null;
    const fallback: BuiltInBrowserHandler = async () => null;
    const unregister = registerBuiltInBrowserHandler(async (request) => {
      if (!loading) {
        loading = new Promise<BuiltInBrowserHandler>((done) => {
          finish = done;
          setReady(() => done);
        });
      }
      if (!browserRef.current) {
        void loadBrowser().then(
          (component) => {
            if (alive) setBrowser(() => component);
          },
          () => {
            if (!alive) return;
            const done = finish;
            finish = null;
            loading = null;
            setReady(null);
            // Pending links fall back to the system browser; the next click
            // retries the lazy import instead of caching the failure forever.
            done?.(fallback);
          },
        );
      }
      return (await loading)(request);
    });
    return () => {
      alive = false;
      unregister();
      const done = finish;
      finish = null;
      loading = null;
      done?.(fallback);
    };
  }, []);
  return Browser && ready ? (
    <Suspense fallback={null}>
      <Browser onReady={ready} />
    </Suspense>
  ) : null;
}
