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

## 后端实现总览

现在后端是单体应用，但内部已经是“入口层 + 路由层 + 服务层 + 底层客户端/存储层”的结构：

- `main.py`：应用入口，只负责创建 `FastAPI`、注册路由、挂载静态资源
- `routes/`：接口分组，按聊天、会话、记忆、生图拆分
- `services/`：业务编排和能力实现
- `llm_client.py`：保留真正的 OpenAI 调用和生图底层逻辑
- `db.py`：SQLite 持久化
- `schemas.py`：请求/响应模型
- `config.py`：运行配置
- `dependencies.py`：共享依赖，目前主要是 `db` 实例

这次重构的目标是降低耦合，不改接口、不改前端调用方式、不改打包和启动方式。

## 后端有多少个文件

按 `backend/` 当前源码统计，一共有 23 个 Python 文件：

- `backend/` 下 3 个：`__init__.py`、`run_exe.py`、`dev_run.py`
- `backend/app/` 根目录下 7 个：`__init__.py`、`main.py`、`config.py`、`schemas.py`、`db.py`、`llm_client.py`、`dependencies.py`
- `backend/app/routes/` 下 5 个：`__init__.py`、`chat.py`、`conversation.py`、`memory.py`、`image.py`
- `backend/app/services/` 下 8 个：`__init__.py`、`chat_service.py`、`file_service.py`、`memory_service.py`、`summary_service.py`、`title_service.py`、`attachment_service.py`、`image_service.py`

如果只看真正承载业务逻辑和启动方式的核心文件，可以重点看这 19 个：

- `run_exe.py`
- `dev_run.py`
- `main.py`
- `config.py`
- `schemas.py`
- `db.py`
- `llm_client.py`
- `dependencies.py`
- `routes/chat.py`
- `routes/conversation.py`
- `routes/memory.py`
- `routes/image.py`
- `services/chat_service.py`
- `services/file_service.py`
- `services/memory_service.py`
- `services/summary_service.py`
- `services/title_service.py`
- `services/attachment_service.py`
- `services/image_service.py`

## 后端每个模块是做什么的

### `backend/run_exe.py`

Windows 打包后的启动入口。

- 导入 `backend.app.main` 中的 `app`
- 读取 `backend.app.config.settings`
- 调用 `uvicorn.run(app, host=settings.host, port=settings.port, reload=False)`

### `backend/dev_run.py`

本地开发启动入口。

负责：

- 兼容 `python -m backend.dev_run` 和 `python backend/dev_run.py`
- 启动前检查 `PORT` 是否已被旧进程占用
- 支持 `--kill-port` 清理占用端口的残留进程
- 支持 `--no-reload` 关闭热重载，避免 Windows 下 reloader 子进程残留

### `backend/app/main.py`

应用入口。

现在它只负责：

- 创建 `FastAPI`
- 注册 CORS 中间件
- `include_router(...)`
- 挂载 `frontend/` 静态资源
- 提供 `/api/health` 和 `/`

它已经不再承载聊天、生图、记忆、文件导出这些具体业务。

### `backend/app/routes/`

接口分组层，只负责接收 HTTP 请求并转发到 service：

- `routes/chat.py`
  - `GET /api/models/chat`
  - `POST /api/conversations/{conversation_id}/messages`
  - `POST /api/conversations/{conversation_id}/messages/stream`
- `routes/conversation.py`
  - `POST /api/conversations`
  - `GET /api/conversations`
  - `GET /api/conversations/{conversation_id}`
  - `PATCH /api/conversations/{conversation_id}`
  - `DELETE /api/conversations/{conversation_id}`
- `routes/memory.py`
  - `GET /api/memories`
  - `POST /api/memories`
  - `PATCH /api/memories/{memory_id}`
  - `DELETE /api/memories/{memory_id}`
- `routes/image.py`
  - `POST /api/conversations/{conversation_id}/image`

这一层的目的就是把“路由定义”和“业务逻辑”拆开。

### `backend/app/services/chat_service.py`

聊天主编排层。

负责：

- 普通聊天流程
- 流式聊天流程
- 上下文组装后的模型调用
- 自动标题更新
- 自动记忆写入
- 文件导出模式下的响应组装


### `backend/app/services/file_service.py`

文件导出相关逻辑。

负责：

- 判断用户是不是想导出文件
- 识别目标格式：`txt/md/html/pdf/docx`
- 清洗模型生成的正文
- 生成 `txt/md/html/pdf/docx` 附件
- 构建“提示文本 + 文件附件”的助手消息

其中：

- `docx` 仍然是手工拼 OpenXML
- `pdf` 仍然是用 `Pillow` 绘字后导出
- `html` 仍然会在必要时自动补完整 HTML 文档


### `backend/app/services/attachment_service.py`

附件和多模态输入处理。

负责：

- 文本、图片、音频、文件附件转成统一的消息片段
- 解析 `docx/pptx/xlsx/pdf/txt/md/html/csv/json`
- 提取可用文本并拼到模型上下文里
- 序列化消息内容


### `backend/app/services/memory_service.py`

