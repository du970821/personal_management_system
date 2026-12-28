#!/usr/bin/env node
import { createHash } from 'node:crypto'
import process from 'node:process'
import { readFileSync, existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '..')

export function extractThemeScript(html) {
  const match = /<script id="pms-theme-init">([\s\S]*?)<\/script>/.exec(html)
  if (!match) throw new Error('未找到 <script id="pms-theme-init"> 内联主题脚本')
  return match[1]
}

export function hashText(text) {
  return createHash('sha256').update(text, 'utf8').digest('base64')
}

function main() {
  const candidates = [resolve(root, 'index.html'), resolve(root, 'dist/index.html')]
  for (const file of candidates) {
    if (!existsSync(file)) continue
    const text = extractThemeScript(readFileSync(file, 'utf8'))
    console.log(`'sha256-${hashText(text)}'  # ${file}`)
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main()
}
