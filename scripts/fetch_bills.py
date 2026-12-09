"""衆議院「議案の一覧」から成立した法案を集め、審議経過・本文・国会会議録を保存する。

使い方:  python scripts/fetch_bills.py            # 最新の国会
         python scripts/fetch_bills.py --session 221

出力:    data/raw/<id>.json  (法案ごとの素材)
"""
import argparse
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
BASE = "https://www.shugiin.go.jp/internet/itdb_gian.nsf/html/gian/"
KOKKAI_API = "https://kokkai.ndl.go.jp/api/speech"
UA = "houan-navi/0.1 (bill explainer; polite crawler)"

KIND_SLUG = {"衆法": "shuho", "参法": "sanho", "閣法": "kakuho"}


def get(url: str, encoding: str = "shift_jis", retries: int = 3) -> str:
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                data = r.read()
            time.sleep(1.0)  # 相手のサーバーに負担をかけない
            return data.decode(encoding, "replace")
        except Exception as e:  # noqa: BLE001
            if attempt == retries - 1:
                raise
            print(f"  retry {url}: {e}", file=sys.stderr)
            time.sleep(3 * (attempt + 1))
    raise RuntimeError("unreachable")


def text_of(fragment: str) -> str:
    t = re.sub(r"<[^>]+>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def parse_menu(page: str, session: str | None):
    """menu.htm（または kaiji###.htm）から、成立した法律案の行を取り出す。"""
    m = re.search(r"第(\d+)回国会", page)
    current = m.group(1) if m else None
    bills = []
    # caption ごとにテーブルを分ける
    for cap, body in re.findall(r"<caption[^>]*>(.*?)</caption>(.*?)</table>", page, re.S | re.I):
        kind = text_of(cap).replace("の一覧", "")
        if kind not in KIND_SLUG:
            continue  # 条約・承諾・決算などは対象外
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S | re.I):
            cells = [text_of(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S | re.I)]
            if len(cells) < 4 or cells[3] != "成立":
                continue
            links = re.findall(r'href="([^"]+)"', row, re.I)
            keika = next((l for l in links if "keika" in l), None)
            honbun = next((l for l in links if "honbun" in l), None)
            bills.append({
                "kind": kind,
                "submitted_session": cells[0],
                "number": cells[1],
                "title": cells[2],
                "status": cells[3],
                "keika_url": urllib.parse.urljoin(BASE, keika) if keika else None,
                "honbun_url": urllib.parse.urljoin(BASE, honbun) if honbun else None,
            })
    return current or session, bills


def parse_keika(page: str) -> dict:
    """審議経過ページの「項目 / 内容」表を辞書にする。"""
    out = {}
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S | re.I):
        cells = [text_of(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S | re.I)]
        if len(cells) == 2 and cells[0] != "項目":
            out[cells[0]] = cells[1]
    return out


def split_parties(v: str | None) -> list[str]:
    return [p.strip() for p in (v or "").split(";") if p.strip()]


def wareki_to_iso(v: str | None) -> str | None:
    """「令和 8年12月 2日」→ 2026-12-02"""
    if not v:
        return None
    m = re.search(r"令和\s*(\d+)年\s*(\d+)月\s*(\d+)日", v)
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    return f"{2018 + y:04d}-{mo:02d}-{d:02d}"


def fetch_bill_text(honbun_url: str) -> str:
    page = get(honbun_url)
    m = re.search(r'href="(\./houan/[^"]+)"', page, re.I)
    if not m:
        return ""
    body = get(urllib.parse.urljoin(honbun_url, m.group(1)))
    # 本文は「第二二二回」などの見出しから始まり、フッターの前で終わる
    t = html.unescape(re.sub(r"<[^>]+>", "", body))
    t = re.sub(r"\n\s*\n+", "\n", t)
    start = re.search(r"第[〇一二三四五六七八九十百]+回\n", t)
    end = t.find("ホームページについて")
    return t[start.start() if start else 0:end if end > 0 else None].strip()


CONCERN_WORDS = ("反対", "懸念", "危惧", "問題", "慎重")


def core_name(title: str) -> str:
    """「警察官職務執行法の一部を改正する法律案」→「警察官職務執行法」"""
    t = re.sub(r"(等?の一部を改正する法律案|に関する特別措置法案|法律案|法案)$", "", title)
    return t.split("及び")[0]


def search_speeches(any_words: str, session: str, limit: int = 30) -> list[dict]:
    params = {
        "any": any_words,
        "sessionFrom": session,
        "sessionTo": session,
        "maximumRecords": str(limit),
        "recordPacking": "json",
    }
    url = KOKKAI_API + "?" + urllib.parse.urlencode(params)
    try:
        data = json.loads(get(url, encoding="utf-8"))
        time.sleep(3)  # 会議録APIは連続アクセスに厳しいので間をあける
        return data.get("speechRecord", [])
    except Exception as e:  # noqa: BLE001
        print(f"  minutes failed: {e}", file=sys.stderr)
        return []


