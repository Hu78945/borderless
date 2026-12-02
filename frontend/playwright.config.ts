import { defineConfig } from '@playwright/test'

// Starts the real stack: Postgres must be running and migrated (DATABASE_URL). The API re-seeds synthetic data.
export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  use: { baseURL: 'http://localhost:5173', trace: 'retain-on-failure' },
  reporter: [['list'], ['json', { outputFile: 'e2e-results.json' }]],
  webServer: [
    {
      command: 'uv run python -m borderless.seed && uv run uvicorn --factory borderless.main:create_app --port 8000',
      cwd: '../backend',
      url: 'http://localhost:8000/health',
      reuseExistingServer: !process.env.CI,
    },
    { command: 'npx vite --port 5173 --strictPort', url: 'http://localhost:5173', reuseExistingServer: !process.env.CI },
  ],
})
