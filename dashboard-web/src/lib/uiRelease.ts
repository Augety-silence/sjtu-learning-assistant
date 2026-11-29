// Only the current interface is shipped. Old persisted choices cannot reactivate it.
export function readUIRelease(): "2" {
  try {
    localStorage.removeItem("sjtu-ui-release");
    localStorage.removeItem("sjtu-ui-layout-generation");
  } catch {
    /* Nonpersistent sessions remain usable. */
  }
  return "2";
}
export function setUIRelease(_value: string = "2") {
  document.documentElement.dataset.uiRelease = "2";
  window.dispatchEvent(new Event("sjtu-ui-release-change"));
}
export function useUIRelease(): "2" {
  return "2";
}