def excerpt(speech: str, key: str, words=CONCERN_WORDS, width=350, near=400, limit=3) -> str:
    """法案名のすぐ近くで懸念・反対に触れている部分だけ切り出す。"""
    spans = []
    for w in words:
        for m in re.finditer(w, speech):
            if key in speech[max(0, m.start() - near):m.end() + near]:
                spans.append((max(0, m.start() - width), m.end() + width))
    spans.sort()
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return " … ".join(speech[a:b] for a, b in merged[:limit])


def fetch_minutes(title: str, session: str) -> list[dict]:
    """国会会議録から、趣旨説明・賛成/反対討論・懸念を示した質疑を拾う。

    会議録の公開は審議から数週間遅れることがあるので、空でも正常。
    """
    core = core_name(title)
    key = core if len(core) >= 5 else title  # 「商法」のような短い名前は誤検出が多い
    seen, picked = set(), []
    records = search_speeches(title, session) + search_speeches(f"{key} 反対", session)
    for s in records:
        sid = s.get("speechID")
        if sid in seen or s.get("nameOfMeeting") == "議院運営委員会":
            continue
        seen.add(sid)
        sp = s.get("speech", "")
        head = sp[:300]
        if key not in sp or "一言御挨拶" in head:
            continue
        if (key in head and ("趣旨" in head or "提案理由" in head)
                and "附帯決議" not in head and "修正案" not in head and len(sp) > 400):
            role, body = "趣旨説明", sp[:6000]
        elif "反対の立場" in sp or "反対する立場" in sp:
            role, body = "反対討論", sp[:6000]
        elif "賛成の立場" in sp or "賛成する立場" in sp:
            role, body = "賛成討論", sp[:4000]
        else:
            body = excerpt(sp, key)
            if not body:
                continue
            role = "質疑・意見"
        picked.append({
            "role": role,
            "house": s.get("nameOfHouse"),
            "meeting": s.get("nameOfMeeting"),
            "date": s.get("date"),
            "speaker": s.get("speaker"),
            "group": s.get("speakerGroup"),
            "url": s.get("speechURL"),
            "speech": body,
        })
    order = {"趣旨説明": 0, "反対討論": 1, "賛成討論": 2, "質疑・意見": 3}
    picked.sort(key=lambda p: order[p["role"]])
    limits = {"趣旨説明": 1, "反対討論": 3, "賛成討論": 2, "質疑・意見": 4}
    out, counts = [], {}
    for p in picked:
        counts[p["role"]] = counts.get(p["role"], 0) + 1
        if counts[p["role"]] <= limits[p["role"]]:
            out.append(p)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", help="国会の回次（省略時は最新）")
    ap.add_argument("--refresh", action="store_true", help="保存済みの法案も取り直す")
    ap.add_argument("--minutes", action="store_true",
                    help="保存済みの法案の会議録だけ取り直す（会議録は数週間遅れて公開されるため）")
    args = ap.parse_args()

    menu_url = BASE + (f"kaiji{args.session}.htm" if args.session else "menu.htm")
    session, bills = parse_menu(get(menu_url), args.session)
    print(f"第{session}回国会: 成立 {len(bills)} 件")
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    for b in bills:
        bill_id = f"{session}-{KIND_SLUG[b['kind']]}-{b['submitted_session']}-{b['number']}"
        path = RAW_DIR / f"{bill_id}.json"
        if path.exists() and args.minutes and not args.refresh:
            record = json.loads(path.read_text(encoding="utf-8"))
            print(f"- {bill_id} 会議録と公布日を更新")
            record["minutes"] = fetch_minutes(b["title"], session)
            if b["keika_url"] and not record.get("promulgated"):
                keika = parse_keika(get(b["keika_url"]))
                record["keika"] = keika
                record["promulgated"] = wareki_to_iso(
                    next((v for k, v in keika.items() if k.startswith("公布年月日")), None))
            path.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
            continue
        if path.exists() and not args.refresh:
            continue
        print(f"- {bill_id} {b['title']}")
        keika = parse_keika(get(b["keika_url"])) if b["keika_url"] else {}
        text = fetch_bill_text(b["honbun_url"]) if b["honbun_url"] else ""
        minutes = fetch_minutes(b["title"], session)

        def date_of(key):
            return wareki_to_iso(next((v for k, v in keika.items() if k.startswith(key)), None))

        record = {
            "id": bill_id,
            "session": session,
            **{k: b[k] for k in ("kind", "submitted_session", "number", "title", "status")},
            "proposer": keika.get("議案提出者"),
            "shu_passed": date_of("衆議院審議終了年月日"),
            "san_passed": date_of("参議院審議終了年月日"),
            "promulgated": date_of("公布年月日"),
            "shu_attitude": keika.get("衆議院審議時会派態度"),
            "shu_for": split_parties(keika.get("衆議院審議時賛成会派")),
            "shu_against": split_parties(keika.get("衆議院審議時反対会派")),
            "sources": {"keika": b["keika_url"], "honbun": b["honbun_url"]},
            "keika": keika,
            "text": text,
            "minutes": minutes,
        }
        # 成立日 = 両院のうち遅いほうの可決日
        record["enacted"] = max(filter(None, [record["shu_passed"], record["san_passed"]]), default=None)
        path.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")

    print("done")


if __name__ == "__main__":
    main()
