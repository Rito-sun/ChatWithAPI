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
    size: "1024x1024",
    quality: "standard",
    style: "vivid",
    n: 1,
  },
};

const el = {
  convList: document.getElementById("convList"),
  chatInner: document.getElementById("chatInner"),
  chat: document.getElementById("chat"),
  newChatBtn: document.getElementById("newChatBtn"),
  memoryBtn: document.getElementById("memoryBtn"),
  renameBtn: document.getElementById("renameBtn"),
  deleteBtn: document.getElementById("deleteBtn"),
  sendBtn: document.getElementById("sendBtn"),
  fileBtn: document.getElementById("fileBtn"),
  chatModeBtn: document.getElementById("chatModeBtn"),
  imageModeBtn: document.getElementById("imageModeBtn"),
  imageCountWrap: document.getElementById("imageCountWrap"),
  imageCountSelect: document.getElementById("imageCountSelect"),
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
};

function setStatus(text) {
  el.status.textContent = text || "";
}

function setDebug(info) {
  if (!info) {
    el.debugBar.classList.add("hidden");
    el.debugBar.textContent = "";
    return;
  }
  el.debugBar.classList.remove("hidden");
  el.debugBar.textContent = `token: ${info.estimated_prompt_tokens}/${info.prompt_budget_tokens} · 阈值: ${info.trigger_tokens} · 最近保留: ${info.used_recent_messages} 轮 · 总历史: ${info.total_history_messages} · 摘要触发: ${info.summary_triggered ? "是" : "否"} · 摘要更新: ${info.summary_updated ? "是" : "否"}`;
}

function roleToClass(role) {
  return role === "user" ? "user" : "assistant";
}

function syncModeUI() {
  const imageMode = state.mode === "image";
  el.chatModeBtn.classList.toggle("active", !imageMode);
  el.imageModeBtn.classList.toggle("active", imageMode);
  el.imageCountWrap.classList.toggle("hidden", !imageMode);
  el.composerHint.textContent = imageMode
    ? "生图模式：使用输入文本和可选参考图生成图片"
    : "聊天模式：回答会直接在聊天区流式输出";
  syncSendButtonUI();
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

function syncHeader() {
  const conv = currentConversation();
  el.conversationTitle.textContent = conv?.title || "未命名对话";
  el.conversationSubTitle.textContent = conv ? `最近更新于 ${conv.updated_at || "-"}` : "多模态聊天";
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
    const isImageMessage = content.some((c) => c.type === "image");
    if (isImageMessage) return createImageMessageNode(content);
    return createStructuredMessageNode(role, content);
  }
  return createTextMessageNode(role, normalizeContent(content));
}

function renderMessages(messages) {
  el.chatInner.innerHTML = "";
  for (const m of messages) {
    const node = createMessageNode(m.role, m.content);
    el.chatInner.appendChild(node);
  }
  el.chat.scrollTop = el.chat.scrollHeight;
}

function formatTime(value) {
  if (!value) return "";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString("zh-CN", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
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

    const title = document.createElement("div");
    title.className = "conv-title";
    title.textContent = c.title || "未命名对话";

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

      const renameBtn = document.createElement("button");
      renameBtn.textContent = "重命名";
      renameBtn.onclick = (e) => {
        e.stopPropagation();
        openRenameModal(c.id);
      };

      const deleteBtn = document.createElement("button");
      deleteBtn.className = "danger";
      deleteBtn.textContent = "删除";
      deleteBtn.onclick = (e) => {
        e.stopPropagation();
        deleteConversation(c.id);
      };

      menu.appendChild(renameBtn);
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
  if (state.currentConversationId && !state.conversations.some((c) => c.id === state.currentConversationId)) {
    state.currentConversationId = state.conversations[0]?.id || null;
  }
  renderConversations();
  syncHeader();
}

async function createConversation() {
  const data = await api("/api/conversations", {
    method: "POST",
    body: JSON.stringify({ title: "未命名对话" }),
  });
  state.currentConversationId = data.id;
  state.menuOpenId = null;
  await refreshConversations();
  await loadConversation(data.id);
}

async function loadConversation(id) {
  const data = await api(`/api/conversations/${id}`);
  state.currentConversationId = id;
  state.menuOpenId = null;
  renderConversations();
  syncHeader();
  renderMessages(data.messages || []);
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

async function deleteConversation(id) {
  if (!confirm("确定删除这个对话吗？")) return;
  await api(`/api/conversations/${id}`, { method: "DELETE" });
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
  const isCsv = lowerName.endsWith(".csv") || file.type === "text/csv";
  const isJson = lowerName.endsWith(".json") || file.type === "application/json";
  const isXlsx = lowerName.endsWith(".xlsx")
    || file.type === "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
  const isPdf = lowerName.endsWith(".pdf") || file.type === "application/pdf";
  const isDoc = lowerName.endsWith(".doc") || file.type === "application/msword";
  const isDocx = lowerName.endsWith(".docx")
    || file.type === "application/vnd.openxmlformats-officedocument.wordprocessingml.document";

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

  if (isTxt || isMarkdown || isCsv || isJson) {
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
        isMarkdown ? "text/markdown" : (isCsv ? "text/csv" : (isJson ? "application/json" : "text/plain"))
      ),
    };
  }

  if (isPdf || isDoc || isDocx || isXlsx) {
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
  el.chatInner.appendChild(node);
  el.chat.scrollTop = el.chat.scrollHeight;
}

function createStreamingAssistantNode() {
  const node = createTextMessageNode("assistant", "正在思考...", { withAssistantControls: false });
  node.dataset.streaming = "1";
  el.chatInner.appendChild(node);
  el.chat.scrollTop = el.chat.scrollHeight;
  return node;
}

function createImagePendingNode() {
  const node = document.createElement("div");
  node.className = "msg assistant image-pending";
  node.textContent = `正在生成 ${state.imageOptions.n} 张图片...`;
  el.chatInner.appendChild(node);
  el.chat.scrollTop = el.chat.scrollHeight;
  return node;
}

function updateStreamingAssistantNode(node, text, done = false) {
  node.innerHTML = renderMarkdown(text);
  if (done) {
    addAssistantCopyButton(node, text);
    addCodeCopyButtons(node);
    node.dataset.streaming = "0";
  }
  el.chat.scrollTop = el.chat.scrollHeight;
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

async function streamChatReply(conversationId, payload, assistantNode, signal, onDelta) {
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
        updateStreamingAssistantNode(assistantNode, fullText, false);
        if (onDelta) onDelta(fullText);
      } catch (_) {
        // ignore bad chunks
      }
    }
  }

  updateStreamingAssistantNode(assistantNode, fullText, true);
  return fullText;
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
  if (state.sending) {
    el.sendBtn.textContent = "■";
    el.sendBtn.title = "停止";
    el.sendBtn.classList.add("is-stop");
    return;
  }
  el.sendBtn.textContent = "↑";
  el.sendBtn.title = state.mode === "image" ? "生成图片" : "发送消息";
  el.sendBtn.classList.remove("is-stop");
}

