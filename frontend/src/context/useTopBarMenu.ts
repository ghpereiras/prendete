import { createContext, useContext, useEffect, useRef } from "react";
import { supportsHover } from "../utils/platform";

// The context object and its hook live apart from TopBarMenuProvider (TopBarMenuContext.tsx): a file that
// exports a component can export nothing else, or Vite cannot hot-reload it (oxlint's only-export-components).
export type MenuId = "language" | "account" | "create";

export interface TopBarMenuContextValue {
  activeMenu: MenuId | null;
  openMenu: (id: MenuId) => void;
  scheduleClose: (id: MenuId) => void;
  closeMenu: (id: MenuId) => void;
}

export const TopBarMenuContext = createContext<TopBarMenuContextValue | undefined>(undefined);

export function useTopBarMenu(id: MenuId) {
  const ctxOrUndefined = useContext(TopBarMenuContext);
  if (!ctxOrUndefined) {
    throw new Error("useTopBarMenu must be used within a TopBarMenuProvider");
  }
  const ctx = ctxOrUndefined;
  const open = ctx.activeMenu === id;
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;

    function handlePointerDown(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        ctx.closeMenu(id);
      }
    }
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        ctx.closeMenu(id);
      }
    }

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open, id, ctx]);

  return {
    open,
    containerRef,
    // Gated to real-mouse devices: a touch tap synthesizes a hover event
    // immediately before its click, so letting hover open the menu there
    // would race with the click's own toggle (see toggle below).
    handleMouseEnter: () => {
      if (supportsHover()) ctx.openMenu(id);
    },
    handleMouseLeave: () => {
      if (supportsHover()) ctx.scheduleClose(id);
    },
    toggle: () => (ctx.activeMenu === id ? ctx.closeMenu(id) : ctx.openMenu(id)),
    close: () => ctx.closeMenu(id),
  };
}
