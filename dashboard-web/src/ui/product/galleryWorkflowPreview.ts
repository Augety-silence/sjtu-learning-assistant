import type {
  ArchiveEntry,
  ArchiveJob,
  ArchiveJobEvent,
  ArchiveListItem,
  ArchiveVersion,
  KnowledgeCompilerTask,
  RestorePlan,
  TranscriptBatch,
  TranscriptJob,
} from "@/lib/types";
import { pdfDataUrl, slideDataUrl } from "./documentPreview";
import type { ProductData } from "./fixtures";
import { getGalleryLocalResources } from "./galleryLocalResources";

export const galleryWorkflowMessage =
  "HTML 内存仿真工作流；不写磁盘、不上传云盘、不调用模型。原文节选来自已导出的本机资源。";
const now = () => new Date().toISOString();
const id = (prefix: string) => `${prefix}-${crypto.randomUUID()}`;
const snap = <T extends object>(value: T) =>
  structuredClone({
    ...value,
    preview: true,
    preview_message: galleryWorkflowMessage,
  });
const index = (value: unknown, fallback = 0) =>
  value === undefined
    ? fallback
    : typeof value === "number" && Number.isInteger(value) && value >= 0
      ? value
      : (() => {
          throw new Error("分页位置须为非负整数");
        })();

