"""Render five deterministic artifacts, escaping every untrusted text cell."""

import csv
from html import escape
import io
import json
import re


HANDOFF_FIELDS = (
    'record_type', 'input_sha256', 'as_of', 'group_id', 'contact_ref_normalized', 'status',
    'review_status', 'reasons', 'company_variants', 'demand_variants',
    'source_lead_ids', 'sources', 'source_row_numbers', 'representative_lead_id',
    'representative_received_at', 'collapsed_eligible_duplicate_rows',
)
ISSUE_FIELDS = ('record_type', 'input_sha256', 'as_of', 'row_number', 'lead_id',
                'contact_ref', 'contact_permission', 'field', 'code', 'message')


def _text(value) -> str:
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _csv_safe(value) -> str:
    text = _text(value)
    # Preserve canonical values in JSON; prefix only the spreadsheet display.
    if text[:1] in {'\t', '\r', '\n'} or text.lstrip()[:1] in {'=', '+', '-', '@'}:
        return "'" + text
    return text


def _csv_bytes(fields, rows) -> bytes:
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({field: _csv_safe(row.get(field, '')) for field in fields})
    return stream.getvalue().encode('utf-8')


def _markdown(value) -> str:
    safe = escape(_text(value), quote=True)
    safe = re.sub(r'([\\`*_{}\[\]()#+\-.!|>~])', r'\\\1', safe)
    return safe.replace('\r\n', '\n').replace('\r', '\n').replace('\n', '<br>')


def _html(value) -> str:
    return escape(_text(value), quote=True)


def _handoffs(payload):
    rows = []
    for group in payload['groups']:
        representative = group['representative']
        row = {field: group[field] for field in HANDOFF_FIELDS if field in group}
        row.update({
            'record_type': 'group',
            'input_sha256': payload['input']['sha256'], 'as_of': payload['as_of'],
            'representative_lead_id': representative['values']['lead_id'] if representative else '',
            'representative_received_at': representative['values']['received_at'] if representative else '',
        })
        rows.append(row)
    return rows


def _report_markdown(payload, handoffs):
    summary = payload['summary']
    lines = [
        '# 东织AI线索清洗与人工交接示例', '',
        '独立合成数据 · AI获客智能体基础模块 · 所有分组待人工复核（pending）', '',
        f"输入：{_markdown(payload['input']['name'])}  ",
        f"判断日期：{_markdown(payload['as_of'])}  ",
        f"源文件 SHA-256：{_markdown(payload['input']['sha256'])}", '',
        f"输入 {summary['input_rows']} 行，其中有效 {summary['valid_rows']} 行、无效 {summary['invalid_rows']} 行；有效记录归为 {summary['groups']} 组。",
        f"仅 {summary['collapsed_eligible_duplicate_rows']} 条重复行符合一致 yes 记录的折叠规则。分组数量减少不等于自动合并。", '',
        '| 状态 | 组数 |', '|---|---:|',
        f"| ready_for_review | {summary['ready_for_review']} |",
        f"| do_not_contact | {summary['do_not_contact']} |",
        f"| needs_review | {summary['needs_review']} |", '',
        '## 全部分组与交接', '',
        '| 组 | 联系标识（规范化） | 状态 | 原因 | 公司全部变体 | 需求全部变体 | 来源记录 ID | 来源 | 候选代表 ID |',
        '|---|---|---|---|---|---|---|---|---|',
    ]
    for row in handoffs:
        cells = [row[field] for field in (
            'group_id', 'contact_ref_normalized', 'status', 'reasons',
            'company_variants', 'demand_variants', 'source_lead_ids', 'sources',
            'representative_lead_id')]
        lines.append('| ' + ' | '.join(_markdown(cell) for cell in cells) + ' |')
    lines.extend(['', '## 无效记录问题', '', '| CSV记录号 | 原始 ID | 原始联系标识 | 原始联系标记 | 字段 | 问题代码 | 说明 |', '|---|---|---|---|---|---|---|'])
    for issue in payload['issues']:
        lines.append('| ' + ' | '.join(_markdown(issue[field]) for field in
                                      ('row_number', 'lead_id', 'contact_ref', 'contact_permission', 'field', 'code', 'message')) + ' |')
    if not payload['issues']:
        lines.append('| — | — | — | — | — | — | 无无效记录问题 |')
    lines.extend([
        '', '## 人工接手', '',
        '仅有效记录参与分组和权限判定。请先处理无效记录问题；无效行中的 no 标记保留在问题表与 JSON 中，不会自动替有效组判定权限。再核对来源、联系标记和岗位责任。do_not_contact 组保留在交接中并阻断联系；ready_for_review 也仅表示可进入人工复核。', '',
        'contact_permission 是演示业务输入，不是实际同意、有效授权或法律资格证明。本例不推断客户意图，不抓取资料，不调用模型，不发送信息。', '',
        'summary.json 保留原始字符串与全部记录来源；CSV 对危险公式开头添加单引号，因此显示值可能与 JSON 原始 ID 不同。', '',
        'verify 重算并核对五份输出的完整字节，只检查一致性；它不提供身份认证、签名或不可伪造审计。', '',
        '东织AI（Eastloommind）· 广州东织彤雅网络科技有限责任公司 · https://eastloommind.com/', '',
    ])
    return '\n'.join(lines).encode('utf-8')


