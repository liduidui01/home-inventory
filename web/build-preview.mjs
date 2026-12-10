import { execFileSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { build } from 'vite'
import vue from '@vitejs/plugin-vue'

const web = fileURLToPath(new URL('.', import.meta.url))
const project = resolve(web, '..')
const destination = resolve(process.argv[2] || join(project, 'dist/家中物品-界面预览.html'))
const favicon = 'data:image/svg+xml;base64,' + readFileSync(join(web, 'src/assets/home-inventory-web-icon.svg'), 'base64')

function previewState() {
 const data = mkdtempSync(join(tmpdir(), 'household-preview-'))
 const snapshot = join(data, 'preview.json')
 const options = {
  cwd: project,
  env: { ...process.env, HOME_INVENTORY_DATA: data, HOME_INVENTORY_PREVIEW: '1' },
  stdio: ['ignore', 'ignore', 'inherit'],
 }
 try {
  execFileSync('php', ['scripts/seed-preview.php'], options)
  execFileSync('php', ['-r', String.raw`
   date_default_timezone_set('Asia/Shanghai');
   require 'server/Store.php';
   $store = new Household\Store(getenv('HOME_INVENTORY_DATA'));
   $store->saveSettings(['family_name'=>'示例家庭','reminder_days'=>7]);
   $store->saveItem(['name'=>'燕麦饼干','category'=>'食品','location'=>'厨房 / 储物柜',
       'quantity'=>2,'unit'=>'袋','due_date'=>(new DateTimeImmutable('yesterday'))->format('Y-m-d')]);
   $state = $store->state();
   $state['self_member_id'] = 1;
   $state['can_manage_members'] = false;
   $state['members'][0]['name'] = '演示成员';
   $state['lists'][0]['entries'][0]['checked'] = 1;
   file_put_contents($argv[1], json_encode($state, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE));
  `, snapshot], options)
  return JSON.parse(readFileSync(snapshot, 'utf8'))
 } finally {
  rmSync(data, { recursive: true, force: true })
 }
}

const fixture = previewState()
const result = await build({
 root: web,
 mode: 'local-preview',
 configFile: false,
 base: './',
 publicDir: false,
 plugins: [vue()],
 experimental: {
  renderBuiltUrl(filename) {
   if (/^assets\/home-inventory-web-icon-[^/]+\.svg$/.test(filename)) return favicon
  },
 },
 build: {
  write: false,
  target: 'chrome87',
  cssCodeSplit: false,
  assetsInlineLimit: () => true,
  rollupOptions: { output: { inlineDynamicImports: true } },
 },
})
const files = result.output
const script = files.find(file => file.type === 'chunk' && file.isEntry)
const css = files.find(file => file.fileName.endsWith('.css'))
const html = files.find(file => file.fileName === 'index.html')
const icon = files.find(file => file.fileName.endsWith('.svg'))
if (!script || !css || !html || !icon || files.length !== 4) {
 throw new Error(`Unexpected preview build files: ${files.map(file => file.fileName).join(', ')}`)
}

const setup = `
(() => {
 const responses = ${JSON.stringify({
  '/api/v1/state': fixture,
  '/api/v1/ui/context': { generation: 'local-demo', revision: '1' },
  '/api/v1/reminder-completions': [],
 })};
 const originalFetch = window.fetch.bind(window);
 const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status, headers: { 'Content-Type': 'application/json' }
 });
 window.fetch = async (input, options) => {
  if (typeof input !== 'string' || !input.startsWith('/api/v1/')) {
   return originalFetch(input, options);
  }
  const path = input.split('?')[0];
  const method = options?.method ?? 'GET';
  if (method !== 'GET') return json({ error: '本地预览使用只读演示数据。' }, 403);
  if (path in responses) return json(responses[path]);
  if (path.startsWith('/api/v1/items/') && path.endsWith('/history')) return json([]);
  return json({ error: '此操作需要完整应用。' }, 404);
 };
 const showPreviewLabel = new MutationObserver(() => {
  const note = document.querySelector('.demo-note');
  if (!note) return;
  note.textContent = '本地预览 · 只读演示数据';
  showPreviewLabel.disconnect();
 });
 showPreviewLabel.observe(document.documentElement, { childList: true, subtree: true });
})();
`

function escapeScript(source) {
 return source.replace(/<\/script/gi, match => match.replace('/', '\\/'))
}

const license = readFileSync(join(web, 'public/Nunito-OFL.txt'), 'utf8')
const page = String(html.source)
 .replace('<title>家中物品</title>', '<title>家中物品 · 本地预览</title>')
 .replace(/<script type="module"[^>]*><\/script>/, '')
 .replace(/<link rel="stylesheet"[^>]*>/, () => `<style>${css.source}</style>`)
 .replace('</body>', () => `<script>${escapeScript(setup)}</script>
<script type="module">${escapeScript(script.code)}</script>
<script type="text/plain" id="nunito-ofl">${escapeScript(license)}</script>
</body>`)
mkdirSync(dirname(destination), { recursive: true })
writeFileSync(destination, page)
console.log(destination)
