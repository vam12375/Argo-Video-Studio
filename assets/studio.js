const STORAGE_KEY = "daoVideoStudioSettings";
const TRANSFER_BACKGROUND_KEY = "daoVideoBackground";
const JOB_HISTORY_KEY = "daoVideoStudioJobs";
const RATIO_OPTIONS = [
  { label: "1:1", value: "1:1" },
  { label: "3:2", value: "3:2" },
  { label: "2:3", value: "2:3" },
  { label: "16:9", value: "16:9" },
  { label: "9:16", value: "9:16" },
  { label: "4:3", value: "4:3" },
  { label: "3:4", value: "3:4" },
  { label: "21:9", value: "21:9" },
  { label: "自定义比例", value: "custom" },
];
const FONT_OPTIONS = [
  { key: "songti", label: "宋体雅致", path: "C:/Windows/Fonts/STSONG.TTF", family: '"Songti SC", STSong, SimSun, serif' },
  { key: "yahei", label: "雅黑清晰", path: "C:/Windows/Fonts/msyh.ttc", family: '"Microsoft YaHei", "Segoe UI", sans-serif' },
  { key: "heiti", label: "黑体醒目", path: "C:/Windows/Fonts/simhei.ttf", family: 'SimHei, "Microsoft YaHei", sans-serif' },
  { key: "serif", label: "经典衬线", path: "C:/Windows/Fonts/simsun.ttc", family: 'Georgia, SimSun, serif' },
];

