# 验收方法

在仓库根目录使用 Python 3.10 或更新版本，先运行测试：

```sh
python3 -m unittest discover -s tests -v
```

测试覆盖有效与无效行、重复 ID 全部失效、日期和表头检查、规范化精确分组、联系标记优先级、冲突保留、代表选择、展示转义、五份输出重算与改动检测。

## 演示路径

```sh
python3 -m eastloom_leads process --input data/leads_demo.csv --as-of 2026-12-04 --output-dir reports/demo
```

预期退出 `2`，并生成全部五份输出。手动核对以下结果：

| 检查项 | 预期 |
|---|---:|
| 输入行数 | 15 |
| 无效行数 | 5 |
| 有效行数 | 10 |
| 有效分组数 | 6 |
| `ready_for_review` | 2 |
| `do_not_contact` | 1 |
| `needs_review` | 3 |
| 符合规则的重复折叠行数 | 1 |

`demo-contact-001` 的代表应为较新的 `L002`，同时保留 `L001` 和 `L002` 的来源。含 `no` 的组应阻断；需求差异、公司差异和 `unknown` 各有相应待复核组。`L012` 的两次出现都应无效，不进入有效组。全部有效组均应出现在交接表中，人工复核状态均为 `pending`。

```sh
# 未改动的五份输出，预期退出 0
python3 -m eastloom_leads verify --input data/leads_demo.csv --as-of 2026-12-04 --output-dir reports/demo
```

可在临时副本中分别改动任一输出，包括 `handoff.csv` 或 HTML 报告，再运行同一校验命令，应退出 `1`。改动源 CSV 后校验旧输出也应退出 `1`。校验不会替换输出，也不提供真实性认证。

## 正常路径

```sh
# 两行正常输入，预期退出 0
python3 -m eastloom_leads process --input data/leads_clean.csv --as-of 2026-12-04 --output-dir reports/clean

# 未改动时，预期退出 0
python3 -m eastloom_leads verify --input data/leads_clean.csv --as-of 2026-12-04 --output-dir reports/clean
```

退出 `0` 仍不代表允许自动联系或人工复核已经完成。真实业务验收还需要实际授权资料、字段口径、业务规则和负责人确认；合成数据结果不能证明真实获客效果。

正常样例应保留原始 ID `0001` 与 `0002`，得到 1 个 `ready_for_review` 组、1 条符合条件的重复折叠行，代表为 `0002`，人工复核状态仍为 `pending`。
