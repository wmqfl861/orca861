// Feature preview opens exactly the same window as the full desktop's Help menu.
import { app, BrowserWindow } from 'electron'
import { openBotStudio } from '../../../../src/main/menu/bot-studio-window'

app.setAppUserModelId('orca861.BotStudio.Preview')
if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (app.isReady()) {
      void openBotStudio()
    }
  })
  app.on('window-all-closed', () => app.quit())
  void app.whenReady().then(async () => {
    await openBotStudio()
    if (!BrowserWindow.getAllWindows().length) {
      app.quit()
    }
  })
}
