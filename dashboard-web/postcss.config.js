import autoprefixer from "autoprefixer";
import tailwindcss from "tailwindcss";

// Scope shared controls to the sole current interface, including body portals.
const currentScope = {
  postcssPlugin: "sjtu-current-ui-scope",
  OnceExit(root) {
    root.walkRules((rule) => {
      if ((rule.source?.input.file ?? "").includes("node_modules")) return;
      for (let p = rule.parent; p; p = p.parent)
        if (p.type === "atrule" && /keyframes$/.test(p.name)) return;
      rule.selectors = rule.selectors.map((selector) =>
        selector.includes(':root[data-ui-release="2"]')
          ? selector
          : selector.includes(":root")
            ? selector.replaceAll(":root", ':root[data-ui-release="2"]')
            : ':root[data-ui-release="2"] ' + selector,
      );
    });
  },
};
export default { plugins: [tailwindcss(), autoprefixer(), currentScope] };
