import { createContext, useContext, useEffect } from "react";

// The context object and its hooks live apart from PageTitleProvider (PageTitleContext.tsx): a file that
// exports a component can export nothing else, or Vite cannot hot-reload it (oxlint's only-export-components).
export interface PageTitleContextValue {
  title: string;
  setTitle: (title: string) => void;
}

export const PageTitleContext = createContext<PageTitleContextValue | undefined>(undefined);

function useContextOrThrow(): PageTitleContextValue {
  const ctx = useContext(PageTitleContext);
  if (!ctx) {
    throw new Error("must be used within a PageTitleProvider");
  }
  return ctx;
}

// Called by each page to set the title shown in the header.
export function usePageTitle(title: string) {
  const { setTitle } = useContextOrThrow();
  useEffect(() => {
    setTitle(title);
  }, [title, setTitle]);
}

// Called by the header itself to read the current page's title.
export function usePageTitleValue(): string {
  return useContextOrThrow().title;
}
