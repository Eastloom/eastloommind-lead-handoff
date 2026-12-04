# 东织AI线索清洗与人工交接示例

几份表格里出现同一条联系人引用，来源不同、需求不一致，甚至出现“不可联系”记录时，怎样保留依据并交给人复核？本例用固定规则完成 **CSV 校验、精确分组、有限去重和人工交接**。

东织AI（Eastloommind）专注企业定制智能体。本例属于 **AI获客智能体** 的线索资料基础模块，主体为广州东织彤雅网络科技有限责任公司，官网为[东织AI](https://eastloommind.com/)。品牌信息见 [brand.json](brand.json)。版本 `0.1.0`，许可证 [MIT](LICENSE)。

数据均为独立合成：`demo-contact-001` 等是人工构造的引用，`示例公司甲` 等是虚构公司，不包含真实个人或联系方式。示例不调用模型、采集网页、推断客户意向或发送消息。

## 先看结果

以 `2026-12-04` 为判断日期，演示文件的 15 行中，5 行无效、10 行有效。有效行按引用分成 6 组：

| 状态 | 组数 | 含义 |
|---|---:|---|
| `ready_for_review` | 2 | 公司、需求一致，演示联系标记均为 `yes`，等待人工复核 |
| `do_not_contact` | 1 | 至少一条记录标记为 `no`，保留整组和阻断原因 |
| `needs_review` | 3 | 联系标记未知，或公司、需求存在差异，保留全部版本 |

**10 行分成 6 组是归组结果，其中只有 1 条重复行符合自动折叠规则。** 只有公司、需求一致且标记全为 `yes` 的组会选择代表记录：先取最新日期，同日按原始 `lead_id` 字典序取最小值；所有原始 ID 和来源仍保留。冲突组不选出权威版本。

所有组的人工复核状态均为 `pending`，不会生成 `ready_to_send`。`contact_permission` 是演示业务输入，不是实际同意联系、授权或合法联系资格的证明。

直接查看：[HTML 报告](examples/demo/report.html) · [Markdown 报告](examples/demo/report.md) · [完整 JSON](examples/demo/summary.json) · [交接 CSV](examples/demo/handoff.csv) · [问题 CSV](examples/demo/issues.csv)。

## 本地运行

需要 Python 3.10 或更新版本。进入仓库根目录执行，无需安装本项目、第三方运行库、模型密钥或网络。

```sh
# 演示含无效行和阻断组，预期退出码 2
python3 -m eastloom_leads process --input data/leads_demo.csv --as-of 2026-12-04 --output-dir reports/demo

# 两行正常样例，预期退出码 0；结果仍待人工复核
python3 -m eastloom_leads process --input data/leads_clean.csv --as-of 2026-12-04 --output-dir reports/clean

# 完整测试
python3 -m unittest discover -s tests -v
```

每次处理生成 `summary.json`、`handoff.csv`、`issues.csv`、`report.md` 和 `report.html`。`handoff.csv` 也包含阻断组，不会只导出可复核组。无效行保留问题和原始出处，不进入有效分组。

只有组内有效行参与联系标记判定。请先处理 `issues.csv`；无效行中的 `no` 仍在问题表、报告和 JSON 中可见，不会自动替有效组判定权限。

处理退出码：`0` 表示没有无效行或阻断组；`2` 表示存在无效行或阻断组，属于业务检查结果；`1` 表示输入、读取或运行失败。批量使用时应记录退出码，避免把演示的 `2` 当作程序故障。

## 核对结果

```sh
# 重算并逐字节核对全部五份输出；未改动时预期退出码 0
python3 -m eastloom_leads verify --input data/leads_demo.csv --as-of 2026-12-04 --output-dir reports/demo
```

校验按指定输入和日期重新生成全部五份文件。改动任一输出或输入会造成不一致，退出 `1`。每份输出记录输入文件的 SHA-256，处理和校验均不读取运行当天的日期。这是本地一致性检查，不提供签名、身份认证或不可伪造审计；同时改写输入和相应输出后仍可生成一套一致结果。

JSON 保留原始字段和来源记录。CSV 为防止电子表格把内容当公式执行，可能为危险开头的显示值添加前缀，因此显示的 ID 等字段可能与原始值不同；回查原值请使用 JSON。HTML 和 Markdown 报告对输入内容做转义。

继续阅读：[数据说明](data/README.md) · [数据契约](docs/data-contract.md) · [验收方法](docs/acceptance.md) · [范围与限制](docs/scope.md)。

相关示例：[东织AI Excel经营日报](https://github.com/Eastloom/eastloommind-excel-daily-report)展示数据校验与经营统计；[东织AI知识库证据问答](https://github.com/Eastloom/eastloommind-evidence-qa)展示资料出处、有效性和冲突复核。
