import { Settings } from "lucide-react";

export function SidebarSettings({
  onClick,
  active = false,
}: {
  onClick: () => void;
  active?: boolean;
}) {
  return (
    <footer className="v2-sidebar-footer">
      <button
        type="button"
        className="v2-sidebar-settings"
        aria-current={active ? "page" : undefined}
        onClick={onClick}
      >
        <Settings size={19} aria-hidden="true" />
        <span>设置</span>
      </button>
    </footer>
  );
}
