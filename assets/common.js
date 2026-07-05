(function () {
  const JSON_HEADERS = { "Content-Type": "application/json" };

  async function requestJson(url, options = {}) {
    const response = await fetch(url, options);
    const result = await response.json().catch(() => ({}));
    if (!response.ok || result.ok === false) {
      const details = result.errors || [result.error || `HTTP ${response.status}`];
      throw new Error(Array.isArray(details) ? details.join("；") : String(details));
    }
    return result;
  }

  function getJson(url, options = {}) {
    return requestJson(url, { cache: "no-store", ...options });
  }

  function postJson(url, payload = {}, options = {}) {
    return requestJson(url, {
      method: "POST",
      headers: { ...JSON_HEADERS, ...(options.headers || {}) },
      body: JSON.stringify(payload),
      ...options,
    });
  }

  function readStorage(key, fallback = null) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }

  function writeStorage(key, value) {
    localStorage.setItem(key, JSON.stringify(value));
  }

  function removeStorage(key) {
    localStorage.removeItem(key);
  }

  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  async function downloadMedia(paths, filename = `argo-media-${Date.now()}.zip`) {
    const response = await fetch("/media-library/download", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ paths }),
    });
    if (!response.ok) {
      const result = await response.json().catch(() => ({}));
      throw new Error(result.error || `HTTP ${response.status}`);
    }
    downloadBlob(await response.blob(), filename);
  }

  function listMedia(kind = "all") {
    return getJson(`/media-library?kind=${encodeURIComponent(kind)}`);
  }

  function deleteMedia(paths, extra = {}) {
    return postJson("/media-library/delete", { paths, ...extra });
  }

  function pathToLocalUrl(path) {
    const normalized = String(path || "").replace(/\\/g, "/");
    for (const marker of ["/.runtime/", "/output/", "/cache/", "/assets/"]) {
      const index = normalized.lastIndexOf(marker);
      if (index !== -1) return normalized.slice(index);
    }
    return "";
  }

  window.ArgoCommon = {
    deleteMedia,
    downloadBlob,
    downloadMedia,
    getJson,
    listMedia,
    pathToLocalUrl,
    postJson,
    readStorage,
    removeStorage,
    requestJson,
    writeStorage,
  };
})();
