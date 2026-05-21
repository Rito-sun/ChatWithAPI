# Windows 可执行版发布（无 IDE / 无 Python 环境）

## 目标
让目标电脑在没有 Python、没有 IDE 的情况下运行本项目。

## 一次性打包（在开发机执行）
在项目根目录运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build_windows_exe.ps1
```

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
