# AI Manga Animation Studio

**AI 漫改动画制作** · Local storyboard planning for AI-assisted animation.

A single-user storyboard editor built with Vue, TypeScript, FastAPI and SQLite.
The first release focuses on shot order, thumbnail framing and manual action groups.
It runs locally and does not call any AI service. Media files are not distributed.

## 当前功能

- 镜头和动作组自动编号。新建组只需选范围，「从本镜拆分」单击生效。可在「编辑当前组」补充名称或备注，清空名称即可恢复自动编号。

- 拖动卡片顶部手柄调整镜头顺序，或点选后使用左右移动、移至按钮。方向键切镜，Alt 加方向键移动。
- 同一张图可在不同镜头使用独立的缩略图焦点。调整缩略图不会裁剪原件。
- 手工新建、拆分、合并、解散动作组，调整分界线并锁定成员。跨组移动有确认步骤。
- SQLite 自动保存编排。撤销最近一次编排，或保存独立的镜头顺序快照供对照。

当前是 11 镜单场景试用版。漫画导入、双页对照、配音试听和多模型提示词组装是后续计划。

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

工作数据保存在 data/studio.sqlite3。备份时请先停止运行，再保存整个 data 目录与引用的外部原件。不要提交个人数据、模型或其他制作素材。

## 测试

在项目根目录运行以下命令。浏览器测试需要已经构建的前端和 Microsoft Edge，使用临时数据库、随机本机端口，生成的截图仅留在本机。

```powershell
.\.venv\Scripts\python.exe -m pytest -q
Set-Location frontend
npm test
```
