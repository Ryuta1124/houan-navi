"""data/raw/*.json の法案を Claude でやさしく解説し、data/explained/<id>.json に保存する。

使い方:  python scripts/explain.py            # まだ解説のない法案だけ
         python scripts/explain.py --force    # すべて作り直す
         python scripts/explain.py --only 222-kakuho-222-15

認証:    ant auth login   # または環境変数 ANTHROPIC_API_KEY
"""
import argparse
import json
import sys
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "explained"
MODEL = "claude-opus-5-5"
PROMPT_VERSION = 1

CATEGORIES = [
    "くらし", "働く", "お金・税金", "医療・福祉", "子ども・教育", "安全・治安",
    "環境・エネルギー", "経済・産業", "交通・物流", "公務員・国の仕組み",
    "外交・防衛", "司法・法律", "地方・選挙", "デジタル・通信",
]

SYSTEM = """あなたは、政治に詳しくない人に日本の法律をやさしく説明する解説者です。
読者は中学生〜社会人。政治や法律の知識はありません。

守ること:
- 与えられた資料（法案本文・提出理由・国会での発言・会派の賛否）に書かれていることだけを根拠にする。資料にないこと（具体的な金額、人数、施行日など）を推測で書かない。わからないことは「資料からはわかりません」と書く。
- 中立を守る。賛成・反対どちらにも肩入れしない。「期待される変化」と「心配されている点」は同じくらい丁寧に書く。
- 「心配されている点」は、国会での発言や反対した会派があれば、それを根拠に書く（誰の意見かを書く）。反対がなく全会一致なら、そのことを書いたうえで、制度上一般的に考えられる注意点を控えめに書き、推測であることを明示する。
- 専門用語はなるべく使わない。使うときは用語集で説明する。
- 一文を短く。です・ます調。
- 法案名の「〜の一部を改正する法律案」は、成立したので「〜法（改正）」のように自然に呼んでよい。"""

SCHEMA = {
    "type": "object",
    "properties": {
        "short_title": {"type": "string", "description": "15〜25字程度の親しみやすい呼び名。例: 「警察がネット上の犯行連絡を調べられるように」"},
        "one_liner": {"type": "string", "description": "この法律をひとことで（60字以内）"},
        "summary": {"type": "string", "description": "何が決まったのかを3〜5文で"},
        "background": {"type": "string", "description": "なぜこの法律が必要になったのか（2〜4文）"},
        "changes": {"type": "array", "items": {"type": "string"}, "description": "具体的に何が変わるか。箇条書き2〜5個"},
        "who_affected": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "who": {"type": "string", "description": "例: 会社員、学生、国家公務員、被害者 など"},
                    "impact": {"type": "string"},
                },
                "required": ["who", "impact"],
                "additionalProperties": False,
            },
        },
        "expected_changes": {"type": "array", "items": {"type": "string"}, "description": "社会にどんな良い変化が期待されているか。2〜4個"},
        "concerns": {"type": "array", "items": {"type": "string"}, "description": "心配されている点・反対意見。誰の意見かも書く。1〜4個"},
        "effective": {"type": "string", "description": "いつから効力をもつか（附則に書かれた施行時期をやさしく）"},
        "closeness": {"type": "string", "enum": ["身近", "一部の人に関係", "制度の内側"], "description": "多くの人の日常に関わるなら身近、特定の職業・立場の人なら一部の人に関係、行政や国会の手続きの話なら制度の内側"},
        "categories": {"type": "array", "items": {"type": "string", "enum": CATEGORIES}, "description": "1〜2個"},
        "glossary": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"term": {"type": "string"}, "meaning": {"type": "string"}},
                "required": ["term", "meaning"],
                "additionalProperties": False,
            },
            "description": "むずかしい言葉の説明。0〜4個",
        },
    },
    "required": [
        "short_title", "one_liner", "summary", "background", "changes", "who_affected",
        "expected_changes", "concerns", "effective", "closeness", "categories", "glossary",
    ],
    "additionalProperties": False,
}


def build_material(r: dict) -> str:
    parts = [
        f"# 法案名\n{r['title']}",
        f"# 種類\n{r['kind']}（提出者: {r.get('proposer') or '不明'}）",
        f"# 審議\n衆議院可決: {r.get('shu_passed')} / 参議院可決: {r.get('san_passed')}",
        f"# 衆議院での会派の態度\n{r.get('shu_attitude') or '不明'}\n"
        f"賛成: {'、'.join(r.get('shu_for') or []) or '不明'}\n"
        f"反対: {'、'.join(r.get('shu_against') or []) or 'なし'}",
    ]
    for m in r.get("minutes", []):
        parts.append(
            f"# 国会での発言（{m['role']}） {m['date']} {m['house']} {m['meeting']} "
            f"{m['speaker']}（{m.get('group') or '所属不明'}）\n{m['speech']}"
        )
    parts.append(f"# 法案本文（提出時）\n{r['text']}")
    return "\n\n".join(parts)


def explain(client: anthropic.Anthropic, r: dict) -> dict:
    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=64000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={
            "effort": "high",
            "format": {"type": "json_schema", "schema": SCHEMA},
        },
        system=SYSTEM,
        messages=[{
            "role": "user",
            "content": build_material(r) + "\n\n上の資料をもとに、この成立した法律を解説してください。",
        }],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason != "end_turn":
        raise RuntimeError(f"stop_reason={msg.stop_reason} {getattr(msg, 'stop_details', None)}")
    text = next(b.text for b in msg.content if b.type == "text")
    data = json.loads(text)
    data["_meta"] = {
        "model": msg.model,
        "prompt_version": PROMPT_VERSION,
        "input_tokens": msg.usage.input_tokens,
        "output_tokens": msg.usage.output_tokens,
    }
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    client = anthropic.Anthropic()
    failed = 0
    for path in sorted(RAW_DIR.glob("*.json")):
        r = json.loads(path.read_text(encoding="utf-8"))
        if args.only and r["id"] != args.only:
            continue
        out = OUT_DIR / path.name
        if out.exists() and not args.force:
            continue
        print(f"- {r['id']} {r['title']}", flush=True)
        try:
            data = explain(client, r)
        except anthropic.RateLimitError as e:
            print(f"  rate limited, stopping: {e}", file=sys.stderr)
            failed += 1
            break
        except anthropic.APIStatusError as e:
            print(f"  API error {e.status_code}: {e.message}", file=sys.stderr)
            failed += 1
            continue
        except anthropic.APIConnectionError as e:
            print(f"  connection error: {e}", file=sys.stderr)
            failed += 1
            continue
        except (RuntimeError, json.JSONDecodeError, StopIteration) as e:
            print(f"  failed: {e}", file=sys.stderr)
            failed += 1
            continue
        out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        m = data["_meta"]
        print(f"  ok ({m['input_tokens']} in / {m['output_tokens']} out)")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
