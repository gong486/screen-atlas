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

默认服务仅监听回环地址。注册信息、登录会话和片单保存在 `local/accounts.sqlite3`，不提交到 Git。密码使用独立随机盐和 PBKDF2-HMAC-SHA256 处理。访客记录留在当前浏览器的本地存储，换端口会使用另一份访客记录。公网模式需要额外配置。[查看部署指南](deploy.md)

## 作品详情与观看入口

当前索引有 41,840 个作品 ID，与详情文件一一对应。完整收录的梗概和人物信息分成每块 128 部的 gzip 数据，按 ID 从映射表定位，读取详情时只需解压相应区块。列表使用短摘要，详情页使用源数据中可获得的长版本。

| 字段 | 含该字段的作品数 |
| --- | ---: |
| 至少一份剧情简介 | 41,840 |
| 中文简介 | 17,857 |
| 片长或单集时长 | 39,496 |
| 演员、导演、主创至少有一项 | 33,075 |
| 演员名单 | 25,532 |
| 外部演职员资料页 | 40,715 |
| 至少一个平台作品页 | 16,330 |

演职资料来自片库快照，可能只包含部分演员或主创。缺少名单时可到对应 TMDB、IMDb、豆瓣页面或 IMDb 检索页继续查看。剧集通常展示创作者和总集数。原文资料、翻译与海报的覆盖范围不同。

平台链接来自历史片目、官网字段与番组播出资料。程序限制主机名和路径格式，并移除无关查询参数。作品页可能已下架、区域受限或要求会员，不能视作实时可用的播放证明。每部作品还提供正规平台搜索或 JustWatch 美国区可用性查询。当前没有定期抓取地区版权变化。

## 使用自己的长简介

`metadata.pack_details(records, folder)` 接收以作品 ID 为键的字典和输出目录。每部可提供 `synopsis`、`synopsis_zh`、`original_title`、`region`、整数分钟数 `runtime`、`episodes`，以及字符串数组 `cast`、`directors`、`creators`、`pages`。替换片库时一并更换 `index.json.gz`、`details.json.gz`、`details-map.json.gz`，避免同一 ID 关联到旧作品。

项目采用 [The Movies Dataset](https://www.kaggle.com/datasets/rounakbanik/the-movies-dataset) 的演职数据和系列信息，辅以 [Netflix](https://www.kaggle.com/datasets/shivamb/netflix-shows)、[Amazon Prime](https://www.kaggle.com/datasets/shivamb/amazon-prime-movies-and-tv-shows)、[Disney+](https://www.kaggle.com/datasets/shivamb/disney-movies-and-tv-shows) 等片目。其余来源见 [README](../README.md)。各来源的许可和署名要求需分别核实。

部分旧海报地址会拒绝外部请求。日推与关联推荐会优先考虑海报来源可用的作品，检索时仍保留这些片目，图片加载失败时显示片名。

## 双语资料与海报核对

`data/editions.json.gz` 按作品编号补充片名、系列名、简介节选和备用图片。文件的 `index_sha256` 绑定原始压缩索引。更新索引后，旧补充文件不会生效。新版本应整套更新，保留稳定的作品编号，避免片单失效。补充文件中不含用户数据。

- 本次核对优先按豆瓣、IMDb、TMDB 等作品编号关联资料，参考 [Wikidata](https://www.wikidata.org/wiki/Property:P4529) 的公开关联和片名。缺少编号时，部分图片按同年、规范化片名或别名一致且候选唯一的方式匹配，仍可能有误。
- `zh_source` 和 `en_source` 分别标记机器翻译（mt）、AI 建议（ai）、原片库暂译（provisional）、音译（roman）和别名（alias）。未标记的名字来自片库、资料补充或人工整理，地区译名会有差异。英文模式可能保留拉丁字母原名。演职员姓名、用户短评和自定义片单保留原文。
- `plot_mt` 记录机翻节选的目标语言。片名机翻和剧情机翻各自标注。使用 [Argos Translate](https://github.com/argosopentech/argos-translate) 离线生成补充资料，运行应用时无需安装模型。机翻可能误解人名、专有名词和剧情，详情页可展开原文。
- 加载海报时优先读取本地缩略图。外部海报失效或超时后，浏览器会尝试可用的其他来源或尺寸，再考虑标注为剧照的背景图。搜索不会因图片失效而丢掉作品。自备有权使用的图片可以放在外部目录下的 `web/posters/<work_id>.jpg`，并通过 `python server.py --media 目录路径` 启动。
- 执行 `python audit_catalog.py` 检查片名、译名标记和图片来源。用 `python audit_catalog.py --media 目录路径 --report local/posters.csv` 导出仅剩已知不稳定图源、没有本地缩略图的作品。报告只检查元数据和本地文件，网络可用性需要浏览器单独验证。
