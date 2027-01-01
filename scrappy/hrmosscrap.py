import re
import time

from . import boards

NAME = "HRMOS"
TENANTS_FILE = "data/hrmos.json"
TIME_LIMIT = 3 * 60 * 60
load_tenants = boards.load_named  # "slug", or "123456|Company"
PREFECTURES = dict(zip(
    "北海道 青森県 岩手県 宮城県 秋田県 山形県 福島県 茨城県 栃木県 群馬県 埼玉県 千葉県 東京都 神奈川県 新潟県 "
    "富山県 石川県 福井県 山梨県 長野県 岐阜県 静岡県 愛知県 三重県 滋賀県 京都府 大阪府 兵庫県 奈良県 和歌山県 "
    "鳥取県 島根県 岡山県 広島県 山口県 徳島県 香川県 愛媛県 高知県 福岡県 佐賀県 長崎県 熊本県 大分県 宮崎県 "
    "鹿児島県 沖縄県 ".split(),
    "Hokkaido Aomori Iwate Miyagi Akita Yamagata Fukushima Ibaraki Tochigi Gunma Saitama Chiba Tokyo "
    "Kanagawa Niigata Toyama Ishikawa Fukui Yamanashi Nagano Gifu Shizuoka Aichi Mie Shiga Kyoto Osaka "
    "Hyogo Nara Wakayama Tottori Shimane Okayama Hiroshima Yamaguchi Tokushima Kagawa Ehime Kochi Fukuoka "
    "Saga Nagasaki Kumamoto Oita Miyazaki Kagoshima Okinawa ".split()))


def fetch_jobs(tenant_info, offset=0):
    company, token = tenant_info["label"], tenant_info["token"]
    page_number = offset or 1
    try:
        page = boards.get(f"https://hrmos.co/pages/{token}/jobs", page=page_number).text
        if "の求人はありません" in page:  # "no open jobs"
            return boards.result([], 0)
        if "jsi-joblist" not in page:
            raise RuntimeError("unknown page")
        jobs = []
        for card in page.split("jsc-joblist-cassette\">")[1:]:
            link = re.search(r'href="(https://hrmos\.co/pages/[^"]+/jobs/[^"]+)"', card)
            title = re.search(r"<h2>(.*?)</h2>", card, re.S)
            if not link or not title:
                continue
            place = re.search(r'sg-tag-location">(.*?)</li>', card, re.S)
            address = boards.plain(place.group(1)) if place else ""  # a full street address
            job = boards.make_job(company, boards.plain(title.group(1)), link.group(1), location=address)
            if address:
                job["locations"] = [{"country": "JP", "city": city} for name, city in PREFECTURES.items()
                                    if name in address] or [{"country": "JP"}]
            jobs.append(job)
        done = f"?page={page_number + 1}\"" not in page
        return boards.result(jobs, None, done, None if done else page_number + 1)
    except Exception as e:
        return boards.failed_strict(e)


def add_descriptions(jobs, deadline=None):
    boards.add_descriptions(jobs, deadline or time.monotonic() + TIME_LIMIT, boards.posting_text, NAME)
