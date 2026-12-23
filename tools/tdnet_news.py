#!/usr/bin/env python3
"""C-9 TDnet（適時開示情報閲覧サービス）から、表題に「優待」を含む発表を拾って tools/data/news.json に足す。

  python tools/tdnet_news.py              # 今日と昨日（日本時間）
  python tools/tdnet_news.py --days 7     # 7日前まで
  python tools/tdnet_news.py --dry-run    # 足さずに、拾った発表だけ出す
  python tools/tdnet_news.py --reclassify # 自動で足した行の種類を、いまの決め方で付け直す

載せるのは「発表日・会社・種類（表題から判断）・表題・PDF の URL」だけ。要約は自動では書かない
（手で書いた要約があれば、そのまま残す）。GitHub Actions（.github/workflows/tdnet-news.yml）から毎日動く。
"""
import argparse
import datetime
import html as htmllib
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pplib import DATA, ROOT, clean_tdnet_name, load_json, save_json, today_jst  # noqa: E402

BASE = "https://www.release.tdnet.info/inbs/"
UA = "Mozilla/5.0 (compatible; yutai-shirabe-news/1.0; +https://yutai-shirabe.com/operator.html)"

# 表題から種類を決める（上から順に当てはめる）
KIND_RULES = [
    # 「廃止の見送り」「新設の中止」などは、制度そのものの廃止・休止ではないので種類を決めない
    ("その他", r"(?:廃止|新設|導入|拡充|変更)の(?:見送り|取りやめ|取り止め|中止|撤回)"),
    ("廃止", r"廃止"),
    ("再開", r"再開|再導入"),
    ("拡充", r"変更（拡充）"),
    ("変更", r"一部変更|内容変更"),
    ("拡充", r"拡充|拡大|増額|充実"),
    ("新設", r"新設|導入|開始"),
    ("休止", r"休止|中止|停止|見送り|取りやめ|取り止め"),
    ("変更", r"変更|改定|見直し|修正"),
]
# 表題を「及び」「、」などで分け、「優待」を含む部分だけで種類を決める（「定款一部変更」「配当予想の修正」などに引っぱられない）
CLAUSE_SPLIT = re.compile(r"及び|および|並びに|ならびに|、|，")
# 優待の制度の発表でないもの・訂正などは拾わない
SKIP = re.compile(r"訂正|取消|延期のお知らせ|株主優待引当金|発送日|発送時期")


# 優待の全部ではなく、一部の品や使い方だけが止まる発表（改善案22 T-2）。「休止」にすると、会社の優待の全部が
# 止まった扱い（会社ページの断り・ランキングから外す）になるので「変更」にする
PARTIAL_STOP = re.compile(r"一部|クーポンの利用|利用の?一時停止|[「『][^」』]+[」』](?:の)?(?:進呈|贈呈|提供|配布|利用)")


def kind_of(title):
    target = "".join(c for c in CLAUSE_SPLIT.split(title) if "優待" in c) or title
    kind = next((k for k, rx in KIND_RULES if re.search(rx, target)), "その他")
    # 「（開示事項の経過）」は、前に出した発表の続き（日付や提携先の連絡など）なので種類を決めない。
    # ただし、廃止・休止（見送り）は会社ページの条件に関わるので、続きの発表でも種類を決める
    if re.match(r"[（(]開示事項の経過[）)]", title) and kind not in ("廃止", "休止"):
        return "その他"
    if kind == "休止" and PARTIAL_STOP.search(target):
        return "変更"
    return kind


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            raw = res.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    for enc in ("utf-8", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def text(s):
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", "", s))).strip()


def parse_list(page):
    """一覧の表の行から（時刻, コード, 社名, 表題, PDF の URL）を取り出す。"""
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S | re.I):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S | re.I)
        link = re.search(r'<a[^>]+href="([^"]+\.pdf)"[^>]*>(.*?)</a>', row, re.S | re.I)
        if len(cells) < 4 or not link:
            continue
        code5 = next((text(c) for c in cells if re.fullmatch(r"[0-9][0-9A-Z]{3}0", text(c))), None)
        if not code5:
            continue
        idx = [text(c) for c in cells].index(code5)
        name = text(cells[idx + 1]) if idx + 1 < len(cells) else ""
        out.append({"time": text(cells[0]), "code": code5[:4], "name": name,
                    "title": text(link.group(2)), "url": urllib.request.urljoin(BASE, link.group(1))})
    return out


def list_day(d):
    rows = []
    for n in range(1, 30):
        page = fetch(f"{BASE}I_list_{n:03d}_{d.strftime('%Y%m%d')}.html")
        if not page:
            break
        got = parse_list(page)
        if not got:
            break
        rows += got
        time.sleep(1)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=1, help="何日前までを見るか（0 なら今日だけ）")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--reclassify", action="store_true", help="自動で足した行（auto）の種類を、いまの決め方で付け直すだけ")
    args = ap.parse_args()

    if args.reclassify:
        path = DATA / "news.json"
        news = load_json(path, [])
        n = 0
        for e in news:
            if e.get("auto") and e.get("kind") != kind_of(e["title"]):
                print(f"  {e['date']} {e['code']} {e['kind']} → {kind_of(e['title'])}：{e['title']}")
                if not args.dry_run:
                    e["kind"] = kind_of(e["title"])
                n += 1
        if n and not args.dry_run:
            save_json(path, news)
        print(f"付け直した件数: {n}")
        return

    today = today_jst()
    found = []
    for i in range(args.days + 1):
        d = today - datetime.timedelta(days=i)
        rows = list_day(d)
        print(f"{d}: 発表 {len(rows)} 件")
        for r in rows:
            if "優待" in r["title"] and not SKIP.search(r["title"]):
                found.append((d.isoformat(), r))

    path = DATA / "news.json"
    news = load_json(path, [])
    known = {e.get("source_url") for e in news}
    added = 0
    for date, r in found:
        print(f"  {date} {r['code']} {r['name']}：{r['title']}")
        if r["url"] in known:
            continue
        e = {"date": date, "code": r["code"], "kind": kind_of(r["title"]), "title": r["title"],
             "summary": "", "source_url": r["url"], "source_label": "TDnet", "auto": True}
        if not (ROOT / f"c/{r['code']}.html").exists():
            e["name"] = clean_tdnet_name(r["name"])
        news.append(e)
        known.add(r["url"])
        added += 1
    if args.dry_run:
        print(f"足す候補: {added} 件（--dry-run なので足していません）")
        return
    if added:
        news.sort(key=lambda e: (e["date"], e["code"]), reverse=True)
        save_json(path, news)
    print(f"足した件数: {added}")


if __name__ == "__main__":
    main()
