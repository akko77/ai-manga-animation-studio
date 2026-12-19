import {spawnSync} from 'node:child_process'
const python=process.platform==='win32'?'.venv/Scripts/python.exe':'.venv/bin/python'
const result=spawnSync(python,['-m','tests.browser'],{cwd:'..',stdio:'inherit'})
if(result.error) throw result.error
process.exitCode=result.status ?? 1