/** 每次创建只持有当前 HTML 会话状态，任务按读取时间推进，无后台副作用。 */
export function createGalleryWorkflowPreview(data: ProductData) {
  const resources = getGalleryLocalResources()?.resources || [];
  const originals = resources.map((resource) => ({
    ...resource,
    text:
      resource.text ||
      resource.searchPages?.map((page) => page.text).join("\n\n") ||
      "",
  }));
  const entries: ArchiveListItem[] = structuredClone(data.archiveList.items);
  const archiveJobs: ArchiveJob[] = structuredClone(data.archiveJobs);
  const archiveEvents = new Map<string, ArchiveJobEvent[]>();
  const restorePlans = new Map<string, RestorePlan>();
  const restorePolicies = new Map<string, string>();
  const authorizedRoots = new Set<string>();
  const archiveRequests = new Map<string, ArchiveJob>();
  const exports = new Map<string, { filename: string; data_url: string }>();
  let backupStarted: number | null = null;
  let backupFinished = false;
  let backupConfigured = true;
  let task: KnowledgeCompilerTask = {
    ...structuredClone(data.knowledgeTask),
    status: "idle",
    task_id: null,
    phase_index: 0,
    progress: {
      done: 0,
      total: originals.filter((item) => item.text).length,
      current_file: null,
    },
    events: [],
    counts: {
      markdown_files: originals.filter((item) => item.text).length,
      processed_files: 0,
      generated_notes: 0,
      warnings: 0,
    },
    error: null,
    finished_at: null,
  };
  let compilerStarted = 0;
  const compiled = new Map<
    string,
    {
      id: string;
      title: string;
      text: string;
      originalId: string;
      relativePath: string;
    }
  >();
  const recovered = new Map<
    string,
    { status: string; action: string; request_id: string; error?: string }
  >();
  const batches = new Map<string, TranscriptBatch>();
  const transcriptStarts = new Map<string, number>();
  let subtitleReady = true;
  let recording = {
    enabled: false,
    paused: true,
    scope: "current_term",
    status: "paused",
    counts: {
      total: data.media.items.length,
      completed: 0,
      requests: 0,
      failed: 0,
    },
  };

  const media = (sourceId: unknown) => {
    const item = data.media.items.find((item) => item.source_id === sourceId);
    if (!item) throw new Error("演示媒体不存在，请重新选择视频");
    return item;
  };
  const entry = (entryId: unknown) => {
    const item = entries.find((item) => item.id === entryId);
    if (!item) throw new Error("演示归档记录不存在，请刷新列表");
    return item;
  };
  const version = (item: ArchiveListItem): ArchiveVersion => ({
    id: item.current_version_id || `${item.id}-version`,
    version_number: item.current_version_number || 1,
    size: item.size_bytes || 0,
    file_type: item.filename.split(".").pop() || null,
    mtime_ns: 0,
    archived_at: item.archived_at,
    sha256: item.sha256 || "演示校验值",
    cloud_remote_id: null,
    cloud_remote_path: item.cloud_path,
    cloud_etag: null,
    status: item.version_status,
    last_error: null,
    retry_count: item.retry_count,
  });
  const addEvent = (job: ArchiveJob, message: string) => {
    const values = archiveEvents.get(job.id) || [];
    values.push({
      id: id("gallery-event"),
      job_id: job.id,
      event_type: "preview",
      status: job.status,
      message: `仿真：${message}`,
      details: { preview: true },
      bytes_done: job.bytes_done,
      bytes_total: job.bytes_total,
      created_at: now(),
    });
    archiveEvents.set(job.id, values.slice(-32));
  };
  const archiveJob = (jobId: unknown) => {
    const job = archiveJobs.find((job) => job.id === jobId);
    if (!job) throw new Error("演示归档任务不存在");
    return job;
  };
  const publish = () => {
    for (const item of originals.filter((item) => item.text)) {
      const documentId = `gallery-compiled-${item.id}`;
      compiled.set(documentId, {
        id: documentId,
        title: item.name.replace(/\.[^.]+$/, "") + " · 原文节选.md",
        originalId: item.id,
        relativePath: item.relativePath,
        text: `# ${item.name}\n\n> 本机原文节选；仅整理为演示阅读结构，未调用模型。来源：${item.relativePath}\n\n${item.text}`,
      });
    }
  };
  const refreshCompiler = () => {
    if (task.status !== "running") return;
    const elapsed = Date.now() - compilerStarted;
    if (elapsed < 1400) {
      task.phase_index = Math.min(5, 1 + Math.floor(elapsed / 280));
      task.progress.done = Math.min(
        task.progress.total,
        Math.floor((task.progress.total * elapsed) / 1400),
      );
      return;
    }
    publish();
    task = {
      ...task,
      status: compiled.size ? "completed" : "completed_with_warnings",
      phase_index: 6,
      current_phase: null,
      progress: {
        done: task.progress.total,
        total: task.progress.total,
        current_file: null,
      },
      counts: {
        ...task.counts,
        processed_files: compiled.size,
        generated_notes: 0,
        warnings: originals.length - compiled.size,
      },
      warnings: originals
        .filter((item) => !item.text)
        .map((item) => `${item.name} 未导出正文，保留原文件入口。`),
      updated_at: now(),
      finished_at: now(),
      events: [
        ...task.events,
        {
          time: now(),
          level: "success",
          message: `仿真整理完成：${compiled.size}份本机原文可阅读；未生成模型笔记。`,
        },
      ],
    };
  };
  const refreshTranscripts = () => {
    for (const batch of batches.values()) {
      for (const job of batch.jobs) {
        if (job.status !== "organizing") continue;
        const elapsed =
          Date.now() - (transcriptStarts.get(job.id) ?? Date.now());
        const duration =
          typeof window !== "undefined" &&
          window.__SJTU_GALLERY_SCENE__?.id === "workflow-media-cancel" &&
          job.attempts === 1
            ? 18000
            : 1400;
        job.progress = Math.min(100, Math.round((elapsed / duration) * 100));
        if (elapsed >= duration) {
          job.status = "completed";
          job.stage = "completed";
          job.lesson_notes_status = "completed";
          job.message = "仿真字幕整理完成，未调用转录或模型接口。";
        }
      }
      batch.status = batch.jobs.every((job) => job.status === "completed")
        ? "completed"
        : batch.jobs.every((job) => job.status === "cancelled")
          ? "cancelled"
          : "organizing";
      batch.progress = Math.round(
        batch.jobs.reduce((sum, job) => sum + job.progress, 0) /
          Math.max(1, batch.jobs.length),
      );
      batch.updated_at = now();
    }
  };
  const findTranscript = (jobId: unknown) => {
    for (const batch of batches.values()) {
      const job = batch.jobs.find((job) => job.id === jobId);
      if (job) return { batch, job };
    }
    throw new Error("演示媒体任务不存在");
  };
  const vtt =
    "WEBVTT\n\n00:00:00.000 --> 00:00:04.000\n【仿真字幕】阅读课程资料并记录关键词。\n\n00:00:04.000 --> 00:00:08.000\n【仿真字幕】整理实验问题与学习日程。\n";
  const classroomChapters = [
    {
      start_ms: 0,
      end_ms: 10000,
      title: "课堂仿真 · 从问题到模型",
      content:
        "【课堂仿真】把现实问题写成数学模型：变量定义选择，约束描述边界，在可行域中寻找更优解。",
    },
    {
      start_ms: 10000,
      end_ms: 20000,
      title: "课堂仿真 · 原问题与对偶",
      content:
        "【课堂仿真】原问题为 min c^T x，约束 Ax≥b、x≥0；对偶为 max b^T y，约束 A^T y≤c、y≥0。对偶给出可核验的下界；满足条件时最优值一致。",
    },
    {
      start_ms: 20000,
      end_ms: 30000,
      title: "课堂仿真 · 复习线索",
      content:
        "【课堂仿真】关联 note_3_duality.pdf 与建模与优化2026大纲.docx，复习时依次定义变量、写出约束、检查结果。",
    },
  ];
  const classroomContent = [
    "此内容为课堂仿真动画的学习提纲，未读取真实课堂录音；未调用模型。",
    ...classroomChapters.map(
      (chapter) => "## " + chapter.title + "\n\n" + chapter.content,
    ),
    "关联材料：note_3_duality.pdf、建模与优化2026大纲.docx。动画为概念示意。",
  ].join("\n\n");
  const timestamp = (milliseconds: number) =>
    "00:00:" + String(milliseconds / 1000).padStart(2, "0") + ".000";
  const classroomVtt =
    "WEBVTT\n\n" +
    classroomChapters
      .map(
        (chapter) =>
          timestamp(chapter.start_ms) +
          " --> " +
          timestamp(chapter.end_ms) +
          "\n" +
          chapter.content,
      )
      .join("\n\n") +
    "\n";
  const subtitleFor = (sourceId: unknown) =>
    sourceId === "visual-video-1" ? classroomVtt : vtt;
  const artifact = (artifactId: unknown) => {
    if (typeof artifactId !== "string") throw new Error("演示产物标识无效");
    const jobId = artifactId.replace(/:(raw_vtt|lesson_summary|lesson)$/, "");
    const { job } = findTranscript(jobId);
    if (job.status !== "completed")
      throw new Error("仿真任务尚未完成，请等待或重试");
    const kind = artifactId.slice(jobId.length + 1);
    if (!["raw_vtt", "lesson_summary", "lesson"].includes(kind))
      throw new Error("演示产物不存在");
    return {
      id: artifactId,
      kind,
      content:
        kind === "raw_vtt"
          ? subtitleFor(job.source_id)
          : job.source_id === "visual-video-1"
            ? `# ${job.title}\n\n${classroomContent}`
            : `# ${job.title}\n\n【仿真整理结果】此内容为交互演示样例，未读取真实录音或调用模型。\n\n1. 阅读课程资料。\n2. 对照关键词与实验要求。\n3. 将问题加入学习日程。`,
    };
  };

  const read = (
    action: string,
    payload: Record<string, unknown> = {},
  ): unknown => {
    switch (action) {
      case "archive_list": {
        const filtered = entries.filter(
          (item) =>
            (!payload.query ||
              `${item.filename} ${item.relative_path}`
                .toLowerCase()
                .includes(String(payload.query).toLowerCase())) &&
            (!payload.status ||
              payload.status === "all" ||
              item.status === payload.status),
        );
        filtered.sort((a, b) =>
          payload.sort === "filename_asc"
            ? a.filename.localeCompare(b.filename, "zh")
            : String(b.updated_at).localeCompare(String(a.updated_at)),
        );
        const offset = payload.cursor
            ? index(Number(payload.cursor))
            : index(payload.offset),
          limit = Math.max(1, Math.min(100, index(payload.limit, 25)));
        return snap({
          items: filtered.slice(offset, offset + limit),
          total: filtered.length,
          limit,
          offset,
          next_cursor:
            offset + limit < filtered.length ? String(offset + limit) : null,
          has_more: offset + limit < filtered.length,
        });
      }
      case "archive_detail": {
        const item = entry(payload.entry_id);
        return snap<ArchiveEntry>({ ...item, versions: [version(item)] });
      }
      case "archive_start": {
        if (payload.cancelled === true)
          throw new Error("未选择演示归档文件，已取消");
        if (archiveJobs.length >= 128)
          throw new Error("演示任务已达上限，请重置演示");
        const requestId =
          typeof payload.idempotency_key === "string"
            ? payload.idempotency_key
            : "";
        if (requestId && archiveRequests.has(requestId))
          return snap(archiveRequests.get(requestId)!);
        const resource = payload.source_id
          ? resources.find((item) => item.id === payload.source_id)
          : resources[0];
        if (payload.source_id && !resource)
          throw new Error("演示本机资源不存在");
        const original = resources.length ? resource : null;
        const item: ArchiveListItem = {
          ...structuredClone(entries[0] || data.archiveList.items[0]),
          id: id("gallery-archive-entry"),
          filename: original?.name || "演示学习笔记.md",
          original_abs_path: "/演示工作区/" + (original?.name || "学习笔记.md"),
          relative_path: original?.relativePath || "学习笔记.md",
          status: payload.preview_failure ? "failed" : "archived",
          entry_status: payload.preview_failure ? "failed" : "archived",
          source_kind: "gallery",
          size_bytes: original?.bytes || 0,
          sha256: original?.sha256 || "演示校验值",
          current_version_id: id("gallery-version"),
          current_version_number: 1,
          version_status: payload.preview_failure ? "failed" : "archived",
          updated_at: now(),
          archived_at: now(),
          retry_count: 0,
        };
        entries.unshift(item);
        const job: ArchiveJob = {
          id: id("gallery-archive-job"),
          idempotency_key: requestId || id("gallery-request"),
          kind: "archive",
          entry_id: item.id,
          version_id: item.current_version_id,
          status: item.status === "failed" ? "failed" : "completed",
          bytes_total: item.size_bytes || 0,
          bytes_done: item.status === "failed" ? 0 : item.size_bytes || 0,
          conflict_policy: null,
          last_error:
            item.status === "failed" ? "仿真归档失败，可点击重试。" : null,
          attempt_count: 1,
          created_at: now(),
          started_at: now(),
          finished_at: now(),
          retryable: item.status === "failed",
        };
        archiveJobs.unshift(job);
        addEvent(job, job.last_error || "已模拟归档完成；本机原文件保留。");
        if (requestId) archiveRequests.set(requestId, job);
        return snap(job);
      }
      case "archive_retry": {
        const job = archiveJob(payload.job_id);
        if (job.status !== "failed")
          return snap({ ...job, deduplicated: true });
        job.status = "completed";
        job.bytes_done = job.bytes_total;
        job.last_error = null;
        job.attempt_count++;
        job.retryable = false;
        job.finished_at = now();
        if (job.entry_id)
          Object.assign(entry(job.entry_id), {
            status: "archived",
            entry_status: "archived",
            version_status: "archived",
          });
        addEvent(job, "重试成功，演示状态已更新。");
        return snap(job);
      }
      case "archive_jobs":
        return snap({
          items: archiveJobs
            .filter((job) => !payload.status || job.status === payload.status)
            .slice(0, index(payload.limit, 20)),
        });
      case "archive_job_events": {
        const job = archiveJob(payload.job_id);
        return snap({ items: archiveEvents.get(job.id) || [] });
      }
      case "archive_authorize_root": {
        if (payload.cancelled === true) throw new Error("未选择演示恢复目录");
        const rootId = id("gallery-root");
        authorizedRoots.add(rootId);
        return snap({
          id: rootId,
          path: "/演示恢复目录",
          source: "HTML 内存仿真",
        });
      }
      case "restore_plan": {
        const item = entry(payload.entry_id);
        if (
          !["original", "choose_location", "save_as"].includes(
            String(payload.mode),
          )
        )
          throw new Error("恢复模式无效");
        if (
          payload.mode !== "original" &&
          !authorizedRoots.has(String(payload.authorized_root_id))
        )
          throw new Error("请先授权演示恢复目录");
        if (
          payload.version_id &&
          payload.version_id !== item.current_version_id
        )
          throw new Error("演示归档版本不存在");
        if (restorePlans.size >= 128)
          throw new Error("演示恢复计划已达上限，请重置");
        const target =
          payload.mode === "original"
            ? item.original_abs_path || `/演示恢复目录/${item.filename}`
            : `/演示恢复目录/${item.filename}`;
        const expected = {
          size: item.size_bytes,
          mtime_ns: 0,
          sha256: item.sha256,
        };
        const job: ArchiveJob = {
          id: id("gallery-restore"),
          idempotency_key: id("gallery-plan"),
          kind: "restore",
          entry_id: item.id,
          version_id: item.current_version_id,
          status: "planned",
          bytes_total: item.size_bytes || 0,
          bytes_done: 0,
          conflict_policy: null,
          last_error: null,
          attempt_count: 1,
          created_at: now(),
          started_at: null,
          finished_at: null,
          target,
        };
        const plan: RestorePlan = {
          job,
          target,
          missing_directories: [],
          existing: {
            size: item.size_bytes,
            mtime_ns: 0,
            sha256: "演示现有文件校验值",
          },
          comparison: {
            size_matches: true,
            mtime_matches: true,
            hash_matches: false,
          },
          expected,
          requires_directory_confirmation: false,
        };
        restorePlans.set(job.id, plan);
        archiveJobs.unshift(job);
        addEvent(job, "恢复计划已建立，尚未模拟执行。");
        return snap(plan);
      }
      case "restore_execute": {
        const plan = restorePlans.get(String(payload.job_id));
        if (!plan) throw new Error("演示恢复计划不存在，请重新检查目标");
        const policy = String(payload.conflict_policy);
        if (!["skip", "save_as", "overwrite", "compare"].includes(policy))
          throw new Error("恢复冲突策略无效");
        if (restorePolicies.has(plan.job.id)) {
          if (restorePolicies.get(plan.job.id) !== policy)
            throw new Error("计划已执行，不能改变冲突策略");
          return snap(plan.job);
        }
        if (
          plan.requires_directory_confirmation &&
          payload.confirm_create_dirs !== true
        )
          throw new Error("请确认演示计划中的目录");
        Object.assign(plan.job, {
          status: policy === "skip" ? "skipped" : "completed",
          bytes_done:
            policy === "compare" || policy === "skip"
              ? 0
              : plan.job.bytes_total,
          conflict_policy: policy,
          started_at: now(),
          finished_at: now(),
          comparison: { existing: plan.existing, expected: plan.expected },
        });
        restorePolicies.set(plan.job.id, policy);
        addEvent(
          plan.job,
          policy === "compare"
            ? "仅模拟文件对照，没有写入。"
            : "演示恢复完成，没有写入本机文件。",
        );
        return snap(plan.job);
      }
      case "archive_organize":
        return snap({
          classified: resources.length,
          reused: 0,
          fallback: 0,
          moved: 0,
          unchanged: resources.length,
          failed: 0,
          message: "仿真分类结果已展示，未移动原文件。",
        });
      case "backup_token_save":
        if (typeof payload.token !== "string" || !payload.token.trim())
          throw new Error("请填写演示云盘凭据");
        backupConfigured = true;
        return snap({ configured: true });
      case "backup_token_delete":
        backupConfigured = false;
        return snap({ configured: false });
      case "backup_start":
        if (!backupConfigured) throw new Error("请先保存演示云盘凭据");
        if (backupStarted !== null && !backupFinished)
          return snap({ status: "already_running" });
        backupStarted = Date.now();
        backupFinished = false;
        return snap({ status: "started" });
      case "backup_status": {
        const elapsed = backupStarted === null ? 0 : Date.now() - backupStarted;
        if (backupStarted !== null && elapsed >= 1400) backupFinished = true;
        const total = data.backupStatus.counts.ready;
        return snap({
          ...data.backupStatus,
          available: backupConfigured,
          availability_message: backupConfigured
            ? "演示云盘连接可用；未建立真实连接。"
            : "演示云盘凭据已删除。",
          status:
            backupStarted === null
              ? "idle"
              : backupFinished
                ? "finished"
                : "running",
          progress:
            backupStarted !== null && !backupFinished
              ? {
                  done: Math.min(total, Math.round((total * elapsed) / 1400)),
                  total,
                  current_name: resources[0]?.name || "演示资料",
                  files: {
                    completed: Math.min(
                      total,
                      Math.round((total * elapsed) / 1400),
                    ),
                    pending: Math.max(
                      0,
                      total - Math.round((total * elapsed) / 1400),
                    ),
                    failed: 0,
                  },
                }
              : null,
          last_result: backupFinished
            ? {
                started_at: new Date(backupStarted!).toISOString(),
                finished_at: now(),
                uploaded: total,
                skipped_existing: 0,
                local_removed: 0,
                failed: 0,
                failures: [],
              }
            : data.backupStatus.last_result,
        });
      }
      case "knowledge_compiler_pick_folder":
        return snap(
          payload.cancelled
            ? { cancelled: true }
            : {
                cancelled: false,
                path: "/演示本机资源",
                name: "已导出的本机资源节选",
              },
        );
      case "knowledge_compiler_inspect":
        if (!String(payload.source_root || "").trim())
          throw new Error("请选择演示资料目录");
        return snap({
          source_name: "本机资源节选",
          markdown_files: originals.filter((item) => item.text).length,
          document_files: resources.length,
          total_bytes: resources.reduce((total, item) => total + item.bytes, 0),
          image_references: resources.filter((item) => item.kind === "image")
            .length,
          courses: [...new Set(resources.map((item) => item.course))],
          truncated_courses: false,
        });
      case "knowledge_compiler_start": {
        refreshCompiler();
        if (task.status === "running")
          return snap({ status: "already_running", task });
        if (
          !String(payload.source_root || "").trim() ||
          !String(payload.target_root || "").trim() ||
          payload.source_root === payload.target_root
        )
          throw new Error("请选择不同的演示来源和输出目录");
        if (!["foundation", "full", "documents"].includes(String(payload.mode)))
          throw new Error("知识整理模式无效");
        compilerStarted = Date.now();
        task = {
          ...task,
          status: payload.preview_failure ? "failed" : "running",
          task_id: id("gallery-compiler"),
          source_name: "本机资源节选",
          target_name: "演示知识库",
          mode: payload.mode as KnowledgeCompilerTask["mode"],
          phase_index: 1,
          current_phase: {
            id: "originals",
            label: "仿真整理本机原文",
            model: "未调用模型",
          },
          progress: {
            done: 0,
            total: originals.filter((item) => item.text).length,
            current_file: originals[0]?.name || null,
          },
          counts: {
            markdown_files: originals.filter((item) => item.text).length,
            processed_files: 0,
            generated_notes: 0,
            warnings: 0,
          },
          warnings: [],
          events: [
            {
              time: now(),
              level: "info",
              message: "仿真整理启动，原文来自已导出的本机资源。",
            },
          ],
          error: payload.preview_failure
            ? "演示整理失败，可重新启动重试。"
            : null,
          started_at: now(),
          updated_at: now(),
          finished_at: null,
        };
        return snap({ status: "started", task });
      }
      case "knowledge_compiler_status":
        refreshCompiler();
        return snap(task);
      case "knowledge_compiler_cancel":
        if (task.status === "running") {
          task.status = "cancelled";
          task.current_phase = null;
          task.updated_at = now();
          task.finished_at = now();
          task.events.push({
            time: now(),
            level: "warning",
            message: "演示整理已取消，后续读取不会发布晚到结果。",
          });
        }
        return snap(task);
      case "course_markdown_status":
        return snap({
          enabled: data.settings.course_markdown_enabled,
          status: data.settings.course_markdown_enabled
            ? "completed_with_warnings"
            : "disabled",
          output_root: "/演示知识库",
          daily_limit: data.settings.course_markdown_daily_calls,
          calls_today: 0,
          total: resources.length,
          completed: recovered.size,
          pending: Math.max(0, resources.length - recovered.size),
          failed: 0,
          issues: ["此页仅整理已导出的本机原文；没有模型调用。"],
          issue_items: resources.map((item) => ({
            source_id: item.id,
            name: item.name,
            course: item.course,
            status: recovered.has(item.id) ? "completed" : "pending",
            reason: recovered.has(item.id)
              ? "本机原文已在演示知识库保留。"
              : "待选择原文保留或模拟重试。",
            advice: "点击保留本地正文查看原文整理结果。",
            text_ready: originals.some(
              (original) => original.id === item.id && original.text,
            ),
            last_recovery: recovered.get(item.id),
          })),
        });
      case "course_markdown_recover": {
        if (
          !["retry", "local_text", "import_md"].includes(String(payload.action))
        )
          throw new Error("课件恢复动作无效");
        if (payload.cancelled)
          return snap({ cancelled: true, status: "cancelled" });
        const original = originals.find(
          (item) => item.id === payload.source_id && item.text,
        );
        if (!original)
          throw new Error(
            "此资源未导出正文，请在正常应用读取原文件，或选择有正文的演示资源",
          );
        publish();
        recovered.set(original.id, {
          status: "completed",
          action: String(payload.action),
          request_id: String(payload.request_id || id("gallery-recover")),
        });
        return snap({ status: "completed", cancelled: false });
      }
      case "compiled_knowledge_sources":
        if (!compiled.size) return undefined;
        return snap({
          items: [
            {
              id: "gallery-compiled",
              name: "本机原文节选知识库",
              kind: "automatic",
              root: "/演示知识库",
              count: compiled.size,
            },
          ],
          count: compiled.size,
          issues: [],
          truncated: false,
        });
      case "compiled_knowledge_search": {
        if (
          !compiled.size ||
          (payload.source_id && payload.source_id !== "gallery-compiled")
        )
          return undefined;
        const matching = [...compiled.values()].filter(
          (item) =>
            !payload.query ||
            `${item.title} ${item.text}`
              .toLowerCase()
              .includes(String(payload.query).toLowerCase()),
        );
        const offset = index(payload.offset),
          limit = Math.max(1, Math.min(100, index(payload.limit, 20)));
        return snap({
          items: matching.slice(offset, offset + limit).map((item) => ({
            id: item.id,
            source_id: "gallery-compiled",
            source_name: "本机原文节选知识库",
            title: item.title,
            relative_path: item.relativePath,
            folder: "",
            status: "completed",
            match_offset: 0,
            snippet: item.text.slice(0, 180),
          })),
          count: matching.length,
          next_offset: offset + limit < matching.length ? offset + limit : null,
          issues: [],
          truncated: false,
          folders: [],
        });
      }
      case "compiled_knowledge_read": {
        const item = compiled.get(String(payload.document_id));
        if (!item) return undefined;
        const offset = index(payload.offset),
          limit = Math.max(1, Math.min(12000, index(payload.max_chars, 8000)));
        return snap({
          id: item.id,
          source_id: "gallery-compiled",
          source_name: "本机原文节选知识库",
          title: item.title,
          relative_path: item.relativePath,
          folder: "",
          status: "completed",
          content_sha256:
            resources.find((resource) => resource.id === item.originalId)
              ?.sha256 || "",
          text: item.text.slice(offset, offset + limit),
          citation: item.relativePath,
          section: "本机原文",
          offset,
          next_offset:
            offset + limit < item.text.length ? offset + limit : null,
          total_chars: item.text.length,
          truncated: false,
        });
      }
      case "compiled_knowledge_open":
        return snap({
          status: "preview",
          message: "本机原文已在演示阅读器展示；不打开系统文件。",
        });
      case "transcript_batch_start": {
        if (
          !Array.isArray(payload.source_ids) ||
          !payload.source_ids.length ||
          payload.source_ids.length > 30
        )
          throw new Error("请选择1至30个演示视频");
        refreshTranscripts();
        const ids = [...new Set(payload.source_ids.map(String))];
        ids.forEach((sourceId) => media(sourceId));
        const active = [...batches.values()].find(
          (batch) =>
            batch.status === "organizing" &&
            batch.jobs.some((job) => ids.includes(job.source_id)),
        );
        if (active) return snap(active);
        if (batches.size >= 64) throw new Error("演示媒体任务已达上限，请重置");
        const batchId = id("gallery-batch");
        const jobs: TranscriptJob[] = ids.map((sourceId) => {
          const jobId = id("gallery-transcript");
          transcriptStarts.set(jobId, Date.now());
          return {
            id: jobId,
            batch_id: batchId,
            source_id: sourceId,
            title: media(sourceId).name,
            status: "organizing",
            stage: "map",
            progress: 0,
            attempts: 1,
            retryable: true,
            message: "仿真整理中，未调用模型。",
            updated_at: now(),
          };
        });
        const batch: TranscriptBatch = {
          id: batchId,
          course_id: String(payload.course_id || "1001"),
          course_name: media(ids[0]).course_name || "演示课程",
          status: "organizing",
          progress: 0,
          created_at: now(),
          updated_at: now(),
          jobs,
        };
        batches.set(batchId, batch);
        return snap(batch);
      }
      case "transcript_batch_get":
        refreshTranscripts();
        if (!batches.has(String(payload.batch_id)))
          throw new Error("演示媒体批次不存在");
        return snap(batches.get(String(payload.batch_id))!);
      case "transcript_jobs":
        refreshTranscripts();
        return snap({
          items: [...batches.values()]
            .filter(
              (batch) =>
                !payload.course_id ||
                String(batch.course_id) === String(payload.course_id),
            )
            .flatMap((batch) => batch.jobs),
        });
      case "transcript_cancel": {
        const { batch, job } = findTranscript(payload.job_id);
        if (job.status === "organizing") {
          job.status = "cancelled";
          job.stage = "cancelled";
          job.message = "仿真任务已取消，不会出现晚到结果。";
        }
        refreshTranscripts();
        return snap(batch);
      }
      case "transcript_retry": {
        const { batch, job } = findTranscript(payload.job_id);
        if (job.status !== "organizing") {
          job.status = "organizing";
          job.stage = "map";
          job.progress = 0;
          job.attempts++;
          transcriptStarts.set(job.id, Date.now());
        }
        refreshTranscripts();
        return snap(batch);
      }
      case "transcript_artifacts": {
        const { job } = findTranscript(payload.job_id);
        if (job.status !== "completed") return snap({ items: [] });
        return snap({
          items: [
            {
              id: `${job.id}:raw_vtt`,
              kind: "raw_vtt",
              label: "仿真字幕原文",
              content_type: "text/vtt",
            },
            {
              id: `${job.id}:lesson_summary`,
              kind: "lesson_summary",
              label: "仿真内容提纲",
              content_type: "text/markdown",
            },
            {
              id: `${job.id}:lesson`,
              kind: "lesson",
              label: "仿真学习讲义",
              content_type: "text/markdown",
            },
          ],
        });
      }
      case "transcript_artifact_read":
        return snap(artifact(payload.artifact_id));
      case "transcript_artifact_reveal": {
        const result = artifact(payload.artifact_id);
        return snap({
          id: result.id,
          status: "preview",
          data_url: `data:text/plain;charset=utf-8,${encodeURIComponent(result.content)}`,
        });
      }
      case "transcript_v2_artifacts":
        return snap({
          available: false,
          status: null,
          pipeline_status: null,
          quality: null,
          warnings: ["演示未执行真实 AI 深度校对，暂无校对产物。"],
          items: [],
        });
      case "transcript_learning_segments": {
        refreshTranscripts();
        const job = [...batches.values()]
          .flatMap((batch) => batch.jobs)
          .find((job) => job.source_id === payload.source_id);
        if (!job || job.status !== "completed")
          return snap({
            status: job?.status === "organizing" ? "processing" : "empty",
            segments: [],
            processing_state:
              job?.status === "cancelled"
                ? "cancelled"
                : job
                  ? "processing"
                  : "not_started",
            processing_done: false,
            is_processing: job?.status === "organizing",
            message: "仿真学习材料尚未就绪，可查看任务或重试。",
          });
        return snap({
          status: "ready",
          processing_state: "completed",
          processing_done: true,
          is_processing: false,
          document: {
            status: "completed",
            title:
              job.source_id === "visual-video-1" ? job.title : "仿真课程讲义",
            content:
              job.source_id === "visual-video-1"
                ? "# " + job.title + "\n\n" + classroomContent
                : "# 仿真课程讲义\n\n此内容为交互演示样例，未调用模型。\n\n阅读资料、整理关键词、核对实验要求。",
          },
          segments:
            job.source_id === "visual-video-1"
              ? classroomChapters.map((chapter, chapterIndex) => ({
                  ...chapter,
                  id: "gallery-classroom-" + (chapterIndex + 1),
                  kind: "summary",
                  source: "HTML 课堂仿真",
                  provisional: true,
                }))
              : [
                  {
                    id: "gallery-learning-1",
                    start_ms: 0,
                    end_ms: 4000,
                    title: "仿真阅读准备",
                    content: "【仿真】阅读课程资料并记录关键词。",
                    kind: "summary",
                    source: "HTML 仿真",
                    provisional: true,
                  },
                  {
                    id: "gallery-learning-2",
                    start_ms: 4000,
                    end_ms: 8000,
                    title: "仿真实验要点",
                    content: "【仿真】对照实验要求与学习日程。",
                    kind: "summary",
                    source: "HTML 仿真",
                    provisional: true,
                  },
                ],
        });
      }
      case "transcript_playback_prepare": {
        media(payload.source_id);
        refreshTranscripts();
        const existing = [...batches.values()].find((batch) =>
          batch.jobs.some((job) => job.source_id === payload.source_id),
        );
        return existing
          ? snap(existing)
          : read("transcript_batch_start", {
              course_id: payload.course_id,
              source_ids: [payload.source_id],
            });
      }
      case "transcript_playback_update":
        media(payload.source_id);
        return snap({
          source_id: payload.source_id,
          seq: payload.seq,
          stale: false,
        });
      case "subtitle_sync_all":
        subtitleReady = true;
        return snap({
          status: "completed",
          scope: "all_courses",
          message: "仿真字幕同步完成，未联网同步。",
        });
      case "video":
        return snap(
          media(payload.source_id).playback || {
            available: false,
            status: "unavailable",
          },
        );
      case "video_subtitles":
        media(payload.source_id);
        return snap({
          status: subtitleReady ? "ready" : "empty",
          message: "演示仿真字幕，未提取真实录播内容。",
          content_type: "text/vtt",
          vtt: subtitleReady ? subtitleFor(payload.source_id) : null,
          cue_count: subtitleReady
            ? payload.source_id === "visual-video-1"
              ? classroomChapters.length
              : 2
            : 0,
        });
      case "video_slides_metadata":
        media(payload.source_id);
        return snap({
          status: "ready",
          message: "演示课件页，用于观察播放器与页面切换。",
          pages: [{ index: 0, time_ms: 0 }],
        });
      case "video_slide_image":
        media(payload.source_id);
        if (payload.page_index !== 0) throw new Error("演示课件页不存在");
        return snap({ data_url: slideDataUrl });
      case "video_slides_pdf":
      case "video_screenshot_pdf": {
        media(payload.source_id);
        if (
          action === "video_screenshot_pdf" &&
          (typeof payload.interval_seconds !== "number" ||
            payload.interval_seconds <= 0 ||
            !Number.isFinite(payload.interval_seconds))
        )
          throw new Error("截图间隔须为正数");
        const token = id("gallery-export"),
          filename =
            action === "video_slides_pdf"
              ? "仿真课件演示.pdf"
              : "仿真视频截图演示.pdf";
        exports.set(token, { filename, data_url: pdfDataUrl });
        return snap({
          status: "ready",
          filename,
          reveal_token: token,
          page_count: 1,
          frame_count: 1,
          size: 0,
          data_url: pdfDataUrl,
        });
      }
      case "academic_export_reveal": {
        const result = exports.get(String(payload.token));
        if (!result) return undefined;
        if (typeof window !== "undefined")
          window.dispatchEvent(
            new CustomEvent("sjtu-gallery-artwork-open", {
              detail: {
                preview: {
                  kind: "pdf",
                  name: result.filename,
                  data_url: result.data_url,
                },
                simulation: true,
              },
            }),
          );
        return snap({ status: "preview", ...result });
      }
      case "recording_asr_status":
        return snap({
          ...recording,
          busy: false,
          coverage: {
            status: "complete",
            total_courses: 1,
            scanned_courses: 1,
            missing_sources: 0,
            inaccessible_courses: [],
          },
        });
      case "recording_asr_jobs":
        return snap({ items: [], total: 0, truncated: false });
      case "recording_asr_scan":
        if (
          payload.scope &&
          !["current_term", "all_unfinished"].includes(String(payload.scope))
        )
          throw new Error("演示转写范围无效");
        recording.scope = String(payload.scope || recording.scope);
        return snap(recording);
      case "recording_asr_start":
        if (payload.consent !== true) throw new Error("请确认演示转写授权");
        recording = {
          ...recording,
          enabled: true,
          paused: false,
          status: "completed",
          scope: String(payload.scope || recording.scope),
          counts: {
            ...recording.counts,
            completed: recording.counts.total,
            requests: 0,
          },
        };
        return snap(recording);
      case "recording_asr_pause":
        recording.paused = true;
        recording.status = "paused";
        return snap(recording);
      case "recording_asr_resume":
        recording.paused = false;
        recording.status = "completed";
        return snap(recording);
      case "recording_asr_retry":
        return snap({
          ...recording,
          message: "演示没有实际失败录音，未发出转写请求。",
        });
      default:
        return undefined;
    }
  };
  return read;
}