长期记忆抽取逻辑。

负责：

- 判断用户是不是明确要求“记住”
- 从模型返回中解析 JSON 记忆候选
- 识别显式身份信息
- 过滤 `kind/confidence`


### `backend/app/services/summary_service.py`

上下文压缩和摘要逻辑。

负责：

- token 估算
- 构造 system prompt 和上下文消息
- 历史裁剪
- 历史摘要生成
- 生成 `context_info/debug_info`


### `backend/app/services/title_service.py`

标题生成逻辑。

负责：

- 根据首轮问答调用模型生成标题
- 本地规则兜底生成标题
- 多模态标题规则生成

### `backend/app/services/image_service.py`

生图业务编排层。

负责：

- 校验生图请求
- 决定会话标题是否需要自动生成
- 写入生图会话消息
- 返回前端所需结构

### `backend/app/llm_client.py`

现在它已经缩成“底层模型客户端”了，不再承载高层业务编排。

当前主要负责：

- 创建聊天模型客户端和图片模型客户端
- 普通聊天 completions 调用
- 流式聊天 completions 调用
- 图片生成和图片编辑底层调用
- 图片尺寸解析与上游尺寸适配
- 生图限流重试

### `backend/app/db.py`

SQLite 持久化层。

负责：

- 初始化数据库表
- 兼容旧表结构
- 会话增删改查
- 消息增删改查
- 记忆增删改查
- 摘要字段更新

### `backend/app/schemas.py`

Pydantic 数据契约层。

负责：

- 请求体
- 响应体
- 消息结构
- 调试信息结构

### `backend/app/config.py`

配置层。

负责：

- 加载 `.env`
- 暴露运行配置
- 暴露模型配置
- 暴露上下文/摘要/记忆相关参数

### `backend/app/dependencies.py`

共享依赖层。

当前主要作用是集中创建并复用 `db = DB(settings.database_path)`，避免每个路由或 service 自己重复构造。

## 主要功能在后端是怎么实现的

### 1. 多会话聊天

实现位置：

- 路由在 `routes/conversation.py`
- 持久化在 `db.py`

实现方式：

- 新建会话时向 `conversations` 表插记录
- 列表按 `is_pinned DESC, updated_at DESC` 排序
- 查询详情时再去 `messages` 表取整段历史
- 删除会话时联动删除消息

### 2. 普通聊天

实现位置：

- 接口在 `routes/chat.py`
- 编排在 `services/chat_service.py`
- 附件处理在 `services/attachment_service.py`
- 上下文处理在 `services/summary_service.py`
- 文件导出处理在 `services/file_service.py`

主流程：

1. 路由收到请求
2. `chat_service.send_message()` 编排整轮流程
3. `build_user_content()` 处理文本和附件
4. 从 `db.py` 读会话、消息、记忆
5. `trim_history_to_budget()` 控制上下文
6. `summarize_history()` 按需压缩旧历史
7. `ask_model_with_messages()` 调模型
8. `build_assistant_content()` 按需转成文件附件
9. 写回会话消息、标题、记忆

### 3. 流式输出

实现位置：

- 接口在 `routes/chat.py`
- 编排在 `services/chat_service.py`

实现方式不变：

- 先插入一条助手占位消息 `正在生成...`
- 调用 `stream_model_with_messages()`
- 每隔 0.8 秒或累计新增 24 个 token 左右回写草稿
- 用 `StreamingResponse` 返回 SSE
- 结束时更新最终内容

### 4. 模型切换

实现位置：

- 接口在 `routes/chat.py`
- 配置在 `config.py`
- 实际调用在 `llm_client.py`

实现方式：

- 可选模型来自 `CHAT_MODEL_OPTIONS`
- 请求里的 `model` 优先
- 没传时回退到 `OPENAI_MODEL`

### 5. 附件上传与多模态输入

实现位置：

- 编排在 `services/attachment_service.py`

实现方式：

- 图片转 `image_url`
- 音频转 `input_audio`
- 文本文件转 `file_text`
- 二进制办公文件转 `file_blob`
- 可解析内容提取成文本后拼进上下文

### 6. 自动记忆

实现位置：

- 触发在 `services/chat_service.py`
- 抽取规则在 `services/memory_service.py`
- 存储在 `db.py`

实现方式：

- 每轮回答后检查是否显式要求“记住”
- 只有显式触发才抽记忆
- 抽出的记忆写入 `memories` 表

### 7. 上下文压缩与摘要

实现位置：

- 编排在 `services/chat_service.py`
- token 与摘要逻辑在 `services/summary_service.py`

实现方式：

- 估算 prompt token
- 超阈值时压缩旧历史
- 摘要写入 `conversations.summary_text`
- 后续请求只带“摘要 + 最近若干轮消息”

### 8. 标题自动生成

实现位置：

- 调用点在 `services/chat_service.py`、`services/image_service.py`
- 规则和模型生成在 `services/title_service.py`

实现方式：

- 优先模型生成标题
- 失败时退回本地规则兜底

### 9. 文件生成

实现位置：

