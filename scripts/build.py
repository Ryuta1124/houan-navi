"""data/raw と data/explained をまとめて site/data/bills.json を作る。"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
EXP_DIR = ROOT / "data" / "explained"
OUT = ROOT / "site" / "data" / "bills.json"
JST = timezone(timedelta(hours=9))


def main():
    bills = []
    pending = []  # 成立したが、解説がまだのもの（名前だけ載せる）
    for path in RAW_DIR.glob("*.json"):
        r = json.loads(path.read_text(encoding="utf-8"))
        exp_path = EXP_DIR / path.name
        if not exp_path.exists():
            pending.append({"title": r["title"], "enacted": r.get("enacted"), "keika": r.get("sources", {}).get("keika")})
            continue
        e = json.loads(exp_path.read_text(encoding="utf-8"))
        e.pop("_meta", None)
        bills.append({
            "id": r["id"],
            "session": r["session"],
            "kind": r["kind"],
            "number": r["number"],
            "title": r["title"],
            "proposer": r.get("proposer"),
            "enacted": r.get("enacted"),
            "shu_passed": r.get("shu_passed"),
            "san_passed": r.get("san_passed"),
            "promulgated": r.get("promulgated"),
            "attitude": r.get("shu_attitude"),
            "for": r.get("shu_for", []),
            "against": r.get("shu_against", []),
            "sources": {
                **r.get("sources", {}),
                "minutes": [
                    {k: m[k] for k in ("role", "date", "house", "meeting", "speaker", "group", "url")}
                    for m in r.get("minutes", [])
                ],
            },
            **e,
        })
    bills.sort(key=lambda b: (b.get("enacted") or "", int(b["number"])), reverse=True)
    pending.sort(key=lambda p: p["enacted"] or "", reverse=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "updated": datetime.now(JST).strftime("%Y-%m-%d %H:%M"),
        "bills": bills,
        "pending": pending,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(bills)} bills, {len(pending)} pending -> {OUT}")


if __name__ == "__main__":
    main()
