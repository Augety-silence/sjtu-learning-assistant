import type { StepEvidence } from "./productGalleryPlayback";
import type { GalleryScene } from "./productGalleryScenes";

export function GalleryResults({
  scene,
  results,
}: {
  scene: GalleryScene;
  results: StepEvidence[];
}) {
  return (
    <>
      <ol className="gallery-steps">
        {scene.steps.map((step, index) => (
          <li
            key={step.label}
            data-status={results[index]?.status || "pending"}
          >
            <span className="gallery-step-index">
              {results[index]?.status === "passed"
                ? "✓"
                : results[index]?.status === "failed"
                  ? "!"
                  : index + 1}
            </span>
            <div>
              <strong>{step.label}</strong>
              <p>
                {results[index]?.detail || "点击自动演示，或在页面中直接操作"}
              </p>
              {results[index]?.before && (
                <div className="gallery-step-change">
                  <span>操作前</span>
                  <p>{results[index].before}</p>
                </div>
              )}
              {results[index]?.after && (
                <div className="gallery-step-change gallery-step-after">
                  <span>操作后</span>
                  <p>{results[index].after}</p>
                </div>
              )}
            </div>
          </li>
        ))}
      </ol>
      <footer className="gallery-source">
        当前页面：<code>{scene.path}</code>
        {scene.view && (
          <span>
            {" "}
            · {scene.view} / {scene.scenario}
          </span>
        )}
        <p>
          本机课程与资料标题来自只读缓存节选；AI输出、媒体正文和操作结果为明确标注的仿真。演示操作在隔离环境内执行，支持系统“减少动态效果”。
        </p>
      </footer>
    </>
  );
}
