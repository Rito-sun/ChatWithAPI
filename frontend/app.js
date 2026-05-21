const state = {
  conversations: [],
  currentConversationId: null,
  attachments: [],
  menuOpenId: null,
  renameTargetId: null,
  memories: [],
  editingMemoryId: null,
  userId: "default",
  mode: "chat",
  sending: false,
  sendingKind: null,
  abortController: null,
  imagePreviewScale: 1,
  imagePreviewOffsetX: 0,
  imagePreviewOffsetY: 0,
  imagePreviewDragging: false,
  imagePreviewDragStartX: 0,
  imagePreviewDragStartY: 0,
  imagePreviewDragBaseX: 0,
  imagePreviewDragBaseY: 0,
  imageOptions: {
    size: "auto",
    quality: "standard",
    style: "vivid",
    n: 1,
  },
  chatModel: "gpt-5.4",
  chatModelOptions: ["gpt-5.4", "gpt-5.4-mini", "gpt-4o-mini"],
  autoScrollLockedToBottom: true,
  draftsByConversation: {},
  runStateByConversation: {},
  questionAnchorsByConversation: {},
  activeQuestionNav: false,
  contextInfoByConversation: {},
  sidebarCollapsed: localStorage.getItem("sidebarCollapsed") === "1",
  messageInputComposing: false,
};

const el = {
  convList: document.getElementById("convList"),
  chatInner: document.getElementById("chatInner"),
  chat: document.getElementById("chat"),
  newChatBtn: document.getElementById("newChatBtn"),
  sidebarToggleBtn: document.getElementById("sidebarToggleBtn"),
  appShell: document.getElementById("appShell"),
  memoryBtn: document.getElementById("memoryBtn"),
  renameBtn: document.getElementById("renameBtn"),
  deleteBtn: document.getElementById("deleteBtn"),
  sendBtn: document.getElementById("sendBtn"),
  fileBtn: document.getElementById("fileBtn"),
  chatModeBtn: document.getElementById("chatModeBtn"),
  imageModeBtn: document.getElementById("imageModeBtn"),
  chatModelWrap: document.getElementById("chatModelWrap"),
  chatModelSelect: document.getElementById("chatModelSelect"),
  imageCountWrap: document.getElementById("imageCountWrap"),
  imageCountSelect: document.getElementById("imageCountSelect"),
  imageSizeWrap: document.getElementById("imageSizeWrap"),
  imageSizeSelect: document.getElementById("imageSizeSelect"),
  composerHint: document.getElementById("composerHint"),
  fileInput: document.getElementById("fileInput"),
  messageInput: document.getElementById("messageInput"),
  attachList: document.getElementById("attachList"),
  status: document.getElementById("status"),
  debugBar: document.getElementById("debugBar"),
  conversationTitle: document.getElementById("conversationTitle"),
  conversationSubTitle: document.getElementById("conversationSubTitle"),
  renameModal: document.getElementById("renameModal"),
  renameInput: document.getElementById("renameInput"),
  cancelRenameBtn: document.getElementById("cancelRenameBtn"),
  saveRenameBtn: document.getElementById("saveRenameBtn"),
  memoryDrawer: document.getElementById("memoryDrawer"),
  memoryDrawerBackdrop: document.getElementById("memoryDrawerBackdrop"),
  closeMemoryBtn: document.getElementById("closeMemoryBtn"),
  memoryList: document.getElementById("memoryList"),
  memoryKey: document.getElementById("memoryKey"),
  memoryValue: document.getElementById("memoryValue"),
  memoryKind: document.getElementById("memoryKind"),
  memoryConfidence: document.getElementById("memoryConfidence"),
  saveMemoryBtn: document.getElementById("saveMemoryBtn"),
  imagePreview: document.getElementById("imagePreview"),
  imagePreviewImg: document.getElementById("imagePreviewImg"),
  closeImagePreviewBtn: document.getElementById("closeImagePreviewBtn"),
  saveImageBtn: document.getElementById("saveImageBtn"),
  copyImageBtn: document.getElementById("copyImageBtn"),
  jumpBottomBtn: document.getElementById("jumpBottomBtn"),
  questionNav: document.getElementById("questionNav"),
  questionNavRail: document.getElementById("questionNavRail"),
  questionNavPanel: document.getElementById("questionNavPanel"),
  questionNavList: document.getElementById("questionNavList"),
};

function setStatus(text) {
  el.status.textContent = text || "";
}

