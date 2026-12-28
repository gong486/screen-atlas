# 索引与本地媒体

## 构建片库

输入为 UTF-8 JSON 数组，每条作品使用稳定且唯一的 ID。ID 以 `jw_` 开头，后面是小写英文字母和数字，例如 `jw_tm1234`。电影、剧集和表现形式组合为真人电影、真人剧集、动画电影、动画剧集四类。

```json
[
  {
    "work_id": "jw_tm1234",
    "title": "The Last Platform",
    "synopsis": "A railway worker discovers a time loop at a deserted station.",
    "genres": ["scifi", "drama"],
    "category": "真人电影",
    "year": 2023,
    "people": {"director": [], "cast": []},
    "region": "CN",
    "imdb_score": 7.1,
    "tmdb_score": 7.0,
    "imdb_votes": 120
  }
]
```

这是用于说明字段的虚构条目。别名文件是作品 ID 到字符串列表的映射，例如 `{"jw_tm1234":["末班站台"]}`。片库中的英语简介用于提取词项，中文名和别名用于搜索。

```bash
python features.py works.json --aliases aliases.json --out custom.json.gz
```

服务默认读取 `data/index.json.gz`。更换索引时，记得一起更新 `web/app.js` 的四个快捷入口，重新运行 `benchmark.py`。内置实验使用每类 10 个起点，需要每类至少 10 部作品。历史盲测仅适用于原实验。

## 可选的本地媒体

```text
media/
  backend/data/works.json
  web/l10n.js
  web/posters/<work_id>.jpg
```

`l10n.js` 的格式为 `window.SCREEN_L10N = {"works":{"jw_tm1234":{"title_zh":"末班站台","synopsis_zh":"……"}}};`。程序只解析等号后的 JSON。传入 `--translations media/web/l10n.js` 可以在构建索引时使用这些译名。

运行 `python server.py --media media` 后，服务根据作品 ID 查找原文、译文和已有图片。缺少海报时继续使用几何封面。媒体文件不会改变推荐排序。只使用有权展示的内容，向他人提供服务前另行确认数据授权。
