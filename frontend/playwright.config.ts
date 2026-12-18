import { defineConfig } from '@playwright/test';

export default defineConfig({
 testDir:'./e2e', workers:1, timeout:45000, expect:{timeout:8000},
 use:{baseURL:'http://127.0.0.1:18080',channel:process.env.BROWSER_CHANNEL || 'chrome',screenshot:'only-on-failure'},
});