function detectRequestedFileFormat(text) {
  const cleaned = String(text || "").trim();
  if (!cleaned) return null;
  const lower = cleaned.toLowerCase();
  const hasAction = /(生成|导出|输出|做成|保存为|写成|整理成|整理为|制作成|转换成|改成|export|save|generate|output)/i.test(cleaned);
  const hasFileTerm = /(文件|文档|word|docx|txt|markdown|md|pdf|html)/i.test(cleaned);
  const looksLikeCode = /```/.test(cleaned)
    || cleaned.split("\n").filter(Boolean).length >= 8
    || /(?:class|def|import|from|return|const|let|var|function|if|else|for|while|try|catch|SELECT|INSERT|UPDATE|DELETE|CREATE)/i.test(cleaned);
  if (looksLikeCode && !/(生成|导出|输出|做成|保存为|写成|整理成|整理为|制作成|转换成|改成).{0,16}(文件|文档|word|docx|txt|markdown|md|pdf|html)/i.test(cleaned)) {
    return null;
  }
  if (!hasAction || !hasFileTerm) return null;
  if (lower.includes(".docx") || lower.includes("docx") || lower.includes("word")) return "docx";
  if (lower.includes(".txt") || lower.includes("txt")) return "txt";
  if (lower.includes(".md") || lower.includes("markdown")) return "md";
  if (lower.includes(".pdf") || lower.includes("pdf")) return "pdf";
  if (lower.includes(".html") || lower.includes(".htm") || lower.includes("html")) return "html";
  return "docx";
}

function defaultComposerSnapshot() {
  return {
    draft: "",
    attachments: [],
    mode: "chat",
    chatModel: state.chatModelOptions[0] || "gpt-5.4",
    imageOptions: {
      size: "auto",
      quality: "standard",
      style: "vivid",
      n: 1,
    },
  };
}

function ensureConversationDraft(id) {
  if (!id) return defaultComposerSnapshot();
  if (!state.draftsByConversation[id]) {
    state.draftsByConversation[id] = defaultComposerSnapshot();
  }
  return state.draftsByConversation[id];
}

function saveComposerStateForConversation(id) {
  if (!id) return;
  const draft = ensureConversationDraft(id);
  draft.draft = el.messageInput.value;
  draft.attachments = state.attachments.map((item) => ({ ...item }));
  draft.mode = state.mode;
  draft.chatModel = state.chatModel;
  draft.imageOptions = { ...state.imageOptions };
}

function restoreComposerStateForConversation(id) {
  const draft = ensureConversationDraft(id);
  el.messageInput.value = draft.draft || "";
  state.attachments = (draft.attachments || []).map((item) => ({ ...item }));
  state.mode = draft.mode === "image" ? "image" : "chat";
  state.chatModel = String(draft.chatModel || defaultComposerSnapshot().chatModel);
  if (el.chatModelSelect.querySelector(`option[value="${state.chatModel}"]`)) {
    el.chatModelSelect.value = state.chatModel;
  } else {
    state.chatModel = defaultComposerSnapshot().chatModel;
    el.chatModelSelect.value = state.chatModel;
  }
  state.imageOptions = {
    ...defaultComposerSnapshot().imageOptions,
    ...(draft.imageOptions || {}),
  };
  const nextCount = Number(state.imageOptions.n);
  state.imageOptions.n = Number.isFinite(nextCount) ? Math.max(1, Math.min(4, nextCount)) : 1;
  el.imageCountSelect.value = String(state.imageOptions.n);
  el.imageSizeSelect.value = String(state.imageOptions.size || "auto");
  if (el.imageSizeSelect.value !== String(state.imageOptions.size || "auto")) {
    el.imageSizeSelect.value = "auto";
    state.imageOptions.size = "auto";
  }
  renderAttachments();
  syncModeUI();
  setDebug(state.contextInfoByConversation[id] || null);
}

function ensureRunState(id) {
  if (!id) {
    return {
      sending: false,
      sendingKind: null,
      abortController: null,
    };
  }
  if (!state.runStateByConversation[id]) {
    state.runStateByConversation[id] = {
      sending: false,
      sendingKind: null,
      abortController: null,
    };
  }
  return state.runStateByConversation[id];
}

function currentRunState() {
  return ensureRunState(state.currentConversationId);
}

function isNearChatBottom(threshold = 80) {
  const distance = el.chat.scrollHeight - (el.chat.scrollTop + el.chat.clientHeight);
  return distance <= threshold;
}

function scrollChatToBottom(force = false) {
  if (!force && !state.autoScrollLockedToBottom) return;
  el.chat.scrollTop = el.chat.scrollHeight;
}

function currentQuestionAnchors() {
  const id = state.currentConversationId;
  if (!id) return [];
  if (!state.questionAnchorsByConversation[id]) state.questionAnchorsByConversation[id] = [];
  return state.questionAnchorsByConversation[id];
}

function trimTextForNav(text, maxLen = 48) {
  const oneLine = String(text || "").replace(/\s+/g, " ").trim();
  if (oneLine.length <= maxLen) return oneLine;
  return `${oneLine.slice(0, maxLen)}…`;
}

function extractUserQuestionLabel(content) {
  if (typeof content === "string") return trimTextForNav(content);
  if (!Array.isArray(content)) return "";
  for (const part of content) {
    if (part?.type === "text" && part?.text) {
      return trimTextForNav(part.text);
    }
  }
  return "[附件消息]";
}

function updateJumpBottomVisibility() {
  el.jumpBottomBtn.classList.toggle("hidden", isNearChatBottom(120));
}

function renderQuestionNav() {
  const anchors = currentQuestionAnchors();
  el.questionNavRail.innerHTML = "";
  el.questionNavList.innerHTML = "";
  if (!anchors.length) {
    el.questionNav.classList.add("hidden");
    return;
  }
  const recent = anchors.slice(-20);
  const activeNode = findActiveQuestionNode();
  const activeId = activeNode?.dataset?.questionId || (recent[recent.length - 1] && recent[recent.length - 1].id);

  for (const item of recent) {
    const dot = document.createElement("button");
    dot.type = "button";
    dot.className = `question-nav-dot${item.id === activeId ? " active" : ""}`;
    dot.title = item.label || "问题";
    dot.onclick = () => jumpToQuestion(item.id);
    el.questionNavRail.appendChild(dot);
  }
  for (const item of recent) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `question-nav-item${item.id === activeId ? " active" : ""}`;
    btn.textContent = item.label || "未命名问题";
    btn.onclick = () => jumpToQuestion(item.id);
    el.questionNavList.appendChild(btn);
  }
  el.questionNav.classList.remove("hidden");
}

function jumpToQuestion(questionId) {
  const node = el.chatInner.querySelector(`[data-question-id="${questionId}"]`);
  if (node) {
    node.scrollIntoView({ behavior: "smooth", block: "start" });
    state.autoScrollLockedToBottom = false;
    updateJumpBottomVisibility();
  }
}

function findActiveQuestionNode() {
  const nodes = Array.from(el.chatInner.querySelectorAll("[data-question-id]"));
  if (!nodes.length) return null;
  const chatRect = el.chat.getBoundingClientRect();
  const threshold = chatRect.top + 120;
  let active = nodes[0];
  for (const node of nodes) {
    const top = node.getBoundingClientRect().top;
    if (top <= threshold) {
      active = node;
    } else {
      break;
    }
  }
  return active;
}

function rebuildQuestionAnchorsFromMessages(messages) {
  const anchors = [];
  for (let i = 0; i < messages.length; i += 1) {
    const m = messages[i];
    if (!m || m.role !== "user") continue;
    anchors.push({
      id: `q-${i}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      label: extractUserQuestionLabel(m.content),
      index: i,
    });
  }
  state.questionAnchorsByConversation[state.currentConversationId] = anchors;
}

function setDebug(info) {
  if (!info) {
    el.debugBar.classList.add("hidden");
    el.debugBar.textContent = "";
    return;
  }
  el.debugBar.classList.remove("hidden");
  const ratio = info.prompt_budget_tokens > 0
    ? `${((info.estimated_prompt_tokens / info.prompt_budget_tokens) * 100).toFixed(1)}%`
    : "-";
  el.debugBar.textContent = `上下文: ${info.estimated_prompt_tokens}/${info.prompt_budget_tokens} (${ratio}) · 压缩阈值: ${info.trigger_tokens} · 最近保留: ${info.used_recent_messages} 轮 · 总历史: ${info.total_history_messages} · 摘要触发: ${info.summary_triggered ? "是" : "否"} · 摘要更新: ${info.summary_updated ? "是" : "否"}`;
}

function roleToClass(role) {
  return role === "user" ? "user" : "assistant";
}

function syncModeUI() {
  const imageMode = state.mode === "image";
  el.chatModeBtn.classList.toggle("active", !imageMode);
  el.imageModeBtn.classList.toggle("active", imageMode);
  el.chatModelWrap.classList.toggle("hidden", imageMode);
  el.imageCountWrap.classList.toggle("hidden", !imageMode);
  el.imageSizeWrap.classList.toggle("hidden", !imageMode);
  el.composerHint.textContent = imageMode
    ? "生图模式：使用输入文本和可选参考图生成图片"
    : "聊天模式：回答会直接在聊天区流式输出";
  syncSendButtonUI();
}

function syncSidebarUI() {
  const collapsed = !!state.sidebarCollapsed;
  el.appShell.classList.toggle("sidebar-collapsed", collapsed);
  el.sidebarToggleBtn.textContent = collapsed ? "⟩" : "⟨";
  el.sidebarToggleBtn.title = collapsed ? "展开边栏" : "收起边栏";
  el.sidebarToggleBtn.setAttribute("aria-label", collapsed ? "展开边栏" : "收起边栏");
  try {
    localStorage.setItem("sidebarCollapsed", collapsed ? "1" : "0");
  } catch (_) {
    // ignore
  }
}

function renderChatModelOptions(options, defaultModel) {
  const fallback = ["gpt-5.4", "gpt-5.4-mini", "gpt-4o-mini"];
  const list = Array.isArray(options) && options.length ? options : fallback;
  state.chatModelOptions = list;
  el.chatModelSelect.innerHTML = "";
  for (const model of list) {
    const opt = document.createElement("option");
    opt.value = model;
    opt.textContent = model;
    el.chatModelSelect.appendChild(opt);
  }
  const picked = (state.chatModel && list.includes(state.chatModel))
    ? state.chatModel
    : ((defaultModel && list.includes(defaultModel)) ? defaultModel : list[0]);
  state.chatModel = picked;
  el.chatModelSelect.value = picked;
}

async function loadChatModelOptions() {
  try {
    const data = await api("/api/models/chat");
    renderChatModelOptions(data.options, data.default_model);
  } catch (_) {
    renderChatModelOptions(state.chatModelOptions, state.chatModelOptions[0]);
  }
}

function setMode(mode) {
  state.mode = mode === "image" ? "image" : "chat";
  syncModeUI();
}

function normalizeContent(content) {
  if (typeof content === "string") return content;
  if (!Array.isArray(content)) return "";
  return content
    .map((c) => {
      if (c.type === "text") return c.text || "";
      if (c.type === "image_url") return "[图片]";
      if (c.type === "input_audio") return "[音频]";
      if (c.type === "image") return "[生成图片]";
      if (c.type === "file_text" || c.type === "file_blob" || c.type === "file_url") return "[文件]";
      return "";
    })
    .join("\n");
}