def _report_html(payload, handoffs):
    summary = payload['summary']
    cards = ''.join(f'<div class="metric"><strong>{summary[key]}</strong><span>{label}</span></div>'
                    for key, label in [('input_rows', '输入行'), ('invalid_rows', '无效行'),
                                       ('groups', '有效记录分组'),
                                       ('collapsed_eligible_duplicate_rows', '可折叠重复行')])
    columns = [('group_id', '组'), ('contact_ref_normalized', '联系标识（规范化）'),
               ('status', '状态'), ('reasons', '原因'), ('company_variants', '公司全部变体'),
               ('demand_variants', '需求全部变体'), ('source_lead_ids', '来源记录 ID'),
               ('sources', '来源'), ('representative_lead_id', '候选代表 ID')]
    header = ''.join(f'<th>{label}</th>' for _, label in columns)
    rows = ''.join('<tr>' + ''.join(f'<td>{_html(row[field])}</td>' for field, _ in columns) + '</tr>'
                   for row in handoffs)
    issue_rows = ''.join('<tr>' + ''.join(f'<td>{_html(issue[field])}</td>' for field in
                                        ('row_number', 'lead_id', 'contact_ref', 'contact_permission', 'field', 'code', 'message')) + '</tr>'
                         for issue in payload['issues'])
    if not issue_rows:
        issue_rows = '<tr><td colspan="7">无无效记录问题</td></tr>'
    html = f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>东织AI线索清洗与人工交接示例</title>
