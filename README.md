# 类 ChatGPT 多模态聊天应用

## 运行方式

1. 复制 `.env.example` 为 `.env`
2. 配置你自己的 OpenAI 兼容 API 参数
   - 聊天接口：`OPENAI_API_KEY` + `OPENAI_BASE_URL`
   - 生图接口：`OPENAI_IMAGE_API_KEY` + `OPENAI_IMAGE_BASE_URL`
   - 生图参数不填时会回退到聊天配置
3. 安装依赖：

```bash
pip install -r requirements.txt
```

4. 启动后端：

```bash
uvicorn backend.app.main:app --reload
```

5. 打开浏览器访问 `http://127.0.0.1:8000`

## 功能

- 会话列表
- 新建对话
- 多模态输入：文本、图片、音频
- SQLite 消息持久化
- OpenAI 兼容 API 适配层

## Windows 可执行版（无 Python / 无 IDE）

如果要给没有开发环境的电脑使用，请看：

- `docs/windows_exe_release.md`
