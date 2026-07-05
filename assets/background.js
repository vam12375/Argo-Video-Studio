const $ = (selector) => document.querySelector(selector);
const state = {
  images: [],
  selectedIndex: -1,
  imageDataUrl: "",
  imageName: "",
  imageUrl: "",
  imagePath: "",
  ratio: "9:16",
  galleryItems: [],
  selectedMediaPaths: new Set(),
  galleryFilter: "all",
  galleryActivePath: "",
};
const SETTINGS_KEY = "daoVideoStudioSettings";
const TRANSFER_BACKGROUND_KEY = "daoVideoBackground";

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("is-visible");
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => toast.classList.remove("is-visible"), 1600);
}

function setStatus(label, text) {
  $("#statusLabel").textContent = label;
  $("#statusText").textContent = text;
}

function setGalleryStatus(text) {
  $("#galleryStatus").textContent = text;
}

function mediaTransferImage(item) {
  if (!item || item.kind !== "image") return null;
  return {
    dataUrl: item.url || "",
    url: item.url || "",
    path: item.path || "",
    name: item.name || "dao-background.png",
  };
}

function filteredGalleryItems() {
  if (state.galleryFilter === "all") return state.galleryItems;
  return state.galleryItems.filter((item) => item.kind === state.galleryFilter);
}

function selectedMediaItems() {
  return state.galleryItems.filter((item) => state.selectedMediaPaths.has(item.path));
}

function selectedGalleryImage() {
  const active = state.galleryItems.find((item) => item.path === state.galleryActivePath && item.kind === "image");
  if (active) return mediaTransferImage(active);
  const selected = selectedMediaItems().find((item) => item.kind === "image");
  return mediaTransferImage(selected);
}

function updateGalleryActions() {
  const selectedCount = state.selectedMediaPaths.size;
  $("#gallerySelectedText").textContent = selectedCount ? `已选择 ${selectedCount} 项` : "未选择";
  $("#downloadSelectedMedia").disabled = selectedCount === 0;
  $("#deleteSelectedMedia").disabled = selectedCount === 0;
}

function readSettings() {
  return window.ArgoCommon.readStorage(SETTINGS_KEY, {});
}

function saveSettingsPatch(patch) {
  try {
    window.ArgoCommon.writeStorage(SETTINGS_KEY, { ...readSettings(), ...patch });
  } catch {
    setStatus("Storage", "浏览器存储空间不足，API Key 未保存");
  }
}

function ratioPair(value) {
  if (value === "custom") {
    return [
      Math.max(1, Number($("#customRatioW").value) || 9),
      Math.max(1, Number($("#customRatioH").value) || 16),
    ];
  }
  const [w, h] = String(value || "9:16").split(":").map((item) => Math.max(1, Number(item) || 1));
  return [w || 9, h || 16];
}

function sizeForRatio(value) {
  const [w, h] = ratioPair(value);
  const minPixels = 3686400;
  const scale = Math.sqrt(minPixels / (w * h));
  const width = Math.ceil((w * scale) / 8) * 8;
  const height = Math.ceil((h * scale) / 8) * 8;
  return `${width}x${height}`;
}

function updateRatio(ratio) {
  state.ratio = ratio;
  document.querySelectorAll("[data-ratio]").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.ratio === ratio);
  });
  $("#customRatioRow").classList.toggle("is-hidden", ratio !== "custom");
  $("#ratioSize").textContent = sizeForRatio(ratio);
}

function setPreview(dataUrl, name, meta = {}) {
  state.imageDataUrl = dataUrl;
  state.imageName = name || "dao-background.png";
  state.imageUrl = meta.url || "";
  state.imagePath = meta.path || "";
  $("#previewImage").src = dataUrl;
  $("#previewEmpty").classList.add("is-hidden");
  $("#downloadImage").href = state.imageUrl || dataUrl;
  $("#downloadImage").download = state.imageName;
  $("#downloadImage").classList.remove("is-hidden");
}

function selectedImage() {
  return state.images[state.selectedIndex] || null;
}

