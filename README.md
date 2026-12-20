# AI Manga Animation Studio

**AI 漫改动画制作** · Local manga reading and storyboard planning for AI-assisted animation.

A single-user storyboard editor built with Vue, TypeScript, FastAPI and SQLite.
Import pages, review panel boundaries and send selected panels to a storyboard.
It runs locally and does not call any AI service. Media files are not distributed.

## 当前功能

- 镜头和动作组自动编号。新建组只需选范围，「从本镜拆分」单击生效。可在「编辑当前组」补充名称或备注，清空名称即可恢复自动编号。

- 拖动卡片顶部手柄调整镜头顺序，或点选后使用左右移动、移至按钮。方向键切镜，Alt 加方向键移动。
- 同一张图可在不同镜头使用独立的缩略图焦点。调整缩略图不会裁剪原件。
- 手工新建、拆分、合并、解散动作组，调整分界线并锁定成员。跨组移动有确认步骤。
- SQLite 自动保存编排。撤销最近一次编排，或保存独立的镜头顺序快照供对照。

## 漫画分格 · 002

在「镜头编排」的场景下拉框旁点击「搜索场景」或「重命名」。新建时无需命名，已有场景也自动显示来源，例如第09卷_P052_场景01。页码按文件页序计算，连续页合并，间隔页分开。可以查 52、P052、第9卷、书名或自定义关键词，也可用空格组合条件。清空自定义名并保存可恢复自动名称。重命名不改动镜头及素材文件。

1. 从顶部打开「漫画分格」。可导入一份 PDF、图像型 MOBI、单张或多张图片，也可选择包含图片的目录。手选文件由本机服务存入 data/sources，单个文件最多 1 GB。图片按文件名自然排序。选取已配置的本机原卷会直接引用 PDF 或 MOBI，不另存整卷。
2. 输入文件页序后按回车，默认适应整页。点百分比适应宽度，中键拖动平移。用「自动分格」查看橙色候选框，点「采用为草稿」才进入编辑。无外部工具也可以手动框选。
3. 拖动框体或四角修改范围。使用 Ctrl 或右侧编号多选。可将一格上下或左右对半拆开再修边，合并取最小外接矩形。用提前、延后调整阅读序。点「撤销」回退未保存的改动。
4. 「保存本页」保留当前状态，「确认整页」将本页标为通过。选历史版本可预览，采用并保存会新增版本。离开前保存草稿。
5. 勾选一格或多格，按阅读顺序新建场景或追加到当前场景。若只选一格也可指定替换当前镜头的关键帧。操作前会保存页面。入镜后保留当时的裁切，后续修格不会改动旧镜头。顺序撤销不适用于追加和替换。

当前按单页分格，手工框为矩形。OCR、配音试听和多模型提示词组装是后续计划。

## 对照阅读 · 003

从「漫画分格」或「镜头编排」顶部打开「对照阅读」。左栏从当前原页开始，右栏每次留空。窄屏点「添加参考漫画」切到右栏。原稿与参考资料可以来自任意作品，不要求名称、卷号、语言或页码一致。

1. **选择参考漫画**。右栏点「＋ 导入参考漫画」选择 PDF、未加密图像型 MOBI 或一张、多张图片。也可导入图片文件夹、从书库选择，或点「使用当前漫画」查看同一本书的另一页。手选文件保存在本机书库中。点右栏的 × 可清空视图，书籍和关联保留。
2. **自行定位**。初始为自由翻阅。两侧可独立选书、跳页和缩放。点百分比恢复整页，放大后拖动查看。点「固定参考页」可保持右页并切换原页或镜头。书签可保存参考页、局部位置、缩放和备注。
3. **按需同步**。先选好两页，再点「同步翻页」。例如左页 10、右页 17，任一侧前进一页即变成 11 和 18。遇插页可先切回自由翻阅。若另一侧越界，会保留该侧位置并退出同步。同步不使用已有页面关联，也不会建立新关联。
4. **记录关联**。点「建立页面关联」，类型可从列表选择、自由输入或留空，备注也可留空。点「保存关联」才会写入。通过「查看关联」可以回看当前原作页在不同书中的所有关联，任选一条打开、编辑或解除。关联按原作页到参考页的方向保存。解除不删除原文件或书签。

按 Esc 或点「关闭对照」返回原编辑位置。对照时临时切换原作卷册不改变当前制作任务，参考页不会自动加入镜头。图像型 MOBI 按资源顺序读取 JPEG/PNG 并过滤小图，页序可能与印刷页码不同。

### 可选本机配置

在 data/tools.local.json 中设置 library（只读书库，列出顶层 PDF 及包含子目录的 MOBI）和 extractor（受信任的 Manga-Panel-Extractor-main 根目录）。相对路径从 data 目录算。分格适配器使用该工具自己的 mangaetc 虚拟环境与 src/image_processing/panel.py，要求 generate_panel_blocks 的矩形结果为原图切片。未安装时手工编辑仍可用。请勿从不可信来源加载本机配置。

## Windows 快速开始

在项目根目录使用 PowerShell。已测试 Python 3.12 和 Node.js 24。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Set-Location frontend
npm ci
npm run build
Set-Location ..
.\.venv\Scripts\python.exe launch.py
```

安装完成后可双击 **启动工作台.bat**。默认浏览器打开 http://127.0.0.1:18760/ 。保留运行窗口，关闭时按 Ctrl+C。端口冲突可使用 launch.py --port 18761。修改前端后需重新构建。

## 使用自己的图片

不提供图片也可以操作编号卡。把自己的图片放入 data/images，命名 S01.jpg 至 S11.jpg，整页图为 p34.jpg 至 p36.jpg。也可以创建 data/media.local.json，按镜头编号覆盖来源。路径相对于 data 目录，修改后重启服务。以下示例展示同一张图片的两个镜头。

```json
{
  "S04": "images/shared.jpg",
  "S05": "images/shared.jpg"
}
```

工作数据保存在 data/studio.sqlite3。首次升级时自动创建 before-library 备份。备份时请先停止运行，再保存整个 data 目录与引用的外部原件。导入副本、页缓存、镜头裁切分别位于 sources、pages、crops。不要提交个人数据、模型或其他制作素材。

## 测试

在项目根目录运行以下命令。浏览器测试需要已经构建的前端和 Microsoft Edge，使用临时数据库、随机本机端口，生成的截图仅留在本机。

```powershell
.\.venv\Scripts\python.exe -m pytest -q
Set-Location frontend
npm test
```
