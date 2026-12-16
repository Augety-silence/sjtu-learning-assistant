import { getGalleryShuiyuanExcerpts } from "./communityPreview";
import { pdfDataUrl } from "./documentPreview";
import type { ProductData } from "./fixtures";
import { getGalleryLocalResources } from "./galleryLocalResources";
import { localAssignmentItems } from "./localExcerptPreview";
export function createProductReader(data: ProductData) {
  const {
    settings,
    courseCapabilities,
    messages,
    assignment,
    materialTree,
    aiSession,
    aiSessionSummary,
    backupStatus,
    archiveList,
    archiveJobs,
    localProjects,
    knowledgeTask,
    calendar,
    timetableStatus,
    timetableSchedule,
    media,
    gradebook,
    grading,
    overview,
    daysFromNow,
  } = data;
  const onboardingChecks = {
    browser: {
      verified: false,
      status: "pending",
      message: "仿真：等待校园登录检查。",
    },
    canvas: {
      verified: false,
      status: "pending",
      message: "仿真：等待读取课程。",
    },
    ai: {
      verified: false,
      status: "pending",
      message: "仿真：等待 AI 连接检查。",
    },
  };
  const community = getGalleryShuiyuanExcerpts();
  const sceneId =
    typeof window === "undefined" ? "" : window.__SJTU_GALLERY_SCENE__?.id;
  if (
    community &&
    ["system-ai-community-sidebar", "product-campus-web"].includes(
      sceneId || "",
    )
  ) {
    const read = community.reads[0];
    if (read) {
      const title = "水源关于高数复习的建议";
      aiSession.title = aiSessionSummary.title = title;
      aiSession.messages[0].content = title;
      aiSession.messages[1].content = [
        "**AI 仿真摘要 · 本机水源只读节选**",
        `### ${read.topic.title}`,
        `作者：${read.topic.author || "作者未提供"} · ${read.topic.created_at?.slice(0, 10) || ""}`,
        `[查看原始主题](${read.topic.url})`,
        ...read.posts.map(
          (post) =>
            `#### 第 ${post.post_number} 楼 · ${post.author}\n\n${post.text}\n\n[核对原始回复](${post.url})`,
        ),
        "本演示仅嵌入精选回复，社区观点请结合课程要求判断。",
      ].join("\n\n");
      aiSession.messages[1].trace_id = undefined;
      aiSession.traces = [];
    }
  }
  const resources = getGalleryLocalResources();
  if (
    resources?.resources.length &&
    !materialTree.root.children?.some(
      (node) => node.id === "gallery-original-resources",
    )
  )
    materialTree.root.children?.unshift({
      id: "gallery-original-resources",
      kind: "folder",
      name: "本机原始学习资料",
      children: resources.resources.map((file) => ({
        id: `resource:${file.id}`,
        kind: "file" as const,
        name: file.name,
        source_id: file.id,
        size: file.bytes,
        updated_at: file.modifiedAt,
        download_status: "downloaded" as const,
        can_preview: true,
        can_open: true,
        local_path: file.relativePath,
      })),
    });
  function messageDetail(kind: string | undefined, sourceId: unknown) {
    const item = messages.find(
      (candidate) =>
        candidate.kind === kind && candidate.source_id === sourceId,
    );
    if (!item) throw new Error("演示消息不存在");
    if (item.source_id.startsWith("local-announcement-"))
      return {
        ...item,
        body: "本机课程公告标题与发布时间的节选。此次未导出公告正文，原文请在正常应用查看。",
        format: "text",
        pending_body_sync: false,
        attachments: [],
        resources: [],
      };
    return {
      title: item.title,
      source_label: item.source_label,
      occurred_at: item.occurred_at,
      body: "这是仅供本地页面验收的合成消息正文，用于观察标题、正文和附件区域的文字起始位置。",
      body_html:
        "<h2>本周课程讨论</h2><p>同学们好：</p><p>本周课程讨论将围绕文本分类展开。请先完成阅读，再结合课堂内容整理自己的思路。</p><blockquote><ul><li><strong>阅读材料：</strong>课程讲义第 4 章，第 4.1、4.3 与 4.5 节。</li><li><strong>提交方式：</strong>请在课程页面提交 PDF 文件。</li><li><strong>截止时间：</strong>以课程页面公布的时间为准。</li></ul></blockquote><h3>准备要点</h3><p>在报告中说明使用的方法、实验设计和结果。用清楚的段落组织内容，保留必要的推导与条件。</p><table role='table'><thead><tr><th>内容</th><th>要求</th></tr></thead><tbody><tr><td>方法说明</td><td>阐述基本原理与适用条件</td></tr><tr><td>实验结果</td><td>解释比较结果和主要发现</td></tr></tbody></table><p>如有问题，请在课程讨论区留言。</p>",
      format: "html",
      pending_body_sync: false,
      attachments: [],
      resources: [],
      url: item.url,
      is_unread: item.is_unread,
    };
  }

  return function readProductData(
    action: string,
    payload: Record<string, unknown> = {},
  ) {
    switch (action) {
      case "onboarding_verify": {
        const target = payload.target;
        if (target === "browser" || target === "canvas" || target === "ai") {
          onboardingChecks[target] = {
            verified: true,
            status: "verified",
            message: "仿真连接检查通过，未请求真实服务。",
          };
        }
        return {
          checks: onboardingChecks,
          all_required_verified: Object.values(onboardingChecks).every(
            (check) => check.verified,
          ),
        };
      }
      case "onboarding_status":
        return {
          checks: onboardingChecks,
          all_required_verified: Object.values(onboardingChecks).every(
            (check) => check.verified,
          ),
        };
      case "overview":
        return overview;
      case "sync_status":
        return {
          status: "idle",
          last_success_at: daysFromNow(-1, 18),
          last_run_status: "success",
          last_run_at: daysFromNow(-1, 18),
        };
      case "capabilities":
        return courseCapabilities;
      case "settings_status":
        return settings;
      case "calendar":
        return calendar;
      case "deadlines":
        return { items: overview.deadlines };
      case "timetable_status":
        return timetableStatus;
      case "timetable_schedule":
        return timetableSchedule;
      case "message_archive":
      case "messages":
        return {
          items:
            payload.kind === "all"
              ? messages
              : messages.filter((item) => item.kind === payload.kind),
        };
      case "message_reference":
        return {
          item: {
            ...messages[0],
            title: "历史消息引用定位",
            source_id: "audit-old-message",
          },
        };
      case "message_detail":
        return messageDetail(String(payload.kind ?? ""), payload.source_id);
      case "message_resource":
        return {
          data_url: "data:text/plain;charset=utf-8,Local%20visual%20fixture",
        };
      case "assignments_list":
        return {
          category: String(payload.category ?? "all"),
          items: [assignment, ...localAssignmentItems(assignment)],
        };
      case "detail":
        return (
          localAssignmentItems(assignment).find(
            (item) =>
              item.id ===
              String(payload.source_id || payload.id || payload.assignment_id),
          ) || assignment
        );
      case "can_submit":
        if (
          localAssignmentItems(assignment).some(
            (item) => item.id === String(payload.assignment_id),
          )
        )
          return {
            can_submit: false,
            requires_external_submission: false,
            submission_types: [],
          };
        return {
          can_submit: true,
          requires_external_submission: false,
          submission_types: assignment.submission_types,
        };
      case "pan_list":
        return {
          remote_path: "",
          page: 1,
          page_size: 50,
          total: 0,
          has_more: false,
          items: [],
        };
      case "material_tree":
        return materialTree;
      case "material_preview":
      case "media_preview":
        return {
          kind: "pdf",
          name: "第 3 周 · 文本表示与分类.pdf",
          data_url: pdfDataUrl,
        };
      case "backup_status":
        return backupStatus;
      case "archive_list":
        return archiveList;
      case "archive_jobs":
        return { items: archiveJobs };
      case "local_projects_list":
        return localProjects;
      case "knowledge_compiler_status":
        return knowledgeTask;
      case "ai_presets":
        return {
          default_preset_id: "general",
          skills: [
            {
              id: "builtin-course-navigator",
              name: "课程导航",
              description: "检索课程和学习资料",
              source: "builtin",
              enabled: true,
              allow_scripts: false,
              files: ["SKILL.md"],
              entry: "SKILL.md",
              instructions: "# 课程导航\n读取本地课程。",
            },
            {
              id: "s-fixture",
              name: "论文阅读",
              description: "原始 ZIP 结构示例，仅用于页面验收",
              source: "user",
              enabled: true,
              allow_scripts: false,
              files: ["skill/SKILL.md", "README.md", "scripts/read.py"],
              entry: "skill/SKILL.md",
              instructions:
                "---\nname: paper-reader\ndescription: 阅读论文\n---\n按原文阅读。",
            },
          ],
          items: [
            {
              id: "general",
              name: "综合助手",
              description: "检索合成课程与学习资料",
              allowed_tools: [
                "list_courses",
                "search_course_files",
                "get_deadlines",
              ],
              is_default: true,
            },
            {
              id: "knowledge",
              name: "资料库助手",
              description: "只读本机资料，不连接外部服务",
              allowed_tools: ["list_courses", "read_compiled_knowledge"],
              is_default: false,
            },
          ],
        };
      case "ai_mcp_list":
        return {
          items: [
            {
              id: "DuckDuckGo",
              name: "DuckDuckGo",
              enabled: true,
              permission: "all",
              transport: "stdio",
              command: "uvx",
              env_keys: [],
              tools: [
                {
                  name: "search",
                  model_name: "mcp-fixture-search",
                  description: "网络搜索，仅示意配置",
                  read_only: false,
                  enabled: true,
                  inputSchema: {
                    type: "object",
                    properties: { query: { type: "string" } },
                    required: ["query"],
                  },
                },
              ],
            },
          ],
        };
      case "ai_chat_sessions":
        return { items: [aiSessionSummary] };
      case "ai_chat_session":
        return aiSession;
      case "ai_file_change_get":
        return {
          change_id: "a".repeat(32),
          path: false
            ? "08_Skills/课程资料与学术论文阅读笔记/" +
              "完整说明文件".repeat(12) +
              ".md"
            : "08_Skills/arxiv-guide.md",
          workspace: "Trial",
          mode: "create",
          summary: "将技能整理为规范的 Markdown 文档，保留原始结构和说明。",
          added: 32,
          removed: 0,
          diff:
            "--- /dev/null\n+++ b/08_Skills/arxiv-guide.md\n@@ -0,0 +1,32 @@\n" +
            Array.from(
              { length: 100 },
              (_, i) => `+第 ${i + 1} 行：学习文档的完整内容与阅读说明。`,
            ).join("\n"),
          diff_truncated: false,
          status: "pending",
        };
      case "media":
        return media;
      case "ai_capabilities":
        return {
          schema_version: 1,
          tasks: [],
          preflight: {
            enabled: true,
            configured: true,
            ready_for_request: true,
            connection_verified: false,
            model: "deepseek-chat",
            key_status_available: true,
            reasons: [],
            streaming_implemented: false,
          },
        };
      case "media_capabilities":
        return {
          video_screenshot_pdf: { available: false, reason: "仅本地视觉验收" },
        };
      case "transcript_jobs":
        return {
          items: true
            ? [
                {
                  id: "a".repeat(32),
                  batch_id: "b".repeat(32),
                  source_id: "visual-video-1",
                  title: "合成课程 · 第三讲",
                  status: "completed",
                  stage: "completed",
                  progress: 100,
                  attempts: 1,
                  phase1_status: "completed",
                  message: "合成验收材料已完成；未调用模型。",
                },
              ]
            : [],
        };
      case "transcript_artifacts":
        return {
          items: [
            {
              id: "visual-summary",
              kind: "summary_json",
              label: "合成学习材料",
              content_type: "application/json",
            },
          ],
        };
      case "transcript_artifact_read":
        return {
          id: "visual-summary",
          kind: "summary_json",
          content: JSON.stringify({
            knowledge_points: ["合成示例：边际贡献是销售收入减去变动成本。"],
            study_guide: {
              questions: [
                {
                  prompt: "单位售价100元、变动成本60元，边际贡献是多少？",
                  answer: "40元。",
                  source: "自编练习或例子",
                },
              ],
            },
          }),
        };
      case "transcript_v2_artifacts":
        return {
          available: true,
          status: "completed",
          pipeline_status: "completed",
          quality: null,
          warnings: [],
          items: ["corrected", "pipeline_events"].map((kind) => ({
            id: `visual-${kind}`,
            kind,
            label: kind,
            content_type:
              kind === "corrected" ? "text/markdown" : "application/json",
            available: true,
            version: "v2",
          })),
        };
      case "transcript_v2_artifact_read": {
        const kind =
          payload.artifact_id === "visual-pipeline_events"
            ? "pipeline_events"
            : "corrected";
        const data = [
          {
            agent: "terminology",
            status: "ok",
            token_usage: {
              prompt_tokens: 609,
              completion_tokens: 278,
              total_tokens: 887,
            },
          },
          {
            agent: "correction",
            status: "ok",
            token_usage: {
              prompt_tokens: 1438,
              completion_tokens: 87,
              total_tokens: 1525,
            },
          },
          {
            agent: "critic",
            status: "ok",
            token_usage: {
              prompt_tokens: 669,
              completion_tokens: 25,
              total_tokens: 694,
            },
          },
        ];
        const content =
          kind === "corrected"
            ? "# 合成校对字幕\n\n边际贡献等于销售收入减去变动成本。"
            : JSON.stringify(data);
        return {
          id: payload.artifact_id,
          kind,
          content,
          version: "v2",
          content_type:
            kind === "corrected" ? "text/markdown" : "application/json",
          size: content.length,
          sha256: "c".repeat(64),
          ...(kind === "pipeline_events" ? { data } : {}),
        };
      }
      case "video":
        return media.items[0].playback;
      case "video_subtitles":
        return {
          status: "ready",
          message: "已加载本地合成字幕。",
          content_type: "text/vtt",
          vtt: "WEBVTT\n\n00:00:01.000 --> 00:00:04.000\n这是用于视觉验收的字幕。\n\n00:00:04.000 --> 00:00:06.000\n第二段字幕展示时间定位与跳转。\n\n00:00:06.000 --> 00:00:08.000\n第三段用于验证播放位置更新。\n",
          cue_count: 3,
        };
      case "gradebook":
        return gradebook;
      case "roster":
        return {
          items: [
            {
              id: 2001,
              name: "林同学",
              sortable_name: "林, 同学",
              login_id: "student-audit-1",
              email: "student-audit-1@example.invalid",
              created_at: daysFromNow(-30),
              academic_roles: ["学生"],
              enrollments: [{ course_section_id: "文本分析与大模型 01 班" }],
            },
            {
              id: 2002,
              name: "周同学",
              sortable_name: "周, 同学",
              login_id: "student-audit-2",
              email: "student-audit-2@example.invalid",
              created_at: daysFromNow(-20),
              academic_roles: ["学生"],
              enrollments: [{ course_section_id: "文本分析与大模型 01 班" }],
            },
          ],
        };
      case "grading":
        return grading;
      default:
        return undefined;
    }
  };
}
