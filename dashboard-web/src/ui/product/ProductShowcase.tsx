import { type ReactNode, useState } from "react";
import composerSource from "@/components/AIChatComposer.tsx?raw";
import type { ThemeMode, ViewName } from "@/lib/types";
import {
  Button,
  Dialog,
  EmptyState,
  ErrorState,
  Field,
  Input,
  LoadingState,
  Panel,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/ui";
import { version } from "../../../package.json";
import buttonSource from "../components/Button.tsx?raw";
import dialogSource from "../components/Dialog.tsx?raw";
import statesSource from "../components/States.tsx?raw";
import tabsSource from "../components/Tabs.tsx?raw";
import { ProductPreview } from "./ProductPreview";
import "./ProductShowcase.css";

const scenes: { view: ViewName; name: string; note: string; source: string }[] =
  [
    {
      view: "overview",
      name: "学习概览",
      note: "从同一门课的消息、任务与资料出发。点击左侧导航，继续体验完整应用。",
      source: "App.tsx",
    },
    {
      view: "materials",
      name: "资料与阅读",
      note: "展开课程资料树，筛选课件并打开 PDF。阅读器和搜索工具来自生产页面。",
      source: "components/CourseMaterialsView.tsx",
    },
    {
      view: "videos",
      name: "视频与字幕",
      note: "选择合成课程视频，播放、调整倍速并点击字幕定位。视频仅为项目自编测试素材。",
      source: "components/VideosView.tsx",
    },
    {
      view: "calendar",
      name: "日程与任务",
      note: "切换月历与周视图，在个人日程中新建或编辑安排。操作仅留在本次内存演示中。",
      source: "components/ScheduleView.tsx",
    },
    {
      view: "ai-chat",
      name: "AI 工作区",
      note: "使用原有输入框发送问题，观察流式回复、工具执行卡与轨迹；运行时可以停止。",
      source: "components/AIChatView.tsx",
    },
  ];
const sourceRoot =
  "https://github.com/Augety-silence/sjtu-learning-assistant/blob/aime/1796044800-sso-210/dashboard-web/src/";
function SourceLink({ path }: { path: string }) {
  return (
    <a
      data-showcase-link
      href={sourceRoot + path}
      target="_blank"
      rel="noreferrer"
    >
      查看源码 ↗
    </a>
  );
}

function ExamplePanel({
  id,
  title,
  description,
  path,
  source,
  children,
}: {
  id: string;
  title: string;
  description: string;
  path: string;
  source: string;
  children: ReactNode;
}) {
  return (
    <Panel
      id={id}
      title={title}
      description={description}
      action={<SourceLink path={path} />}
    >
      <Tabs defaultValue="preview">
        <TabsList aria-label={title + "示例内容"}>
          <TabsTrigger value="preview">预览</TabsTrigger>
          <TabsTrigger value="code">代码</TabsTrigger>
        </TabsList>
        <TabsContent value="preview">{children}</TabsContent>
        <TabsContent value="code">
          <pre>
            <code>{source}</code>
          </pre>
        </TabsContent>
      </Tabs>
    </Panel>
  );
}
function ComponentExamples({ onAI }: { onAI: () => void }) {
  const [query, setQuery] = useState("");
  const matches = (text: string) =>
    !query.trim() || text.toLowerCase().includes(query.trim().toLowerCase());
  const [clicks, setClicks] = useState(0),
    [name, setName] = useState("");
  const [dialog, setDialog] = useState(false);
  const [feedback, setFeedback] = useState<"empty" | "loading" | "error">(
    "empty",
  );
  const [selection, setSelection] = useState("materials");
  return (
    <div className="sjtu-product-showcase-library">
      <nav aria-label="组件分类" className="sjtu-product-showcase-categories">
        {[
          ["controls", "基础控件"],
          ["feedback", "反馈状态"],
          ["overlays", "浮层"],
          ["patterns", "组合"],
          ["agent", "Agent"],
        ].map(([id, label]) => (
          <a
            key={id}
            href={"#" + id}
            onClick={(event) => {
              event.preventDefault();
              document
                .getElementById(id)
                ?.scrollIntoView({ behavior: "smooth", block: "start" });
            }}
          >
            {label}
          </a>
        ))}
      </nav>
      <div className="sjtu-product-showcase-examples">
        <Field label="搜索组件" hint="按分类或组件名称筛选">
          {(props) => (
            <Input
              {...props}
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Button、Dialog、Agent…"
            />
          )}
        </Field>
        {matches("基础控件 Button Field Input") && (
          <ExamplePanel
            id="controls"
            title="基础控件"
            description="同一套按钮、输入与字段，保留原生键盘和表单语义。"
            path="ui/components/Button.tsx"
            source={buttonSource}
          >
            <div className="sjtu-product-showcase-row">
              <Button onClick={() => setClicks((value) => value + 1)}>
                点击体验 · {clicks}
              </Button>
              <Button disabled>不可用</Button>
            </div>
            <Field label="学习计划名称" hint={name.length + " 个字符"}>
              {(props) => (
                <Input
                  {...props}
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="输入本周计划"
                />
              )}
            </Field>
            <pre>
              <code>{'import { Button, Field, Input } from "@/ui";'}</code>
            </pre>
          </ExamplePanel>
        )}
        {matches("反馈状态 LoadingState EmptyState ErrorState") && (
          <ExamplePanel
            id="feedback"
            title="反馈状态"
            description="在同一空间保留加载、空列表与错误恢复的反馈。"
            path="ui/components/States.tsx"
            source={statesSource}
          >
            <div className="sjtu-product-showcase-row">
              <Button variant="outline" onClick={() => setFeedback("loading")}>
                加载状态
              </Button>
              <Button variant="outline" onClick={() => setFeedback("error")}>
                错误状态
              </Button>
              <Button variant="outline" onClick={() => setFeedback("empty")}>
                空状态
              </Button>
            </div>
            {feedback === "loading" ? (
              <LoadingState label="正在读取演示资料…" />
            ) : feedback === "error" ? (
              <ErrorState
                message="演示读取失败"
                retry={() => setFeedback("empty")}
              />
            ) : (
              <EmptyState
                title="资料已整理"
                description="此处展示已有组件的空状态。"
              />
            )}
          </ExamplePanel>
        )}
        {matches("浮层 Dialog") && (
          <ExamplePanel
            id="overlays"
            title="浮层"
            description="真实受控弹窗，支持 Escape、焦点约束与关闭后焦点恢复。"
            path="ui/components/Dialog.tsx"
            source={dialogSource}
          >
            <Button onClick={() => setDialog(true)}>打开演示弹窗</Button>
            <Dialog
              open={dialog}
              onOpenChange={setDialog}
              title="安排学习时间"
              description="与应用共用 Dialog。"
              footer={<Button onClick={() => setDialog(false)}>完成</Button>}
            >
              <p>关闭后返回刚才的按钮，草稿由父组件管理。</p>
            </Dialog>
          </ExamplePanel>
        )}
        {matches("组合 Tabs Panel") && (
          <ExamplePanel
            id="patterns"
            title="组合"
            description="组合相同的 Panel、Tabs 和 Button，避免复制页面实现。"
            path="ui/components/Tabs.tsx"
            source={tabsSource}
          >
            <Tabs value={selection} onValueChange={setSelection}>
              <TabsList aria-label="学习资料示例">
                <TabsTrigger value="materials">课程资料</TabsTrigger>
                <TabsTrigger value="notes">学习笔记</TabsTrigger>
              </TabsList>
              <TabsContent value="materials">
                当前选择：课程资料。PDF 阅读请到上方真实工作区体验。
              </TabsContent>
              <TabsContent value="notes">
                当前选择：学习笔记。文本与 Markdown 渲染来自同一产品组件。
              </TabsContent>
            </Tabs>
          </ExamplePanel>
        )}
        {matches("Agent AIChatComposer AIChatView") && (
          <ExamplePanel
            id="agent"
            title="Agent"
            description="AI 消息、工具轨迹、取消与会话恢复仍由实际产品负责。"
            path="components/AIChatComposer.tsx"
            source={composerSource}
          >
            <Button onClick={onAI}>体验 AI 工作区</Button>
            <p>
              发送问题后可以停止，演示事件按游标读取；完成后回复只保存一次。此处不连接真实模型。
            </p>
            <code>AIChatView → api.ts → PreviewBridge → 内存任务快照</code>
          </ExamplePanel>
        )}
      </div>
    </div>
  );
}

/** 展示层只组织生产 App 与已有组件目录，不引入另一套产品实现。 */
export function ProductShowcase({ theme = "light" }: { theme?: ThemeMode }) {
  const [view, setView] = useState<ViewName>("overview");
  const [tab, setTab] = useState<"product" | "components">("product");
  const scene = scenes.find((item) => item.view === view) ?? scenes[0];
  const openAI = () => {
    setView("ai-chat");
    setTab("product");
    window.scrollTo?.({ top: 0, behavior: "smooth" });
  };
  return (
    <div className="sjtu-product-showcase">
      <header className="sjtu-product-showcase-header">
        <a
          href="#showcase-top"
          onClick={(event) => {
            event.preventDefault();
            document
              .getElementById("showcase-top")
              ?.scrollIntoView({ behavior: "smooth" });
          }}
          className="sjtu-product-showcase-brand"
        >
          SJTU Learning Assistant <span>v{version}</span>
        </a>
        <nav aria-label="展示导航">
          <Button
            variant={tab === "product" ? "outline" : "ghost"}
            onClick={() => setTab("product")}
          >
            产品展示
          </Button>
          <Button
            variant={tab === "components" ? "outline" : "ghost"}
            onClick={() => setTab("components")}
          >
            组件库
          </Button>
          <SourceLink path="ui/product/ProductShowcase.tsx" />
        </nav>
      </header>
      <section id="showcase-top" className="sjtu-product-showcase-hero">
        <p className="sjtu-product-showcase-eyebrow">
          来自真实应用的交互与组件
        </p>
        <h1>
          学习的每一步，
          <br />
          在同一个工作空间。
        </h1>
        <p>
          课程、资料、视频、日程与 AI。直接操作下面的生产页面，查看组件与实现。
        </p>
      </section>
      <section
        aria-label="产品交互展示"
        className={tab === "product" ? "" : "sjtu-product-showcase-hidden"}
        inert={tab !== "product"}
      >
        <div className="sjtu-product-showcase-scenes" aria-label="展示场景">
          {scenes.map((item) => (
            <Button
              key={item.view}
              variant={view === item.view ? "outline" : "ghost"}
              aria-pressed={view === item.view}
              onClick={() => setView(item.view)}
            >
              {item.name}
            </Button>
          ))}
        </div>
        <div className="sjtu-product-showcase-stage">
          <div className="sjtu-product-showcase-demo">
            <ProductPreview view={view} theme={theme} />
          </div>
          <aside
            className="sjtu-product-showcase-note"
            aria-label="当前场景说明"
          >
            <span>交互演示</span>
            <h2>{scene.name}</h2>
            <p>{scene.note}</p>
            <SourceLink path={scene.source} />
            <p className="sjtu-product-showcase-disclosure">
              生产
              App、原有路由与样式；服务数据在内存中模拟。刷新或切换场景会重置演示。真实登录、校园写入、下载与模型请求在桌面应用执行。
            </p>
          </aside>
        </div>
      </section>
      {tab === "components" && <ComponentExamples onAI={openAI} />}
      <footer>
        所有示例复用本仓库组件。展示组织参考 Dela
        的场景与组件目录；源码、视觉资产和交互均来自本项目。
      </footer>
    </div>
  );
}
