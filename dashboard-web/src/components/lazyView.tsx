import {
  type ComponentType,
  type ReactNode,
  Suspense,
  useEffect,
  useState,
} from "react";
import { ErrorState } from "@/components/States";

// Each route suspends independently, including views retained in detached portals.
export function lazyView<P extends object>(
  load: () => Promise<ComponentType<P>>,
  fallback: ReactNode = (
    <div className="state-box" role="status">
      正在加载…
    </div>
  ),
) {
  let Loaded: ComponentType<P> | null = null;
  let pending: Promise<ComponentType<P>> | null = null;
  const loadOnce = () => {
    if (Loaded) return Promise.resolve(Loaded);
    if (!pending) {
      let started: Promise<ComponentType<P>>;
      try {
        started = load();
      } catch (error) {
        pending = null;
        return Promise.reject(error);
      }
      pending = started.then(
        (component) => {
          Loaded = component;
          pending = null;
          return component;
        },
        (error) => {
          // A transient chunk failure must be retryable on the next mount.
          pending = null;
          throw error;
        },
      );
    }
    return pending;
  };
  return function Route(props: P) {
    const [View, setView] = useState<ComponentType<P> | null>(() => Loaded);
    const [failed, setFailed] = useState(false);
    const [attempt, setAttempt] = useState(0);
    useEffect(() => {
      if (View) return;
      let active = true;
      setFailed(false);
      loadOnce().then(
        (component) => {
          if (active) setView(() => component);
        },
        () => {
          if (active) setFailed(true);
        },
      );
      return () => {
        active = false;
      };
    }, [View, attempt]);
    if (View)
      return (
        <Suspense fallback={fallback}>
          <View {...props} />
        </Suspense>
      );
    if (failed)
      return (
        <ErrorState
          message="页面资源暂时无法加载，请重试。"
          retry={() => {
            setFailed(false);
            setAttempt((value) => value + 1);
          }}
        />
      );
    return <>{fallback}</>;
  };
}
