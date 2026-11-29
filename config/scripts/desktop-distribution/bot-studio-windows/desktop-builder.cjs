const desktop = require('../../../electron-builder.config.cjs')

// Keep Orca's native rebuild, packaging and post-pack checks. This local artifact has no feed.
module.exports = {
  ...desktop,
  appId: 'local.orca861.botstudio.desktop',
  productName: 'Orca861',
  extraMetadata: {
    ...desktop.extraMetadata,
    name: 'orca861',
    productName: 'Orca861',
    version: '1.4.214-orca861.3'
  },
  publish: null,
  directories: { ...desktop.directories, output: '.build/bot-studio-windows-x64/desktop' }
}