function imagePartToSrc(part) {
  const payload = part?.image || {};
  if (payload.url) return payload.url;
  if (payload.b64_json) {
    return `data:${payload.mime_type || "image/png"};base64,${payload.b64_json}`;
  }
  return "";
}

function attachmentImageSrc(part) {
  if (!part || part.type !== "image_url") return "";
  if (typeof part.url === "string" && part.url) return part.url;
  const nested = part.image_url;
  if (nested && typeof nested.url === "string") return nested.url;
  return "";
}

function attachmentAudioSrc(part) {
  if (!part || part.type !== "input_audio") return "";
  const raw = String(part.data || "");
  if (!raw) return "";
  if (raw.startsWith("data:audio/")) return raw;
  const base64 = raw.includes(",") ? raw.split(",")[1] : raw;
  const format = String(part.format || "wav").toLowerCase();
  return `data:audio/${format};base64,${base64}`;
}

function filePartName(part) {
  const raw = String(part?.name || "").trim();
  if (raw) return raw;
  const mime = String(part?.mime || "").toLowerCase();
  if (mime.includes("markdown")) return "未命名文件.md";
  if (mime.includes("html")) return "未命名文件.html";
  if (mime.includes("csv")) return "未命名文件.csv";
  if (mime.includes("json")) return "未命名文件.json";
  if (mime.includes("pdf")) return "未命名文件.pdf";
  if (mime.includes("word")) return "未命名文件.docx";
  if (mime.includes("presentation") || mime.includes("powerpoint")) return "未命名文件.pptx";
  if (mime.includes("sheet")) return "未命名文件.xlsx";
  if (mime.startsWith("text/")) return "未命名文件.txt";
  return "未命名文件";
}

function filePartMime(part) {
  return String(part?.mime || part?.type || "application/octet-stream").trim() || "application/octet-stream";
}

function filePartLabel(part) {
  const mime = filePartMime(part);
  if (mime.includes("markdown")) return "Markdown 文档";
  if (mime.includes("html")) return "HTML 文档";
  if (mime.includes("csv")) return "CSV 文件";
  if (mime.includes("json")) return "JSON 文件";
  if (mime.includes("pdf")) return "PDF 文件";
  if (mime.includes("word")) return "Word 文档";
  if (mime.includes("presentation") || mime.includes("powerpoint")) return "PowerPoint 演示文稿";
  if (mime.includes("sheet")) return "Excel 表格";
  if (mime.startsWith("text/")) return "文本文件";
  return "文件";
}

async function fetchBlobFromSource(src) {
  const res = await fetch(src);
  if (!res.ok) {
    throw new Error("文件加载失败");
  }
  return res.blob();
}

function downloadBlob(blob, filename) {
  const objectUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = objectUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

async function downloadFilePart(part) {
  const name = filePartName(part);
  try {
    if (part?.type === "file_text") {
      const text = String(part.text || "");
      const blob = new Blob([text], { type: filePartMime(part) || "text/plain;charset=utf-8" });
      downloadBlob(blob, name);
      setStatus("文件已开始下载");
      return;
    }
    if (part?.type === "file_blob") {
      const data = String(part.data || "");
      if (data.startsWith("data:")) {
        const blob = await fetchBlobFromSource(data);
        downloadBlob(blob, name);
        setStatus("文件已开始下载");
        return;
      }
      if (data) {
        const blob = new Blob([data], { type: filePartMime(part) || "application/octet-stream" });
        downloadBlob(blob, name);
        setStatus("文件已开始下载");
        return;
      }
    }
    if (part?.type === "file_url") {
      const url = String(part.url || "").trim();
      if (!url) throw new Error("文件地址为空");
      if (url.startsWith("data:")) {
        const blob = await fetchBlobFromSource(url);
        downloadBlob(blob, name);
        setStatus("文件已开始下载");
        return;
      }
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setStatus("文件已开始下载");
      return;
    }
    throw new Error("不支持下载该文件类型");
  } catch (e) {
    setStatus(`下载失败: ${e.message}`);
  }
}

function getFileNameFromImageSrc(src) {
  try {
    const url = new URL(src, window.location.origin);
    const last = url.pathname.split("/").pop() || "";
    if (last.includes(".")) return last;
  } catch (_) {
    // ignore
  }
  return `image-${Date.now()}.png`;
}

function openImagePreview(src) {
  if (!src) return;
  state.imagePreviewScale = 1;
  state.imagePreviewOffsetX = 0;
  state.imagePreviewOffsetY = 0;
  state.imagePreviewDragging = false;
  el.imagePreviewImg.src = src;
  applyImagePreviewTransform();
  el.imagePreview.classList.remove("hidden");
}

function closeImagePreview() {
  el.imagePreview.classList.add("hidden");
  el.imagePreviewImg.src = "";
  state.imagePreviewScale = 1;
  state.imagePreviewOffsetX = 0;
  state.imagePreviewOffsetY = 0;
  state.imagePreviewDragging = false;
  applyImagePreviewTransform();
}

function applyImagePreviewTransform() {
  el.imagePreviewImg.style.transform = `translate(${state.imagePreviewOffsetX}px, ${state.imagePreviewOffsetY}px) scale(${state.imagePreviewScale})`;
}

function applyImagePreviewScale(scale) {
  const clamped = Math.max(0.2, Math.min(5, scale));
  state.imagePreviewScale = clamped;
  if (clamped <= 1) {
    state.imagePreviewOffsetX = 0;
    state.imagePreviewOffsetY = 0;
  }
  applyImagePreviewTransform();
}

function zoomImagePreviewByWheel(deltaY) {
  const factor = deltaY > 0 ? 0.9 : 1.1;
  applyImagePreviewScale(state.imagePreviewScale * factor);
}

function startImagePreviewDrag(clientX, clientY) {
  if (state.imagePreviewScale <= 1) return;
  state.imagePreviewDragging = true;
  state.imagePreviewDragStartX = clientX;
  state.imagePreviewDragStartY = clientY;
  state.imagePreviewDragBaseX = state.imagePreviewOffsetX;
  state.imagePreviewDragBaseY = state.imagePreviewOffsetY;
  el.imagePreviewImg.classList.add("dragging");
}

function moveImagePreviewDrag(clientX, clientY) {
  if (!state.imagePreviewDragging) return;
  const dx = clientX - state.imagePreviewDragStartX;
  const dy = clientY - state.imagePreviewDragStartY;
  state.imagePreviewOffsetX = state.imagePreviewDragBaseX + dx;
  state.imagePreviewOffsetY = state.imagePreviewDragBaseY + dy;
  applyImagePreviewTransform();
}

function stopImagePreviewDrag() {
  if (!state.imagePreviewDragging) return;
  state.imagePreviewDragging = false;
  el.imagePreviewImg.classList.remove("dragging");
}

async function fetchImageBlob(src) {
  const res = await fetch(src);
  if (!res.ok) {
    throw new Error("图片加载失败");
  }
  return res.blob();
}

async function saveCurrentPreviewImage() {
  const src = el.imagePreviewImg.src;
  if (!src) return;
  try {
    const a = document.createElement("a");
    if (src.startsWith("data:")) {
      a.href = src;
      a.download = getFileNameFromImageSrc(src);
      document.body.appendChild(a);
      a.click();
      a.remove();
      setStatus("图片已开始下载");
      return;
    }
    const blob = await fetchImageBlob(src);
    const objectUrl = URL.createObjectURL(blob);
    a.href = objectUrl;
    a.download = getFileNameFromImageSrc(src);
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(objectUrl);
    setStatus("图片已开始下载");
  } catch (e) {
    setStatus(`保存失败: ${e.message}`);
  }
}

async function copyCurrentPreviewImage() {
  const src = el.imagePreviewImg.src;
  if (!src) return;
  if (!navigator.clipboard || typeof window.ClipboardItem === "undefined") {
    setStatus("当前浏览器不支持复制图片");
    return;
  }
  try {
    const blob = await fetchImageBlob(src);
    await navigator.clipboard.write([
      new window.ClipboardItem({
        [blob.type || "image/png"]: blob,
      }),
    ]);
    setStatus("图片已复制");
  } catch (e) {
    setStatus(`复制图片失败: ${e.message}`);
  }
}

function renderMarkdown(text) {
  const raw = (window.marked && typeof window.marked.parse === "function")
    ? window.marked.parse(text || "")
    : (text || "");
  if (window.DOMPurify && typeof window.DOMPurify.sanitize === "function") {
    return window.DOMPurify.sanitize(raw);
  }
  return raw;
}

async function copyToClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    setStatus("已复制");
  } catch (_) {
    setStatus("复制失败");
  }
}