function renderCandidates() {
  const grid = $("#candidateGrid");
  grid.innerHTML = "";
  state.images.forEach((image, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `candidate-card${index === state.selectedIndex ? " is-active" : ""}`;
    button.setAttribute("aria-label", `选择第 ${index + 1} 张背景图`);
    button.innerHTML = `
      <img src="${image.dataUrl}" alt="背景候选 ${index + 1}" />
      <span class="candidate-index">${index + 1}</span>
    `;
    button.addEventListener("click", () => selectCandidate(index));
    grid.appendChild(button);
  });
  window.lucide?.createIcons({ attrs: { width: 18, height: 18, "stroke-width": 1.8 } });
}

function renderGallery() {
  const grid = $("#galleryGrid");
  const items = filteredGalleryItems();
  grid.innerHTML = "";
  document.querySelectorAll("[data-gallery-filter]").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.galleryFilter === state.galleryFilter);
  });
  if (!items.length) {
    const empty = document.createElement("div");
    empty.className = "gallery-empty";
    empty.textContent = "还没有生成媒体。生成背景或视频后会出现在这里。";
    grid.appendChild(empty);
    updateGalleryActions();
    window.lucide?.createIcons({ attrs: { width: 18, height: 18, "stroke-width": 1.8 } });
    return;
  }

  items.forEach((item) => {
    const card = document.createElement("article");
    card.className = `media-card${state.selectedMediaPaths.has(item.path) ? " is-selected" : ""}`;

    const checkbox = document.createElement("input");
    checkbox.className = "media-check";
    checkbox.type = "checkbox";
    checkbox.checked = state.selectedMediaPaths.has(item.path);
    checkbox.setAttribute("aria-label", `选择 ${item.name}`);
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) {
        state.selectedMediaPaths.add(item.path);
      } else {
        state.selectedMediaPaths.delete(item.path);
      }
      renderGallery();
    });

    const thumb = document.createElement("button");
    thumb.className = "media-thumb";
    thumb.type = "button";
    thumb.setAttribute("aria-label", item.kind === "image" ? `预览 ${item.name}` : `打开 ${item.name}`);
    if (item.kind === "image") {
      const image = document.createElement("img");
      image.src = item.url;
      image.alt = item.name;
      thumb.appendChild(image);
      thumb.addEventListener("click", () => {
        state.galleryActivePath = item.path;
        setPreview(item.url, item.name, { url: item.url, path: item.path });
        setStatus("Selected", `已从图库选择 ${item.name}`);
      });
    } else {
      const video = document.createElement("video");
      video.src = item.url;
      video.muted = true;
      video.playsInline = true;
      video.preload = "metadata";
      thumb.appendChild(video);
      thumb.addEventListener("click", () => {
        window.open(item.url, "_blank", "noreferrer");
      });
    }

    const type = document.createElement("span");
    type.className = "media-type";
    type.textContent = item.kind === "image" ? "图片" : "视频";

    const info = document.createElement("div");
    info.className = "media-info";
    const name = document.createElement("div");
    name.className = "media-name";
    name.title = item.name;
    name.textContent = item.name;
    const meta = document.createElement("div");
    meta.className = "media-meta";
    meta.textContent = [item.dimensions, item.sizeLabel, item.modifiedLabel].filter(Boolean).join(" · ");
    info.append(name, meta);

    card.append(checkbox, thumb, type, info);
    grid.appendChild(card);
  });
  updateGalleryActions();
  window.lucide?.createIcons({ attrs: { width: 18, height: 18, "stroke-width": 1.8 } });
}

async function loadGallery(options = {}) {
  if (!options.silent) setGalleryStatus("正在读取本地生成文件");
  try {
    const result = await window.ArgoCommon.listMedia("all");
    state.galleryItems = Array.isArray(result.items) ? result.items : [];
    const available = new Set(state.galleryItems.map((item) => item.path));
    state.selectedMediaPaths.forEach((path) => {
      if (!available.has(path)) state.selectedMediaPaths.delete(path);
    });
    if (state.galleryActivePath && !available.has(state.galleryActivePath)) {
      state.galleryActivePath = "";
    }
    renderGallery();
    setGalleryStatus(`${state.galleryItems.length} 个本地生成文件`);
  } catch (error) {
    setGalleryStatus(error.message || "图库读取失败");
    renderGallery();
  }
}

