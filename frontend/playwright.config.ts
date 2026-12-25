import { defineConfig, devices } from '@playwright/test'

export default defineConfig({
  testDir: './tests', timeout: 60000, expect: { timeout: 20000 }, fullyParallel: false, workers: 1,
  use: { baseURL: 'http://127.0.0.1:8010', trace: 'retain-on-failure', screenshot: 'only-on-failure',
    ...(process.env.PLAYWRIGHT_CHANNEL ? { channel: process.env.PLAYWRIGHT_CHANNEL } : {}) },
  reporter: [['list'], ['junit', { outputFile: '../docs/e2e-tests.xml' }]],
  webServer: { command: '..\\.venv\\Scripts\\python.exe ..\\scripts\\e2e-server.py', url: 'http://127.0.0.1:8010/health/live', reuseExistingServer: false, timeout: 30000 },
  projects: [{ name: 'desktop', use: { ...devices['Desktop Chrome'] } }, { name: 'mobile', use: { ...devices['Pixel 7'] } }],
})