function addCodeCopyButtons(container) {
  const pres = container.querySelectorAll("pre");
  pres.forEach((pre) => {
    if (pre.dataset.copyReady === "1") return;
    pre.dataset.copyReady = "1";
    pre.classList.add("code-block");

    const wrap = document.createElement("div");
    wrap.className = "code-wrap";
    pre.parentNode.insertBefore(wrap, pre);
    wrap.appendChild(pre);

    const btn = document.createElement("button");
    btn.className = "code-copy-btn";
    btn.type = "button";
    btn.title = "复制代码";
    btn.textContent = "⧉";
    btn.onclick = async (e) => {
      e.stopPropagation();
      const code = pre.querySelector("code");
      await copyToClipboard((code?.innerText || pre.innerText || "").trim());
    };
    wrap.appendChild(btn);
  });
}

function addAssistantCopyButton(container, plainText) {
  if (container.querySelector(".msg-copy-btn")) return;
  const copyBtn = document.createElement("button");
  copyBtn.className = "msg-copy-btn";
  copyBtn.type = "button";
  copyBtn.title = "复制回答";
  copyBtn.textContent = "⧉";
  copyBtn.onclick = async (e) => {
    e.stopPropagation();
    await copyToClipboard(plainText);
  };
  container.appendChild(copyBtn);
}

function currentConversation() {
  return state.conversations.find((c) => c.id === state.currentConversationId) || null;
}

function parseUtcTimestamp(value) {
  if (!value) return null;
  if (value instanceof Date) return value;
  const text = String(value).trim();
  if (!text) return null;
  if (/[zZ]|[+-]\d{2}:\d{2}$/.test(text)) return new Date(text);
  return new Date(`${text}Z`);
}

