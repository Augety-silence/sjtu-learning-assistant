import {
  ArrowUpRight,
  BookOpen,
  FileText,
  GraduationCap,
  HardDrive,
  Mail,
  ShieldCheck,
} from "lucide-react";
import { useState } from "react";
import { getGalleryLocalResources } from "./galleryLocalResources";
import { getLocalExcerpts } from "./localExcerptPreview";

export function GalleryHeader({
  offline,
  onSelect,
}: {
  offline: boolean;
  onSelect: (id: string) => void;
}) {
  const local = getLocalExcerpts();
  const resources = getGalleryLocalResources();
  const [tab, setTab] = useState<
    "courses" | "assignments" | "files" | "announcements"
  >("courses");
  const [expanded, setExpanded] = useState(false);
  const stats = local
    ? [
        {
          icon: BookOpen,
          value: local.counts.courses,
          label: "本机课程",
          id: "product-materials",
        },
        {
          icon: FileText,
          value: local.counts.assignments,
          label: "缓存作业",
          id: "product-assignments",
        },
        {
          icon: HardDrive,
          value: local.counts.files,
          label: "课程资料",
          id: "product-materials",
        },
        {
          icon: Mail,
          value: local.counts.emails,
          label: "缓存邮件",
          id: "product-messages",
        },
      ]
    : [];
  return (
    <>
      <header className="gallery-header">
        <div className="gallery-brand">
          <span className="gallery-seal">
            <GraduationCap size={27} />
          </span>
          <div>
            <span className="gallery-eyebrow">
              SHANGHAI JIAO TONG UNIVERSITY
            </span>
            <h1>上海交通大学学习助手</h1>
            <p>从一条消息到一份学习成果，让每一步都有回应。</p>
          </div>
        </div>
        <div className="gallery-header-tags">
          <span className="gallery-offline">
            <ShieldCheck size={14} />
            {offline ? "单文件 · 本机演示" : "本机源码预览"}
          </span>
          <span className="gallery-simulated">AI 输出为仿真</span>
        </div>
      </header>
      {resources && (
        <section className="gallery-originals" aria-label="本机原文件">
          <div className="gallery-local-heading">
            <strong>本机原文件 · 可阅读、引用与下载</strong>
            <small>
              {resources.resources.length} 份 ·{" "}
              {Math.round(
                resources.resources.reduce((n, f) => n + f.bytes, 0) / 1024,
              )}{" "}
              KB · {new Date(resources.capturedAt).toLocaleString("zh-CN")}
            </small>
          </div>
          <div className="gallery-original-grid">
            {resources.resources.map((file) => (
              <button
                key={file.id}
                onClick={() => onSelect(`resource-${file.id}`)}
              >
                <span className="gallery-original-format">
                  {file.name.split(".").at(-1)?.toUpperCase()}
                </span>
                <strong>{file.name}</strong>
                <span>
                  {file.course} · {(file.bytes / 1024).toFixed(1)} KB
                  {file.pageCount ? ` · ${file.pageCount}页` : ""}
                </span>
                <small title={file.sha256}>
                  SHA256 {file.sha256.slice(0, 12)}… <ArrowUpRight size={14} />
                </small>
              </button>
            ))}
          </div>
          {resources.errors.map((item) => (
            <p role="alert" key={item.id}>
              {item.name}：{item.message}
            </p>
          ))}
        </section>
      )}
      {local ? (
        <section className="gallery-local" aria-label="本机数据节选">
          <div className="gallery-local-heading">
            <div>
              <span className="gallery-live-dot" />
              本机环境 · 已接入缓存节选{" "}
              <small>
                2.1 数据目录 ·{" "}
                {new Date(local.capturedAt).toLocaleString("zh-CN", {
                  hour12: false,
                })}
              </small>
            </div>
            <button
              aria-expanded={expanded}
              onClick={() => setExpanded((value) => !value)}
            >
              {expanded ? "收起节选" : "查看实际数据"}
            </button>
          </div>
          <div className="gallery-stat-grid">
            {stats.map(({ icon: Icon, value, label, id }) => (
              <button key={label} onClick={() => onSelect(id)}>
                <Icon size={19} />
                <div>
                  <strong>{value.toLocaleString()}</strong>
                  <span>{label}</span>
                </div>
                <ArrowUpRight className="gallery-stat-arrow" size={14} />
              </button>
            ))}
          </div>
          <div className="gallery-course-ribbon">
            {local.courses.slice(0, 6).map((course) => (
              <button
                key={course.source_id}
                onClick={() => {
                  setTab("courses");
                  setExpanded(true);
                }}
              >
                <BookOpen size={13} />
                {course.name}
              </button>
            ))}
          </div>
          {expanded && (
            <div className="gallery-excerpts">
              <div role="tablist" aria-label="本机节选类别">
                {(
                  [
                    ["courses", "课程"],
                    ["assignments", "作业"],
                    ["files", "资料"],
                    ["announcements", "公告"],
                  ] as const
                ).map(([id, label]) => (
                  <button
                    key={id}
                    role="tab"
                    id={"excerpt-tab-" + id}
                    aria-controls="excerpt-content"
                    aria-selected={tab === id}
                    onClick={() => setTab(id)}
                  >
                    {label} <small>{local[id].length}</small>
                  </button>
                ))}
              </div>
              <div
                id="excerpt-content"
                role="tabpanel"
                aria-labelledby={"excerpt-tab-" + tab}
                tabIndex={0}
              >
                {tab === "courses" &&
                  local.courses.map((item) => (
                    <div className="gallery-excerpt-row" key={item.source_id}>
                      <strong>{item.name}</strong>
                      <span>{item.term_name || "学期未记录"}</span>
                    </div>
                  ))}
                {tab === "assignments" &&
                  local.assignments.map((item, index) => (
                    <div className="gallery-excerpt-row" key={index}>
                      <strong>{item.name}</strong>
                      <span>
                        {item.course} ·{" "}
                        {item.due_at?.slice(0, 10) || "无截止日期"} ·{" "}
                        {item.submission_state === "graded"
                          ? "已评分"
                          : item.submission_state || "未记录"}
                      </span>
                    </div>
                  ))}
                {tab === "files" &&
                  local.files.map((item, index) => (
                    <div className="gallery-excerpt-row" key={index}>
                      <strong>{item.name}</strong>
                      <span>
                        {item.course} ·{" "}
                        {item.size === null
                          ? "大小未记录"
                          : (item.size / 1024 / 1024).toFixed(2) + " MB"}{" "}
                        · {item.download_status}
                      </span>
                    </div>
                  ))}
                {tab === "announcements" &&
                  local.announcements.map((item, index) => (
                    <div className="gallery-excerpt-row" key={index}>
                      <strong>{item.title}</strong>
                      <span>
                        {item.course} · {item.posted_at?.slice(0, 10)}
                      </span>
                    </div>
                  ))}
              </div>
              <p>
                {local.scope}
                。历史截止时间原样保留；缓存节选仅展示已读取元数据；下方“本机原文件”提供实际正文与文件字节。以上统计来自本机缓存，未执行在线同步。
              </p>
            </div>
          )}
        </section>
      ) : (
        <div className="gallery-local-empty">
          38 个已有演示入口 · 生产 App 与组件 · 点击或输入，立即观察结果
        </div>
      )}
    </>
  );
}
