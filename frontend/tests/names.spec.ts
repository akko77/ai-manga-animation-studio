import {test,expect} from '@playwright/test'

test('scene search matches inside a page range and supports optional rename', async ({page})=>{
  await page.goto('/')
  const click=(name:string)=>page.getByRole('button',{name,exact:true}).click()
  const chosen=page.locator('select[aria-label="切换场景"] option:checked')
  const search=page.getByLabel('搜索关键词')
  const results=page.locator('.results button')
  await expect(chosen).toContainText('第09卷_P034-036')
  await click('重命名')
  await page.getByLabel('自定义名称（选填）').fill('灯下对话')
  await click('保存')
  await expect(chosen).toHaveText('第09卷_P034-036_灯下对话')
  await page.reload()
  await click('搜索场景')
  for (const word of ['灯下','第9卷 35','P035','35','09卷 35 对话']) {
    await search.fill(word)
    await expect(results.first()).toContainText('灯下对话')
  }
  await search.fill('P037')
  await expect(results).toHaveCount(0)
  await search.fill('对话')
  await results.first().click()
  await click('重命名')
  await click('清空名称')
  await click('保存')
  await expect(chosen).toContainText('Noise')
})