<style>
:root{{font-family:system-ui,-apple-system,"PingFang SC",sans-serif;color:#173f39;background:#edf3ef;line-height:1.65}}
*{{box-sizing:border-box}}body{{margin:0}}main{{max-width:1440px;margin:auto;padding:36px 24px 60px}}
header{{border-top:5px solid #165d4d;background:#fff;padding:26px;border-radius:12px}}h1{{font-size:clamp(24px,4vw,36px);line-height:1.3;margin:8px 0 16px}}
.eyebrow{{letter-spacing:.12em;font-size:12px;font-weight:700;color:#476b61}}.badge{{display:inline-block;background:#fff3d2;color:#6b4a00;padding:4px 12px;border-radius:20px;font-size:14px}}
.meta{{font-size:13px;color:#46665d;overflow-wrap:anywhere}}.metrics{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:22px 0}}
.metric,section{{background:#fff;border:1px solid #d6e3d9;border-radius:12px;padding:20px}}.metric strong{{font-size:30px;display:block}}.metric span{{font-size:13px;color:#55766a}}
section{{margin-top:18px}}h2{{font-size:20px;margin:0 0 12px}}p{{margin:10px 0}}.scroll{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-size:13px}}
th,td{{padding:12px;border-bottom:1px solid #e3ebe5;text-align:left;vertical-align:top;white-space:pre-wrap;overflow-wrap:anywhere;min-width:100px}}th{{background:#f3f7f3;color:#37594d}}
footer{{font-size:13px;margin-top:24px;color:#55766a}}a{{color:#165d4d}}.note{{border-left:4px solid #d3a344;padding-left:14px}}
@media(max-width:650px){{main{{padding:18px 12px 36px}}header,section{{padding:18px}}.metrics{{grid-template-columns:repeat(2,1fr)}}.metric{{padding:16px}}}}
</style></head><body><main>
<header><div class="eyebrow">EASTLOOMMIND · AI获客智能体基础模块</div><h1>线索清洗与人工交接</h1>
<span class="badge">独立合成数据 · 全部分组 pending</span>
<p>把来源留下，把冲突标清，再交给人核对。</p>
<div class="meta">输入：{_html(payload['input']['name'])} · 判断日期：{_html(payload['as_of'])}<br>源文件 SHA-256：{_html(payload['input']['sha256'])}</div></header>
<div class="metrics">{cards}</div>
<section><h2>先看结果</h2><p>{summary['valid_rows']} 条有效记录归为 {summary['groups']} 组：ready_for_review {summary['ready_for_review']} 组，do_not_contact {summary['do_not_contact']} 组，needs_review {summary['needs_review']} 组。</p>
<p class="note">仅 {summary['collapsed_eligible_duplicate_rows']} 条重复行符合一致 yes 记录的折叠规则。分组数量减少不等于自动合并；所有分组仍待人工复核。</p></section>
<section><h2>全部分组与交接</h2><p class="meta">表格可左右滚动查看全部字段。</p><div class="scroll"><table><thead><tr>{header}</tr></thead><tbody>{rows}</tbody></table></div></section>
<section><h2>无效记录问题</h2><div class="scroll"><table><thead><tr><th>CSV记录号</th><th>原始 ID</th><th>原始联系标识</th><th>原始联系标记</th><th>字段</th><th>问题代码</th><th>说明</th></tr></thead><tbody>{issue_rows}</tbody></table></div></section>
<section><h2>人工接手</h2><p>仅有效记录参与分组和权限判定。请先处理无效记录问题；无效行中的 no 标记保留在问题表与 JSON 中，不会自动替有效组判定权限。再核对来源、联系标记和岗位责任。do_not_contact 组保留在交接中并阻断联系；ready_for_review 仅表示可进入人工复核。</p>
<p>contact_permission 是演示业务输入，不是实际同意、有效授权或法律资格证明。本例不推断客户意图，不抓取资料，不调用模型，不发送信息。</p>
<p>summary.json 保留原始字符串与全部记录来源。CSV 对危险公式开头添加单引号，显示值可能与 JSON 原始 ID 不同。verify 重算全部五份输出字节，只检查一致性，不提供身份认证、签名或不可伪造审计。</p></section>
<footer>东织AI（Eastloommind）· 广州东织彤雅网络科技有限责任公司 · <a href="https://eastloommind.com/">东织AI官网</a></footer>
</main></body></html>
'''
    return html.encode('utf-8')


def render_outputs(payload: dict) -> dict[str, bytes]:
    """All public bytes derive only from input bytes and explicit parameters."""
    handoffs = _handoffs(payload)
    csv_handoffs = handoffs or [{'record_type': 'metadata',
                                'input_sha256': payload['input']['sha256'],
                                'as_of': payload['as_of'], 'review_status': 'pending'}]
    issues = [dict(issue, record_type='issue', input_sha256=payload['input']['sha256'], as_of=payload['as_of'])
              for issue in payload['issues']]
    # Even a zero-issue CSV carries a metadata row so its source is explicit.
    if not issues:
        issues = [{'record_type': 'metadata', 'input_sha256': payload['input']['sha256'], 'as_of': payload['as_of'],
                   'code': 'no_issues', 'message': 'No invalid record issues.'}]
    return {
        'summary.json': (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode('utf-8'),
        'handoff.csv': _csv_bytes(HANDOFF_FIELDS, csv_handoffs),
        'issues.csv': _csv_bytes(ISSUE_FIELDS, issues),
        'report.md': _report_markdown(payload, handoffs),
        'report.html': _report_html(payload, handoffs),
    }