function setGalleryFilter(filter) {
  state.galleryFilter = filter;
  loadGallery();
}

function toggleVisibleMediaSelection() {
  const items = filteredGalleryItems();
  if (!items.length) return;
  const allSelected = items.every((item) => state.selectedMediaPaths.has(item.path));
  items.forEach((item) => {
    if (allSelected) {
      state.selectedMediaPaths.delete(item.path);
    } else {
      state.selectedMediaPaths.add(item.path);
    }
  });
  renderGallery();
}

async function downloadSelectedMedia() {
  const items = selectedMediaItems();
  if (!items.length) {
    showToast("请先选择媒体");
    return;
  }
  try {
    await window.ArgoCommon.downloadMedia(items.map((item) => item.path));
    showToast(`已打包 ${items.length} 个文件`);
  } catch (error) {
    showToast(error.message || "下载失败");
  }
}

async function deleteSelectedMedia() {
  const items = selectedMediaItems();
  if (!items.length) {
    showToast("请先选择媒体");
    return;
  }
  if (!window.confirm(`删除选中的 ${items.length} 个本地生成文件？`)) {
    return;
  }
  try {
    const result = await window.ArgoCommon.deleteMedia(items.map((item) => item.path));
    state.selectedMediaPaths.clear();
    state.galleryItems = Array.isArray(result.items) ? result.items : [];
    renderGallery();
    setGalleryStatus(`${state.galleryItems.length} 个本地生成文件`);
    showToast(`已删除 ${result.deleted?.length || items.length} 个文件`);
  } catch (error) {
    showToast(error.message || "删除失败");
    loadGallery({ silent: true });
  }
}

function selectCandidate(index) {
  const image = state.images[index];
  if (!image) return;
  state.selectedIndex = index;
  setPreview(image.dataUrl, image.name, { url: image.url, path: image.path });
  setStatus("Selected", `已选择第 ${index + 1} 张背景图`);
  renderCandidates();
}

function appendCandidate(image) {
  state.images.push(image);
  if (state.selectedIndex === -1) {
    selectCandidate(state.images.length - 1);
    return;
  }
  renderCandidates();
}

function clearCandidates() {
  state.images = [];
  state.selectedIndex = -1;
  state.imageDataUrl = "";
  state.imageName = "";
  state.imageUrl = "";
  state.imagePath = "";
  $("#previewImage").removeAttribute("src");
  $("#previewEmpty").classList.remove("is-hidden");
  $("#downloadImage").classList.add("is-hidden");
  renderCandidates();
  setStatus("Ready", "等待调用火山引擎");
}

async function requestBackground(index, batchId, prompt, apiKey, size) {
  const result = await window.ArgoCommon.postJson("/generate-background", {
    id: `background_page_${batchId}_${index + 1}`,
    prompt,
    arkApiKey: apiKey,
    size,
  });
  return {
    dataUrl: result.imageDataUrl,
    url: result.outputUrl || "",
    path: result.output || "",
    name: `volcengine-background-${String(index + 1).padStart(2, "0")}.png`,
    size: result.size || size,
  };
}

async function generateBackground() {
  const prompt = $("#promptInput").value.trim();
  if (!prompt) {
    showToast("请填写背景提示词");
    $("#promptInput").focus();
    return;
  }

  const count = Math.max(1, Math.min(4, Number($("#imageCount").value) || 1));
  const apiKey = $("#arkApiKey").value;
  const size = sizeForRatio(state.ratio);
  const batchId = Date.now();
  let completed = 0;
  $("#generateButton").disabled = true;
  clearCandidates();
  setStatus("Generating", `正在并行调用火山引擎生成 ${count} 张`);
  try {
    const tasks = Array.from({ length: count }, (_, index) =>
      requestBackground(index, batchId, prompt, apiKey, size).then((image) => {
        completed += 1;
        appendCandidate(image);
        $("#sizeHint").textContent = `实际 ${image.size}`;
        setStatus("Generating", `已完成 ${completed} / ${count} 张`);
        return image;
      })
    );
    const results = await Promise.allSettled(tasks);
    const failed = results.filter((result) => result.status === "rejected");
    if (failed.length === count) {
      throw new Error(failed[0]?.reason?.message || "生成失败");
    }
    if (failed.length) {
      setStatus("Partial", `已生成 ${count - failed.length} / ${count} 张，当前选择第 ${state.selectedIndex + 1} 张`);
      showToast(`已生成 ${count - failed.length} 张，${failed.length} 张失败`);
      loadGallery({ silent: true });
      return;
    }
    setStatus("Done", `已生成 ${count} 张，当前选择第 ${state.selectedIndex + 1} 张`);
    showToast(`已生成 ${count} 张背景`);
    loadGallery({ silent: true });
  } catch (error) {
    setStatus("Failed", error.message || "生成失败");
    showToast("生成失败");
  } finally {
    $("#generateButton").disabled = false;
  }
}

