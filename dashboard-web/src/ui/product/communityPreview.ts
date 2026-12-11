import type { ShuiyuanPost, ShuiyuanTopic } from "@/hooks/useShuiyuanReader";

export type GalleryShuiyuanExcerpts = {
  ok: boolean;
  capturedAt: string;
  source: string;
  query: string;
  topics: ShuiyuanTopic[];
  reads: { topic: ShuiyuanTopic; posts: ShuiyuanPost[] }[];
};
declare global {
  interface Window {
    __SJTU_SHUIYUAN_EXCERPTS__?: GalleryShuiyuanExcerpts | null;
  }
}
/** 仅回放用户授权采集的本机节选；未知搜索及主题不借用其他正文。 */
export function getGalleryShuiyuanExcerpts(): GalleryShuiyuanExcerpts | null {
  if (typeof window === "undefined") return null;
  try {
    return (
      window.__SJTU_SHUIYUAN_EXCERPTS__ ||
      window.top?.__SJTU_SHUIYUAN_EXCERPTS__ ||
      null
    );
  } catch {
    return null;
  }
}
function readLocalCommunity(
  data: GalleryShuiyuanExcerpts,
  action: string,
  payload: Record<string, unknown>,
): unknown {
  if (!data.ok || !Array.isArray(data.topics) || !Array.isArray(data.reads))
    throw new Error("本机水源节选加载失败，请重新打开演示。");
  if (action === "shuiyuan_status")
    return {
      status: "connected",
      authorized: true,
      checked_at: data.capturedAt,
      scope: data.source,
      read_only: true,
      excerpt_only: true,
    };
  const offset = Math.max(0, Number(payload.offset) || 0);
  if (action === "shuiyuan_search" || action === "shuiyuan_list") {
    const query = String(payload.query || "").trim();
    const found =
      !query || query === data.query
        ? data.topics
        : data.topics.filter((topic) =>
            `${topic.title} ${topic.excerpt || ""}`.includes(query),
          );
    const limit = Math.max(1, Math.min(Number(payload.limit) || 20, 2));
    const more = offset + limit < found.length;
    return {
      topics: found.slice(offset, offset + limit),
      next_page: more ? Number(payload.page) || 1 : null,
      next_offset: more ? offset + limit : null,
      has_more: more,
      truncated: found.length > 0,
      queried_at: data.capturedAt,
      scope: data.source,
      excerpt_only: true,
    };
  }
  if (action === "shuiyuan_read") {
    const id = Number(payload.topic_id);
    const read = data.reads.find((item) => item.topic.topic_id === id);
    if (!read)
      throw new Error("本机节选中没有这个话题正文，请打开原始链接查看。");
    const posts = read.posts.filter((post) =>
      post.url.startsWith(`https://shuiyuan.sjtu.edu.cn/t/${id}/`),
    );
    const limit = Math.max(1, Math.min(Number(payload.limit) || 15, 1));
    const more = offset + limit < posts.length;
    return {
      topic: read.topic,
      posts: posts.slice(offset, offset + limit),
      next_offset: more ? offset + limit : null,
      has_more: more,
      truncated: (read.topic.posts_count || 0) > posts.length,
      queried_at: data.capturedAt,
      scope: data.source,
      excerpt_only: true,
    };
  }
  return undefined;
}

const date = "2026-12-08T08:00:00+08:00";
const topics: ShuiyuanTopic[] = [
  {
    topic_id: 101,
    title: "高数期末复习：从错题到整卷",
    author: "演示同学甲",
    created_at: date,
    posts_count: 4,
    url: "https://shuiyuan.sjtu.edu.cn/t/101",
    excerpt: "按知识点整理错题，先补极限、导数和积分基本功，再限时完成整卷。",
  },
  {
    topic_id: 102,
    title: "微积分复习中的三个常见失分点",
    author: "演示同学乙",
    created_at: date,
    posts_count: 3,
    url: "https://shuiyuan.sjtu.edu.cn/t/102",
    excerpt: "定义域、积分上下限与分段函数条件需要单独核对。",
  },
  {
    topic_id: 103,
    title: "文本分类实验：如何比较宏平均 F1",
    author: "演示同学丙",
    created_at: date,
    posts_count: 2,
    url: "https://shuiyuan.sjtu.edu.cn/t/103",
    excerpt: "固定数据划分和随机种子，报告每类召回率并抽查误分类样本。",
  },
];
/** 有本机节选时使用真实只读结果；普通测试夹具保持合成内容。 */
export function createCommunityPreview() {
  const local = getGalleryShuiyuanExcerpts();
  return (action: string, payload: Record<string, unknown>): unknown => {
    if (local && action.startsWith("shuiyuan_"))
      return readLocalCommunity(local, action, payload);
    if (action === "shuiyuan_status")
      return {
        status: "connected",
        authorized: true,
        checked_at: date,
        scope: "合成演示会话",
      };
    if (action === "shuiyuan_search" || action === "shuiyuan_list") {
      const query = String(payload.query || "");
      const found = query
        ? topics.filter(
            (t) =>
              `${t.title} ${t.excerpt}`.includes(query) ||
              (query.includes("高数") && t.topic_id < 103),
          )
        : topics;
      const offset = Number(payload.offset || 0),
        limit = Math.min(Number(payload.limit || 20), 2);
      return {
        topics: found.slice(offset, offset + limit),
        next_page: offset + limit < found.length ? 0 : null,
        next_offset: offset + limit < found.length ? offset + limit : null,
        has_more: offset + limit < found.length,
        truncated: offset + limit < found.length,
        queried_at: date,
      };
    }
    if (action === "shuiyuan_read") {
      const topic = topics.find((t) => t.topic_id === Number(payload.topic_id));
      if (!topic) throw new Error("合成话题不存在");
      const texts =
        topic.topic_id === 103
          ? [
              "固定训练与验证划分，以宏平均 F1 比较模型。",
              "抽查误分类样本，注明类别分布与随机种子。",
            ]
          : [
              "先整理错题：区分概念不清、运算错误与题型不熟。",
              "复习极限、导数与积分的定义和基本方法，不只背答案。",
              "用限时整卷检查时间分配，把反复出错的题重新独立完成。",
              "例题结论保留适用条件，考前核对教材范围与老师公布的要求。",
            ];
      const posts: ShuiyuanPost[] = texts.map((text, i) => ({
        post_id: topic.topic_id * 10 + i,
        post_number: i + 1,
        author: i ? "演示回复同学" : topic.author!,
        created_at: date,
        text,
        url: topic.url + "/" + (i + 1),
      }));
      const offset = Number(payload.offset || 0),
        limit = Math.min(Number(payload.limit || 15), 2);
      return {
        topic,
        posts: posts.slice(offset, offset + limit),
        next_offset: offset + limit < posts.length ? offset + limit : null,
        has_more: offset + limit < posts.length,
        truncated: offset + limit < posts.length,
        queried_at: date,
      };
    }
    return undefined;
  };
}
