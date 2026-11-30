import { useRef, useState, type ReactNode } from "react";
import { TopBarMenuContext, type MenuId } from "./useTopBarMenu";

const CLOSE_DELAY_MS = 150;

export function TopBarMenuProvider({ children }: { children: ReactNode }) {
  const [activeMenu, setActiveMenu] = useState<MenuId | null>(null);
  const closeTimeoutRef = useRef<number | null>(null);

  function cancelPendingClose() {
    if (closeTimeoutRef.current !== null) {
      window.clearTimeout(closeTimeoutRef.current);
      closeTimeoutRef.current = null;
    }
  }

  function openMenu(id: MenuId) {
    cancelPendingClose();
    setActiveMenu(id);
  }

  function scheduleClose(id: MenuId) {
    cancelPendingClose();
    closeTimeoutRef.current = window.setTimeout(() => {
      setActiveMenu((current) => (current === id ? null : current));
    }, CLOSE_DELAY_MS);
  }

  function closeMenu(id: MenuId) {
    cancelPendingClose();
    setActiveMenu((current) => (current === id ? null : current));
  }

  return (
    <TopBarMenuContext.Provider value={{ activeMenu, openMenu, scheduleClose, closeMenu }}>
      {children}
    </TopBarMenuContext.Provider>
  );
}
