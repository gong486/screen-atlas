import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from features import motifs
from metadata import Details, destinations, official, pack_details


class TitleData(unittest.TestCase):
    def test_lazy_blocks(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            pack_details({f"jw_tm{i}": {"synopsis": str(i)} for i in range(300)}, root)
            items = Details(root)
            for i in [14, 234, 0, 190, 124, 299]:
                value = items.get({"work_id": f"jw_tm{i}", "title": "A"})
                self.assertEqual(value["synopsis"], str(i))
            self.assertLessEqual(items.block.cache_info().misses, 3)

    def test_official_route_sanitization(self):
        self.assertIsNone(official("https://v.qq.com.unrelated.invalid/x/cover/title.html"))
        self.assertIsNone(official("https://v.qq.com/redirect"))
        self.assertIsNone(official("https://m.miguvideo.com/mgs/msite/prd/detail.html"))
        page = official("http://v.qq.com/x/cover/title.html?ptag=ref")
        self.assertEqual(page["url"], "https://v.qq.com/x/cover/title.html")

    def test_platform_search(self):
        title = "A & B / 爱情"
        links = destinations({"title": title})
        self.assertTrue(all(p["kind"] != "official" for p in links))
        self.assertEqual(parse_qs(urlsplit(links[0]["url"]).query)["q"], [title])
        self.assertEqual(links[-1]["kind"], "availability")

    def test_full_entry(self):
        item = Details().get({"work_id": "jw_tm92641", "title": "Inception", "zh": "盗梦空间"})
        self.assertEqual(item["runtime"], 148)
        self.assertIn("Christopher Nolan", item["directors"])
        self.assertIn("Leonardo DiCaprio", item["cast"])
        self.assertGreater(len(item["synopsis_zh"]), 200)
        self.assertTrue(any(x["kind"] == "official" for x in item["watch"]))

    def test_metaphorical_nightmares(self):
        for text in ("The city turns into a waking nightmare.", "战争变成了一场噩梦。"):
            self.assertNotIn("梦境与潜意识", motifs(text, ["scifi"]))
        self.assertIn(
            "梦境与潜意识", motifs("She has recurring nightmares about an alien city.", ["scifi"])
        )

    def test_chinese_plot(self):
        tags = motifs("侦探追查连环杀手，却陷入了时间循环。", ["scifi"])
        self.assertIn("时间旅行", tags)
        self.assertIn("犯罪调查", tags)