function lockSending(kind) {
  state.sending = true;
  state.sendingKind = kind;
  state.abortController = new AbortController();
  syncSendButtonUI();
}

function unlockSending() {
  state.sending = false;
  state.sendingKind = null;
  state.abortController = null;
  syncSendButtonUI();
}

function stopCurrentRequest() {
  if (!state.sending || !state.abortController) return;
  state.abortController.abort();
}

async function sendChatMessage() {
  const text = el.messageInput.value.trim();
  if (!text && state.attachments.length === 0) return;
  if (!state.currentConversationId) await createConversation();

  lockSending("chat");
  setStatus("");
  setDebug(null);

  const conversationId = state.currentConversationId;
  const attachmentsForSend = state.attachments.map((item) => ({ ...item }));
  const attachmentsForPreview = [...state.attachments];
  let assistantNode = null;
  let partialText = "";
  try {
    appendUserMessagePreview(text, attachmentsForPreview);
    assistantNode = createStreamingAssistantNode();
    el.messageInput.value = "";
    state.attachments = [];
    renderAttachments();

    await streamChatReply(conversationId, {
      content: text,
      attachments: attachmentsForSend,
      user_id: state.userId,
    }, assistantNode, state.abortController?.signal, (textNow) => {
      partialText = textNow;
    });

    await refreshConversations();
    setStatus("");
  } catch (e) {
    if (isAbortError(e)) {
      if (assistantNode) {
        updateStreamingAssistantNode(assistantNode, partialText, true);
      }
      setStatus("已停止");
      return;
    }
    setStatus(`发送失败: ${e.message}`);
    await loadConversation(conversationId);
  } finally {
    unlockSending();
  }
}

async function generateImageFromComposer() {
  const prompt = el.messageInput.value.trim();
  if (!prompt) {
    alert("请输入图片描述");
    return;
  }
  if (!state.currentConversationId) await createConversation();

  lockSending("image");
  setStatus("");
  setDebug(null);
  const conversationId = state.currentConversationId;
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
    await waitWithAbort(800, state.abortController?.signal);
    pendingNode.textContent = `正在生成 ${state.imageOptions.n} 张图片...`;
    requestStarted = true;

    await api(`/api/conversations/${conversationId}/image`, {
      method: "POST",
      signal: state.abortController?.signal,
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

    await refreshConversations();
    await loadConversation(conversationId);
    setStatus("");
  } catch (e) {
    if (isAbortError(e)) {
      pendingNode.textContent = requestStarted ? "已停止图片生成" : "已取消（未发起生成）";
      return;
    }
    pendingNode.textContent = `生成失败: ${e.message}`;
  } finally {
    unlockSending();
  }
}

async function submitComposer(options = {}) {
  const allowStopWhenSending = options.allowStopWhenSending !== false;
  if (state.sending) {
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
el.fileBtn.onclick = () => {
  el.fileInput.accept = "image/*,audio/*,.pdf,.doc,.docx,.txt,.md,.markdown,.csv,.xlsx,.json,text/plain,text/markdown,text/csv,application/json,application/pdf,application/msword,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
  el.fileInput.click();
};
el.chatModeBtn.onclick = () => setMode("chat");
el.imageModeBtn.onclick = () => setMode("image");
el.imageCountSelect.onchange = () => {
  const n = Number(el.imageCountSelect.value);
  state.imageOptions.n = Number.isFinite(n) ? Math.max(1, Math.min(4, n)) : 1;
};
el.messageInput.addEventListener("keydown", async (e) => {
  if (e.isComposing || e.keyCode === 229) return;
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    await submitComposer({ allowStopWhenSending: false });
  }
});

el.fileInput.addEventListener("change", async (e) => {
  const files = Array.from(e.target.files || []);
  for (const f of files) {
    const at = await fileToAttachment(f);
    if (at) state.attachments.push(at);
  }
  renderAttachments();
  el.fileInput.value = "";
});

document.addEventListener("click", () => {
  if (state.menuOpenId !== null) {
    state.menuOpenId = null;
    renderConversations();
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
  syncModeUI();
  await refreshConversations();
  await refreshMemories();
  if (state.conversations.length === 0) {
    await createConversation();
  } else {
    await loadConversation(state.conversations[0].id);
  }
})();
