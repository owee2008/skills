#!/usr/bin/env python3
"""把「场景 → 模型 → 字段」数据注入模板，生成零依赖单文件 HTML。"""
import argparse
import json
import pathlib
import sys


def main():
    ap = argparse.ArgumentParser(description="scene-field-map builder")
    ap.add_argument("--data", required=True, help="输入 JSON 路径")
    ap.add_argument("--out", required=True, help="输出 HTML 路径")
    ap.add_argument("--title", default="业务场景 · 字段数据流", help="页面标题")
    args = ap.parse_args()

    root = pathlib.Path(__file__).resolve().parent.parent
    tpl_path = root / "assets" / "template.html"
    if not tpl_path.exists():
        print("找不到模板: %s" % tpl_path, file=sys.stderr)
        sys.exit(1)

    try:
        data = json.loads(pathlib.Path(args.data).read_text(encoding="utf-8-sig"))
    except Exception as e:
        print("JSON 解析失败: %s" % e, file=sys.stderr)
        sys.exit(1)

    for k in ("models", "fields", "scenes"):
        if k not in data:
            print("缺少顶层字段: %s" % k, file=sys.stderr)
            sys.exit(1)

    payload = json.dumps(data, ensure_ascii=False, indent=2).replace("</", "<\\/")
    html = tpl_path.read_text(encoding="utf-8")
    html = html.replace("__TITLE__", args.title)
    html = html.replace("/*__DATA__*/{}", payload)

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print("已生成: %s" % out)


if __name__ == "__main__":
    main()
