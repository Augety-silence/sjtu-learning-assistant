/** 首页先可探索；重建后的两个下载页面由 boot 接入同一组件。 */
import fs from 'node:fs';
import { createHash } from 'node:crypto';
import path from 'node:path';

export function enhanceLearningScenes(input, publicDir) {
  const hash = name => createHash('sha256').update(fs.readFileSync(path.join(publicDir, name))).digest('hex');
  let html = input.replace(/<link\b[^>]*href="learning-scenes\.css[^" ]*"[^>]*>/g, '')
    .replace(/<script\b[^>]*src="learning-scenes\.js[^" ]*"[^>]*><\/script>/g, '')
    .replace(/ data-learning-scenes-(?:js|css)-sha="[^"]*"/g, '')
    .replace(/ data-site-assets="[^"]*"/g, '');
  if (!html.includes('data-learning-scenes="welcome"')) {
    html = html.replace('<a class="download-explore"', '<div data-learning-scenes="welcome"></div><a class="download-explore"');
  }
  const js = hash('learning-scenes.js'), css = hash('learning-scenes.css');
  const effects = Object.fromEntries(['particles.js', 'flow.js', 'flow.css', 'explore.js', 'explore.css', 'survey-story.js', 'survey-story.css', 'chapter-motion.js', 'chapter-motion.css'].map(name => [name, hash(name)]));
  const encodedEffects = Buffer.from(JSON.stringify(effects)).toString('base64');
  html = html.replace('</head>', `<link rel="stylesheet" href="learning-scenes.css?sha=${css}"><script src="learning-scenes.js?sha=${js}" defer></script></head>`)
    .replace(/src="boot\.js[^" ]*"/, `src="boot.js?sha=${hash('boot.js')}"`)
    .replace(/(<script\b[^>]*src="boot\.js[^" ]*"[^>]*)>/, `$1 data-learning-scenes-js-sha="${js}" data-learning-scenes-css-sha="${css}" data-site-assets="${encodedEffects}">`);
  return html;
}
