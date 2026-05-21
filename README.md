# ChatGPT-like 多模态助手

一个基于 FastAPI + OpenAI 兼容接口的本地聊天应用，支持文本、图片、音频、附件、图片生成、文件生成、会话记忆和 Windows 打包发布。

## 功能

- 多会话聊天
- 流式输出
- 模型可选
- 图片生成
- 文件生成：txt / md / html / pdf / docx
- 附件上传：图片、音频、pdf、doc/docx、ppt/pptx、txt、md、html、csv、xlsx、json
- 生成图片预览、保存、复制
- 对话置顶、重命名、删除
- 自动记忆抽取
- 上下文压缩与摘要
- Windows 可执行版打包

## 项目结构

- `backend/` 后端服务
- `frontend/` 前端静态页面
- `scripts/` 打包脚本
- `docs/` 发布说明

## 本地运行

1. 复制 `.env.example` 为 `.env`
2. 填写你的 API 配置
3. 安装依赖

```bash
pip install -r requirements.txt
```

4. 启动服务

```bash
uvicorn backend.app.main:app --reload
```

5. 打开浏览器

```text
http://127.0.0.1:<PORT>
```

## 环境变量

### 聊天模型

- `OPENAI_API_KEY`
- `OPENAI_BASE_URL`
- `OPENAI_MODEL`
- `CHAT_MODEL_OPTIONS`

### 生图模型

- `OPENAI_IMAGE_API_KEY`
- `OPENAI_IMAGE_BASE_URL`
- `OPENAI_IMAGE_MODEL`

### 运行配置

- `HOST`
- `PORT`
- `DATABASE_PATH`

### 记忆与上下文

- `AUTO_MEMORY_ENABLED`
- `AUTO_MEMORY_MAX_ITEMS`
- `AUTO_MEMORY_MIN_CONFIDENCE`
- `SUMMARY_ENABLED`
- `CONTEXT_WINDOW_TOKENS`
- `CONTEXT_RESPONSE_RESERVED_TOKENS`
- `SUMMARY_TRIGGER_RATIO`
- `SUMMARY_RECENT_MESSAGES`

## 附件支持

上传入口支持：

- 图片
- 音频
- `pdf`
- `doc` / `docx`
- `ppt` / `pptx`
- `txt`
- `md`
- `html`
- `csv`
- `xlsx`
- `json`

其中：

- `txt/md/html` 可直接作为文本上下文
- `docx/pptx/xlsx/pdf` 会尽量抽取内容
- `ppt` 目前只作为附件保留，不做稳定文本抽取

## 文件生成

支持根据聊天内容生成：

- `txt`
- `md`
- `html`
- `pdf`
- `docx`

当前实现是“模型生成正文，项目再封装成文件”。

## Windows 可执行版

在开发机执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build_windows_exe.ps1
```

产物在：

- `release/chatgpt_like_app/`

目标电脑使用：

1. 复制整个 `release/chatgpt_like_app/` 目录
2. 修改其中的 `.env`
3. 双击 `start.bat`

## 常见问题

### 端口怎么改

修改 `.env` 里的 `PORT`。

### 为什么刷新后回答消失

流式回答如果中途断开，旧版可能只保存了部分结果。当前版本已改成草稿回写，但仍建议不要在生成中频繁刷新。

### 为什么有些问题要问两遍

通常是上游接口超时、限流、代理不稳定或网络波动。

### HTML 文件打开显示源码

请确认模型输出的是完整 HTML 或至少是可直接渲染的 HTML 片段。

## 许可证

未指定。