function formatTime(value) {
  const d = parseUtcTimestamp(value);
  if (!d || Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    month: "long",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(d);
}

function syncHeader() {
  const conv = currentConversation();
  el.conversationTitle.textContent = conv?.title || "未命名对话";
  el.conversationSubTitle.textContent = conv ? `最近更新于 ${formatTime(conv.updated_at) || "-"}` : "多模态聊天";
}

function createTextMessageNode(role, text, options = {}) {
  const withAssistantControls = options.withAssistantControls !== false;
  const div = document.createElement("div");
  div.className = `msg ${roleToClass(role)}`;
  if (role === "assistant") {
    div.classList.add("markdown");
    div.innerHTML = renderMarkdown(text);
    if (withAssistantControls) {
      addAssistantCopyButton(div, text);
      addCodeCopyButtons(div);
    }
  } else {
    div.textContent = text;
  }
  return div;
}

function createImageMessageNode(contentParts) {
  const div = document.createElement("div");
  div.className = "msg assistant image-msg";
  for (const part of contentParts) {
    if (part.type !== "image") continue;
    const src = imagePartToSrc(part);
    if (!src) continue;
    const img = document.createElement("img");
    img.src = src;
    img.alt = "生成图片";
    img.loading = "lazy";
    img.onclick = () => openImagePreview(src);
    div.appendChild(img);
  }
  return div;
}

function createAttachmentNode(part) {
  if (!part || !part.type) return null;

  if (part.type === "image") {
    const src = imagePartToSrc(part);
    if (!src) return null;
    const wrap = document.createElement("button");
    wrap.type = "button";
    wrap.className = "attach-thumb-btn generated-image-btn";
    wrap.title = "点击预览";
    wrap.onclick = () => openImagePreview(src);

    const img = document.createElement("img");
    img.className = "attach-thumb generated-image-thumb";
    img.src = src;
    img.alt = "生成图片";
    img.loading = "lazy";
    wrap.appendChild(img);
    return wrap;
  }

  if (part.type === "image_url") {
    const src = attachmentImageSrc(part);
    if (!src) return null;
    const wrap = document.createElement("button");
    wrap.type = "button";
    wrap.className = "attach-thumb-btn";
    wrap.title = "点击预览";
    wrap.onclick = () => openImagePreview(src);

    const img = document.createElement("img");
    img.className = "attach-thumb";
    img.src = src;
    img.alt = part.name || "图片附件";
    img.loading = "lazy";
    wrap.appendChild(img);
    return wrap;
  }

  if (part.type === "input_audio") {
    const card = document.createElement("div");
    card.className = "attach-card audio-card";

    const label = document.createElement("div");
    label.className = "attach-card-label";
    const format = String(part.format || "audio").toUpperCase();
    label.textContent = part.name ? `音频附件 · ${part.name} (${format})` : `音频附件 · ${format}`;
    card.appendChild(label);

    const src = attachmentAudioSrc(part);
    if (src) {
      const audio = document.createElement("audio");
      audio.controls = true;
      audio.preload = "none";
      audio.src = src;
      card.appendChild(audio);
    }
    return card;
  }

  if (part.type === "file_text" || part.type === "file_blob" || part.type === "file_url") {
    const card = document.createElement("div");
    card.className = "attach-card file-card";

    const icon = document.createElement("div");
    icon.className = "file-card-icon";
    icon.textContent = "文件";

    const body = document.createElement("div");
    body.className = "file-card-body";

    const title = document.createElement("div");
    title.className = "file-card-title";
    title.textContent = filePartName(part);

    const meta = document.createElement("div");
    meta.className = "file-card-meta";
    meta.textContent = filePartLabel(part);

    body.appendChild(title);
    body.appendChild(meta);

    const actions = document.createElement("div");
    actions.className = "file-card-actions";

    const downloadBtn = document.createElement("button");
    downloadBtn.type = "button";
    downloadBtn.className = "mini-btn file-download-btn";
    downloadBtn.textContent = "下载";
    downloadBtn.onclick = (e) => {
      e.stopPropagation();
      downloadFilePart(part);
    };

    actions.appendChild(downloadBtn);

    card.appendChild(icon);
    card.appendChild(body);
    card.appendChild(actions);
    card.onclick = () => downloadFilePart(part);
    return card;
  }

  const fallback = document.createElement("div");
  fallback.className = "attach-card file-card";
  fallback.textContent = part.name
    ? `附件 · ${part.name}`
    : `附件 · ${part.type}`;
  return fallback;
}

function createStructuredMessageNode(role, contentParts) {
  const div = document.createElement("div");
  div.className = `msg ${roleToClass(role)} rich-msg`;

  let hasRenderablePart = false;
  for (const part of contentParts) {
    if (part.type === "text") {
      const text = String(part.text || "");
      if (!text) continue;
      const textDiv = document.createElement("div");
      textDiv.className = "part-text";
      textDiv.textContent = text;
      div.appendChild(textDiv);
      hasRenderablePart = true;
      continue;
    }
    const node = createAttachmentNode(part);
    if (node) {
      div.appendChild(node);
      hasRenderablePart = true;
    }
  }

  if (!hasRenderablePart) {
    div.textContent = normalizeContent(contentParts);
  }
  return div;
}

function createMessageNode(role, content) {
  if (Array.isArray(content)) {
    const onlyImages = content.length > 0 && content.every((c) => c.type === "image");
    if (onlyImages) return createImageMessageNode(content);
    return createStructuredMessageNode(role, content);
  }
  return createTextMessageNode(role, normalizeContent(content));
}

function renderMessages(messages) {
  el.chatInner.innerHTML = "";
  rebuildQuestionAnchorsFromMessages(messages || []);
  let userIdx = 0;
  const anchors = currentQuestionAnchors();
  for (const m of messages) {
    const node = createMessageNode(m.role, m.content);
    if (m.role === "user") {
      const anchor = anchors[userIdx];
      if (anchor) node.dataset.questionId = anchor.id;
      userIdx += 1;
    }
    el.chatInner.appendChild(node);
  }
  renderQuestionNav();
  scrollChatToBottom(true);
  updateJumpBottomVisibility();
}

function openRenameModal(id) {
  const conv = state.conversations.find((item) => item.id === id);
  if (!conv) return;
  state.renameTargetId = id;
  el.renameInput.value = conv.title || "";
  el.renameModal.classList.remove("hidden");
  setTimeout(() => el.renameInput.focus(), 0);
}

function closeRenameModal() {
  state.renameTargetId = null;
  el.renameModal.classList.add("hidden");
}

function renderConversations() {
  el.convList.innerHTML = "";
  for (const c of state.conversations) {
    const item = document.createElement("div");
    item.className = "conv-item" + (c.id === state.currentConversationId ? " active" : "");
    if (state.menuOpenId === c.id) {
      item.classList.add("menu-open");
    }

    const title = document.createElement("div");
    title.className = "conv-title";
    title.textContent = `${c.is_pinned ? "[置顶] " : ""}${c.title || "未命名对话"}`;

    const meta = document.createElement("div");
    meta.className = "conv-meta";
    meta.textContent = formatTime(c.updated_at);

    const menuBtn = document.createElement("button");
    menuBtn.className = "conv-menu-btn";
    menuBtn.textContent = "⋯";
    menuBtn.onclick = (e) => {
      e.stopPropagation();
      state.menuOpenId = state.menuOpenId === c.id ? null : c.id;
      renderConversations();
    };

    item.onclick = () => loadConversation(c.id);
    item.appendChild(title);
    item.appendChild(meta);
    item.appendChild(menuBtn);

    if (state.menuOpenId === c.id) {
      const menu = document.createElement("div");
      menu.className = "conv-menu";
      menu.onclick = (e) => e.stopPropagation();

      const renameBtn = document.createElement("button");
      renameBtn.textContent = "重命名";
      renameBtn.onclick = (e) => {
        e.stopPropagation();
        openRenameModal(c.id);
      };

      const pinBtn = document.createElement("button");
      pinBtn.textContent = c.is_pinned ? "取消置顶" : "置顶";
      pinBtn.onclick = async (e) => {
        e.stopPropagation();
        await setConversationPinned(c.id, !c.is_pinned);
      };

      const deleteBtn = document.createElement("button");
      deleteBtn.className = "danger";
      deleteBtn.textContent = "删除";
      deleteBtn.onclick = (e) => {
        e.stopPropagation();
        deleteConversation(c.id);
      };

      menu.appendChild(renameBtn);
      menu.appendChild(pinBtn);
      menu.appendChild(deleteBtn);
      item.appendChild(menu);
    }

    el.convList.appendChild(item);
  }
}

function renderAttachments() {
  el.attachList.innerHTML = "";
  for (let i = 0; i < state.attachments.length; i += 1) {
    const a = state.attachments[i];
    const tag = document.createElement("span");
    tag.className = "attach-item";
    tag.innerHTML = `<span>${a.name}</span>`;

    const remove = document.createElement("button");
    remove.className = "attach-remove";
    remove.textContent = "×";
    remove.onclick = () => {
      state.attachments.splice(i, 1);
      renderAttachments();
      saveComposerStateForConversation(state.currentConversationId);
    };

    tag.appendChild(remove);
    el.attachList.appendChild(tag);
  }
}

function resetMemoryForm() {
  state.editingMemoryId = null;
  el.memoryKey.value = "";
  el.memoryValue.value = "";
  el.memoryKind.value = "fact";
  el.memoryConfidence.value = "0.8";
  el.saveMemoryBtn.textContent = "保存记忆";
}

function openMemoryDrawer() {
  el.memoryDrawer.classList.remove("hidden");
  el.memoryDrawerBackdrop.classList.remove("hidden");
}

function closeMemoryDrawer() {
  el.memoryDrawer.classList.add("hidden");
  el.memoryDrawerBackdrop.classList.add("hidden");
  resetMemoryForm();
}

function renderMemories() {
  el.memoryList.innerHTML = "";
  if (state.memories.length === 0) {
    const empty = document.createElement("div");
    empty.className = "memory-item";
    empty.textContent = "暂无记忆，添加后会在所有会话生效。";
    el.memoryList.appendChild(empty);
    return;
  }

  for (const memory of state.memories) {
    const item = document.createElement("div");
    item.className = "memory-item";

    const key = document.createElement("div");
    key.className = "memory-key";
    key.textContent = memory.key;

    const value = document.createElement("div");
    value.className = "memory-value";
    value.textContent = memory.value;

    const meta = document.createElement("div");
    meta.className = "memory-meta";
    meta.textContent = `${memory.kind} · confidence=${memory.confidence}`;

    const actions = document.createElement("div");
    actions.className = "memory-actions";

    const editBtn = document.createElement("button");
    editBtn.className = "mini-btn";
    editBtn.textContent = "编辑";
    editBtn.onclick = () => {
      state.editingMemoryId = memory.id;
      el.memoryKey.value = memory.key;
      el.memoryValue.value = memory.value;
      el.memoryKind.value = memory.kind;
      el.memoryConfidence.value = String(memory.confidence);
      el.saveMemoryBtn.textContent = "更新记忆";
    };

    const delBtn = document.createElement("button");
    delBtn.className = "mini-btn danger";
    delBtn.textContent = "删除";
    delBtn.onclick = async () => {
      await deleteMemory(memory.id);
    };

    actions.appendChild(editBtn);
    actions.appendChild(delBtn);

    item.appendChild(key);
    item.appendChild(value);
    item.appendChild(meta);
    item.appendChild(actions);

    el.memoryList.appendChild(item);
  }
}

async function parseApiError(res) {
  let message = "Request failed";
  try {
    const data = await res.json();
    message = data.detail || data.message || JSON.stringify(data);
  } catch (_) {
    try {
      const body = await res.text();
      if (body) message = body;
    } catch (_) {
      // ignore
    }
  }
  return message;
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    throw new Error(await parseApiError(res));
  }
  return res.json();
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitBackendReady(maxAttempts = 40, intervalMs = 500) {
  for (let i = 0; i < maxAttempts; i += 1) {
    try {
      const res = await fetch("/api/health", { cache: "no-store" });
      if (res.ok) return true;
    } catch (_) {
      // ignore and retry
    }
    await sleep(intervalMs);
  }
  return false;
}

async function refreshConversations() {
  state.conversations = await api("/api/conversations");
  const idSet = new Set(state.conversations.map((c) => c.id));
  for (const key of Object.keys(state.draftsByConversation)) {
    if (!idSet.has(key)) delete state.draftsByConversation[key];
  }
  for (const key of Object.keys(state.runStateByConversation)) {
    if (!idSet.has(key)) delete state.runStateByConversation[key];
  }
  for (const key of Object.keys(state.questionAnchorsByConversation)) {
    if (!idSet.has(key)) delete state.questionAnchorsByConversation[key];
  }
  for (const key of Object.keys(state.contextInfoByConversation)) {
    if (!idSet.has(key)) delete state.contextInfoByConversation[key];
  }
  if (state.currentConversationId && !state.conversations.some((c) => c.id === state.currentConversationId)) {
    state.currentConversationId = state.conversations[0]?.id || null;
  }
  renderConversations();
  syncHeader();
}

async function createConversation() {
  saveComposerStateForConversation(state.currentConversationId);
  const data = await api("/api/conversations", {
    method: "POST",
    body: JSON.stringify({ title: "未命名对话" }),
  });
  ensureConversationDraft(data.id);
  ensureRunState(data.id);
  state.currentConversationId = data.id;
  state.menuOpenId = null;
  await refreshConversations();
  await loadConversation(data.id);
}

async function loadConversation(id) {
  saveComposerStateForConversation(state.currentConversationId);
  const data = await api(`/api/conversations/${id}`);
  state.currentConversationId = id;
  ensureConversationDraft(id);
  ensureRunState(id);
  state.menuOpenId = null;
  renderConversations();
  syncHeader();
  renderMessages(data.messages || []);
  if (data.context_info) {
    state.contextInfoByConversation[id] = data.context_info;
  }
  restoreComposerStateForConversation(id);
  syncSendButtonUI();
}

async function renameConversation(id, title) {
  const data = await api(`/api/conversations/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
  await refreshConversations();
  if (state.currentConversationId === id) {
    el.conversationTitle.textContent = data.title;
  }
}

async function setConversationPinned(id, pinned) {
  await api(`/api/conversations/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ is_pinned: !!pinned }),
  });
  state.menuOpenId = null;
  await refreshConversations();
}

