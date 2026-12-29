#!/usr/bin/env node
// Save one secret into a dotenvx-encrypted .env, taking the VALUE ON STDIN.
//
// Why: `dotenvx set NAME VALUE` puts the value on the command line, where any process on the
// machine can read it (ps) while the command runs. This calls dotenvx's own library instead, so
// the value only ever travels through a pipe. It then reads the key back and checks it decrypts
// to the same value. It never prints the value (dotenvx's debug log would, so the log level is
// pinned to "error").
//
// Usage: printf %s "$value" | node scripts/lib/dotenvx-set-stdin.js NAME ENV_FILE KEYS_FILE DOTENVX_PACKAGE_DIR
// Exit 0 saved and checked, 1 the save or the check failed, 2 bad arguments or no value.
'use strict'

const [name, envFile, keysFile, pkgDir] = process.argv.slice(2)
const log = (ev, msg) => process.stderr.write(`${new Date().toISOString()} pid=${process.pid} ev=${ev} name=${name || '-'}${msg ? ` msg="${msg}"` : ''}\n`)

if (!name || !envFile || !keysFile || !pkgDir || !/^[A-Z][A-Z0-9_]*$/.test(name)) {
  log('bad_args', 'need NAME ENV_FILE KEYS_FILE DOTENVX_PACKAGE_DIR')
  process.exit(2)
}

const chunks = []
process.stdin.on('data', (c) => chunks.push(c))
process.stdin.on('end', () => {
  const value = Buffer.concat(chunks).toString('utf8')
  if (!value || /[\r\n]/.test(value)) {
    log('bad_value', 'empty, or holds a line break')
    process.exit(2)
  }
  let dotenvx
  try {
    dotenvx = require(pkgDir)
  } catch (e) {
    log('no_dotenvx', `cannot load dotenvx from ${pkgDir}`)
    process.exit(1)
  }
  const opts = { path: [envFile], envKeysFile: keysFile, logLevel: 'error', quiet: true }
  try {
    dotenvx.set(name, value, opts)
    // overload: this runs under `dotenvx run`, so process.env already holds the OLD value of
    // NAME (empty, invalid or shared); without it dotenvx.get returns that instead of the file's.
    const back = dotenvx.get(name, { ...opts, strict: false, overload: true })
    if (back !== value) {
      log('check_failed', 'the saved value does not read back the same')
      process.exit(1)
    }
  } catch (e) {
    log('save_failed', String(e && e.message ? e.message : e).replace(/"/g, "'").slice(0, 200))
    process.exit(1)
  }
  log('saved', `encrypted into ${envFile}`)
})
