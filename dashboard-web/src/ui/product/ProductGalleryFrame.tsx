import "./galleryAssetBase";
import "@/productionStyles";
import "./galleryDiagnostics";
import { createRoot } from "react-dom/client";
import type { ViewName } from "@/lib/types";
import type { PreviewScenario } from "./PreviewBridge";
import { ProductPreview } from "./ProductPreview";

const params = new URLSearchParams(location.search);
const scene = window.__SJTU_GALLERY_SCENE__;
const view = (scene?.view || params.get("view") || "overview") as ViewName;
const scenario = (scene?.scenario ||
  params.get("scenario") ||
  "ready") as PreviewScenario;
document.documentElement.dataset.uiRelease = "2";
createRoot(document.getElementById("root")!).render(
  <ProductPreview view={view} scenario={scenario} reducedMotion="user" />,
);
