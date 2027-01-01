// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const readRel = (rel: string) =>
  readFileSync(resolve(process.cwd(), rel), "utf8");

describe("Codex minimalist high-efficiency white UI tokens & compatibility", () => {
  it("defines pure white main canvas and bright Codex-style sidebar hierarchy in light mode without Aime theme", () => {
    const tokens = readRel("src/ui/styles/tokens-design.css");
    expect(tokens).toContain("--v2-page: #ffffff;");
    expect(tokens).toContain("--v2-bg: #ffffff;");
    expect(tokens).toContain("--v2-sidebar: #f9f9fa;");
    expect(tokens).toContain("--v2-surface-subtle: #fafafc;");
    expect(tokens).toContain("--v2-surface-active-pill: #ffffff;");
    expect(tokens).toContain("--v2-line: #eaeaef;");
    expect(tokens).toContain("--v2-ink: #16161a;");
    expect(tokens).not.toContain('data-theme-mode="aime"');
  });

  it("defines high-contrast dark theme tokens without grey-out regressions", () => {
    const tokens = readRel("src/ui/styles/tokens-design.css");
    expect(tokens).toContain("--v2-page: #161618;");
    expect(tokens).toContain("--v2-bg: #1b1b1e;");
    expect(tokens).toContain("--v2-sidebar: #131315;");
    expect(tokens).toContain("--v2-ink: #f2f2f5;");
  });

  it("aligns index.html pre-hydration background with Codex white and dark canvas", () => {
    const html = readRel("index.html");
    expect(html).not.toContain("#eaf1fb");
    expect(html).toContain("background: #ffffff;");
    expect(html).toContain("background: #161618;");
  });

  it("keeps ThemePreview swatches synced with tokens-design.css", () => {
    const preview = readRel("src/components/ThemePreview.tsx");
    expect(preview).toContain('page: "#ffffff"');
    expect(preview).toContain('sidebar: "#f9f9fa"');
    expect(preview).toContain('page: "#161618"');
    expect(preview).toContain('sidebar: "#131315"');
    expect(preview).not.toContain("aime:");
  });

  it("preserves search-box no-color-change and pointer no-focus-ring rules", () => {
    const focus = readRel("src/v2/control-focus.css");
    expect(focus).toContain(".compiled-knowledge-searchbar");
    expect(focus).toContain(".wiki-field");
    expect(focus).toContain(".v2-settings-search");
    expect(focus).toContain("outline: none !important;");
    expect(focus).toContain("box-shadow: none !important;");

    const refinement = readRel("src/v2/workspace-refinement.css");
    expect(refinement).not.toMatch(
      /\.compiled-knowledge-searchbar input\[type=search\]:focus\s*\{[^}]*border-color/,
    );
  });

  it("avoids stacked child color transitions in themeTransition.css and cancels pending transitions via transition-property: none when inactive", () => {
    const transition = readRel("src/ui/lib/themeTransition.css");
    expect(transition).toContain(':root[data-theme-transition="true"] body');
    expect(transition).toContain(
      ':root:not([data-theme-transition="true"]) body',
    );
    expect(transition).toContain("transition-property: none;");
    expect(transition).not.toContain(
      ".v2-sidebar :is(button, footer, strong, small)",
    );
  });

  it("maintains container-query and dock compatibility rules in layout.css and workspace-refinement.css", () => {
    const layout = readRel("src/v2/layout.css");
    expect(layout).toContain("container: workspace / inline-size;");
    expect(layout).toContain("@container workspace (max-width: 900px)");
    expect(layout).toContain("@container workspace (max-width: 760px)");
    expect(layout).toContain("@container workspace (max-width: 600px)");

    const refinement = readRel("src/v2/workspace-refinement.css");
    expect(refinement).toContain(".v2-shell[data-sidebar-side=right]");
  });

  it("prevents white-on-white dark-mode contrast regressions on dates, send buttons, switches, and segmented controls", () => {
    const datePicker = readRel("src/v2/DatePicker.css");
    expect(datePicker).not.toMatch(
      /background:\s*var\(--v2-accent\);\s*color:\s*white/,
    );
    expect(datePicker).toContain(
      "background:var(--button-primary);color:var(--button-primary-ink)",
    );

    const schedule = readRel("src/v2/Schedule.css");
    expect(schedule).not.toMatch(
      /background:\s*var\(--v2-accent\);\s*color:\s*white/,
    );
    expect(schedule).toContain(
      "background:var(--button-primary);color:var(--button-primary-ink)",
    );

    const ui2 = readRel("src/ui-2.css");
    expect(ui2).not.toMatch(
      /background:\s*var\(--v2-(?:ink|accent)\);\s*color:\s*white/,
    );
    expect(ui2).toContain("background:var(--v2-page)");
    expect(ui2).not.toContain("#14203344");
    expect(ui2).not.toContain("#15203622");

    const extensions = readRel("src/v2/extensions.css");
    expect(extensions).not.toContain("background:#c5c5c5");
    expect(extensions).not.toContain("background:#222");
    expect(extensions).toContain("background:var(--button-primary)");

    const forms = readRel("src/v2/forms.css");
    expect(forms).toContain("background:var(--v2-surface-active-pill)");
    expect(forms).toContain("box-shadow:var(--v2-pill-shadow)");
  });

  it("uses Codex scrim and shadow tokens consistently across narrow drawers, modals, and toasts", () => {
    const smallScreen = readRel("src/v2/small-screen.css");
    expect(smallScreen).not.toContain("#14203344");
    expect(smallScreen).toContain("background: var(--v2-scrim);");
    expect(smallScreen).toContain("box-shadow: var(--shadow-popover);");

    const features = readRel("src/v2/features.css");
    expect(features).not.toContain("#131a2b66");
    expect(features).not.toContain("#14203422");

    const mailComposer = readRel("src/v2/mail-composer.css");
    expect(mailComposer).toContain("var(--v2-scrim");
    expect(mailComposer).toContain("var(--shadow-popover");

    const navGuard = readRel("src/v2/navigation-guard.css");
    expect(navGuard).toContain("var(--v2-scrim");
  });

  it("keeps AI chat header and reading column aligned at narrow drawer breakpoint (<700px)", () => {
    const ui2 = readRel("src/ui-2.css");
    expect(ui2).toContain(
      ".ai-chat-messages,.ai-composer,.ai-chat-empty{width:var(--ai-reading-width,calc(100% - 28px))}",
    );
    const layout = readRel("src/v2/layout.css");
    expect(layout).toContain("@media (max-width: 699px)");
    expect(layout).toContain("var(--ai-reading-left, 14px)");
  });

  it("strips native macOS WebKit gradient on single-select controls and uses flat custom chevron styling", () => {
    const focus = readRel("src/v2/control-focus.css");
    expect(focus).toContain("select:not([multiple]):not([size])");
    expect(focus).toContain("-webkit-appearance: none;");

    const metrics = readRel("src/v2/control-metrics.css");
    expect(metrics).toContain(
      ':root[data-ui-release="2"] :is(select:not([multiple]):not([size]), select[size="1"])',
    );
    expect(metrics).toContain("appearance: none;");
    expect(metrics).toContain("-webkit-appearance: none;");
    expect(metrics).toContain("background-image: url(");

    const features = readRel("src/v2/features.css");
    expect(features).toContain(
      ".drive-page-size select{padding:0 24px 0 8px!important;",
    );
    expect(features).toContain(
      ".token-usage-period select{font-size:12px!important;padding:0 26px 0 10px!important;",
    );
    expect(features).toContain(
      ".v2-assignment-detail{display:flex;flex-direction:column;",
    );
    expect(features).toContain(".v2-assignment-detail>*{flex-shrink:0}");
    expect(features).toContain(
      ".assignment-meta{display:grid;grid-template-columns:repeat(auto-fit,minmax(92px,1fr));",
    );

    const startupGuide = readRel("src/components/StartupGuide.css");
    expect(startupGuide).toContain(
      ".startup-guide-dialog .config-dialog select:not([multiple])",
    );
    expect(startupGuide).toContain("padding: 0 32px 0 11px;");

    const videoCourseware = readRel("src/v2/video-courseware.css");
    expect(videoCourseware).toContain("padding: 0 26px 0 8px;");

    const qaLayout = readRel("src/v2/qa-layout.css");
    expect(qaLayout).not.toContain(
      ".assignment-file-drop-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; flex-basis: 100%; }",
    );
    expect(qaLayout).not.toContain(
      ".assignment-local-file-ready { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; flex-basis: 100%;",
    );

    const monochrome = readRel("src/v2/monochrome.css");
    expect(monochrome).not.toContain(
      ".assignment-submit-workspace :is(h4,label,p,small)",
    );
    expect(monochrome).toContain(
      ".submission-forms button:not(.v2-button-default):not(.primary):hover:not(:disabled)",
    );
  });

  it("de-boxes nested task progress borders into minimalist timeline and borderless sections", () => {
    const ui2 = readRel("src/ui-2.css");
    expect(ui2).toContain(
      ".ai-turn-trace-detail{border:0;border-left:1.5px solid var(--v2-line);",
    );
    expect(ui2).toContain(".ai-tool-run,.ai-tool-group{border:0;");
    expect(ui2).toContain(".ai-resume-notice {");
    expect(ui2).toContain(".ai-scroll-bottom {");

    const features = readRel("src/v2/features.css");
    expect(features).toContain(".knowledge-backup-section{padding:0}");
    expect(features).toContain(
      ".markdown-progress-row:first-of-type{border-top:0;",
    );

    const backupPanel = readRel("src/components/KnowledgeCloudBackupPanel.tsx");
    expect(backupPanel).not.toContain('className="backup-status-card"');
    expect(backupPanel).not.toContain(
      "rounded-lg border border-[color:var(--v2-line)]",
    );

    const monitor = readRel("src/components/campus-facility-monitor.css");
    expect(monitor).toContain(
      ".campus-monitor-tasks article{padding:14px 16px;border:0;",
    );
  });
});
