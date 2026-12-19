import {defineConfig} from '@playwright/test'
const baseURL=process.env.PH_TEST_URL
if(!baseURL) throw new Error('Run npm test to start the isolated server')
export default defineConfig({
  testDir:'tests', workers:1, timeout:35000, expect:{timeout:5000},
  use:{baseURL,channel:process.env.PH_BROWSER || 'msedge',viewport:{width:1440,height:960}},
})
