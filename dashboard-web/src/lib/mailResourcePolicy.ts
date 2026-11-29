import { useSyncExternalStore } from "react";

const EVENT = "sjtu-mail-resource-policy";
let blocked = true;
export function applyMailResourcePolicy(settings: {
  mail_block_external_resources?: boolean;
}) {
  blocked = settings.mail_block_external_resources ?? true;
  window.dispatchEvent(new Event(EVENT));
}
export function useMailResourcePolicy() {
  return useSyncExternalStore(
    (notify) => {
      window.addEventListener(EVENT, notify);
      return () => window.removeEventListener(EVENT, notify);
    },
    () => blocked,
  );
}
