// Populate a fresh unpacked upstream Electron Windows x64 distribution. No native files are patched.
import { build } from 'esbuild'
import { cp, mkdir, readFile, rename, rm, writeFile } from 'node:fs/promises'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../../../../', import.meta.url))
const arg = process.argv[2]
if (!arg) {
  throw new Error('Usage: node stage-preview.mjs <fresh Electron Windows x64 distribution folder>')
}
const dest = resolve(arg)
const app = join(dest, 'resources', 'app')
const { devDependencies } = JSON.parse(await readFile(join(root, 'package.json'), 'utf8'))
if ((await readFile(join(dest, 'version'), 'utf8')).trim() !== devDependencies.electron) {
  throw new Error('Electron version does not match this Orca source')
}
async function requireAmd64(path) {
  const b = await readFile(path)
  if (b.toString('ascii', 0, 2) !== 'MZ' || b.readUInt16LE(b.readUInt32LE(60) + 4) !== 0x8664) {
    throw new Error(`Expected Windows x64: ${path}`)
  }
}
const bot = join(root, 'resources', 'bot-studio')
await requireAmd64(join(dest, 'electron.exe'))
await requireAmd64(join(bot, 'python-runtime', 'python.exe'))
await mkdir(app)
await build({
  entryPoints: [fileURLToPath(new URL('./preview-main.ts', import.meta.url))],
  bundle: true,
  platform: 'node',
  format: 'cjs',
  target: 'node24',
  external: ['electron'],
  outfile: join(app, 'main.cjs')
})
await writeFile(
  join(app, 'package.json'),
  JSON.stringify(
    {
      name: 'orca861-bot-studio-preview',
      productName: 'Orca861 Bot Studio Preview',
      version: '0.1.0',
      private: true,
      main: 'main.cjs'
    },
    null,
    2
  )
)
const payload = join(dest, 'resources', 'bot-studio')
await mkdir(payload)
for (const rel of ['launch.py', 'studio', 'python-runtime', 'README.md', 'LICENSE']) {
  await cp(join(bot, rel), join(payload, rel), {
    recursive: true,
    filter: (source) => !source.endsWith('__pycache__') && !source.endsWith('.pyc')
  })
}
await cp(
  fileURLToPath(new URL('./configure-account.py', import.meta.url)),
  join(payload, 'configure-account.py')
)
await writeFile(
  join(dest, 'Configure-Bot.cmd'),
  '@echo off\r\n"%~dp0resources\\bot-studio\\python-runtime\\python.exe" -B "%~dp0resources\\bot-studio\\configure-account.py"\r\npause\r\n'
)
await cp(fileURLToPath(new URL('./PREVIEW-zh.txt', import.meta.url)), join(dest, '使用说明.txt'))
await rm(join(dest, 'resources', 'default_app.asar'), { force: true })
await rename(join(dest, 'electron.exe'), join(dest, 'Orca861-BotStudio.exe'))
console.log(
  'Staged Windows x64 Bot Studio feature preview using original Orca window and process-host.'
)
