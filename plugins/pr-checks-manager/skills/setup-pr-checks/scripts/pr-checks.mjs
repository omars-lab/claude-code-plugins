#!/usr/bin/env node
// Local PR checks that GitHub treats like its own required checks.
//
// A check that runs on your machine (tests, a lint, a code review by Claude) posts its result to
// the pull request's commit as a GitHub commit status, under a name like "local/tests". Branch
// protection can then require that name, the same way it requires a CI job, so GitHub will not
// merge the pull request until the local check has passed on its latest commit.
//
//   node pr-checks.mjs run <name> -- <command> [args…]   run a check on HEAD and post its status
//   node pr-checks.mjs require [--apply] [--branch main]  make the names in .github/required-checks
//                                                         required on the branch (dry run without --apply)
//   node pr-checks.mjs status                              the listed checks' statuses on HEAD
//
// It uses only git and the GitHub CLI (gh, signed in). No installs. Every step logs an `ev=` line
// to stderr with the UTC time; no token is ever printed.
import { spawnSync } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

export const LIST_FILE = '.github/required-checks'
const PREFIX = 'local/'

export function log(ev, fields = {}) {
  const kv = Object.entries(fields).map(([k, v]) => `${k}=${/[\s"]/.test(String(v)) ? JSON.stringify(String(v)) : v}`)
  process.stderr.write(`${new Date().toISOString()} pid=${process.pid} ev=${ev}${kv.length ? ' ' + kv.join(' ') : ''}\n`)
}

function sh(cmd, args, opts = {}) {
  const r = spawnSync(cmd, args, { encoding: 'utf8', ...opts })
  if (r.error) throw new Error(`${cmd} could not run: ${r.error.message}`)
  return r
}

function must(cmd, args, what) {
  const r = sh(cmd, args)
  if (r.status !== 0) throw new Error(`${what} failed: ${(r.stderr || r.stdout).trim().split('\n')[0]}`)
  return r.stdout.trim()
}

