import fs from 'node:fs';
import path from 'node:path';
import { enhanceSkillMarket } from './enhance-skill-market.mjs';
const root = path.resolve(import.meta.dirname, '../..');
const source = path.join(root, 'website/public');
const dist = path.join(root, 'dist');
fs.rmSync(dist, { recursive: true, force: true });
fs.mkdirSync(dist, { recursive: true });
fs.cpSync(source, dist, { recursive: true, filter: (file) => {
  const relative = path.relative(source, file).split(path.sep).join('/');
  return relative !== 'skill-market/downloads' && relative !== 'skill-market/assets' && !['skill-market/agentbuddy.css','skill-market/agentbuddy.js'].includes(relative);
}});
const original = fs.readFileSync(path.join(source, 'index.html'), 'utf8');
fs.writeFileSync(path.join(dist, 'index.html'), enhanceSkillMarket(original));
console.log('介绍页与 Skill 市场静态资源已准备：dist/');