function writeTransferPayload(payload) {
  try {
    window.ArgoCommon.writeStorage(TRANSFER_BACKGROUND_KEY, payload);
    return true;
  } catch {
    if (payload.dataUrl && (payload.url || payload.path)) {
      try {
        window.ArgoCommon.writeStorage(TRANSFER_BACKGROUND_KEY, { ...payload, dataUrl: "" });
        return true;
      } catch {
        return false;
      }
    }
    return false;
  }
}

function studioTransferUrl(image) {
  const params = new URLSearchParams();
  params.set("background", "1");
  params.set("backgroundProvider", "api");
  params.set("backgroundName", image.name || "dao-background.png");
  if (image.url) params.set("backgroundUrl", image.url);
  if (image.path) params.set("backgroundPath", image.path);
  return `index.html?${params.toString()}`;
}

function useInVideo() {
  const image = selectedImage() || selectedGalleryImage();
  if (!image) {
    showToast("还没有可用背景图");
    return;
  }
  if (image.url || image.path) {
    showToast("已发送到创作台");
    window.setTimeout(() => {
      window.location.href = studioTransferUrl(image);
    }, 180);
    return;
  }
  const payload = {
    dataUrl: image.path || image.url ? "" : image.dataUrl,
    url: image.url || "",
    path: image.path || "",
    name: image.name || "dao-background.png",
    provider: "api",
  };
  if (!writeTransferPayload(payload)) {
    showToast("浏览器存储空间不足，无法发送到创作台");
    setStatus("Storage", "无法写入背景传递数据");
    return;
  }
  showToast("已发送到创作台");
  window.setTimeout(() => {
    window.location.href = "index.html";
  }, 260);
}

document.querySelectorAll("[data-ratio]").forEach((button) => {
  button.addEventListener("click", () => updateRatio(button.dataset.ratio));
});
$("#customRatioW").addEventListener("input", () => updateRatio("custom"));
$("#customRatioH").addEventListener("input", () => updateRatio("custom"));

$("#clearCandidates").addEventListener("click", clearCandidates);
$("#refreshGallery").addEventListener("click", () => loadGallery());
$("#selectVisibleMedia").addEventListener("click", toggleVisibleMediaSelection);
$("#downloadSelectedMedia").addEventListener("click", downloadSelectedMedia);
$("#deleteSelectedMedia").addEventListener("click", deleteSelectedMedia);
document.querySelectorAll("[data-gallery-filter]").forEach((button) => {
  button.addEventListener("click", () => setGalleryFilter(button.dataset.galleryFilter || "all"));
});

$("#generateButton").addEventListener("click", generateBackground);
$("#useInVideo").addEventListener("click", useInVideo);
$("#arkApiKey").value = readSettings().arkApiKey || "";
$("#arkApiKey").addEventListener("input", (event) => {
  saveSettingsPatch({ arkApiKey: event.target.value });
});
$("#copyDataUrl").addEventListener("click", async () => {
  if (!state.imageDataUrl) {
    showToast("还没有可复制的图片");
    return;
  }
  try {
    await navigator.clipboard.writeText(state.imageDataUrl);
    showToast("Data URL 已复制");
  } catch {
    showToast("复制失败");
  }
});

updateRatio("9:16");
setStatus("Ready", "等待调用火山引擎");
loadGallery();
window.lucide?.createIcons({ attrs: { width: 18, height: 18, "stroke-width": 1.8 } });
