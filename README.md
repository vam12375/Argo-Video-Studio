# 批量文案视频生成器

这个工具生成竖版文案短视频：顶部标题、底部品牌/logo 固定，中间文案可直接输入；后续也可以用 CSV 批量生成。背景可以用本地图片，也可以接生图 API。

## 安装依赖

```powershell
python -m pip install -r requirements.txt
```

## 启动前端和后端

现在页面的“运行生成”按钮需要本地后端：

```powershell
python server.py
```

启动后打开：

```text
http://127.0.0.1:8787/index.html
```

点击页面里的“运行生成”，后端会调用 `batch_video.py` 并把视频输出到 `output/`。

## 直接输入文案生成

最简单的方式：

```powershell
python batch_video.py --text "你给我带来的欢乐\n让我未来的一切际遇\n都相形见绌" --out output
```

指定背景提示词：

```powershell
python batch_video.py --text "人的脆弱和坚强都超乎自己的想象。" --prompt "蓝紫色远山和雾气，安静，柔和，书店文案背景" --out output
```

使用本地背景图：

```powershell
python batch_video.py --text "有些路，只能一个人慢慢走。" --background "D:/path/to/background.jpg" --out output
```

从文本文件读取文案：

```powershell
python batch_video.py --text-file input.txt --out output
```

不加 `--text` 和 `--csv` 时，程序会让你在命令行里粘贴多行文案，输入空行结束。

## CSV 批量生成

每行导出一个视频：

```powershell
python batch_video.py --csv inputs/sample.csv --config config.sample.json --out output --mode batch
```

按 CSV 顺序合成一条长视频：

```powershell
python batch_video.py --csv inputs/sample.csv --config config.sample.json --out output --mode sequence
```

## CSV 字段

- `id`：输出文件名的一部分。
- `bg_prompt`：背景图提示词。
- `center_text`：中间主文案，支持 `\n` 换行。
- `duration_seconds`：单段时长，可为空，默认读配置。
- `background_path`：可选。本地背景图路径，有它时优先使用本地图片。

## 接生图 API

默认配置里的 `image_api.provider` 是 `none`，会用提示词生成可预览的渐变背景，先跑通流程。

如果要在页面里用火山引擎生图：

1. 启动后端：`python server.py`。
2. 打开页面，在“生图模式”选择“火山引擎”。
3. 在页面里填写火山方舟 API Key，或先在启动后端的 PowerShell 里设置环境变量：

```powershell
$env:ARK_API_KEY="你的火山方舟 API Key"
python server.py
```

当前默认火山配置：

- 接口：`https://ark.cn-beijing.volces.com/api/v3/images/generations`
- 模型：`doubao-seedream-5-0-260128`
- 输出：`1440x2560`，`response_format=b64_json`

命令行直接调用也可以这样写：

```powershell
$env:ARK_API_KEY="你的火山方舟 API Key"
python batch_video.py --provider volcengine --text "有些路，只能一个人慢慢走。" --prompt "雨夜窗边，玻璃水痕，低饱和电影感" --out output
```

如果要用 OpenAI 生图：

1. 把 `config.sample.json` 里的 `image_api.provider` 改成 `openai`。
2. 设置环境变量：

```powershell
$env:OPENAI_API_KEY="你的 API Key"
```

3. 再运行批处理命令。

同一个提示词会缓存到 `cache/backgrounds/`，重复生成时不会再次调用 API。

## 常改的位置

- 画幅：`canvas.width` / `canvas.height`
- 视频时长：`canvas.duration_seconds`
- 固定顶部文案：`template.top_title` / `template.top_subtitle`
- 中间文案位置：`template.main_box`
- 底部品牌：`template.brand_name` / `template.brand_subtitle`
- logo：`template.logo_path`
- 背景暗度：`template.overlay_opacity`
- 颗粒火光：`motion.particles`
