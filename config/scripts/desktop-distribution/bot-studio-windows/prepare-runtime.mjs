// Stage the pinned CPython embeddable distribution without relying on a system Python.
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { mkdtemp, readFile, writeFile, mkdir, readdir, rename, rm } from 'node:fs/promises'
import { basename, dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../../../../', import.meta.url))
const target = join(root, 'resources/bot-studio/python-runtime')
const name = 'python-3.14.10-embed-amd64.zip'
const sha256 = '90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159'
const url = `https://www.python.org/ftp/python/3.14.10/${name}`
const cache = join(root, '.build/bot-studio-windows')
await mkdir(cache, { recursive: true })
const tmp = await mkdtemp(join(cache, 'cpython-'))
try {
  const input = process.env.ORCA_BOT_STUDIO_RUNTIME_ZIP
  let bytes
  if (input) {
    bytes = await readFile(resolve(input))
  } else {
    const res = await fetch(url, { signal: AbortSignal.timeout(120000) })
    if (!res.ok) {
      throw new Error(`Downloading ${name}: HTTP ${res.status}`)
    }
    bytes = Buffer.from(await res.arrayBuffer())
  }
  if (createHash('sha256').update(bytes).digest('hex') !== sha256) {
    throw new Error(`Checksum mismatch for ${name}; nothing installed`)
  }
  const zip = join(tmp, name)
  const staged = join(tmp, 'unpacked')
  await writeFile(zip, bytes)
  await mkdir(staged)
  if (process.platform === 'win32') {
    // Paths are data, never interpolated into PowerShell program text.
    execFileSync(
      'powershell.exe',
      [
        '-NoProfile',
        '-NonInteractive',
        '-Command',
        '$ErrorActionPreference="Stop"; Expand-Archive -LiteralPath $env:STUDIO_EMBED_ZIP -DestinationPath $env:STUDIO_EMBED_OUT'
      ],
      {
        env: { ...process.env, STUDIO_EMBED_ZIP: zip, STUDIO_EMBED_OUT: staged },
        windowsHide: true
      }
    )
  } else {
    execFileSync('unzip', ['-q', zip, '-d', staged])
  }
  await writeFile(join(staged, 'python314._pth'), 'python314.zip\n.\n..\n')
  const files = await readdir(staged)
  for (const file of [
    'python.exe',
    'python314.dll',
    '_sqlite3.pyd',
    'sqlite3.dll',
    '_ssl.pyd',
    'LICENSE.txt'
  ]) {
    if (!files.includes(file)) {
      throw new Error(`Incomplete runtime: ${file}`)
    }
  }
  let exists = true
  try {
    await readdir(target)
  } catch (e) {
    if (e.code === 'ENOENT') {
      exists = false
    } else {
      throw e
    }
  }
  if (exists) {
    const existing = await readdir(target)
    if (existing.length !== files.length) {
      throw new Error(`Unexpected files in ${target}; move the directory aside first`)
    }
    for (const file of files) {
      if (!(await readFile(join(target, file))).equals(await readFile(join(staged, file)))) {
        throw new Error(
          `Existing ${basename(file)} differs; move ${target} aside before rebuilding`
        )
      }
    }
  } else {
    await mkdir(dirname(target), { recursive: true })
    await rename(staged, target)
  }
  console.log(`Validated CPython 3.14.10 x64 in ${target}`)
} finally {
  await rm(tmp, { recursive: true, force: true })
}
