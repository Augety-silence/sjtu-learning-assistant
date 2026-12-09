import type { GalleryLocalResource } from "./galleryLocalResources";
import { getGalleryLocalResources } from "./galleryLocalResources";
import type { GalleryScene, GalleryStep } from "./productGalleryScenes";

function resourceCorpus(file: GalleryLocalResource): string {
  return file.kind === "spreadsheet"
    ? (file.sheets || [])
        .flatMap((sheet) =>
          sheet.rows.flatMap((row, r) =>
            row.map(
              (value, c) =>
                `${sheet.cells?.[r]?.[c]?.display ?? value} ${sheet.cells?.[r]?.[c]?.formula ?? ""}`,
            ),
          ),
        )
        .join("\n")
    : file.text || file.searchPages?.map((page) => page.text).join("\n") || "";
}
function multipleSearchHits(
  file: GalleryLocalResource,
  query: string,
): boolean {
  if (file.kind === "spreadsheet") {
    let hits = 0;
    for (const sheet of file.sheets || [])
      for (let r = 0; r < sheet.rows.length; r++) {
        for (let c = 0; c < sheet.column_count; c++) {
          const value = `${sheet.cells?.[r]?.[c]?.display ?? sheet.rows[r]?.[c] ?? ""} ${sheet.cells?.[r]?.[c]?.formula ?? ""}`;
          if (value.toLowerCase().includes(query.toLowerCase()) && ++hits > 1)
            return true;
        }
      }
    return false;
  }
  return (
    resourceCorpus(file).toLowerCase().split(query.toLowerCase()).length > 2
  );
}
/** 关键词必须命中本次已读取原文，不能为了演示捏造正文或匹配数量。 */
export function resourceSearchKeyword(file: GalleryLocalResource): string {
  if (file.kind === "image") return "";
  const corpus = resourceCorpus(file);
  const preferred =
    file.kind === "pdf"
      ? ["Properties", "原问题", "对偶", "优化"]
      : file.kind === "spreadsheet"
        ? ["3", "优化", "科目"]
        : file.kind === "office" && file.mime.includes("presentationml")
          ? ["宏观经济学", "模型", "需求"]
          : file.kind === "office"
            ? ["课程", "优化", "模型"]
            : ["事务", "日志", "恢复", "数据库"];
  const candidates = [
    ...preferred,
    ...(corpus.match(/[\p{Script=Han}]{2,4}|[A-Za-z]{3,20}/gu) || []),
  ];
  const repeated = candidates.find(
    (word) => corpus.toLowerCase().split(word.toLowerCase()).length > 2,
  );
  return (
    repeated ||
    candidates.find((word) =>
      corpus.toLowerCase().includes(word.toLowerCase()),
    ) ||
    ""
  );
}

/** 原有入口与本机原文件使用同一组生产阅读控件，结束时保留可见搜索结果。 */
export function documentSearchSteps(
  keyword: string,
  kind: "text" | "document" | "spreadsheet" = "document",
  multiple = true,
  scope?: string,
): GalleryStep[] {
  const selector =
    kind === "text"
      ? "input[aria-label='搜索文档']"
      : "input[aria-label='搜索文档正文']";
  const current =
    kind === "spreadsheet"
      ? ".sheet-cell[data-search-current='true']"
      : "mark[data-search-current='true']";
  const count = (text: string, label: string): GalleryStep => ({
    kind: "observe",
    selector: ".content-search-count",
    text,
    label,
  });
  const steps: GalleryStep[] = [
    {
      kind: "input",
      selector,
      value: keyword,
      label: `输入正文关键词“${keyword}”`,
    },
    {
      kind: "observe",
      selector: "button[aria-label='下一个匹配']:enabled",
      label: "等待正文扫描完成",
    },
    count("1 /", "读取第一处与匹配总数"),
    { kind: "observe", selector: current, label: "查看首处正文高亮" },
    {
      kind: "click",
      selector: "button[aria-label='下一个匹配']",
      label: "移动鼠标并点击下一处匹配",
    },
    count(
      multiple ? "2 /" : "1 /",
      multiple ? "核验第二处正文定位结果" : "核验唯一匹配循环定位",
    ),
    { kind: "observe", selector: current, label: "显示跳转后的正文或单元格" },
    {
      kind: "click",
      selector: "button[aria-label='上一个匹配']",
      label: "返回上一处匹配",
    },
    count("1 /", "确认返回首处"),
    {
      kind: "input",
      selector,
      value: "此处没有匹配的演示查询",
      label: "演示未命中关键词",
    },
    count(kind === "text" ? "无匹配" : "0 / 0", "显示明确的空结果反馈"),
    {
      kind: "observe",
      selector: "button[aria-label='下一个匹配']:disabled",
      label: "空结果禁止旧匹配跳转",
    },
    {
      kind: "click",
      selector: "button[aria-label='清除搜索']",
      label: "清除关键词并恢复阅读",
    },
    { kind: "observe", selector, value: "", label: "回读已清空的正文搜索框" },
    {
      kind: "input",
      selector,
      value: keyword,
      label: "重新搜索并保留可见结果",
    },
    count("1 /", "核验恢复首处结果"),
    {
      kind: "click",
      selector: "button[aria-label='下一个匹配']",
      label: "再次定位下一处便于手动继续",
    },
    count(multiple ? "2 /" : "1 /", "保留当前搜索位置与匹配数量"),
  ];
  return scope ? steps.map((step) => ({ ...step, scope })) : steps;
}