function studioApp() {
  const incomingBackground = (() => {
    const params = new URLSearchParams(window.location.search);
    if (!params.get("background")) return null;
    const payload = {
      dataUrl: "",
      url: params.get("backgroundUrl") || "",
      path: params.get("backgroundPath") || "",
      name: params.get("backgroundName") || "dao-background.png",
      provider: params.get("backgroundProvider") || "api",
    };
    return payload.url || payload.path ? payload : null;
  })();
  return {
    ready: false,
    incomingBackground,
    sidePanel: "project",
    textMode: "timeline",
    provider: "volcengine",
    backgroundSource: "api",
    defaultText: "你给我带来的欢乐\n让我未来的一切际遇\n都相形见绌",
    defaultPrompt: "黑白电影感，拥抱，夜晚，微弱火光，情绪短视频背景",
    defaultTopTitle: "我与我的无声对谈",
    defaultTopSubtitle: "Dao bookstore",
    defaultBrandName: "Argo",
    defaultBrandSubtitle: "Island Bookstore",
    defaultWatermarkText: "美和爱 DAOBOOKSTORE",
    singleText: "你给我带来的欢乐\n让我未来的一切际遇\n都相形见绌",
    bulkText: "你给我带来的欢乐，让我未来的一切际遇都相形见绌。",
    prompt: "黑白电影感，拥抱，夜晚，微弱火光，情绪短视频背景",
    singleDuration: 6,
    topTitle: "我与我的无声对谈",
    topSubtitle: "Dao bookstore",
    brandName: "Argo",
    brandSubtitle: "Island Bookstore",
    watermarkText: "美和爱 DAOBOOKSTORE",
    outputId: "direct_test",
    arkApiKey: "",
    imageSize: "1440x2560",
    backgroundRatio: "9:16",
    customRatioW: 9,
    customRatioH: 16,
    mainFontKey: "songti",
    mainTextColor: "#F5F4EF",
    mainTextSize: 44,
    mainTextAlign: "center",
    mainTextX: 50,
    mainTextY: 44.5,
    textTransition: "fade",
    backgroundEffect: "zoom-in",
    particleStyle: "ember",
    motionEnabled: true,
    particlesEnabled: true,
    backgroundDataUrl: "",
    backgroundUrl: "",
    backgroundPath: "",
    backgroundName: "",
    backgroundProvider: "",
    backgroundImages: [],
    activeBackgroundIndex: 0,
    backgroundCycleSeconds: 4,
    backgroundGenerateCount: 3,
    coverSource: "api",
    coverPrompt: "安静书店封面，柔和电影光，留白适合文字，无文字，无水印，竖版 9:16",
    coverRatio: "9:16",
    coverCustomRatioW: 9,
    coverCustomRatioH: 16,
    coverDataUrl: "",
    coverUrl: "",
    coverPath: "",
    coverName: "",
    coverProvider: "",
    coverText: "我与我的无声对谈",
    coverDuration: 2,
    coverFontKey: "songti",
    coverTextColor: "#F5F1E7",
    coverFontSize: 64,
    coverTextX: 50,
    coverTextY: 42,
    coverImageRipple: true,
    coverRippleStrength: 55,
    activeIndex: 0,
    activeSegmentIndex: 0,
    startedAt: Date.now(),
    running: false,
    preflightRunning: false,
    preflightChecks: [],
    generatingBackground: false,
    generatingCover: false,
    statusLabel: "Ready",
    statusText: "等待生成",
    runNote: "会优先连接本地生成服务，并在生成完成后返回视频与封面。",
    runProgress: 0,
    resultVideoUrl: "",
    resultCoverUrl: "",
    toastText: "已处理",
    toastVisible: false,
    toastTimer: 0,
    previewTimer: 0,
    mediaItems: [],
    mediaStatus: "正在读取本地素材",
    projectItems: [],
    projectStatus: "未保存",
    jobHistory: [],
    segments: [
      { id: 1, text: "你给我带来的欢乐", seconds: 2 },
      { id: 2, text: "让我未来的一切际遇", seconds: 2 },
      { id: 3, text: "都相形见绌", seconds: 2 },
    ],

    init() {
      this.restoreSettings();
      this.restoreJobHistory();
      this.applyTransferredBackground();
      this.syncImageSizes();
      this.refreshProjects();
      this.refreshMediaLibrary({ silent: true });
      this.refreshJobs({ silent: true });
      this.previewTimer = window.setInterval(() => this.tickPreview(), 260);
      this.$nextTick(() => {
        this.ready = true;
        this.saveSettings();
        this.refreshIcons();
      });
    },

    get timelineItems() {
      const items = this.segments
        .map((segment) => ({
          text: String(segment.text || "").trim(),
          seconds: this.cleanSeconds(segment.seconds),
        }))
        .filter((segment) => segment.text);
      return items.length ? items : [{ text: "", seconds: 1 }];
    },

    get totalDuration() {
      if (this.textMode === "single") return this.cleanSeconds(this.singleDuration);
      return this.timelineItems.reduce((sum, segment) => sum + segment.seconds, 0);
    },

    get minimumTimelineDuration() {
      return Math.max(0.5, this.timelineItems.length * 0.5);
    },

    get ratioOptions() {
      return RATIO_OPTIONS;
    },

    get fontOptions() {
      return FONT_OPTIONS;
    },

    get mainFont() {
      return this.fontOption(this.mainFontKey);
    },

    get coverFont() {
      return this.fontOption(this.coverFontKey);
    },

    get previewMainStyle() {
      const fontScale = Math.max(3.2, Math.min(10, this.clampMainTextSize(this.mainTextSize) / 720 * 100));
      return [
        `color: ${this.mainTextColor}`,
        `font-family: ${this.mainFont.family}`,
        `--preview-main-size: ${fontScale}cqw`,
        `left: ${this.clampPercent(this.mainTextX)}%`,
        `top: ${this.clampPercent(this.mainTextY)}%`,
        `text-align: ${this.normalizeMainTextAlign(this.mainTextAlign)}`,
      ].join("; ");
    },

    get coverTextStyle() {
      const fontScale = Math.max(2.5, Math.min(18, (Number(this.coverFontSize) || 64) / 720 * 100));
      return [
        `color: ${this.coverTextColor}`,
        `font-family: ${this.coverFont.family}`,
        `left: ${this.clampPercent(this.coverTextX)}%`,
        `top: ${this.clampPercent(this.coverTextY)}%`,
        `font-size: clamp(12px, ${fontScale}cqw, 78px)`,
      ].join("; ");
    },

    get coverImageRippleStyle() {
      const strength = this.coverImageRipple ? Math.max(0, Math.min(100, Number(this.coverRippleStrength) || 0)) : 0;
      const blur = 6 + strength * 0.12;
      return `--cover-image-blur: ${blur.toFixed(1)}px`;
    },

    get previewTransitionClass() {
      return `transition-${this.textTransition}`;
    },

    get backgroundSizeLabel() {
      return `火山 ${this.imageSize}`;
    },

    get coverSizeLabel() {
      return `火山 ${this.sizeForRatio(this.coverRatio, this.coverCustomRatioW, this.coverCustomRatioH)}`;
    },

    get backgroundEffectLabel() {
      const labels = {
        "zoom-in": "慢速推近",
        "zoom-out": "缓慢拉远",
        "pan-up": "向上漂移",
        "pan-down": "向下漂移",
        "drift-left": "左向平移",
        "drift-right": "右向平移",
        none: "静止",
      };
      return labels[this.backgroundEffect] || "慢速推近";
    },

    get durationLabel() {
      return `${this.formatSeconds(this.totalDuration)} 秒`;
    },

    get timelineHint() {
      return `${this.timelineItems.length} 段，总计 ${this.formatSeconds(this.totalDuration)} 秒`;
    },

    get previewText() {
      if (this.textMode === "single") return this.singleText.trim() || this.defaultText;
      return this.timelineItems[Math.min(this.activeIndex, this.timelineItems.length - 1)]?.text || "";
    },

    get textForMetrics() {
      return this.textMode === "single" ? this.singleText : this.timelineItems.map((segment) => segment.text).join("\n");
    },

    get charCount() {
      return this.textForMetrics.replace(/\s/g, "").length;
    },

    get lineCount() {
      if (this.textMode === "timeline") return this.timelineItems.filter((segment) => segment.text).length || 1;
      return this.textForMetrics.split(/\n/).filter(Boolean).length || 1;
    },

    get hasBackground() {
      return Boolean(this.backgroundImages.length || this.backgroundUrl || this.backgroundDataUrl || this.backgroundPath);
    },

    get hasCover() {
      return Boolean(this.coverUrl || this.coverDataUrl || this.coverPath);
    },

    get backgroundStatus() {
      if (!this.hasBackground) return "默认预览背景";
      if (this.backgroundImages.length > 1) return `${this.backgroundImages.length} 张背景轮播`;
      if (this.backgroundProvider === "api") return "API 背景已应用";
      return "本地背景已应用";
    },

    get activeBackground() {
      if (!this.backgroundImages.length) return null;
      const index = Math.max(0, Math.min(this.activeBackgroundIndex, this.backgroundImages.length - 1));
      return this.backgroundImages[index] || null;
    },

    get previewBackgroundSrc() {
      const active = this.activeBackground;
      return active?.url || active?.dataUrl || this.pathToLocalUrl(active?.path) || this.backgroundUrl || this.backgroundDataUrl || this.pathToLocalUrl(this.backgroundPath) || "assets/preview-bg.jpg";
    },

    get coverPreviewSrc() {
      return this.coverUrl || this.coverDataUrl || "";
    },

    get coverStatus() {
      if (!this.hasCover) return "未设置封面";
      return this.coverProvider === "api" ? "火山封面已应用" : "本地封面已应用";
    },

    get downloadBackgroundHref() {
      const active = this.activeBackground;
      return active?.url || active?.dataUrl || this.pathToLocalUrl(active?.path) || this.backgroundUrl || this.backgroundDataUrl || this.pathToLocalUrl(this.backgroundPath) || "#";
    },

    get downloadBackgroundName() {
      return this.activeBackground?.name || this.backgroundName || "dao-background.png";
    },

    fontOption(key) {
      return FONT_OPTIONS.find((font) => font.key === key) || FONT_OPTIONS[0];
    },

    normalizeMainTextAlign(value) {
      return ["left", "center", "right"].includes(value) ? value : "center";
    },

    pathToLocalUrl(path) {
      return window.ArgoCommon.pathToLocalUrl(path);
    },

    async refreshMediaLibrary(options = {}) {
      if (!options.silent) this.mediaStatus = "正在读取本地素材";
      try {
        const result = await window.ArgoCommon.listMedia("all");
        this.mediaItems = Array.isArray(result.items) ? result.items : [];
        this.mediaStatus = this.mediaItems.length ? `${this.mediaItems.length} 个本地素材` : "还没有生成素材";
      } catch (error) {
        this.mediaStatus = error.message || "素材库读取失败";
      }
    },

    applyMediaItem(item) {
      if (!item) return;
      if (item.kind === "image") {
        this.applyBackground({
          dataUrl: "",
          url: item.url || "",
          path: item.path || "",
          name: item.name || "dao-background.png",
          provider: "local",
        });
        this.sidePanel = "background";
        this.showToast("已设为当前背景");
        return;
      }
      if (item.kind === "video" && item.url) {
        window.open(item.url, "_blank", "noreferrer");
      }
    },

    selectBackgroundIndex(index) {
      if (!this.backgroundImages.length) return;
      this.activeBackgroundIndex = Math.max(0, Math.min(index, this.backgroundImages.length - 1));
      const active = this.activeBackground;
      this.backgroundDataUrl = active?.dataUrl || "";
      this.backgroundUrl = active?.url || "";
      this.backgroundPath = active?.path || "";
      this.backgroundName = active?.name || "";
      this.backgroundProvider = active?.provider || this.backgroundProvider;
      this.restartPreview();
      this.saveSettings();
    },

    projectSnapshot() {
      const data = this.settingsSnapshot(true);
      delete data.arkApiKey;
      data.jobs = this.jobHistory.map((job) => ({
        localId: job.localId,
        jobId: job.jobId,
        name: job.name,
        status: job.status,
        progress: job.progress,
        stage: job.stage,
        error: job.error,
        result: job.result,
        retryPayload: job.retryPayload || null,
        created: job.created,
        createdLabel: job.createdLabel,
      }));
      return data;
    },

    async refreshProjects() {
      try {
        const result = await window.ArgoCommon.getJson("/projects");
        this.projectItems = Array.isArray(result.items) ? result.items : [];
        if (this.projectItems.length && this.projectStatus === "未保存") {
          this.projectStatus = `${this.projectItems.length} 个本地作品`;
        }
      } catch {
        this.projectStatus = "作品服务未连接";
      }
    },

    async saveProject() {
      const name = this.outputId || "current";
      try {
        const result = await window.ArgoCommon.postJson("/project/save", { name, project: this.projectSnapshot() });
        this.projectStatus = `已保存 ${result.item?.modifiedLabel || ""}`.trim();
        await this.refreshProjects();
        this.showToast("作品已保存");
      } catch (error) {
        this.projectStatus = error.message || "保存失败";
        this.showToast("作品保存失败");
      }
    },

    async loadLatestProject() {
      if (!this.projectItems.length) await this.refreshProjects();
      const latest = this.projectItems[0];
      if (!latest) {
        this.showToast("还没有本地作品");
        return;
      }
      await this.loadProject(latest.name);
    },

    async loadProject(name) {
      try {
        const result = await window.ArgoCommon.getJson(`/project?name=${encodeURIComponent(name)}`);
        this.applyProjectData(result.project || {});
        this.projectStatus = `已加载 ${result.savedAtLabel || name}`;
        this.showToast("作品已加载");
      } catch (error) {
        this.projectStatus = error.message || "加载失败";
        this.showToast("作品加载失败");
      }
    },

    applyProjectData(saved) {
      const savedBrandName = saved.brandName === "小岛书店" ? this.defaultBrandName : saved.brandName;
      Object.assign(this, {
        textMode: saved.textMode ?? this.textMode,
        provider: "volcengine",
        backgroundSource: saved.backgroundSource ?? this.backgroundSource,
        singleText: saved.singleText ?? this.singleText,
        bulkText: saved.bulkText ?? this.bulkText,
        prompt: saved.prompt ?? this.prompt,
        singleDuration: this.cleanSeconds(saved.singleDuration ?? this.singleDuration),
        topTitle: saved.topTitle ?? this.topTitle,
        topSubtitle: saved.topSubtitle ?? this.topSubtitle,
        brandName: savedBrandName ?? this.brandName,
        brandSubtitle: saved.brandSubtitle ?? this.brandSubtitle,
        watermarkText: saved.watermarkText ?? this.watermarkText,
        outputId: saved.outputId ?? this.outputId,
        imageSize: saved.imageSize ?? this.imageSize,
        backgroundRatio: saved.backgroundRatio ?? this.backgroundRatio,
        customRatioW: saved.customRatioW ?? this.customRatioW,
        customRatioH: saved.customRatioH ?? this.customRatioH,
        mainFontKey: saved.mainFontKey ?? this.mainFontKey,
        mainTextColor: saved.mainTextColor ?? this.mainTextColor,
        mainTextSize: this.clampMainTextSize(saved.mainTextSize ?? this.mainTextSize),
        mainTextAlign: this.normalizeMainTextAlign(saved.mainTextAlign ?? this.mainTextAlign),
        mainTextX: this.clampPercent(saved.mainTextX ?? this.mainTextX),
        mainTextY: this.clampPercent(saved.mainTextY ?? this.mainTextY),
        textTransition: saved.textTransition ?? this.textTransition,
        backgroundEffect: saved.backgroundEffect ?? this.backgroundEffect,
        particleStyle: saved.particleStyle ?? this.particleStyle,
        backgroundGenerateCount: this.clampBackgroundGenerateCount(saved.backgroundGenerateCount ?? this.backgroundGenerateCount),
        motionEnabled: saved.motionEnabled ?? this.motionEnabled,
        particlesEnabled: saved.particlesEnabled ?? this.particlesEnabled,
        coverSource: saved.coverSource ?? this.coverSource,
        coverPrompt: saved.coverPrompt ?? this.coverPrompt,
        coverRatio: saved.coverRatio ?? this.coverRatio,
        coverCustomRatioW: saved.coverCustomRatioW ?? this.coverCustomRatioW,
        coverCustomRatioH: saved.coverCustomRatioH ?? this.coverCustomRatioH,
        coverText: saved.coverText ?? this.coverText,
        coverDuration: this.cleanSeconds(saved.coverDuration ?? this.coverDuration),
        coverFontKey: saved.coverFontKey ?? this.coverFontKey,
        coverTextColor: saved.coverTextColor ?? this.coverTextColor,
        coverFontSize: Math.max(18, Math.min(96, Number(saved.coverFontSize ?? this.coverFontSize) || 64)),
        coverTextX: this.clampPercent(saved.coverTextX ?? this.coverTextX),
        coverTextY: this.clampPercent(saved.coverTextY ?? this.coverTextY),
        coverImageRipple: saved.coverImageRipple ?? saved.coverTextRipple ?? this.coverImageRipple,
        coverRippleStrength: Math.max(0, Math.min(100, Number(saved.coverRippleStrength ?? this.coverRippleStrength) || 0)),
      });
      if (Array.isArray(saved.segments) && saved.segments.length) {
        this.segments = saved.segments.map((segment, index) => ({
          id: segment.id || Date.now() + index,
          text: String(segment.text || ""),
          seconds: this.cleanSeconds(segment.seconds || 2),
        }));
      }
      this.clearBackground();
      if (Array.isArray(saved.backgroundImages) && saved.backgroundImages.length) {
        this.applyBackgroundImages(saved.backgroundImages, saved.backgroundImages[0]?.provider || "local");
      } else if (saved.background && (saved.background.dataUrl || saved.background.url || saved.background.path)) {
        this.applyBackground({
          dataUrl: saved.background.dataUrl || "",
          url: saved.background.url || "",
          path: saved.background.path || "",
          name: saved.background.name || "",
          provider: saved.background.provider || "",
        });
      }
      this.clearCover();
      if (saved.cover && (saved.cover.dataUrl || saved.cover.url || saved.cover.path)) {
        this.applyCover({
          dataUrl: saved.cover.dataUrl || "",
          url: saved.cover.url || "",
          path: saved.cover.path || "",
          name: saved.cover.name || "",
          provider: saved.cover.provider || "",
        });
      }
      if (Array.isArray(saved.jobs)) {
        this.jobHistory = saved.jobs;
        this.saveJobHistory();
      }
      this.syncImageSizes();
      this.restartPreview();
      this.refreshIcons();
      this.saveSettings();
    },

    ratioPair(value, customW = 9, customH = 16) {
      if (value === "custom") {
        return [Math.max(1, Number(customW) || 9), Math.max(1, Number(customH) || 16)];
      }
      const [w, h] = String(value || "9:16").split(":").map((item) => Math.max(1, Number(item) || 1));
      return [w || 9, h || 16];
    },

    sizeForRatio(value, customW = 9, customH = 16) {
      const [w, h] = this.ratioPair(value, customW, customH);
      const minPixels = 3686400;
      const scale = Math.sqrt(minPixels / (w * h));
      const width = Math.ceil((w * scale) / 8) * 8;
      const height = Math.ceil((h * scale) / 8) * 8;
      return `${width}x${height}`;
    },

    syncImageSizes() {
      this.imageSize = this.sizeForRatio(this.backgroundRatio, this.customRatioW, this.customRatioH);
    },

    selectBackgroundRatio(value) {
      this.backgroundRatio = value;
      this.syncImageSizes();
    },

    selectCoverRatio(value) {
      this.coverRatio = value;
      this.syncImageSizes();
    },

    currentImageSize(kind = "background") {
      if (kind === "cover") {
        return this.sizeForRatio(this.coverRatio, this.coverCustomRatioW, this.coverCustomRatioH);
      }
      this.syncImageSizes();
      return this.imageSize;
    },

    cleanSeconds(value) {
      const number = Number(value);
      if (!Number.isFinite(number)) return 1;
      return Math.max(0.5, Math.min(120, number));
    },

    formatSeconds(value) {
      const number = Number(value);
      if (!Number.isFinite(number)) return "0";
      const safeNumber = Math.max(0, Math.min(1200, number));
      return Number.isInteger(safeNumber) ? String(safeNumber) : safeNumber.toFixed(1);
    },

    clampPercent(value) {
      const number = Number(value);
      if (!Number.isFinite(number)) return 50;
      return Math.max(0, Math.min(100, number));
    },

    resetMainTextLayout() {
      this.mainTextAlign = "center";
      this.mainTextX = 50;
      this.mainTextY = 44.5;
      this.restartPreview();
      this.saveSettings();
    },

    resetCoverTextLayout() {
      this.coverTextX = 50;
      this.coverTextY = 42;
      this.coverFontSize = 64;
      this.saveSettings();
    },

    startMainTextDrag(event) {
      const preview = event.currentTarget.closest(".phone");
      if (!preview) return;
      event.preventDefault();
      event.currentTarget.setPointerCapture?.(event.pointerId);
      const update = (pointerEvent) => {
        const rect = preview.getBoundingClientRect();
        this.mainTextX = Math.round(this.clampPercent(((pointerEvent.clientX - rect.left) / rect.width) * 100) * 10) / 10;
        this.mainTextY = Math.round(this.clampPercent(((pointerEvent.clientY - rect.top) / rect.height) * 100) * 10) / 10;
      };
      const stop = () => {
        window.removeEventListener("pointermove", update);
        window.removeEventListener("pointerup", stop);
        window.removeEventListener("pointercancel", stop);
        this.saveSettings();
      };
      update(event);
      window.addEventListener("pointermove", update);
      window.addEventListener("pointerup", stop, { once: true });
      window.addEventListener("pointercancel", stop, { once: true });
    },

    startCoverTextDrag(event) {
      const preview = event.currentTarget.closest(".cover-preview");
      if (!preview) return;
      event.preventDefault();
      event.currentTarget.setPointerCapture?.(event.pointerId);
      const update = (pointerEvent) => {
        const rect = preview.getBoundingClientRect();
        this.coverTextX = this.clampPercent(((pointerEvent.clientX - rect.left) / rect.width) * 100);
        this.coverTextY = this.clampPercent(((pointerEvent.clientY - rect.top) / rect.height) * 100);
      };
      const stop = () => {
        window.removeEventListener("pointermove", update);
        window.removeEventListener("pointerup", stop);
        window.removeEventListener("pointercancel", stop);
        this.saveSettings();
      };
      update(event);
      window.addEventListener("pointermove", update);
      window.addEventListener("pointerup", stop, { once: true });
      window.addEventListener("pointercancel", stop, { once: true });
    },

    segmentTimeLabel(index) {
      const items = this.segments.map((segment) => this.cleanSeconds(segment.seconds));
      const start = items.slice(0, index).reduce((sum, seconds) => sum + seconds, 0);
      const end = start + (items[index] || 0);
      return `${this.formatSeconds(start)}s - ${this.formatSeconds(end)}s`;
    },

    segmentExcerpt(segment) {
      const text = String(segment?.text || "").replace(/\s+/g, " ").trim();
      return text || "空片段";
    },

    clampMainTextSize(value) {
      return Math.max(24, Math.min(72, Math.round(Number(value) || 44)));
    },

    clampBackgroundGenerateCount(value) {
      return Math.max(1, Math.min(8, Math.round(Number(value) || 1)));
    },

    normalizeSegmentSeconds(segment) {
      segment.seconds = this.cleanSeconds(segment.seconds);
    },

    setTimelineDuration(value) {
      const target = Math.max(this.minimumTimelineDuration, this.cleanSeconds(value));
      const current = Math.max(this.minimumTimelineDuration, this.timelineItems.reduce((sum, segment) => sum + segment.seconds, 0));
      const ratio = target / current;
      const editableSegments = this.segments.length ? this.segments : [{ id: Date.now(), text: "", seconds: target }];
      this.segments = editableSegments.map((segment) => ({
        ...segment,
        seconds: Math.max(0.5, Math.round(this.cleanSeconds(segment.seconds) * ratio * 10) / 10),
      }));

      const total = this.segments.reduce((sum, segment) => sum + this.cleanSeconds(segment.seconds), 0);
      const last = this.segments[this.segments.length - 1];
      if (last) {
        last.seconds = Math.max(0.5, Math.round((this.cleanSeconds(last.seconds) + target - total) * 10) / 10);
      }
      this.restartPreview();
      this.saveSettings();
    },

    splitLongText(text, maxLength = 18) {
      const chunks = [];
      let remaining = text.trim();
      while (remaining.length > maxLength) {
        let cut = -1;
        for (const mark of ["，", ",", "、", " "]) {
          const index = remaining.lastIndexOf(mark, maxLength);
          if (index > 4) {
            cut = index + 1;
            break;
          }
        }
        if (cut <= 0) cut = maxLength;
        chunks.push(remaining.slice(0, cut).trim());
        remaining = remaining.slice(cut).trim();
      }
      if (remaining) chunks.push(remaining);
      return chunks;
    },

    autoSplitText(value) {
      const normalized = String(value || "")
        .replace(/\r\n/g, "\n")
        .replace(/\r/g, "\n")
        .replace(/[“”]/g, '"')
        .replace(/[‘’]/g, "'");
      const rawParts = normalized
        .split(/\n+/)
        .flatMap((line) => line.match(/[^。！？!?；;]+[。！？!?；;]?/g) || [line])
        .map((part) => part.trim())
        .filter(Boolean);
      const parts = rawParts.flatMap((part) => this.splitLongText(part));
      return parts.length ? parts : [""];
    },

    splitBulkText(force = false) {
      const text = this.bulkText.trim();
      if (!text && !force) return;
      const parts = this.autoSplitText(text);
      const previousTotal = this.segments.reduce((sum, segment) => sum + this.cleanSeconds(segment.seconds), 0) || this.cleanSeconds(this.singleDuration) || 6;
      const seconds = Math.max(1, Math.round((previousTotal / Math.max(1, parts.length)) * 10) / 10);
      this.segments = parts.map((part, index) => ({
        id: Date.now() + index,
        text: part,
        seconds,
      }));
      this.activeSegmentIndex = 0;
      this.restartPreview();
      this.refreshIcons();
    },

    setTextMode(mode) {
      this.textMode = mode;
      if (mode === "timeline" && this.bulkText.trim()) {
        this.splitBulkText();
      }
      this.restartPreview();
    },

    restartPreview() {
      this.startedAt = Date.now();
      this.tickPreview();
    },

    tickPreview() {
      const total = Math.max(0.5, this.totalDuration);
      let elapsed = ((Date.now() - this.startedAt) / 1000) % total;
      if (this.backgroundImages.length > 1) {
        const cycle = Math.max(0.5, Number(this.backgroundCycleSeconds) || 4);
        this.activeBackgroundIndex = Math.floor(((Date.now() - this.startedAt) / 1000) / cycle) % this.backgroundImages.length;
      }
      if (this.textMode !== "timeline") return;
      const items = this.timelineItems;
      for (let index = 0; index < items.length; index += 1) {
        elapsed -= items[index].seconds;
        if (elapsed < 0) {
          this.activeIndex = index;
          return;
        }
      }
      this.activeIndex = Math.max(0, items.length - 1);
    },

    addSegment() {
      this.segments.push({ id: Date.now(), text: "新的文案片段", seconds: 2 });
      this.activeSegmentIndex = this.segments.length - 1;
      this.restartPreview();
      this.refreshIcons();
    },

    removeSegment(index) {
      if (this.segments.length <= 1) {
        this.segments[0].text = "";
        this.restartPreview();
        return;
      }
      this.segments.splice(index, 1);
      this.activeSegmentIndex = Math.min(this.activeSegmentIndex, this.segments.length - 1);
      this.restartPreview();
      this.refreshIcons();
    },

    resetSegments() {
      this.segments = [
        { id: 1, text: "你给我带来的欢乐", seconds: 2 },
        { id: 2, text: "让我未来的一切际遇", seconds: 2 },
        { id: 3, text: "都相形见绌", seconds: 2 },
      ];
      this.activeSegmentIndex = 0;
      this.bulkText = this.segments.map((segment) => segment.text).join("，");
      this.restartPreview();
      this.refreshIcons();
    },

    clearText() {
      if (this.textMode === "single") {
        this.singleText = "";
      } else {
        this.bulkText = "";
        this.segments = [{ id: Date.now(), text: "", seconds: 2 }];
        this.activeSegmentIndex = 0;
      }
      this.restartPreview();
    },

    sanitizeRetryPayload(payload) {
      const clone = JSON.parse(JSON.stringify(payload || {}));
      clone.arkApiKey = "";
      clone.backgroundImages = Array.isArray(clone.backgroundImages)
        ? clone.backgroundImages.map((item) => ({ ...item, dataUrl: item.path || item.url ? "" : item.dataUrl || "" }))
        : [];
      if (clone.backgroundPath || clone.backgroundImages.length) clone.backgroundDataUrl = "";
      if (clone.coverPath) clone.coverDataUrl = "";
      return clone;
    },

    restoreJobHistory() {
      try {
        this.jobHistory = window.ArgoCommon.readStorage(JOB_HISTORY_KEY, []);
      } catch {
        this.jobHistory = [];
        window.ArgoCommon.removeStorage(JOB_HISTORY_KEY);
      }
    },

    saveJobHistory() {
      try {
        window.ArgoCommon.writeStorage(JOB_HISTORY_KEY, this.jobHistory.slice(0, 30));
      } catch {
        window.ArgoCommon.removeStorage(JOB_HISTORY_KEY);
      }
    },

    createJobEntry(payload) {
      const now = Date.now();
      const entry = {
        localId: `local-${now}`,
        jobId: "",
        name: payload.id || "生成任务",
        status: "queued",
        progress: 0,
        stage: "等待提交",
        error: "",
        result: null,
        created: now / 1000,
        createdLabel: new Date(now).toLocaleString(),
        retryPayload: this.sanitizeRetryPayload(payload),
      };
      this.jobHistory = [entry, ...this.jobHistory.filter((job) => job.localId !== entry.localId)].slice(0, 30);
      this.saveJobHistory();
      return entry;
    },

    updateJobEntry(id, patch) {
      const index = this.jobHistory.findIndex((job) => job.localId === id || job.jobId === id);
      if (index === -1) return;
      this.jobHistory[index] = { ...this.jobHistory[index], ...patch };
      this.jobHistory = [...this.jobHistory];
      this.saveJobHistory();
    },

    mergeServerJobs(items) {
      for (const item of items || []) {
        const index = this.jobHistory.findIndex((job) => job.jobId && job.jobId === item.jobId);
        if (index === -1) {
          this.jobHistory.unshift({ ...item, localId: item.jobId, retryPayload: null });
        } else {
          this.jobHistory[index] = { ...this.jobHistory[index], ...item };
        }
      }
      this.jobHistory.sort((a, b) => Number(b.created || 0) - Number(a.created || 0));
      this.jobHistory = this.jobHistory.slice(0, 30);
      this.saveJobHistory();
    },

    async refreshJobs(options = {}) {
      try {
        const result = await window.ArgoCommon.getJson("/jobs");
        this.mergeServerJobs(result.items || []);
      } catch {
        if (!options.silent) this.showToast("任务服务未连接");
      }
    },

    jobResultUrl(job) {
      const result = job?.result || {};
      return result.outputUrl || this.pathToLocalUrl(result.output) || "";
    },

    jobResultPath(job) {
      const result = job?.result || {};
      return result.output || "";
    },

    jobStatusLabel(job) {
      const labels = { queued: "等待提交", running: "生成中", done: "已完成", error: "失败" };
      const progress = Number.isFinite(Number(job.progress)) ? ` · ${Math.round(Number(job.progress))}%` : "";
      const stage = job.error || job.stage || labels[job.status] || job.status || "任务";
      const time = job.createdLabel ? ` · ${job.createdLabel}` : "";
      return `${stage}${progress}${time}`;
    },

    async retryJob(job) {
      const payload = job?.retryPayload ? JSON.parse(JSON.stringify(job.retryPayload)) : this.buildGeneratePayload();
      payload.arkApiKey = this.arkApiKey;
      await this.runGenerate(payload);
      this.sidePanel = "jobs";
    },

    async copyJobPath(job) {
      const path = this.jobResultPath(job);
      if (!path) return;
      try {
        await navigator.clipboard.writeText(path);
        this.showToast("输出路径已复制");
      } catch {
        this.showToast(path);
      }
    },

    async clearJobFiles(job) {
      const result = job?.result || {};
      const paths = [result.output, result.coverOutput].filter(Boolean);
      if (!paths.length) return;
      try {
        await window.ArgoCommon.deleteMedia(paths, { jobId: job.jobId || "" });
        this.updateJobEntry(job.localId || job.jobId, { result: null, stage: "输出文件已清理" });
        await this.refreshMediaLibrary({ silent: true });
        this.showToast("输出文件已清理");
      } catch (error) {
        this.showToast(error.message || "清理失败");
      }
    },

    async clearFinishedJobs() {
      this.jobHistory = this.jobHistory.filter((job) => job.status === "running" || job.status === "queued");
      this.saveJobHistory();
      try {
        const result = await window.ArgoCommon.requestJson("/jobs/clear", { method: "POST" });
        this.mergeServerJobs(result.items || []);
      } catch {
        // 本地记录已清理，后端离线时不阻断用户操作。
      }
      this.showToast("任务记录已清理");
    },

    buildGeneratePayload() {
      const items = this.timelineItems;
      return {
        mode: this.textMode,
        provider: "volcengine",
        id: this.outputId,
        texts: this.textMode === "timeline" ? items.map((segment) => segment.text) : [this.singleText],
        textDurations: this.textMode === "timeline" ? items.map((segment) => segment.seconds) : [],
        singleText: this.singleText,
        prompt: this.hasBackground ? "" : this.prompt,
        duration: this.totalDuration,
        topTitle: this.topTitle,
        topSubtitle: this.topSubtitle,
        brandName: this.brandName,
        brandSubtitle: this.brandSubtitle,
        watermarkText: this.watermarkText,
        mainFont: this.mainFont.path,
        mainTextColor: this.mainTextColor,
        mainTextSize: this.clampMainTextSize(this.mainTextSize),
        mainTextAlign: this.normalizeMainTextAlign(this.mainTextAlign),
        mainTextX: this.clampPercent(this.mainTextX),
        mainTextY: this.clampPercent(this.mainTextY),
        textTransition: this.textTransition,
        backgroundEffect: this.motionEnabled ? this.backgroundEffect : "none",
        particleStyle: this.particlesEnabled ? this.particleStyle : "none",
        arkApiKey: this.arkApiKey,
        backgroundPath: this.backgroundPath,
        backgroundDataUrl: this.backgroundPath ? "" : this.backgroundDataUrl,
        backgroundImages: this.backgroundImages,
        backgroundName: this.backgroundName,
        coverDataUrl: this.coverPath ? "" : this.coverDataUrl,
        coverPath: this.coverPath,
        coverName: this.coverName,
        coverText: this.coverText,
        coverTextColor: this.coverTextColor,
        coverFontPath: this.coverFont.path,
        coverFontSize: this.coverFontSize,
        coverTextX: this.coverTextX,
        coverTextY: this.coverTextY,
        coverImageRipple: this.coverImageRipple,
        coverRippleStrength: this.coverRippleStrength,
        coverDuration: this.coverDuration,
        coverSize: this.currentImageSize("cover"),
        motionEnabled: this.motionEnabled,
        particlesEnabled: this.particlesEnabled,
      };
    },

    async runPreflight(payload = null, options = {}) {
      const checkPayload = payload || this.buildGeneratePayload();
      this.preflightRunning = true;
      this.preflightChecks = [];
      this.statusLabel = "Checking";
      this.statusText = "正在检查生成环境";
      this.runNote = "正在检查后端、依赖、ffmpeg、API Key、字体和输出目录...";
      try {
        const result = await window.ArgoCommon.postJson("/preflight", checkPayload);
        this.preflightChecks = Array.isArray(result.checks) ? result.checks : [];
        const errors = this.preflightChecks.filter((item) => item.status === "error");
        const warnings = this.preflightChecks.filter((item) => item.status === "warning");
        if (errors.length || result.passed === false) {
          const message = errors.length
            ? errors.map((item) => `${item.label}：${item.message}`).join("；")
            : "生成环境不可用";
          this.statusLabel = "Blocked";
          this.statusText = "生成前自检未通过";
          this.runNote = `自检未通过：${message}`;
          this.showToast("自检未通过");
          return false;
        }
        this.statusLabel = "Ready";
        this.statusText = warnings.length ? `自检通过，${warnings.length} 项提醒` : "生成环境自检通过";
        this.runNote = warnings.length
          ? `自检通过，有提醒：${warnings[0].label}：${warnings[0].message}`
          : "生成环境可用，可以开始渲染。";
        if (options.manual) this.showToast("自检通过");
        return true;
      } catch (error) {
        const message = error instanceof TypeError ? "未检测到本地生成服务" : error.message || "自检失败";
        this.preflightChecks = [{ key: "backend", label: "后端服务", status: "error", message }];
        this.statusLabel = "Offline";
        this.statusText = message;
        this.runNote = "请先启动本地后端服务，再回到页面点击运行生成。";
        this.showToast("自检失败");
        return false;
      } finally {
        this.preflightRunning = false;
      }
    },

    async runGenerate(payloadOverride = null) {
      const payload = payloadOverride || this.buildGeneratePayload();
      const preflightReady = await this.runPreflight(payload);
      if (!preflightReady) return;

      const entry = this.createJobEntry(payload);
      this.sidePanel = "jobs";
      this.running = true;
      this.runProgress = 0;
      this.resultVideoUrl = "";
      this.resultCoverUrl = "";
      this.statusLabel = "Running";
      this.statusText = "正在准备生成任务";
      this.runNote = "正在尝试连接本地生成服务...";
      try {
        const result = await window.ArgoCommon.postJson("/generate", payload);
        if (result.jobId && !result.outputUrl) {
          this.updateJobEntry(entry.localId, {
            jobId: result.jobId,
            status: "running",
            progress: 0,
            stage: "任务已提交",
          });
          await this.watchGenerateJob(result.jobId, entry.localId);
        } else {
          this.applyGenerateResult(result, entry.localId);
        }
      } catch (error) {
        const message = error instanceof TypeError ? "未检测到本地生成服务" : error.message || "生成失败";
        this.updateJobEntry(entry.localId, {
          status: "error",
          progress: 100,
          stage: "生成失败",
          error: message,
        });
        if (error instanceof TypeError) {
          this.statusLabel = "Offline";
          this.statusText = "未检测到本地生成服务";
          this.runNote = "请先启动本地后端服务，再回到页面点击运行生成。";
        } else {
          this.statusLabel = "Failed";
          this.statusText = "请检查 API Key、提示词或后端日志";
          this.runNote = `生成失败：${error.message}`;
          this.showToast("生成失败");
        }
      } finally {
        this.running = false;
      }
    },

    sleep(ms) {
      return new Promise((resolve) => window.setTimeout(resolve, ms));
    },

    async watchGenerateJob(jobId, localId = jobId) {
      while (true) {
        const status = await window.ArgoCommon.getJson(`/generate-status?job=${encodeURIComponent(jobId)}&t=${Date.now()}`);
        const progress = Math.max(0, Math.min(100, Number(status.progress) || 0));
        this.runProgress = Math.max(this.runProgress, progress);
        this.statusText = status.stage || "正在生成";
        this.runNote = `${status.stage || "正在生成"} · ${Math.round(this.runProgress)}%`;
        this.updateJobEntry(localId, {
          jobId,
          status: status.status || "running",
          progress: this.runProgress,
          stage: status.stage || "正在生成",
          error: status.error || "",
          result: status.result || null,
        });
        if (status.status === "done") {
          this.applyGenerateResult(status.result || {}, localId);
          return;
        }
        if (status.status === "error") {
          this.updateJobEntry(localId, {
            status: "error",
            progress: this.runProgress,
            stage: status.stage || "生成失败",
            error: status.error || status.stage || "生成失败",
          });
          throw new Error(status.error || status.stage || "生成失败");
        }
        await this.sleep(1000);
      }
    },

    applyGenerateResult(result, localId = "") {
      const videoUrl = result.outputUrl || this.pathToLocalUrl(result.output) || "";
      const coverUrl = result.coverOutputUrl || this.pathToLocalUrl(result.coverOutput) || "";
      if (!videoUrl) {
        if (localId) {
          this.updateJobEntry(localId, {
            status: "error",
            progress: 100,
            stage: "生成结果缺少视频地址",
            error: "生成完成但没有返回视频地址",
          });
        }
        throw new Error("生成完成但没有返回视频地址");
      }
      this.runProgress = 100;
      this.resultVideoUrl = videoUrl;
      this.resultCoverUrl = coverUrl;
      this.statusLabel = "Done";
      this.statusText = "视频已生成";
      const coverState = result.coverEmbedded
        ? `，封面已拼接到视频开头（${this.formatSeconds(this.coverDuration)} 秒）`
        : coverUrl
          ? "，封面已单独导出"
          : "";
      this.runNote = `生成完成，可以打开视频${coverState}`;
      if (localId) {
        this.updateJobEntry(localId, {
          status: "done",
          progress: 100,
          stage: "生成完成",
          error: "",
          result,
        });
      }
      this.refreshMediaLibrary({ silent: true });
      this.refreshJobs({ silent: true });
      this.showToast("视频已生成");
    },

    async generateBackground() {
      if (!this.prompt.trim()) {
        this.showToast("请填写背景提示词");
        return;
      }
      const count = this.clampBackgroundGenerateCount(this.backgroundGenerateCount);
      this.backgroundGenerateCount = count;
      this.generatingBackground = true;
      this.statusLabel = "Generating";
      const images = [];
      try {
        for (let index = 0; index < count; index += 1) {
          this.statusText = count > 1 ? `正在生成背景 ${index + 1}/${count}` : "正在生成背景图";
          const result = await window.ArgoCommon.postJson("/generate-background", {
              id: `${this.outputId || "background"}_${Date.now()}_${index + 1}`,
              provider: "volcengine",
              prompt: this.prompt,
              arkApiKey: this.arkApiKey,
              size: this.currentImageSize("background"),
          });
          images.push({
            dataUrl: result.imageDataUrl,
            url: result.outputUrl || "",
            path: result.output || "",
            name: count > 1 ? `volcengine-background-${String(index + 1).padStart(2, "0")}.png` : "volcengine-background.png",
            provider: "api",
          });
        }
        this.applyBackgroundImages(images, "api");
        this.statusLabel = "Done";
        this.statusText = count > 1 ? `${count} 张 API 背景已加入轮播` : "API 背景图已应用到预览";
        this.showToast(count > 1 ? "API 背景轮播已生成" : "背景图已生成");
      } catch (error) {
        if (images.length) {
          this.applyBackgroundImages(images, "api");
        }
        this.statusLabel = "Failed";
        this.statusText = error.message || "背景生成失败";
        this.showToast(images.length ? "部分背景已生成" : "背景生成失败");
      } finally {
        this.generatingBackground = false;
      }
    },
    readFileAsDataUrl(file) {
      return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(reader.error || new Error("File read failed"));
        reader.readAsDataURL(file);
      });
    },

    async handleBackgroundFile(event) {
      const files = Array.from(event.target.files || []);
      if (!files.length) return;
      const images = await Promise.all(
        files.map(async (file) => ({
          dataUrl: await this.readFileAsDataUrl(file),
          url: "",
          path: "",
          name: file.name,
          provider: "local",
        }))
      );
      this.applyBackgroundImages(images, "local");
      this.statusLabel = "Local";
      this.statusText = images.length > 1 ? `${images.length} 张本地背景将轮播` : "本地背景已应用";
      this.showToast(images.length > 1 ? "本地背景轮播已应用" : "本地背景已应用");
      event.target.value = "";
    },

    normalizeBackgroundItem(item, fallbackProvider = "local") {
      return {
        dataUrl: String(item?.dataUrl || ""),
        url: String(item?.url || ""),
        path: String(item?.path || ""),
        name: String(item?.name || "dao-background.png"),
        provider: String(item?.provider || fallbackProvider || "local"),
      };
    },

    applyBackgroundImages(images, provider = "local") {
      const normalized = images.map((item) => this.normalizeBackgroundItem(item, provider)).filter((item) => item.dataUrl || item.url || item.path);
      this.backgroundImages = normalized;
      this.activeBackgroundIndex = 0;
      const first = normalized[0] || {};
      this.backgroundDataUrl = first.dataUrl || "";
      this.backgroundUrl = first.url || "";
      this.backgroundPath = first.path || "";
      this.backgroundName = normalized.length > 1 ? `${normalized.length} backgrounds` : first.name || "";
      this.backgroundProvider = first.provider || provider || "";
      this.backgroundSource = this.backgroundProvider === "api" ? "api" : "local";
      this.$nextTick(() => {
        const preview = document.querySelector(".preview-bg");
        if (preview) preview.src = this.previewBackgroundSrc;
      });
      this.saveSettings();
    },

    applyBackground({ dataUrl = "", url = "", path = "", name = "", provider = "local" }) {
      this.applyBackgroundImages([{ dataUrl, url, path, name, provider }], provider);
    },

    clearBackground() {
      this.backgroundImages = [];
      this.activeBackgroundIndex = 0;
      this.backgroundDataUrl = "";
      this.backgroundUrl = "";
      this.backgroundPath = "";
      this.backgroundName = "";
      this.backgroundProvider = "";
      this.saveSettings();
      this.showToast("背景已清除");
    },
    async generateCoverImage() {
      if (!this.coverPrompt.trim()) {
        this.showToast("请填写封面提示词");
        return;
      }
      this.generatingCover = true;
      this.statusLabel = "Generating";
      this.statusText = "正在生成封面图";
      try {
        const result = await window.ArgoCommon.postJson("/generate-background", {
            id: `${this.outputId || "cover"}_cover_${Date.now()}`,
            provider: "volcengine",
            prompt: this.coverPrompt,
            arkApiKey: this.arkApiKey,
            size: this.currentImageSize("cover"),
        });
        this.applyCover({
          dataUrl: result.imageDataUrl,
          url: result.outputUrl || "",
          path: result.output || "",
          name: "volcengine-cover.png",
          provider: "api",
        });
        this.statusLabel = "Done";
        this.statusText = "火山封面图已生成";
        this.showToast("火山封面图已生成");
      } catch (error) {
        this.statusLabel = "Failed";
        this.statusText = error.message || "封面生成失败";
        this.showToast("封面生成失败");
      } finally {
        this.generatingCover = false;
      }
    },

    handleCoverFile(event) {
      const file = event.target.files?.[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        this.applyCover({
          dataUrl: String(reader.result || ""),
          url: "",
          path: "",
          name: file.name,
          provider: "local",
        });
        this.statusLabel = "Cover";
        this.statusText = "本地封面已应用";
        this.showToast("本地封面已应用");
      };
      reader.readAsDataURL(file);
    },

    applyCover({ dataUrl = "", url = "", path = "", name = "", provider = "local" }) {
      this.coverDataUrl = dataUrl;
      this.coverUrl = url;
      this.coverPath = path;
      this.coverName = name || "dao-cover.png";
      this.coverProvider = provider;
      this.coverSource = provider === "api" ? "api" : "local";
      this.saveSettings();
    },

    clearCover() {
      this.coverDataUrl = "";
      this.coverUrl = "";
      this.coverPath = "";
      this.coverName = "";
      this.coverProvider = "";
      this.saveSettings();
      this.showToast("封面已清除");
    },

    useBackgroundAsCover() {
      if (!this.hasBackground) {
        this.showToast("还没有可用背景");
        return;
      }
      this.applyCover({
        dataUrl: this.backgroundDataUrl,
        url: this.backgroundUrl,
        path: this.backgroundPath,
        name: this.backgroundName || "dao-cover.png",
        provider: this.backgroundProvider || "local",
      });
      this.showToast("已用背景做封面");
    },

    async downloadCover() {
      if (!this.coverPreviewSrc) {
        this.showToast("还没有封面图");
        return;
      }
      const image = new Image();
      image.crossOrigin = "anonymous";
      image.onload = () => {
        const [rawW, rawH] = this.ratioPair(this.coverRatio, this.coverCustomRatioW, this.coverCustomRatioH);
        const canvasWidth = rawW >= rawH ? 1280 : 720;
        const canvasHeight = Math.round((canvasWidth * rawH) / rawW);
        const canvas = document.createElement("canvas");
        canvas.width = canvasWidth;
        canvas.height = canvasHeight;
        const ctx = canvas.getContext("2d");
        const scale = Math.max(canvas.width / image.width, canvas.height / image.height);
        const drawW = image.width * scale;
        const drawH = image.height * scale;
        ctx.drawImage(image, (canvas.width - drawW) / 2, (canvas.height - drawH) / 2, drawW, drawH);
        const gradient = ctx.createLinearGradient(0, 0, 0, canvas.height);
        gradient.addColorStop(0, "rgba(0,0,0,0.42)");
        gradient.addColorStop(0.45, "rgba(0,0,0,0.08)");
        gradient.addColorStop(1, "rgba(0,0,0,0.46)");
        ctx.fillStyle = gradient;
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        if (this.coverText.trim()) {
          const fontSize = Math.max(18, Math.round((Number(this.coverFontSize) || 64) * (canvas.width / 720)));
          const textX = canvas.width * (this.clampPercent(this.coverTextX) / 100);
          const textY = canvas.height * (this.clampPercent(this.coverTextY) / 100);
          const maxWidth = canvas.width * 0.86;
          const lines = this.autoSplitText(this.coverText).slice(0, 5);
          const lineHeight = Math.max(fontSize * 1.14, 26);
          const startY = textY - ((lines.length - 1) * lineHeight) / 2;
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.font = `800 ${fontSize}px ${this.coverFont.family}`;
          ctx.shadowColor = "transparent";
          ctx.shadowBlur = 0;
          lines.forEach((line, index) => {
            const y = startY + index * lineHeight;
            ctx.fillStyle = this.coverTextColor;
            ctx.fillText(line, textX, y, maxWidth);
          });
        }
        const anchor = document.createElement("a");
        anchor.href = canvas.toDataURL("image/png");
        anchor.download = this.coverName || "dao-cover.png";
        anchor.click();
        this.showToast("封面已下载");
      };
      image.onerror = () => this.showToast("封面下载失败");
      image.src = this.coverPreviewSrc;
    },

    downloadConfig() {
      const payload = {
        mode: this.textMode,
        provider: "volcengine",
        singleText: this.singleText,
        timelineTexts: this.segments.map((segment) => segment.text),
        timelineDurations: this.segments.map((segment) => this.cleanSeconds(segment.seconds)),
        prompt: this.prompt,
        duration: this.totalDuration,
        topTitle: this.topTitle,
        topSubtitle: this.topSubtitle,
        brandName: this.brandName,
        brandSubtitle: this.brandSubtitle,
        watermarkText: this.watermarkText,
        mainFontKey: this.mainFontKey,
        mainTextColor: this.mainTextColor,
        mainTextSize: this.clampMainTextSize(this.mainTextSize),
        mainTextAlign: this.normalizeMainTextAlign(this.mainTextAlign),
        mainTextX: this.clampPercent(this.mainTextX),
        mainTextY: this.clampPercent(this.mainTextY),
        textTransition: this.textTransition,
        backgroundEffect: this.backgroundEffect,
        particleStyle: this.particleStyle,
        backgroundGenerateCount: this.clampBackgroundGenerateCount(this.backgroundGenerateCount),
        backgroundName: this.backgroundName,
        backgroundPath: this.backgroundPath,
        backgroundImages: this.backgroundImages,
        coverName: this.coverName,
        coverText: this.coverText,
        coverFontSize: this.coverFontSize,
        coverTextX: this.coverTextX,
        coverTextY: this.coverTextY,
        coverImageRipple: this.coverImageRipple,
        coverRippleStrength: this.coverRippleStrength,
      };
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      window.ArgoCommon.downloadBlob(blob, "dao-video-settings.json");
    },

    resetAll() {
      this.textMode = "timeline";
      this.provider = "volcengine";
      this.backgroundSource = "api";
      this.singleText = this.defaultText;
      this.bulkText = this.defaultText.replace(/\n/g, "，");
      this.prompt = this.defaultPrompt;
      this.singleDuration = 6;
      this.topTitle = this.defaultTopTitle;
      this.topSubtitle = this.defaultTopSubtitle;
      this.brandName = this.defaultBrandName;
      this.brandSubtitle = this.defaultBrandSubtitle;
      this.watermarkText = this.defaultWatermarkText;
      this.outputId = "direct_test";
      this.backgroundRatio = "9:16";
      this.coverRatio = "9:16";
      this.mainFontKey = "songti";
      this.mainTextColor = "#F5F4EF";
      this.mainTextSize = 44;
      this.mainTextAlign = "center";
      this.mainTextX = 50;
      this.mainTextY = 44.5;
      this.textTransition = "fade";
      this.backgroundEffect = "zoom-in";
      this.particleStyle = "ember";
      this.backgroundGenerateCount = 3;
      this.coverPrompt = "安静书店封面，柔和电影光，留白适合文字，无文字，无水印，竖版 9:16";
      this.coverText = this.defaultTopTitle;
      this.coverDuration = 2;
      this.coverFontKey = "songti";
      this.coverTextColor = "#F5F1E7";
      this.coverFontSize = 64;
      this.coverTextX = 50;
      this.coverTextY = 42;
      this.coverImageRipple = true;
      this.coverRippleStrength = 55;
      this.motionEnabled = true;
      this.particlesEnabled = true;
      this.clearBackground();
      this.clearCover();
      this.resetSegments();
      this.statusLabel = "Ready";
      this.statusText = "已重置为默认参数";
      this.runNote = "会优先连接本地生成服务，并在生成完成后返回视频与封面。";
      this.syncImageSizes();
    },

    togglePreviewWidth() {
      const phone = document.querySelector("#phone");
      if (!phone) return;
      phone.style.width = phone.style.width === "390px" ? "" : "390px";
    },

    showToast(message) {
      this.toastText = message;
      this.toastVisible = true;
      window.clearTimeout(this.toastTimer);
      this.toastTimer = window.setTimeout(() => {
        this.toastVisible = false;
      }, 1600);
    },

    refreshIcons() {
      this.$nextTick(() => {
        window.lucide?.createIcons({ attrs: { width: 18, height: 18, "stroke-width": 1.8 } });
      });
    },

    settingsSnapshot(includeInlineBackground = true) {
      return {
        textMode: this.textMode,
        provider: "volcengine",
        backgroundSource: this.backgroundSource,
        singleText: this.singleText,
        bulkText: this.bulkText,
        prompt: this.prompt,
        singleDuration: this.singleDuration,
        topTitle: this.topTitle,
        topSubtitle: this.topSubtitle,
        brandName: this.brandName,
        brandSubtitle: this.brandSubtitle,
        watermarkText: this.watermarkText,
        outputId: this.outputId,
        arkApiKey: this.arkApiKey,
        imageSize: this.imageSize,
        backgroundRatio: this.backgroundRatio,
        customRatioW: this.customRatioW,
        customRatioH: this.customRatioH,
        mainFontKey: this.mainFontKey,
        mainTextColor: this.mainTextColor,
        mainTextSize: this.clampMainTextSize(this.mainTextSize),
        mainTextAlign: this.normalizeMainTextAlign(this.mainTextAlign),
        mainTextX: this.clampPercent(this.mainTextX),
        mainTextY: this.clampPercent(this.mainTextY),
        textTransition: this.textTransition,
        backgroundEffect: this.backgroundEffect,
        particleStyle: this.particleStyle,
        backgroundGenerateCount: this.clampBackgroundGenerateCount(this.backgroundGenerateCount),
        motionEnabled: this.motionEnabled,
        particlesEnabled: this.particlesEnabled,
        segments: this.segments,
        background: {
          dataUrl: includeInlineBackground ? this.backgroundDataUrl : "",
          url: this.backgroundUrl,
          path: this.backgroundPath,
          name: this.backgroundName,
          provider: this.backgroundProvider,
        },
        backgroundImages: includeInlineBackground ? this.backgroundImages : this.backgroundImages.map((item) => ({ ...item, dataUrl: "" })),
        coverSource: this.coverSource,
        coverPrompt: this.coverPrompt,
        coverRatio: this.coverRatio,
        coverCustomRatioW: this.coverCustomRatioW,
        coverCustomRatioH: this.coverCustomRatioH,
        coverText: this.coverText,
        coverDuration: this.coverDuration,
        coverFontKey: this.coverFontKey,
        coverTextColor: this.coverTextColor,
        coverFontSize: this.coverFontSize,
        coverTextX: this.coverTextX,
        coverTextY: this.coverTextY,
        coverImageRipple: this.coverImageRipple,
        coverRippleStrength: this.coverRippleStrength,
        cover: {
          dataUrl: includeInlineBackground ? this.coverDataUrl : "",
          url: this.coverUrl,
          path: this.coverPath,
          name: this.coverName,
          provider: this.coverProvider,
        },
      };
    },

    saveSettings() {
      if (!this.ready) return;
      try {
        window.ArgoCommon.writeStorage(STORAGE_KEY, this.settingsSnapshot(true));
      } catch {
        try {
          window.ArgoCommon.writeStorage(STORAGE_KEY, this.settingsSnapshot(false));
        } catch {
          this.statusLabel = "Storage";
          this.statusText = "浏览器存储空间不足，背景图未持久化";
        }
      }
    },

    restoreSettings() {
      try {
        const saved = window.ArgoCommon.readStorage(STORAGE_KEY, null);
        if (!saved) return;
        const savedBrandName = saved.brandName === "小岛书店" ? this.defaultBrandName : saved.brandName;
        Object.assign(this, {
          textMode: saved.textMode ?? this.textMode,
          provider: "volcengine",
          backgroundSource: saved.backgroundSource ?? this.backgroundSource,
          singleText: saved.singleText ?? this.singleText,
          bulkText: saved.bulkText ?? this.bulkText,
          prompt: saved.prompt ?? this.prompt,
          singleDuration: this.cleanSeconds(saved.singleDuration ?? this.singleDuration),
          topTitle: saved.topTitle ?? this.topTitle,
          topSubtitle: saved.topSubtitle ?? this.topSubtitle,
          brandName: savedBrandName ?? this.brandName,
          brandSubtitle: saved.brandSubtitle ?? this.brandSubtitle,
          watermarkText: saved.watermarkText ?? this.watermarkText,
          outputId: saved.outputId ?? this.outputId,
          arkApiKey: saved.arkApiKey ?? "",
          imageSize: saved.imageSize ?? this.imageSize,
          backgroundRatio: saved.backgroundRatio ?? this.backgroundRatio,
          customRatioW: saved.customRatioW ?? this.customRatioW,
          customRatioH: saved.customRatioH ?? this.customRatioH,
          mainFontKey: saved.mainFontKey ?? this.mainFontKey,
          mainTextColor: saved.mainTextColor ?? this.mainTextColor,
          mainTextSize: this.clampMainTextSize(saved.mainTextSize ?? this.mainTextSize),
          mainTextAlign: this.normalizeMainTextAlign(saved.mainTextAlign ?? this.mainTextAlign),
          mainTextX: this.clampPercent(saved.mainTextX ?? this.mainTextX),
          mainTextY: this.clampPercent(saved.mainTextY ?? this.mainTextY),
          textTransition: saved.textTransition ?? this.textTransition,
          backgroundEffect: saved.backgroundEffect ?? this.backgroundEffect,
          particleStyle: saved.particleStyle ?? this.particleStyle,
          backgroundGenerateCount: this.clampBackgroundGenerateCount(saved.backgroundGenerateCount ?? this.backgroundGenerateCount),
          motionEnabled: saved.motionEnabled ?? this.motionEnabled,
          particlesEnabled: saved.particlesEnabled ?? this.particlesEnabled,
          coverSource: saved.coverSource ?? this.coverSource,
          coverPrompt: saved.coverPrompt ?? this.coverPrompt,
          coverRatio: saved.coverRatio ?? this.coverRatio,
          coverCustomRatioW: saved.coverCustomRatioW ?? this.coverCustomRatioW,
          coverCustomRatioH: saved.coverCustomRatioH ?? this.coverCustomRatioH,
          coverText: saved.coverText ?? this.coverText,
          coverDuration: this.cleanSeconds(saved.coverDuration ?? this.coverDuration),
          coverFontKey: saved.coverFontKey ?? this.coverFontKey,
          coverTextColor: saved.coverTextColor ?? this.coverTextColor,
          coverFontSize: Math.max(18, Math.min(96, Number(saved.coverFontSize ?? this.coverFontSize) || 64)),
          coverTextX: this.clampPercent(saved.coverTextX ?? this.coverTextX),
          coverTextY: this.clampPercent(saved.coverTextY ?? this.coverTextY),
          coverImageRipple: saved.coverImageRipple ?? saved.coverTextRipple ?? this.coverImageRipple,
          coverRippleStrength: Math.max(0, Math.min(100, Number(saved.coverRippleStrength ?? this.coverRippleStrength) || 0)),
        });
        if (Array.isArray(saved.segments) && saved.segments.length) {
          this.segments = saved.segments.map((segment, index) => ({
            id: segment.id || Date.now() + index,
            text: String(segment.text || ""),
            seconds: this.cleanSeconds(segment.seconds || 2),
          }));
        }
        if (!this.incomingBackground && Array.isArray(saved.backgroundImages) && saved.backgroundImages.length) {
          this.applyBackgroundImages(saved.backgroundImages, saved.backgroundImages[0]?.provider || "local");
        }
        if (!this.incomingBackground && !this.backgroundImages.length && saved.background && (saved.background.dataUrl || saved.background.url || saved.background.path)) {
          this.applyBackground({
            dataUrl: saved.background.dataUrl || "",
            url: saved.background.url || "",
            path: saved.background.path || "",
            name: saved.background.name || "",
            provider: saved.background.provider || "",
          });
        }
        if (saved.cover && (saved.cover.dataUrl || saved.cover.url || saved.cover.path)) {
          this.applyCover({
            dataUrl: saved.cover.dataUrl || "",
            url: saved.cover.url || "",
            path: saved.cover.path || "",
            name: saved.cover.name || "",
            provider: saved.cover.provider || "",
          });
        }
      } catch {
        window.ArgoCommon.removeStorage(STORAGE_KEY);
      }
    },

    transferredBackgroundFromSearch() {
      return this.incomingBackground;
    },

    applyTransferredBackground() {
      const queryPayload = this.transferredBackgroundFromSearch();
      if (queryPayload) {
        this.applyBackground(queryPayload);
        this.statusLabel = "Loaded";
        this.statusText = "已从背景页覆盖当前背景图";
        window.ArgoCommon.removeStorage(TRANSFER_BACKGROUND_KEY);
        window.history.replaceState({}, "", `${window.location.pathname}${window.location.hash || ""}`);
        return;
      }
      try {
        const payload = window.ArgoCommon.readStorage(TRANSFER_BACKGROUND_KEY, null);
        if (!payload) return;
        if (payload?.dataUrl || payload?.url || payload?.path) {
          this.applyBackground({
            dataUrl: payload.dataUrl || "",
            url: payload.url || "",
            path: payload.path || "",
            name: payload.name || "dao-background.png",
            provider: payload.provider || "api",
          });
          this.statusLabel = "Loaded";
          this.statusText = "已从背景页载入背景图";
        }
        window.ArgoCommon.removeStorage(TRANSFER_BACKGROUND_KEY);
      } catch {
        window.ArgoCommon.removeStorage(TRANSFER_BACKGROUND_KEY);
      }
    },
  };
}
