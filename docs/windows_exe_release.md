# Windows 可执行版发布（无 IDE / 无 Python 环境）

## 目标
让目标电脑在没有 Python、没有 IDE 的情况下运行本项目。

## 一次性打包（在开发机执行）
在项目根目录运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build_windows_exe.ps1
```

说明：

- 这条打包命令在最近一次后端重构后没有变化
- 内部代码虽然从 `main.py` / `llm_client.py` 拆成了 `routes/` 和 `services/`
- 但打包入口仍然是 `backend/run_exe.py`
- 发布目录仍然是 `release/chatgpt_like_app/`

完成后会生成：

- `release/chatgpt_like_app/`
  - `chatgpt_like_app.exe`
  - `frontend/`（静态资源）
  - `.env`（由 `.env.example` 复制）
  - `start.bat`

## 目标电脑使用
1. 复制整个 `release/chatgpt_like_app/` 到目标电脑（不要拆散文件）。
2. 打开 `.env`，至少填写：
   - `OPENAI_API_KEY`
   - `OPENAI_BASE_URL`（如果你用代理网关）
   - `OPENAI_MODEL`
   - `OPENAI_IMAGE_MODEL`
3. 双击 `start.bat`。
4. 浏览器访问 `http://127.0.0.1:<PORT>`。

## 说明
- 数据库默认是同目录下 `chat.db`，便于便携。
- 若端口冲突，可在 `.env` 里改 `PORT`。
- 若首次启动被系统拦截，请在 Windows 安全提示中允许程序运行。
- 本地开发更推荐使用 `python backend/dev_run.py`。
- 如果端口被旧进程占用，可使用 `python backend/dev_run.py --kill-port`。
- 仍然支持 `uvicorn backend.app.main:app --reload`，但在 Windows 下热重载模式可能留下残留进程。