async function deleteConversation(id) {
  if (!confirm("确定删除这个对话吗？")) return;
  const run = ensureRunState(id);
  if (run.abortController) {
    run.abortController.abort();
  }
  await api(`/api/conversations/${id}`, { method: "DELETE" });
  delete state.draftsByConversation[id];
  delete state.runStateByConversation[id];
  delete state.questionAnchorsByConversation[id];
  const next = state.conversations.find((c) => c.id !== id);
  state.currentConversationId = next?.id || null;
  state.menuOpenId = null;
  await refreshConversations();
  if (state.currentConversationId) {
    await loadConversation(state.currentConversationId);
  } else {
    el.chatInner.innerHTML = "";
    syncHeader();
  }
}

async function refreshMemories() {
  state.memories = await api(`/api/memories?user_id=${encodeURIComponent(state.userId)}`);
  renderMemories();
}

async function saveMemory() {
  const key = el.memoryKey.value.trim();
  const value = el.memoryValue.value.trim();
  const kind = el.memoryKind.value;
  const confidence = Number(el.memoryConfidence.value);

  if (!key || !value) {
    alert("记忆键和值不能为空");
    return;
  }
  if (Number.isNaN(confidence) || confidence < 0 || confidence > 1) {
    alert("confidence 必须在 0 到 1 之间");
    return;
  }

  if (state.editingMemoryId) {
    await api(`/api/memories/${state.editingMemoryId}`, {
      method: "PATCH",
      body: JSON.stringify({ key, value, kind, confidence }),
    });
  } else {
    await api("/api/memories", {
      method: "POST",
      body: JSON.stringify({ user_id: state.userId, key, value, kind, confidence }),
    });
  }

  resetMemoryForm();
  await refreshMemories();
}

async function deleteMemory(id) {
  if (!confirm("确定删除这条记忆吗？")) return;
  await api(`/api/memories/${id}`, { method: "DELETE" });
  if (state.editingMemoryId === id) {
    resetMemoryForm();
  }
  await refreshMemories();
}

async function fileToAttachment(file) {
  const isImage = file.type.startsWith("image/");
  const isAudio = file.type.startsWith("audio/");
  const lowerName = (file.name || "").toLowerCase();
  const isTxt = lowerName.endsWith(".txt") || file.type === "text/plain";
  const isMarkdown = lowerName.endsWith(".md") || lowerName.endsWith(".markdown") || file.type === "text/markdown";
  const isHtml = lowerName.endsWith(".html") || lowerName.endsWith(".htm") || file.type === "text/html";
  const isCsv = lowerName.endsWith(".csv") || file.type === "text/csv";
  const isJson = lowerName.endsWith(".json") || file.type === "application/json";
  const isXlsx = lowerName.endsWith(".xlsx")
    || file.type === "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
  const isPdf = lowerName.endsWith(".pdf") || file.type === "application/pdf";
  const isDoc = lowerName.endsWith(".doc") || file.type === "application/msword";
  const isDocx = lowerName.endsWith(".docx")
    || file.type === "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  const isPpt = lowerName.endsWith(".ppt") || file.type === "application/vnd.ms-powerpoint";
  const isPptx = lowerName.endsWith(".pptx")
    || file.type === "application/vnd.openxmlformats-officedocument.presentationml.presentation";

  if (isImage) {
    const base64 = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = reject;
      reader.readAsDataURL(file);
    });
    return {
      type: "image_url",
      url: base64,
      detail: "low",
      name: file.name,
    };
  }

  if (isAudio) {
    const base64 = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = reject;
      reader.readAsDataURL(file);
    });
    const pure = String(base64).split(",")[1] || "";
    const format = file.name.split(".").pop()?.toLowerCase() || "wav";
    return {
      type: "input_audio",
      data: `data:;base64,${pure}`,
      format,
      name: file.name,
    };
  }

  if (isTxt || isMarkdown || isHtml || isCsv || isJson) {
    const text = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = reject;
      reader.readAsText(file, "utf-8");
    });
    return {
      type: "file_text",
      name: file.name,
      text: text.slice(0, 12000),
      mime: file.type || (
        isMarkdown
          ? "text/markdown"
          : (isHtml ? "text/html" : (isCsv ? "text/csv" : (isJson ? "application/json" : "text/plain")))
      ),
    };
  }

  if (isPdf || isDoc || isDocx || isXlsx || isPpt || isPptx) {
    const dataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = reject;
      reader.readAsDataURL(file);
    });
    return {
      type: "file_blob",
      name: file.name,
      mime: file.type || "",
      data: dataUrl,
    };
  }

  return null;
}

function appendUserMessagePreview(text, attachments) {
  const contentParts = [];
  if (text) contentParts.push({ type: "text", text });
  for (const item of attachments) {
    contentParts.push(item);
  }
  const node = contentParts.length > 0
    ? createStructuredMessageNode("user", contentParts)
    : createTextMessageNode("user", "");
  const anchors = currentQuestionAnchors();
  const anchor = {
    id: `q-live-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    label: extractUserQuestionLabel(contentParts),
    index: anchors.length,
  };
  anchors.push(anchor);
  node.dataset.questionId = anchor.id;
  el.chatInner.appendChild(node);
  renderQuestionNav();
  scrollChatToBottom();
  updateJumpBottomVisibility();
}

function createStreamingAssistantNode(initialText = "正在思考...") {
  const node = createTextMessageNode("assistant", initialText, { withAssistantControls: false });
  node.dataset.streaming = "1";
  el.chatInner.appendChild(node);
  scrollChatToBottom();
  updateJumpBottomVisibility();
  return node;
}

function createImagePendingNode() {
  const node = document.createElement("div");
  node.className = "msg assistant image-pending";
  node.textContent = `正在生成 ${state.imageOptions.n} 张图片...`;
  el.chatInner.appendChild(node);
  scrollChatToBottom();
  updateJumpBottomVisibility();
  return node;
}

function updateStreamingAssistantNode(node, text, done = false) {
  node.innerHTML = renderMarkdown(text);
  if (done) {
    addAssistantCopyButton(node, text);
    addCodeCopyButtons(node);
    node.dataset.streaming = "0";
  }
  scrollChatToBottom();
  updateJumpBottomVisibility();
}

function parseSSEEvent(raw) {
  const lines = raw.split("\n");
  let event = "message";
  const dataParts = [];
  for (const line of lines) {
    if (line.startsWith("event:")) {
      event = line.slice(6).trim() || "message";
    } else if (line.startsWith("data:")) {
      dataParts.push(line.slice(5).trimStart());
    }
  }
  const data = dataParts.join("\n");
  return { event, data };
}

async function streamChatReply(conversationId, payload, assistantNode, signal, onDelta, options = {}) {
  const suppressDeltaRender = !!options.suppressDeltaRender;
  const res = await fetch(`/api/conversations/${conversationId}/messages/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) {
    throw new Error(await parseApiError(res));
  }
  if (!res.body) {
    throw new Error("浏览器不支持流式响应");
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let done = false;
  let fullText = "";
  let donePayload = null;

  while (!done) {
    const { value, done: streamDone } = await reader.read();
    if (streamDone) break;
    buffer += decoder.decode(value, { stream: true });

    while (true) {
      const splitIdx = buffer.indexOf("\n\n");
      if (splitIdx < 0) break;
      const rawEvent = buffer.slice(0, splitIdx).trim();
      buffer = buffer.slice(splitIdx + 2);
      if (!rawEvent) continue;

      const parsed = parseSSEEvent(rawEvent);
      if (parsed.event === "done") {
        try {
          const doneObj = JSON.parse(parsed.data || "{}");
          donePayload = doneObj;
          if (doneObj.debug_info) {
            state.contextInfoByConversation[conversationId] = doneObj.debug_info;
            if (state.currentConversationId === conversationId) {
              setDebug(doneObj.debug_info);
            }
          }
        } catch (_) {
          // ignore
        }
        done = true;
        continue;
      }
      if (parsed.event === "error") {
        let errText = "流式输出失败";
        try {
          const obj = JSON.parse(parsed.data || "{}");
          errText = obj.error || errText;
        } catch (_) {
          if (parsed.data) errText = parsed.data;
        }
        throw new Error(errText);
      }

      try {
        const data = JSON.parse(parsed.data || "{}");
        const delta = data.delta || "";
        if (!delta) continue;
        fullText += delta;
        if (!suppressDeltaRender) {
          updateStreamingAssistantNode(assistantNode, fullText, false);
        }
        if (onDelta) onDelta(fullText);
      } catch (_) {
        // ignore bad chunks
      }
    }
  }

  if (!suppressDeltaRender) {
    updateStreamingAssistantNode(assistantNode, fullText, true);
  }
  return { text: fullText, donePayload };
}

function isAbortError(err) {
  return err?.name === "AbortError";
}

function waitWithAbort(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException("Aborted", "AbortError"));
      return;
    }
    const timer = setTimeout(() => {
      cleanup();
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      cleanup();
      reject(new DOMException("Aborted", "AbortError"));
    };
    const cleanup = () => {
      if (signal) signal.removeEventListener("abort", onAbort);
    };
    if (signal) signal.addEventListener("abort", onAbort, { once: true });
  });
}