/** The check names a repo requires: one per line in .github/required-checks; # starts a comment. */
export function readList(text) {
  const names = []
  for (const raw of text.split('\n')) {
    const name = raw.replace(/#.*/, '').trim()
    if (!name) continue
    if (!name.startsWith(PREFIX)) throw new Error(`"${name}" in ${LIST_FILE} must start with "${PREFIX}", so it can't be mistaken for a CI job`)
    if (!names.includes(name)) names.push(name)
  }
  return names
}

/**
 * What `require --apply` would change. Only adds: a required check the file doesn't list (a CI job,
 * say) is kept and reported, never removed, because the file only speaks for the local checks.
 */
export function planRequire(current, wanted) {
  const add = wanted.filter((n) => !current.includes(n))
  const keep = wanted.filter((n) => current.includes(n))
  const other = current.filter((n) => !wanted.includes(n))
  return { add, keep, other, contexts: [...current, ...add] }
}

/** A status description GitHub accepts (140 characters at most). */
export function describe(code, seconds) {
  return (code === 0 ? `Passed in ${seconds}s on this machine` : `Failed (exit ${code}) after ${seconds}s on this machine`).slice(0, 140)
}

function repo() {
  return must('gh', ['repo', 'view', '--json', 'nameWithOwner', '-q', '.nameWithOwner'], 'gh repo view (is gh signed in, and is this a GitHub repo?)')
}

function postStatus(nwo, sha, name, state, description) {
  must('gh', ['api', '-X', 'POST', `repos/${nwo}/statuses/${sha}`, '-f', `state=${state}`, '-f', `context=${name}`, '-f', `description=${description}`], `posting ${name}=${state}`)
  log('status_posted', { check: name, state, sha: sha.slice(0, 12) })
}

export function run(name, command) {
  if (!name.startsWith(PREFIX)) throw new Error(`a local check's name must start with "${PREFIX}" (got "${name}")`)
  if (!command.length) throw new Error('nothing to run: put the command after --')
  const dirty = must('git', ['status', '--porcelain', '--untracked-files=no'], 'git status')
  if (dirty) throw new Error('uncommitted changes: the status would be posted on a commit that does not hold what was tested. Commit first.')
  const sha = must('git', ['rev-parse', 'HEAD'], 'git rev-parse')
  const nwo = repo()
  postStatus(nwo, sha, name, 'pending', 'Running on this machine')
  const started = Date.now()
  log('check_start', { check: name, cmd: command.join(' ') })
  const r = spawnSync(command[0], command.slice(1), { stdio: 'inherit' })
  const code = r.error ? 127 : r.status ?? 1
  const seconds = Math.round((Date.now() - started) / 1000)
  log('check_end', { check: name, code, seconds })
  postStatus(nwo, sha, name, code === 0 ? 'success' : 'failure', describe(code, seconds))
  return code
}

function currentRequired(nwo, branch) {
  const r = sh('gh', ['api', `repos/${nwo}/branches/${branch}/protection/required_status_checks`])
  if (r.status === 0) return { exists: true, contexts: JSON.parse(r.stdout).contexts ?? [] }
  const msg = (r.stderr || r.stdout).trim()
  // Only a branch with no protection at all may be given new protection (a PUT replaces the whole
  // rule set, so on a protected branch it would drop its review and push rules).
  if (/Branch not protected/.test(msg)) return { exists: false, contexts: [] }
  if (/Required status checks not enabled/.test(msg))
    throw new Error(`${branch} is protected but has no required checks yet; GitHub's API can't add them without replacing the branch's other rules. Turn on "Require status checks to pass" once at https://github.com/${nwo}/settings/branches, then run require again`)
  if (/Upgrade to GitHub Pro|make this repository public/.test(msg))
    throw new Error(`GitHub only protects branches of a private repo on a paid plan (Pro, Team or Enterprise); on a free plan it needs a public repo. The statuses still post and show on the pull request, but nothing can require them. (${msg.split('\n')[0]})`)
  throw new Error(`reading ${branch}'s protection failed: ${msg.split('\n')[0]}`)
}

export function requireChecks({ apply = false, branch = 'main', root = process.cwd() } = {}) {
  const file = path.join(root, LIST_FILE)
  if (!existsSync(file)) throw new Error(`no ${LIST_FILE}: list the local checks to require there, one per line (e.g. local/tests)`)
  const wanted = readList(readFileSync(file, 'utf8'))
  if (!wanted.length) throw new Error(`${LIST_FILE} lists no checks`)
  const nwo = repo()
  const now = currentRequired(nwo, branch)
  const plan = planRequire(now.contexts, wanted)
  log('require_plan', { branch, add: plan.add.join(',') || '-', keep: plan.keep.join(',') || '-', other: plan.other.join(',') || '-', apply })
  if (!apply || !plan.add.length) return plan
  const args = now.exists
    ? ['api', '-X', 'PATCH', `repos/${nwo}/branches/${branch}/protection/required_status_checks`, '--input', '-']
    : ['api', '-X', 'PUT', `repos/${nwo}/branches/${branch}/protection`, '--input', '-']
  const body = now.exists
    ? { contexts: plan.contexts }
    : { required_status_checks: { strict: false, contexts: plan.contexts }, enforce_admins: null, required_pull_request_reviews: null, restrictions: null }
  const r = sh('gh', args, { input: JSON.stringify(body) })
  if (r.status !== 0) {
    const msg = (r.stderr || r.stdout).trim().split('\n')[0]
    throw new Error(`setting ${branch}'s required checks failed: ${msg}. It needs admin rights on the repo; or set them by hand at https://github.com/${nwo}/settings/branches`)
  }
  log('require_applied', { branch, contexts: plan.contexts.join(',') })
  return plan
}

export function status({ root = process.cwd() } = {}) {
  const wanted = readList(readFileSync(path.join(root, LIST_FILE), 'utf8'))
  const sha = must('git', ['rev-parse', 'HEAD'], 'git rev-parse')
  const all = JSON.parse(must('gh', ['api', `repos/${repo()}/commits/${sha}/status`], 'reading the commit status'))
  const by = new Map((all.statuses ?? []).map((s) => [s.context, s.state]))
  return wanted.map((n) => ({ check: n, state: by.get(n) ?? 'missing' }))
}

function main(argv) {
  const [cmd, ...rest] = argv
  if (cmd === 'run') {
    const dash = rest.indexOf('--')
    const name = rest[0]
    if (!name || dash !== 1) throw new Error('usage: pr-checks.mjs run <local/name> -- <command> [args…]')
    return run(name, rest.slice(dash + 1))
  }
  if (cmd === 'require') {
    const b = rest.indexOf('--branch')
    const plan = requireChecks({ apply: rest.includes('--apply'), branch: b >= 0 ? rest[b + 1] : 'main' })
    console.log(`add: ${plan.add.join(', ') || 'nothing'}\nalready required: ${plan.keep.join(', ') || 'none'}\nother required checks, left as they are: ${plan.other.join(', ') || 'none'}`)
    if (!rest.includes('--apply') && plan.add.length) console.log('Dry run. Run again with --apply to make these required.')
    return 0
  }
  if (cmd === 'status') {
    const rows = status()
    for (const r of rows) console.log(`${r.state.padEnd(8)} ${r.check}`)
    return rows.every((r) => r.state === 'success') ? 0 : 1
  }
  throw new Error('usage: pr-checks.mjs run <local/name> -- <command> | require [--apply] [--branch <b>] | status')
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  try {
    process.exit(main(process.argv.slice(2)))
  } catch (e) {
    log('error', { msg: e.message })
    console.error(`pr-checks: ${e.message}`)
    process.exit(2)
  }
}
