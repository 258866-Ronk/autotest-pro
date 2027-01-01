"""Review-first amount cases. No generated text is interpreted as YAML or SQL."""
import argparse
import getpass
import json
from pathlib import Path
import sys
import warnings

import requests
import yaml

PROMPT = """为模拟下单接口生成等价类和边界值测试。amount 只接受 1 到 10000 的整数，
合法时返回 200，否则 400。包含上下界、相邻值、区间中间值和错误类型。
只返回 JSON 对象，格式 {"cases":[{"amount":1,"status":200}]}，不超过 40 条。
不提供代码、地址、凭据或其他字段。"""


def generate(key):
    response = requests.post(
        "https://api.deepseek.com/chat/completions",
        headers={"Authorization": "Bearer " + key},
        json={"model": "deepseek-flash", "messages": [{"role": "user", "content": PROMPT}],
              "response_format": {"type": "json_object"}, "max_tokens": 1024,
              "thinking": {"type": "disabled"}}, timeout=45, allow_redirects=False)
    if response.status_code != 200:
        raise ValueError(f"HTTP {response.status_code}")
    content = response.json()["choices"][0]["message"]["content"]
    if key in content:
        raise ValueError("unexpected response")
    return json.loads(content)


def classify(row, seen):
    if not isinstance(row, dict) or set(row) != {"amount", "status"}:
        return "unexpected fields"
    x = row["amount"]
    if type(x) is str:
        if len(x) > 24 or not x.isascii() or not x.isprintable() or "${" in x:
            return "invalid string"
    elif type(x) in (int, float):
        if not -10**9 <= x <= 10**9:
            return "out of demo range"
    elif x is not None and type(x) is not bool:
        return "invalid structure"
    target = 200 if type(x) is int and 1 <= x <= 10000 else 400
    if type(row["status"]) is not int or row["status"] != target:
        return "wrong expected status"
    key = (type(x), x)
    if key in seen:
        return "duplicate"
    seen.add(key)
    return ""


def review(draft, approve):
    if not isinstance(draft, dict) or set(draft) != {"cases"}:
        raise ValueError("expected a cases object")
    rows = draft["cases"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 40:
        raise ValueError("expected 1..40 candidates")
    selected, seen = [], set()
    for index, row in enumerate(rows, 1):
        reason = classify(row, seen)
        if reason:
            print(f"{index}: rejected ({reason})")
        else:
            print(f"{index}: {json.dumps(row, ensure_ascii=True)}")
            if approve(index, row):
                selected.append((index, row))
    return selected


def export(selected, folder):
    if not selected:
        raise ValueError("nothing approved")
    # A fresh directory prevents a stale approved case from running on a later review.
    folder.mkdir(parents=True, exist_ok=False)
    for index, row in selected:
        checks = [{"type": "status_code", "expected": row["status"]}]
        if row["status"] == 200:
            checks.extend([{"type": "json_path", "path": "$.data.amount", "expected": row["amount"]},
                           {"type": "db_order"}])
        else:
            checks.append({"type": "json_path", "path": "$.msg", "expected": "invalid amount"})
        case = {"name": f"amount-{index:02d}", "tags": ["mock-only"],
                "request": {"method": "POST", "url": "/api/orders",
                            "headers": {"Authorization": "Bearer ${token}"},
                            "body": {"amount": row["amount"]}}, "assertions": checks}
        (folder / f"{index:02d}.yaml").write_text(yaml.safe_dump(case, sort_keys=False), encoding="utf-8")
    login = Path(__file__).resolve().parents[1] / "testcases" / "01_login.yaml"
    setup = yaml.safe_load(login.read_text(encoding="utf-8"))
    setup["tags"] = ["mock-only"]
    (folder / "00_login.yaml").write_text(yaml.safe_dump(setup), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--draft", type=Path)
    source.add_argument("--deepseek", action="store_true", help="one paid API call, interactive only")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("choose a new output directory")
    if args.deepseek:
        if not sys.stdin.isatty() or input("One billed DeepSeek request. Continue? [y/N] ").lower() != "y":
            return 1
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            key = getpass.getpass("DeepSeek API key (hidden): ").strip()
        if not key:
            return 1
        try:
            draft = generate(key)
        except (requests.RequestException, KeyError, IndexError, TypeError, ValueError):
            parser.error("provider error or malformed draft; no cases exported")
    else:
        draft = json.loads(args.draft.read_text(encoding="utf-8"))
    selected = review(draft, lambda i, row: input("Approve? [y/N] ").strip().lower() == "y")
    if selected:
        export(selected, args.out)
    print(f"Approved {len(selected)} / {len(draft['cases'])} candidates")
    return 0 if selected else 1


if __name__ == "__main__":
    sys.exit(main())
