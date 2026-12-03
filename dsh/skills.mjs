// Registers every skills/<name>/SKILL.md bundled with this package on
// ctx.skills, so DeepSeek Harness lists them without any copying.
// Keep this file self-contained: plugins installed by path cannot resolve
// bare dependencies, only node: builtins and relative files.
import { readdirSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'personal-assistant-skills'
export const inject = ['skills']

const SKILLS_DIR = join(dirname(fileURLToPath(import.meta.url)), '..', 'skills')

export function apply(ctx) {
  if (typeof ctx.skills?.register !== 'function') {
    ctx.logger.warn('personal-assistant: this DeepSeek Harness has no ctx.skills.register; skills not registered')
    return
  }
  let entries
  try {
    entries = readdirSync(SKILLS_DIR, { withFileTypes: true })
  } catch {
    ctx.logger.warn(`personal-assistant: no skills directory at ${SKILLS_DIR}`)
    return
  }
  for (const entry of entries) {
    if (!entry.isDirectory()) continue
    const dir = join(SKILLS_DIR, entry.name)
    const file = join(dir, 'SKILL.md')
    try {
      ctx.skills.register(parseSkill(readFileSync(file, 'utf8'), file, dir))
    } catch (error) {
      ctx.logger.warn(`personal-assistant: skipped ${file}: ${error.message}`)
    }
  }
}

// The frontmatter these skills use is a flat `key: value` block; only the
// name and description are needed to register, the body is the rest.
function parseSkill(raw, file, dir) {
  const match = raw.match(/^---\r?\n([\s\S]*?)\r?\n---[ \t]*\r?\n/)
  if (!match) throw new Error('missing --- frontmatter block')
  const fields = {}
  for (const line of match[1].split(/\r?\n/)) {
    const field = line.match(/^([A-Za-z0-9_-]+):\s*(.*)$/)
    if (field) fields[field[1]] = field[2].replace(/^["']|["']$/g, '')
  }
  if (!fields.name) throw new Error('frontmatter has no name')
  if (!fields.description) throw new Error('frontmatter has no description')
  return {
    name: fields.name,
    description: fields.description,
    content: raw.slice(match[0].length),
    source: 'bundled',
    path: file,
    resourceBase: { kind: 'directory', path: dir },
  }
}
