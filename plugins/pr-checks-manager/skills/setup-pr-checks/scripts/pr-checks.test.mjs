// Tests for pr-checks.mjs, on a throwaway git repo with a fake `gh` first on PATH that records each
// call and answers like GitHub. Nothing reaches GitHub. Every repo name here is made up.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, writeFileSync, readFileSync, mkdirSync, chmodSync } from 'node:fs'
import { spawnSync, execFileSync } from 'node:child_process'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { readList, planRequire, describe } from './pr-checks.mjs'

const SCRIPT = path.join(path.dirname(fileURLToPath(import.meta.url)), 'pr-checks.mjs')

// A fake gh: logs its arguments (and stdin) to calls.log, and answers from env switches.
const FAKE_GH = `#!/bin/sh
dir=$(dirname "$0")
input=""
case "$*" in *"--input -"*) input=$(cat) ;; esac
echo "$* $input" >> "$dir/calls.log"
case "$*" in
  "repo view"*) echo "toai-inc/toy-board" ;;
  *"protection/required_status_checks"*"PATCH"*|*"PATCH"*"protection/required_status_checks"*) echo '{}' ;;
  *"protection/required_status_checks"*)
    if [ -n "$FAKE_FREE_PLAN" ]; then echo "gh: Upgrade to GitHub Pro or make this repository public to enable this feature. (HTTP 403)" >&2; exit 1; fi
    if [ -n "$FAKE_NO_CHECKS" ]; then echo "gh: Required status checks not enabled (HTTP 404)" >&2; exit 1; fi
    if [ -n "$FAKE_MISSING" ]; then echo "gh: Branch not found (HTTP 404)" >&2; exit 1; fi
    if [ -n "$FAKE_UNPROTECTED" ]; then echo '{"message":"Branch not protected"}' >&2; echo "gh: Branch not protected (HTTP 404)" >&2; exit 1; fi
    echo '{"contexts":["ci/build"]}' ;;
  *"-X PUT"*) [ -n "$FAKE_NO_ADMIN" ] && { echo "gh: Resource not accessible (HTTP 403)" >&2; exit 1; }; echo '{}' ;;
  *"/status"*) echo '{"statuses":[{"context":"local/tests","state":"success"}]}' ;;
  *) echo '{}' ;;
esac
`

function sandbox() {
  const dir = mkdtempSync(path.join(os.tmpdir(), 'pr-checks-'))
  const bin = path.join(dir, 'bin')
  mkdirSync(bin)
  writeFileSync(path.join(bin, 'gh'), FAKE_GH)
  chmodSync(path.join(bin, 'gh'), 0o755)
  const repo = path.join(dir, 'repo')
  mkdirSync(path.join(repo, '.github'), { recursive: true })
  const git = (...a) => execFileSync('git', a, { cwd: repo, stdio: 'pipe' })
  git('init', '-q', '-b', 'main')
  git('config', 'user.email', 'test@example.com')
  git('config', 'user.name', 'Test')
  writeFileSync(path.join(repo, '.github/required-checks'), '# local checks\nlocal/tests\nlocal/review  # the Claude review\n')
  git('add', '.')
  git('commit', '-q', '-m', 'start')
  const run = (args, env = {}) =>
    spawnSync(process.execPath, [SCRIPT, ...args], { cwd: repo, encoding: 'utf8', env: { ...process.env, PATH: `${bin}:${process.env.PATH}`, ...env } })
  const calls = () => {
    try {
      return readFileSync(path.join(bin, 'calls.log'), 'utf8')
    } catch {
      return ''
    }
  }
  return { repo, run, calls }
}

test('the list file: one name per line, comments dropped, each must start with local/', () => {
  assert.deepEqual(readList('# x\nlocal/tests\n\nlocal/review # why\nlocal/tests\n'), ['local/tests', 'local/review'])
  assert.throws(() => readList('ci/build\n'), /must start with "local\/"/)
})

test('the plan only adds; checks the file does not list are kept', () => {
  assert.deepEqual(planRequire(['ci/build', 'local/tests'], ['local/tests', 'local/review']), {
    add: ['local/review'],
    keep: ['local/tests'],
    other: ['ci/build'],
    contexts: ['ci/build', 'local/tests', 'local/review'],
  })
  assert.match(describe(0, 12), /^Passed in 12s/)
  assert.match(describe(3, 5), /^Failed \(exit 3\)/)
})

