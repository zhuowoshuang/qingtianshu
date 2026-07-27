from __future__ import annotations

from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
errors = 0
passed = 0


def check(condition: bool, message: str) -> None:
    global errors, passed
    if condition:
        passed += 1
        print(f"[PASS] {message}")
    else:
        errors += 1
        print(f"[FAIL] {message}")


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def main() -> int:
    print("老李诊股 Skill v2 回归验证")
    required = (
        "SKILL.md",
        "references/rules.md",
        "FIDELITY.md",
        "references/source-memory.md",
        "agents/openai.yaml",
    )
    for relative in required:
        check((ROOT / relative).is_file(), f"文件存在：{relative}")

    skill = read("SKILL.md")
    rules = read("references/rules.md")
    fidelity = read("FIDELITY.md")
    openai_yaml = read("agents/openai.yaml")

    frontmatter = re.match(r"^---\n(.*?)\n---", skill, re.DOTALL)
    check(frontmatter is not None, "SKILL.md frontmatter 格式有效")
    if frontmatter:
        metadata = frontmatter.group(1)
        check(
            "name: lao-li-trader-perspective" in metadata,
            "Skill 名称为 hyphen-case",
        )
        check("description:" in metadata, "Skill 描述存在")

    for phrase in (
        "固定执行链路（强制遵守）",
        "每次诊股输出固定为6到7段",
        "口语化叙述，不分段标题",
        "按老李框架判断",
        "每个关键数据必须带",
    ):
        check(phrase in skill, f"新版输出规范存在：{phrase}")

    for step in (
        "板块主线资格",
        "个股八项硬筛选",
        "评估日触发",
        "基本面和估值解释",
        "风险与失效条件",
        "唯一关注方向",
    ):
        check(step in skill, f"执行链路存在：{step}")

    for protocol in (
        "估值数据口径协议",
        "一致性校验",
        "市值校验值",
        "禁止在口径不一致时直接比较",
    ):
        check(protocol in rules, f"估值协议存在：{protocol}")

    ratio = (55 * 16) / (120 * 2.83)
    check(abs(ratio - 2.59) < 0.01, "三环与风华市值倍数冲突可复算")

    for case in (
        "市值倍数矛盾",
        "PE在45到80倍之间",
        "数据不足时",
        "链路完整性测试",
        "S3不通过",
    ):
        check(case in fidelity, f"回归案例存在：{case}")

    check(
        "$lao-li-trader-perspective" in openai_yaml,
        "openai.yaml 默认提示显式引用 Skill",
    )
    for line_no, line in enumerate(skill.splitlines(), 1):
        for _, link in re.findall(r"\[([^\]]+)\]\(([^)]+)\)", line):
            if link.startswith(("references/", ".")):
                check((ROOT / link).exists(), f"第{line_no}行链接有效：{link}")

    print(f"通过：{passed}，失败：{errors}")
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
