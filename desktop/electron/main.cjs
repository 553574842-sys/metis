const {app, BrowserWindow, dialog, shell, Menu} = require('electron')
const {spawn} = require('node:child_process')
const fs = require('node:fs')
const http = require('node:http')
const path = require('node:path')

app.setName('Metis')
const isDev = !app.isPackaged
const projectRoot = path.resolve(__dirname, '..', '..')
const bundleDir = isDev ? projectRoot : path.join(process.resourcesPath, 'app-bundle')
const homeDir = process.env.METIS_HOME ||
  (isDev ? projectRoot : path.join(app.getPath('userData'), 'home'))
const runtimeDir = path.join(homeDir, 'runtime')
const urlFile = path.join(runtimeDir, 'portable-url.txt')
const logFile = path.join(runtimeDir, 'desktop-backend.log')

let backend = null
let mainWindow = null
let quitting = false

if (!app.requestSingleInstanceLock()) app.quit()

function readAccountConfig() {
  const candidates = [
    process.env.METIS_ACCOUNT_CONFIG,
    path.join(homeDir, 'account.json'),
    path.join(bundleDir, 'account.json'),
  ].filter(Boolean)
  for (const candidate of candidates) {
    try {
      const value = JSON.parse(fs.readFileSync(candidate, 'utf8'))
      if (value && typeof value.url === 'string' && value.url.trim()) return value
    } catch {}
  }
  if (process.env.METIS_ACCOUNT_SERVER_URL) return {url: process.env.METIS_ACCOUNT_SERVER_URL, required: true}
  return null
}

function backendEnv() {
  const env = {...process.env,
    METIS_HOME: homeDir,
    METIS_BUNDLE: bundleDir,
    METIS_NO_BROWSER: '1',
    METIS_PORT: '0',
    PYTHONUTF8: '1',
    PYTHONNOUSERSITE: '1',
    PLAYWRIGHT_BROWSERS_PATH: path.join(homeDir, 'browsers'),
    ELECTRON_RUN_AS_NODE: '1',
    DOUYIN_NODE_PATH: process.execPath,
    XHS_NODE_PATH: process.execPath,
  }
  if (process.platform === 'darwin') {
    env.DOUYIN_BROWSER_CHANNEL = env.DOUYIN_BROWSER_CHANNEL || 'chrome'
    env.XHS_BROWSER_CHANNEL = env.XHS_BROWSER_CHANNEL || 'chrome'
  }
  const account = readAccountConfig()
  if (account) {
    env.ACCOUNT_SERVER_URL = account.url.trim()
    env.ACCOUNT_REQUIRED = String(account.required !== false)
  }
  return env
}

function startBackend() {
  fs.mkdirSync(runtimeDir, {recursive: true})
  fs.rmSync(urlFile, {force: true})
  const env = backendEnv()
  let command, args
  if (isDev) {
    const venv = process.platform === 'win32'
      ? path.join(projectRoot, '.venv', 'Scripts', 'python.exe')
      : path.join(projectRoot, '.venv', 'bin', 'python')
    command = process.env.METIS_PYTHON || (fs.existsSync(venv) ? venv : (process.platform === 'win32' ? 'python' : 'python3'))
    args = ['-X', 'utf8', path.join(bundleDir, 'scripts', 'metis-portable.py')]
  } else {
    const bin = process.platform === 'win32' ? 'metis-backend.exe' : 'metis-backend'
    command = path.join(bundleDir, 'backend', 'metis-backend', bin)
    args = []
  }
  const log = fs.createWriteStream(logFile, {flags: 'a'})
  log.write(`\n[${new Date().toISOString()}] starting ${command} ${args.join(' ')}\n`)
  backend = spawn(command, args, {cwd: homeDir, env, windowsHide: true})
  backend.stdout.pipe(log)
  backend.stderr.pipe(log)
  backend.on('exit', (code) => {
    log.write(`[${new Date().toISOString()}] backend exited with code ${code}\n`)
    if (!quitting) {
      dialog.showErrorBox('Metis 后台已停止', `后台服务意外退出（代码 ${code}）。\n日志：${logFile}`)
      app.quit()
    }
  })
  backend.on('error', (error) => {
    log.write(`backend spawn error: ${error.message}\n`)
    if (!quitting) {
      dialog.showErrorBox('Metis 无法启动', `无法启动后台服务：${error.message}`)
      app.quit()
    }
  })
}

function waitForBackend(timeoutMs = 180000) {
  const started = Date.now()
  return new Promise((resolve, reject) => {
    const tick = () => {
      if (quitting) return reject(new Error('quitting'))
      let url = ''
      try { url = fs.readFileSync(urlFile, 'utf8').trim() } catch {}
      if (url) {
        const request = http.get(url + '/health', response => {
          response.resume()
          if (response.statusCode === 200) return resolve(url)
          retry()
        })
        request.on('error', retry)
        request.setTimeout(1000, () => { request.destroy(); retry() })
        return
      }
      retry()
    }
    const retry = () => {
      if (Date.now() - started > timeoutMs) return reject(new Error('后台服务启动超时'))
      setTimeout(tick, 300)
    }
    tick()
  })
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1360, height: 900, minWidth: 960, minHeight: 640,
    title: 'Metis',
    backgroundColor: '#f5f5f5',
    show: false,
    webPreferences: {contextIsolation: true, sandbox: true, nodeIntegration: false},
  })
  mainWindow.once('ready-to-show', () => mainWindow.show())
  mainWindow.webContents.setWindowOpenHandler(({url}) => {
    if (/^https?:\/\//i.test(url)) shell.openExternal(url)
    return {action: 'deny'}
  })
  mainWindow.webContents.on('will-navigate', (event, url) => {
    let local = ''
    try { local = fs.readFileSync(urlFile, 'utf8').trim() } catch {}
    if (local && !url.startsWith(local)) {
      event.preventDefault()
      if (/^https?:\/\//i.test(url)) shell.openExternal(url)
    }
  })
  mainWindow.on('closed', () => { mainWindow = null })
  mainWindow.webContents.once('did-finish-load', () => {
    const shot = process.env.METIS_SCREENSHOT
    if (!shot) return
    setTimeout(async () => {
      try {
        const image = await mainWindow.webContents.capturePage()
        fs.writeFileSync(shot, image.toPNG())
      } catch (error) {
        console.error('screenshot failed', error)
      }
      if (process.env.METIS_SCREENSHOT_EXIT === '1') app.quit()
    }, Number(process.env.METIS_SCREENSHOT_DELAY || 3500))
  })
  Promise.race([waitForBackend(), new Promise((_, reject) => {
    if (backend) backend.once('exit', code => reject(new Error(`后台服务退出（${code}）`)))
  })]).then(url => {
    if (mainWindow) mainWindow.loadURL(url)
  }).catch(error => {
    if (quitting) return
    dialog.showErrorBox('Metis 启动失败', `${error.message}\n日志：${logFile}`)
    app.quit()
  })
}

function stopBackend() {
  if (!backend || backend.killed) return
  const pid = backend.pid
  if (!pid) return
  try {
    if (process.platform === 'win32') spawn('taskkill', ['/pid', String(pid), '/T', '/F'], {windowsHide: true})
    else backend.kill('SIGTERM')
  } catch {}
  backend = null
}

app.on('second-instance', () => {
  if (mainWindow) {
    if (mainWindow.isMinimized()) mainWindow.restore()
    mainWindow.focus()
  }
})

app.whenReady().then(() => {
  Menu.setApplicationMenu(null)
  startBackend()
  createWindow()
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow()
  })
})

app.on('before-quit', () => { quitting = true; stopBackend() })
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit() })
