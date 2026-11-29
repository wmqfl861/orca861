const desktop = require('../../../electron-builder.config.cjs')
const packageVersion = require('../../../../package.json').version

// Keep Orca's native rebuild, packaging and post-pack checks. This local artifact has no feed.
module.exports = {
  ...desktop,
  appId: 'local.orca861.botstudio.desktop',
  productName: 'Orca861',
  extraMetadata: {
    ...desktop.extraMetadata,
    name: 'orca861',
    productName: 'Orca861',
    version: packageVersion
  },
  publish: null,
  directories: { ...desktop.directories, output: '.build/bot-studio-windows-x64/desktop' }
}
