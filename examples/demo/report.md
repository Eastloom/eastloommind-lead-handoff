# 东织AI线索清洗与人工交接示例

独立合成数据 · AI获客智能体基础模块 · 所有分组待人工复核（pending）

输入：leads\_demo\.csv  
判断日期：2026\-12\-04  
源文件 SHA-256：fb9f31e178a803f23b373cba8b68dbe8f9aff449bcbbe3073230e861e281ab3b

输入 15 行，其中有效 10 行、无效 5 行；有效记录归为 6 组。
仅 1 条重复行符合一致 yes 记录的折叠规则。分组数量减少不等于自动合并。

| 状态 | 组数 |
|---|---:|
| ready_for_review | 2 |
| do_not_contact | 1 |
| needs_review | 3 |

## 全部分组与交接

| 组 | 联系标识（规范化） | 状态 | 原因 | 公司全部变体 | 需求全部变体 | 来源记录 ID | 来源 | 候选代表 ID |
|---|---|---|---|---|---|---|---|---|
| G001 | demo\-contact\-001 | ready\_for\_review | \[\] | \[&quot;示例公司甲&quot;\] | \[&quot;经营日报&quot;\] | \[&quot;L001&quot;, &quot;L002&quot;\] | \[&quot;示例表单A&quot;, &quot;示例表单B&quot;\] | L002 |
| G002 | demo\-contact\-002 | ready\_for\_review | \[\] | \[&quot;示例公司乙&quot;\] | \[&quot;知识库&quot;\] | \[&quot;L003&quot;\] | \[&quot;示例导入C&quot;\] | L003 |
| G003 | demo\-contact\-003 | do\_not\_contact | \[&quot;permission\_no&quot;\] | \[&quot;示例公司丙&quot;\] | \[&quot;经营日报&quot;\] | \[&quot;L004&quot;, &quot;L005&quot;\] | \[&quot;示例表单A&quot;, &quot;示例导入C&quot;\] |  |
| G004 | demo\-contact\-004 | needs\_review | \[&quot;permission\_unknown&quot;\] | \[&quot;示例公司丁&quot;\] | \[&quot;ERP&quot;\] | \[&quot;L006&quot;\] | \[&quot;示例表单B&quot;\] |  |
| G005 | demo\-contact\-005 | needs\_review | \[&quot;demand\_conflict&quot;\] | \[&quot;示例公司戊&quot;\] | \[&quot;ERP&quot;, &quot;知识库&quot;\] | \[&quot;L007&quot;, &quot;L008&quot;\] | \[&quot;示例表单A&quot;, &quot;示例表单B&quot;\] |  |
| G006 | demo\-contact\-006 | needs\_review | \[&quot;company\_conflict&quot;\] | \[&quot;示例公司己&quot;, &quot;示例公司庚&quot;\] | \[&quot;ERP&quot;\] | \[&quot;L009&quot;, &quot;L010&quot;\] | \[&quot;示例表单A&quot;, &quot;示例导入C&quot;\] |  |

## 无效记录问题

| CSV记录号 | 原始 ID | 原始联系标识 | 原始联系标记 | 字段 | 问题代码 | 说明 |
|---|---|---|---|---|---|---|
| 12 | L011 | demo\-contact\-007 | yes | company | required | Required field is blank\. |
| 13 | L012 | demo\-contact\-008 | yes | lead\_id | duplicate\_lead\_id | Every occurrence of a repeated normalized lead\_id is invalid\. |
| 14 | L012 | demo\-contact\-009 | yes | lead\_id | duplicate\_lead\_id | Every occurrence of a repeated normalized lead\_id is invalid\. |
| 15 | L013 | demo\-contact\-010 | yes | received\_at | future\_date | Received date is later than as\_of\. |
| 16 | L014 |  | yes | contact\_ref | required | Required field is blank\. |

## 人工接手

仅有效记录参与分组和权限判定。请先处理无效记录问题；无效行中的 no 标记保留在问题表与 JSON 中，不会自动替有效组判定权限。再核对来源、联系标记和岗位责任。do_not_contact 组保留在交接中并阻断联系；ready_for_review 也仅表示可进入人工复核。

contact_permission 是演示业务输入，不是实际同意、有效授权或法律资格证明。本例不推断客户意图，不抓取资料，不调用模型，不发送信息。

summary.json 保留原始字符串与全部记录来源；CSV 对危险公式开头添加单引号，因此显示值可能与 JSON 原始 ID 不同。

verify 重算并核对五份输出的完整字节，只检查一致性；它不提供身份认证、签名或不可伪造审计。

东织AI（Eastloommind）· 广州东织彤雅网络科技有限责任公司 · https://eastloommind.com/
