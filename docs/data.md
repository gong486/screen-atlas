# 索引与本地媒体

## 构建片库

输入为 UTF-8 JSON 数组，每条作品使用稳定且唯一的 ID。ID 以 `jw_` 开头，后面是小写英文字母和数字，例如 `jw_tm1234`。电影、剧集和表现形式组合为真人电影、真人剧集、动画电影、动画剧集四类。

```json
[
  {
    "work_id": "jw_tm1234",
    "zh": "末班站台",
    "aliases": ["终点站台"],
    "series": "",
    "cover": "",
    "zh_plot": "一名铁路工人发现，自己总在同一座废弃车站醒来。",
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

服务默认读取 `data/index.json.gz`。用自己的片库替换时，重新运行 `python benchmark.py` 生成对照数据。每类至少需要 10 部作品才能做分层抽样。

索引构建接收已经合并的作品记录。当前快照优先按 IMDb 编号匹配已有片目，再参考标准化标题、年份和电影或剧集类型。没有共同编号的跨语言记录仍可能重名或重复。系列来自片源提供的合集名、标题规则和人工别名。自定义片库中，让同系列各部使用相同的 `series` 字符串即可。

`cover` 可填写 TMDB、Metahub、TVmaze 或豆瓣图片的 HTTPS 地址。插入本地海报时，路径为 `web/posters/<work_id>.jpg`。也可用 `python server.py --media media` 指定附加目录，程序会优先查找 `media/web/posters/<work_id>.jpg`。没有本地文件时才请求远程海报。图片加载失败仍可通过片名打开简介。缩略图和译文齐全的作品优先进入每日精选。

## 本地数据

默认服务仅监听回环地址。注册信息、登录会话和片单保存在 `local/accounts.sqlite3`，不提交到 Git。密码使用独立随机盐和 PBKDF2-HMAC-SHA256 处理。访客记录留在当前浏览器的本地存储，换端口会使用另一份访客记录。这个版本供本机使用，不直接作为公网账号服务部署。
