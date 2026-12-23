/**
 * 可编辑全局配置（部署到 augety.top 或本地演示均可直接修改）
 *
 * VIDEO_SOURCE_MODE:
 * - "local-first"  : 优先播放同目录 ./media/videos/*.mp4（断网秒播），本地找不到时自动回退到 REMOTE_VIDEO_BASE
 * - "remote-first" : 优先从 augety.top 拉取流式视频，失败时回退到本地 ./media/videos/
 */
window.DECK_CONFIG = {
  title: "上海交通大学学习助手 · MGTS3605 课堂汇报",
  version: "v2.1.7",
  presenter: "周济睿",
  VIDEO_SOURCE_MODE: "local-first",
  REMOTE_VIDEO_BASE: "https://augety.top/sjtu-learning-assistant/slides/media/videos",
  LOCAL_VIDEO_BASE: "./media/videos",
  links: {
    report: "https://my.feishu.cn/docx/SaqNdz2rHoofdsxBmIlcNHwMnhh",
    github: "https://github.com/Augety-silence/sjtu-learning-assistant",
    site: "https://augety.top/sjtu-learning-assistant/"
  },
  sections: [
    { label: "缘起基座", startSlide: 2 },
    { label: "课内加工", startSlide: 5 },
    { label: "能力与细节", startSlide: 7 },
    { label: "透视与实测", startSlide: 10 }
  ]
};