function syncSendButtonUI() {
  const run = currentRunState();
  if (run.sending) {
    el.sendBtn.textContent = "■";
    el.sendBtn.title = "停止";
    el.sendBtn.classList.add("is-stop");
    return;
  }
  el.sendBtn.textContent = "↑";
  el.sendBtn.title = state.mode === "image" ? "生成图片" : "发送消息";
  el.sendBtn.classList.remove("is-stop");
}

function lockSending(conversationId, kind) {
  const run = ensureRunState(conversationId);
  run.sending = true;
  run.sendingKind = kind;
  run.abortController = new AbortController();
  syncSendButtonUI();
}

function unlockSending(conversationId) {
  const run = ensureRunState(conversationId);
  run.sending = false;
  run.sendingKind = null;
  run.abortController = null;
  syncSendButtonUI();
}

function stopCurrentRequest() {
  const run = currentRunState();
  if (!run.sending || !run.abortController) return;
  run.abortController.abort();
}

async function sendChatMessage() {
  const text = el.messageInput.value.trim();
  if (!text && state.attachments.length === 0) return;
  if (!state.currentConversationId) await createConversation();

  const conversationId = state.currentConversationId;
  lockSending(conversationId, "chat");
  const run = ensureRunState(conversationId);
  setStatus("");
  const attachmentsForSend = state.attachments.map((item) => ({ ...item }));
  const attachmentsForPreview = [...state.attachments];
  const requestedFileFormat = detectRequestedFileFormat(text);
  const fileGenerationMode = !!requestedFileFormat;
  let assistantNode = null;
  let partialText = "";
  try {
    appendUserMessagePreview(text, attachmentsForPreview);
    assistantNode = createStreamingAssistantNode(
      fileGenerationMode
        ? `正在生成 ${requestedFileFormat.toUpperCase()} 文件，请稍候...`
        : "正在思考..."
    );
    el.messageInput.value = "";
    state.attachments = [];
    renderAttachments();

    const streamResult = await streamChatReply(conversationId, {
      content: text,
      attachments: attachmentsForSend,
      user_id: state.userId,
      model: state.chatModel,
    }, assistantNode, run.abortController?.signal, (textNow) => {
      partialText = textNow;
    }, { suppressDeltaRender: fileGenerationMode });

    const assistantMessage = streamResult?.donePayload?.assistant_message;
    const assistantParts = Array.isArray(assistantMessage?.content) ? assistantMessage.content : [];
    if (assistantNode && assistantParts.length > 0) {
      const ackPart = assistantParts.find((part) => part?.type === "text" && String(part?.text || "").trim());
      if (ackPart) {
        updateStreamingAssistantNode(assistantNode, String(ackPart.text || ""), true);
      }
      for (const part of assistantParts) {
        if (part?.type === "file_blob" || part?.type === "file_text" || part?.type === "file_url") {
          const node = createAttachmentNode(part);
          if (node) assistantNode.appendChild(node);
        }
      }
      scrollChatToBottom();
    }

    await refreshConversations();
    setStatus("");
  } catch (e) {
    if (isAbortError(e)) {
      if (assistantNode) {
        updateStreamingAssistantNode(
          assistantNode,
          fileGenerationMode ? "已停止文件生成" : partialText,
          true
        );
      }
      setStatus("已停止");
      return;
    }
    setStatus(`发送失败: ${e.message}`);
    if (state.currentConversationId === conversationId) {
      await loadConversation(conversationId);
    }
  } finally {
    unlockSending(conversationId);
  }
}

async function generateImageFromComposer() {
  const prompt = el.messageInput.value.trim();
  if (!prompt) {
    alert("请输入图片描述");
    return;
  }
  if (!state.currentConversationId) await createConversation();

  const conversationId = state.currentConversationId;
  lockSending(conversationId, "image");
  const run = ensureRunState(conversationId);
  setStatus("");
  const attachmentsForSend = state.attachments.map((item) => ({ ...item }));
  const attachmentsForPreview = [...state.attachments];
  appendUserMessagePreview(`生成图片（${state.imageOptions.n}张）：${prompt}`, attachmentsForPreview);
  const pendingNode = createImagePendingNode();
  el.messageInput.value = "";
  state.attachments = [];
  renderAttachments();

  let requestStarted = false;
  try {
    pendingNode.textContent = `即将生成 ${state.imageOptions.n} 张图片，点击停止可取消`;
    await waitWithAbort(800, run.abortController?.signal);
    pendingNode.textContent = `正在生成 ${state.imageOptions.n} 张图片...`;
    requestStarted = true;

    const imageResp = await api(`/api/conversations/${conversationId}/image`, {
      method: "POST",
      signal: run.abortController?.signal,
      body: JSON.stringify({
        prompt,
        user_id: state.userId,
        size: state.imageOptions.size,
        quality: state.imageOptions.quality,
        style: state.imageOptions.style,
        n: state.imageOptions.n,
        attachments: attachmentsForSend,
      }),
    });
    if (imageResp?.context_info) {
      state.contextInfoByConversation[conversationId] = imageResp.context_info;
      if (state.currentConversationId === conversationId) {
        setDebug(imageResp.context_info);
      }
    }

    await refreshConversations();
    if (state.currentConversationId === conversationId) {
      await loadConversation(conversationId);
    }
    setStatus("");
  } catch (e) {
    if (isAbortError(e)) {
      pendingNode.textContent = requestStarted ? "已停止图片生成" : "已取消（未发起生成）";
      return;
    }
    pendingNode.textContent = `生成失败: ${e.message}`;
  } finally {
    unlockSending(conversationId);
  }
}

async function submitComposer(options = {}) {
  const allowStopWhenSending = options.allowStopWhenSending !== false;
  const run = currentRunState();
  if (run.sending) {
    if (allowStopWhenSending) {
      stopCurrentRequest();
    }
    return;
  }
  if (state.mode === "image") {
    await generateImageFromComposer();
  } else {
    await sendChatMessage();
  }
}

