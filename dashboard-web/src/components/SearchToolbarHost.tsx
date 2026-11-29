import { createContext, useContext } from "react";

/** 搜索逻辑仍留在正文组件中，工具条可挂载到所属窗口的标题栏。 */
export const SearchToolbarHost = createContext<HTMLElement | null>(null);
export const useSearchToolbarHost = () => useContext(SearchToolbarHost);
