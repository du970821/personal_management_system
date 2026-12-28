#!/usr/bin/env node
import { createHash } from 'node:crypto'
import process from 'node:process'
import { readFileSync, existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '..')

function extractScript(html, file) {
  const match = /<script id="pms-theme-init">([\s\S]*?)<\/script>/.exec(html)
  if (!match) throw new Error(`${file}: 未找到内联主题脚本 <script id="pms-theme-init">`)
  return match[1]
}

function hash(text) {
  return createHash('sha256').update(text, 'utf8').digest('base64')
}

function fail(message) {
  console.error(`[csp] ${message}`)
  process.exit(1)
}

const sourcePath = resolve(root, 'index.html')
const distPath = resolve(root, 'dist/index.html')
const nginxPath = resolve(root, 'nginx/nginx.conf')

if (!existsSync(sourcePath)) fail('缺少 frontend/index.html')
const sourceText = extractScript(readFileSync(sourcePath, 'utf8'), 'index.html')

if (existsSync(distPath)) {
  const distText = extractScript(readFileSync(distPath, 'utf8'), 'dist/index.html')
  if (distText !== sourceText) {
    fail('dist/index.html 中的内联主题脚本与源 index.html 不一致；请检查 Vite 是否改写了内联脚本')
  }
} else {
  console.warn('[csp] 未找到 dist/index.html（未构建时跳过构建产物比对）')
}

const expected = `'sha256-${hash(sourceText)}'`
const nginx = readFileSync(nginxPath, 'utf8')
const cspLine = nginx
  .split('\n')
  .find((line) => line.includes('Content-Security-Policy') && line.includes('script-src'))
if (!cspLine) fail('nginx.conf 中未找到 Content-Security-Policy script-src')
const scriptSrc = /script-src([^;]+)/.exec(cspLine)?.[1] || ''
if (!scriptSrc.includes(expected)) {
  fail(`nginx.conf 的 script-src 缺少主题脚本 hash：${expected}\n请运行 npm run csp:hash 并同步到 frontend/nginx/nginx.conf`)
}
if (/'unsafe-inline'/.test(scriptSrc)) fail('script-src 禁止使用 unsafe-inline')
if (!/'self'/.test(scriptSrc)) fail('script-src 需保留 self')
const externalDomain = /script-src[^;]*https?:\/\//.test(cspLine)
if (externalDomain) fail('script-src 不得新增外链域')
console.log(`[csp] OK: ${expected}`)