export function createResourceGalleryScenes(
  files = getGalleryLocalResources()?.resources || [],
): GalleryScene[] {
  return files.map((file) => {
    const keyword = resourceSearchKeyword(file);
    const multiple = keyword ? multipleSearchHits(file, keyword) : false;
    const input =
      file.kind === "text"
        ? "input[aria-label='搜索文档']"
        : "input[aria-label='搜索文档正文']";
    const current =
      file.kind === "spreadsheet"
        ? ".sheet-cell[data-search-current='true']"
        : "mark[data-search-current='true']";
    const steps: GalleryStep[] = [
      { kind: "observe", text: "本机原始学习资料", label: "打开实际资源目录" },
      {
        kind: "click",
        text: "本机原始学习资料",
        exact: true,
        label: "进入本机已读取文件列表",
      },
      {
        kind: "click",
        selector: ".v2-material-row button",
        text: file.name,
        label: "打开本机原文件预览",
      },
      {
        kind: "observe",
        selector: "[role='dialog'] h2,[role='dialog'] h3",
        text: file.name,
        label: "核验原文件标题",
      },
    ];
    if (file.kind === "pdf")
      steps.push({
        kind: "observe",
        selector: ".pdf-rendered-page canvas",
        readiness: "pdf-painted",
        label: "核验原PDF实际绘制",
      });
    else if (file.kind === "image")
      steps.push({
        kind: "observe",
        selector: `img[alt=${JSON.stringify(file.name)}]`,
        label: "查看本机原图片；此预览没有OCR搜索",
      });
    if (keyword) {
      steps.push(
        {
          kind: "input",
          selector: input,
          value: keyword,
          label: `在原文中搜索“${keyword}”`,
        },
        {
          kind: "observe",
          selector: "button[aria-label='下一个匹配']:enabled",
          label: "等待原文扫描并启用匹配导航",
        },
        {
          kind: "observe",
          selector: ".content-search-count",
          text: "1 /",
          label: "读取首处匹配数量",
        },
        { kind: "observe", selector: current, label: "定位并高亮首处原文" },
        {
          kind: "click",
          selector: "button[aria-label='下一个匹配']",
          label: "连续移动到下一处并定位",
        },
        {
          kind: "observe",
          selector: ".content-search-count",
          text: multiple ? "2 /" : "1 /",
          label: multiple ? "核验游标前进到第二处" : "单一匹配回到原位置",
        },
        {
          kind: "observe",
          selector: current,
          label: "查看跳转后的高亮与正文位置",
        },
        ...(file.kind === "pdf" && file.searchPages?.length
          ? (() => {
              const hits = file.searchPages.flatMap((page) =>
                Array.from(
                  {
                    length:
                      page.text.toLowerCase().split(keyword.toLowerCase())
                        .length - 1,
                  },
                  () => page.page,
                ),
              );
              const nextPage = hits[Math.min(1, hits.length - 1)];
              return nextPage
                ? [
                    {
                      kind: "observe" as const,
                      selector: `.pdf-rendered-page[data-pdf-page='${nextPage}'] mark[data-search-current='true']`,
                      label: `核验原PDF定位到第${nextPage}页`,
                    },
                  ]
                : [];
            })()
          : []),
        {
          kind: "click",
          selector: "button[aria-label='上一个匹配']",
          label: "返回上一处原文",
        },
        {
          kind: "observe",
          selector: ".content-search-count",
          text: "1 /",
          label: "核验返回第一处",
        },
        {
          kind: "input",
          selector: input,
          value: "此处没有匹配的演示查询",
          label: "输入未命中的关键词",
        },
        {
          kind: "observe",
          selector: ".content-search-count",
          text: file.kind === "text" ? "无匹配" : "0 / 0",
          label: "读取明确空结果",
        },
        {
          kind: "observe",
          selector: "button[aria-label='下一个匹配']:disabled",
          label: "空结果禁止旧匹配跳转",
        },
        {
          kind: "click",
          selector: "button[aria-label='清除搜索']",
          label: "清除搜索并保留原文",
        },
        {
          kind: "input",
          selector: input,
          value: keyword,
          label: "重新搜索并恢复阅读",
        },
        {
          kind: "observe",
          selector: ".content-search-count",
          text: "1 /",
          label: "重新读取第一处原文结果",
        },
      );
    }
    steps.push(
      {
        kind: "click",
        selector: "button[aria-label='关闭文件预览']",
        label: "关闭原文件预览",
      },
      {
        kind: "observe",
        selector: "[aria-label='关闭文件预览']",
        absent: true,
        label: "确认预览及旧搜索状态关闭",
      },
    );
    return {
      id: `resource-${file.id}`,
      name: `本机原文件 · ${file.name}`,
      category: "本机真实资源",
      path: "tests/fixtures/product-page.html",
      view: "materials",
      scenario: "ready",
      content: file.name,
      description: `来自${file.course}，实际${file.bytes.toLocaleString()}字节；${keyword ? `搜索“${keyword}”、下一处定位与返回` : file.kind === "image" ? "查看实际图片；当前未提供OCR搜索" : "当前没有可搜索的已读正文"}。`,
      steps,
    };
  });
}