test('run posts pending, runs the command, then posts its result on HEAD', () => {
  const s = sandbox()
  const ok = s.run(['run', 'local/tests', '--', 'true'])
  assert.equal(ok.status, 0, ok.stderr)
  const bad = s.run(['run', 'local/tests', '--', 'sh', '-c', 'exit 3'])
  assert.equal(bad.status, 3)
  const log = s.calls()
  assert.match(log, /statuses\/[0-9a-f]{40} -f state=pending -f context=local\/tests/)
  assert.match(log, /state=success -f context=local\/tests -f description=Passed in/)
  assert.match(log, /state=failure -f context=local\/tests -f description=Failed \(exit 3\)/)
  assert.match(ok.stderr, /ev=check_end check=local\/tests code=0/)
})

test('run refuses a name without local/, and a tree with uncommitted changes', () => {
  const s = sandbox()
  assert.equal(s.run(['run', 'tests', '--', 'true']).status, 2)
  writeFileSync(path.join(s.repo, '.github/required-checks'), 'local/tests\n# edited\n')
  const r = s.run(['run', 'local/tests', '--', 'true'])
  assert.equal(r.status, 2)
  assert.match(r.stderr, /uncommitted changes/)
  assert.doesNotMatch(s.calls(), /statuses/, 'nothing posted')
})

test('require is a dry run until --apply, and then adds to the existing list', () => {
  const s = sandbox()
  const dry = s.run(['require'])
  assert.equal(dry.status, 0, dry.stderr)
  assert.match(dry.stdout, /add: local\/tests, local\/review/)
  assert.match(dry.stdout, /other required checks, left as they are: ci\/build/)
  assert.match(dry.stdout, /Dry run/)
  assert.doesNotMatch(s.calls(), /PATCH/)
  const apply = s.run(['require', '--apply'])
  assert.equal(apply.status, 0, apply.stderr)
  assert.match(s.calls(), /-X PATCH repos\/toai-inc\/toy-board\/branches\/main\/protection\/required_status_checks --input - \{"contexts":\["ci\/build","local\/tests","local\/review"\]\}/)
})

test('require on an unprotected branch turns protection on with just the checks', () => {
  const s = sandbox()
  const r = s.run(['require', '--apply'], { FAKE_UNPROTECTED: '1' })
  assert.equal(r.status, 0, r.stderr)
  assert.match(s.calls(), /-X PUT repos\/toai-inc\/toy-board\/branches\/main\/protection --input - \{"required_status_checks":\{"strict":false,"contexts":\["local\/tests","local\/review"\]\}/)
})

test('require without admin rights fails loud and names the settings page', () => {
  const s = sandbox()
  const r = s.run(['require', '--apply'], { FAKE_UNPROTECTED: '1', FAKE_NO_ADMIN: '1' })
  assert.equal(r.status, 2)
  assert.match(r.stderr, /needs admin rights.*github\.com\/toai-inc\/toy-board\/settings\/branches/)
})

test('status lists each required check and exits 1 until all have passed', () => {
  const s = sandbox()
  const r = s.run(['status'])
  assert.equal(r.status, 1)
  assert.match(r.stdout, /success  local\/tests/)
  assert.match(r.stdout, /missing  local\/review/)
})

test('require on a private repo with a free plan says why, and stops', () => {
  const s = sandbox()
  const r = s.run(['require'], { FAKE_FREE_PLAN: '1' })
  assert.equal(r.status, 2)
  assert.match(r.stderr, /only protects branches of a private repo on a paid plan/)
})

test('require never replaces the rules of a protected branch that has no required checks yet', () => {
  const s = sandbox()
  const r = s.run(['require', '--apply'], { FAKE_NO_CHECKS: '1' })
  assert.equal(r.status, 2)
  assert.match(r.stderr, /protected but has no required checks yet.*settings\/branches/)
  assert.doesNotMatch(s.calls(), /-X PUT/)
})

test('require on a branch that does not exist fails instead of planning', () => {
  const s = sandbox()
  const r = s.run(['require', '--branch', 'mian'], { FAKE_MISSING: '1' })
  assert.equal(r.status, 2)
  assert.match(r.stderr, /Branch not found/)
})