el.newChatBtn.onclick = createConversation;
el.memoryBtn.onclick = async () => {
  openMemoryDrawer();
  await refreshMemories();
};
el.closeMemoryBtn.onclick = closeMemoryDrawer;
el.memoryDrawerBackdrop.onclick = closeMemoryDrawer;
el.saveMemoryBtn.onclick = saveMemory;
el.renameBtn.onclick = () => {
  const conv = currentConversation();
  if (conv) openRenameModal(conv.id);
};
el.deleteBtn.onclick = () => {
  const conv = currentConversation();
  if (conv) deleteConversation(conv.id);
};
el.saveRenameBtn.onclick = async () => {
  if (!state.renameTargetId) return;
  const title = el.renameInput.value.trim();
  if (!title) return;
  await renameConversation(state.renameTargetId, title);
  closeRenameModal();
};
el.cancelRenameBtn.onclick = closeRenameModal;
el.renameModal.onclick = (e) => {
  if (e.target === el.renameModal) closeRenameModal();
};
el.closeImagePreviewBtn.onclick = closeImagePreview;
el.saveImageBtn.onclick = saveCurrentPreviewImage;
el.copyImageBtn.onclick = copyCurrentPreviewImage;
el.imagePreview.onclick = (e) => {
  if (e.target === el.imagePreview && !state.imagePreviewDragging) closeImagePreview();
};
el.imagePreviewImg.addEventListener("wheel", (e) => {
  if (el.imagePreview.classList.contains("hidden")) return;
  e.preventDefault();
  zoomImagePreviewByWheel(e.deltaY);
}, { passive: false });
el.imagePreviewImg.ondblclick = () => applyImagePreviewScale(1);
el.imagePreviewImg.addEventListener("mousedown", (e) => {
  if (el.imagePreview.classList.contains("hidden")) return;
  if (e.button !== 0) return;
  e.preventDefault();
  startImagePreviewDrag(e.clientX, e.clientY);
});
document.addEventListener("mousemove", (e) => {
  if (!state.imagePreviewDragging) return;
  moveImagePreviewDrag(e.clientX, e.clientY);
});
document.addEventListener("mouseup", () => {
  stopImagePreviewDrag();
});
el.sendBtn.onclick = () => submitComposer({ allowStopWhenSending: true });
el.sidebarToggleBtn.onclick = () => {
  state.sidebarCollapsed = !state.sidebarCollapsed;
  syncSidebarUI();
};
el.fileBtn.onclick = () => {
  el.fileInput.accept = "image/*,audio/*,.pdf,.doc,.docx,.ppt,.pptx,.txt,.md,.markdown,.html,.htm,.csv,.xlsx,.json,text/plain,text/markdown,text/html,text/csv,application/json,application/pdf,application/msword,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.ms-powerpoint,application/vnd.openxmlformats-officedocument.presentationml.presentation,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
  el.fileInput.click();
};
el.chatModeBtn.onclick = () => {
  setMode("chat");
  saveComposerStateForConversation(state.currentConversationId);
};
el.imageModeBtn.onclick = () => {
  setMode("image");
  saveComposerStateForConversation(state.currentConversationId);
};
el.chatModelSelect.onchange = () => {
  state.chatModel = String(el.chatModelSelect.value || "gpt-5.4");
  saveComposerStateForConversation(state.currentConversationId);
};
el.imageCountSelect.onchange = () => {
  const n = Number(el.imageCountSelect.value);
  state.imageOptions.n = Number.isFinite(n) ? Math.max(1, Math.min(4, n)) : 1;
  saveComposerStateForConversation(state.currentConversationId);
};
el.imageSizeSelect.onchange = () => {
  const allowed = new Set([
    "auto",
    "1024x1024",
    "1024x1536",
    "1536x1024",
    "1024x1792",
    "1792x1024",
    "1365x1024",
    "1024x1365",
    "1280x1024",
    "1024x1280",
    "1536x768",
    "768x1536",
    "1536x658",
    "658x1536",
  ]);
  const val = String(el.imageSizeSelect.value || "1024x1024");
  state.imageOptions.size = allowed.has(val) ? val : "1024x1024";
  saveComposerStateForConversation(state.currentConversationId);
};
el.messageInput.addEventListener("input", () => {
  saveComposerStateForConversation(state.currentConversationId);
});
el.messageInput.addEventListener("compositionstart", () => {
  state.messageInputComposing = true;
});
el.messageInput.addEventListener("compositionend", () => {
  state.messageInputComposing = false;
});
el.messageInput.addEventListener("keydown", async (e) => {
  if (state.messageInputComposing || e.isComposing) return;
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    await submitComposer({ allowStopWhenSending: false });
  }
});
el.messageInput.addEventListener("paste", async (e) => {
  const clipboard = e.clipboardData;
  if (!clipboard) return;

  const files = [];
  const items = Array.from(clipboard.items || []);
  for (const item of items) {
    if (!item || item.kind !== "file") continue;
    if (!item.type || !item.type.startsWith("image/")) continue;
    const f = item.getAsFile();
    if (f) files.push(f);
  }
  if (!files.length && clipboard.files && clipboard.files.length) {
    for (const f of Array.from(clipboard.files)) {
      if (f && f.type && f.type.startsWith("image/")) files.push(f);
    }
  }
  if (!files.length) return;

  e.preventDefault();

  for (const f of files) {
    const at = await fileToAttachment(f);
    if (at) state.attachments.push(at);
  }
  renderAttachments();
  saveComposerStateForConversation(state.currentConversationId);
  setStatus(`已粘贴 ${files.length} 张图片`);
});

el.fileInput.addEventListener("change", async (e) => {
  const files = Array.from(e.target.files || []);
  for (const f of files) {
    const at = await fileToAttachment(f);
    if (at) state.attachments.push(at);
  }
  renderAttachments();
  saveComposerStateForConversation(state.currentConversationId);
  el.fileInput.value = "";
});

el.chat.addEventListener("scroll", () => {
  state.autoScrollLockedToBottom = isNearChatBottom();
  updateJumpBottomVisibility();
  renderQuestionNav();
});
el.jumpBottomBtn.onclick = () => {
  state.autoScrollLockedToBottom = true;
  scrollChatToBottom(true);
  updateJumpBottomVisibility();
};
el.questionNav.addEventListener("mouseenter", () => {
  if (el.questionNav.classList.contains("hidden")) return;
  state.activeQuestionNav = true;
  el.questionNavPanel.classList.remove("hidden");
});
el.questionNav.addEventListener("mouseleave", () => {
  state.activeQuestionNav = false;
  el.questionNavPanel.classList.add("hidden");
});
el.chat.addEventListener("mousemove", (e) => {
  const nearRight = (el.chat.clientWidth - e.offsetX) < 90;
  if (nearRight && !isNearChatBottom(120)) {
    renderQuestionNav();
  }
});
el.chat.addEventListener("wheel", (e) => {
  const rect = el.chat.getBoundingClientRect();
  const x = e.clientX - rect.left;
  const nearRight = (rect.width - x) < 90;
  if (nearRight && !isNearChatBottom(120)) {
    renderQuestionNav();
  }
});

document.addEventListener("click", () => {
  if (state.menuOpenId !== null) {
    state.menuOpenId = null;
    renderConversations();
  }
});
window.addEventListener("beforeunload", (e) => {
  if (currentRunState().sending) {
    e.preventDefault();
    e.returnValue = "";
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !el.imagePreview.classList.contains("hidden")) {
    closeImagePreview();
  }
});

(async function init() {
  const ready = await waitBackendReady();
  if (!ready) {
    setStatus("后端启动中，请稍后重试。");
    return;
  }
  await loadChatModelOptions();
  syncModeUI();
  syncSidebarUI();
  await refreshConversations();
  await refreshMemories();
  if (state.conversations.length === 0) {
    await createConversation();
  } else {
    await loadConversation(state.conversations[0].id);
  }
  setDebug(state.contextInfoByConversation[state.currentConversationId] || null);
})();