- 编排在 `services/chat_service.py`
- 具体封装在 `services/file_service.py`

实现方式：

- 识别导出意图
- 让模型生成或整理正文
- 再封装成 `txt/md/html/pdf/docx`

### 10. 图片生成

实现位置：

- 接口在 `routes/image.py`
- 编排在 `services/image_service.py`
- 底层调用在 `llm_client.py`

实现方式：

- 先决定尺寸
- 有参考图走 `images.edit`
- 无参考图走 `images.generate`
- 支持最多 4 张
- 限流时指数退避重试

### 11. 前端静态资源托管

实现位置：

- `main.py`

实现方式：

- `app.mount("/assets", ...)`
- `GET /` 返回 `frontend/index.html`

## 后端调用关系

当前的主链路：

前端请求  
-> `routes/*.py` 路由函数  
-> `services/*.py` 业务编排  
-> `db.py` 读写会话/消息/记忆  
-> `llm_client.py` 调模型或生图  
-> `services/*.py` 整理结果  
-> 返回前端

几个关键调用链如下。

### 普通聊天调用链

`POST /api/conversations/{id}/messages`

-> `routes/chat.py`  
-> `chat_service.send_message()`  
-> `attachment_service.build_user_content()`  
-> `summary_service.trim_history_to_budget()`  
-> `summary_service.summarize_history()`（按需）  
-> `llm_client.ask_model_with_messages()`  
-> `file_service.build_assistant_content()`  
-> `title_service.suggest_title_from_first_qa()`（按需）  
-> `memory_service.suggest_memories_from_turn()`（按需）  
-> `db.py`

### 流式聊天调用链

`POST /api/conversations/{id}/messages/stream`

-> `routes/chat.py`  
-> `chat_service.stream_message()`  
-> `attachment_service.build_user_content()`  
-> `summary_service.trim_history_to_budget()`  
-> `llm_client.stream_model_with_messages()`  
-> `db.update_message_content()` 周期回写  
-> `file_service.build_assistant_content()`  
-> `title_service.suggest_title_from_first_qa()`（按需）  
-> `memory_service.suggest_memories_from_turn()`（按需）

### 生图调用链

`POST /api/conversations/{id}/image`

-> `routes/image.py`  
-> `image_service.generate_conversation_image()`  
-> `llm_client.resolve_requested_image_size()`  
-> `llm_client.generate_image()`  
-> `db.py`

## 耦合性怎么样

### 总体判断

当前版本的耦合度已经比旧版明显下降，但仍然不是完全低耦合架构。

相比旧版，已经拆开的部分有：

- 入口层：`main.py`
- 路由层：`routes/`
- 服务层：`services/`
- 底层模型层：`llm_client.py`
- 数据层：`db.py`

这意味着：

- 改接口定义，主要改 `routes/`
- 改聊天编排，主要改 `chat_service.py`
- 改文件导出，主要改 `file_service.py`
- 改记忆规则，主要改 `memory_service.py`
- 改上下文/摘要，主要改 `summary_service.py`

### 现在耦合下降的地方

- `main.py` 已经从业务编排中心缩成应用装配层
- 路由与业务逻辑已经分离
- 聊天、附件、文件、标题、记忆、摘要、生图被拆到独立 service
- `llm_client.py` 已经不再承载高层业务流程

### 仍然存在的耦合点

- `chat_service.py` 仍然是聊天主流程总控，职责最多
- `db.py` 返回的仍然是偏原始字典结构，service 仍然知道 `message_rows/summary_text` 这些字段
- 各 service 之间还是函数级协作，不是完整的领域对象架构

### 当前结构的优点

- 比旧版更容易维护和定位问题
- 各功能边界已经清晰很多
- 对现有前端、打包、启动方式零侵入
- 继续扩展功能时，不必再把所有代码塞回 `main.py`

### 当前结构的限制

- 还没有进一步引入更强的领域模型或 repository/service interface 抽象
- `chat_service.py` 仍然偏重
- 自动测试目前仍然偏少

## 本地运行

1. 复制 `.env.example` 为 `.env`
2. 填写你的 API 配置
3. 安装依赖

```bash
pip install -r requirements.txt
```

4. 启动服务

推荐用开发入口：

```bash
python backend/dev_run.py
```

如果端口被旧进程占用，可以直接：

```bash
python backend/dev_run.py --kill-port
```

如果不想使用热重载，也可以：

```bash
python backend/dev_run.py --no-reload
```

也仍然支持直接使用 Uvicorn：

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

如果改完 `.env` 后没有生效，通常是旧进程还占着端口。优先使用：

```bash
python backend/dev_run.py --kill-port
```

### 为什么刷新后回答消失

流式回答如果中途断开，旧版可能只保存了部分结果。当前版本已改成草稿回写，但仍建议不要在生成中频繁刷新。

### 为什么有些问题要问两遍

通常是上游接口超时、限流、代理不稳定或网络波动。

### HTML 文件打开显示源码

请确认模型输出的是完整 HTML 或至少是可直接渲染的 HTML 片段。

## 许可证

未指定。
