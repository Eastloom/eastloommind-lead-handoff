"""Business contract tests use independently hand-checked synthetic rows."""

import csv
import hashlib
import importlib
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIELDS = ['lead_id', 'company', 'contact_ref', 'demand', 'source',
          'received_at', 'contact_permission']


def row(lead_id='0001', company='示例公司甲', contact_ref='demo-contact-001',
        demand='经营日报', source='示例表单A', received_at='2026-12-01',
        contact_permission='yes'):
    return dict(zip(FIELDS, [lead_id, company, contact_ref, demand, source,
                             received_at, contact_permission]))


class CoreTests(unittest.TestCase):
    def core(self):
        try:
            return importlib.import_module('eastloom_leads.core')
        except ModuleNotFoundError:
            self.fail('The deterministic CSV processing module is not implemented')

    def process_rows(self, rows, as_of='2026-12-04'):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'synthetic.csv'
            with path.open('w', encoding='utf-8', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator='\n')
                writer.writeheader()
                writer.writerows(rows)
            return self.core().read_and_process(path, as_of)

    def test_demo_grouping_is_not_silently_counted_as_duplicate_merging(self):
        result = self.core().read_and_process(ROOT / 'data/leads_demo.csv', '2026-12-04')
        self.assertEqual(result['summary'], {
            'input_rows': 15, 'invalid_rows': 5, 'valid_rows': 10, 'groups': 6,
            'ready_for_review': 2, 'do_not_contact': 1, 'needs_review': 3,
            'collapsed_eligible_duplicate_rows': 1,
        })
        self.assertEqual([g['status'] for g in result['groups']], [
            'ready_for_review', 'ready_for_review', 'do_not_contact',
            'needs_review', 'needs_review', 'needs_review'])
        self.assertTrue(all(g['review_status'] == 'pending' for g in result['groups']))
        self.assertEqual(result['groups'][0]['representative']['values']['lead_id'], 'L002')
        self.assertEqual(result['groups'][0]['source_lead_ids'], ['L001', 'L002'])
        self.assertIsNone(result['groups'][2]['representative'])
        self.assertIsNone(result['groups'][4]['representative'])
        self.assertEqual(len(result['source_rows']), 15)
        invalid_ids = [r['values']['lead_id'] for r in result['source_rows'] if not r['valid']]
        self.assertEqual(invalid_ids, ['L011', 'L012', 'L012', 'L013', 'L014'])

    def test_normalized_exact_matching_preserves_raw_ids_and_lineage(self):
        original = row('0001', '示例公司甲', ' ＤＥＭＯ-contact-001 ', 'ERP  日报')
        second = row('0002', '示例公司甲', 'demo-CONTACT-001', 'erp\t日报',
                     source='示例表单B', received_at='2026-12-03')
        result = self.process_rows([original, second, row('0003', contact_ref='demo-contact-001x')])
        self.assertEqual(result['summary']['groups'], 2)
        self.assertEqual(result['summary']['collapsed_eligible_duplicate_rows'], 1)
        group = result['groups'][0]
        self.assertEqual(group['contact_ref_normalized'], 'demo-contact-001')
        self.assertEqual(group['status'], 'ready_for_review')
        self.assertEqual(group['source_lead_ids'], ['0001', '0002'])
        self.assertEqual(group['representative']['values']['lead_id'], '0002')
        self.assertEqual(result['source_rows'][0]['values'], original)
        self.assertEqual(result['source_rows'][1]['values'], second)

    def test_duplicate_normalized_lead_id_invalidates_every_occurrence(self):
        result = self.process_rows([
            row('0001'), row(' ０００１ ', contact_ref='demo-contact-other'), row('1')])
        self.assertEqual(result['summary']['invalid_rows'], 2)
        self.assertEqual(result['summary']['valid_rows'], 1)
        self.assertEqual(result['groups'][0]['source_lead_ids'], ['1'])
        self.assertEqual([i['code'] for i in result['issues']],
                         ['duplicate_lead_id', 'duplicate_lead_id'])

    def test_no_permission_outranks_conflicts_without_hiding_reasons(self):
        result = self.process_rows([
            row('A', contact_permission='yes'),
            row('B', company='示例公司乙', demand='知识库', contact_permission='no'),
            row('C', contact_permission='unknown')])
        group = result['groups'][0]
        self.assertEqual(group['status'], 'do_not_contact')
        self.assertEqual(group['reasons'], [
            'company_conflict', 'demand_conflict', 'permission_no', 'permission_unknown'])
        self.assertIsNone(group['representative'])
        self.assertEqual(result['summary']['collapsed_eligible_duplicate_rows'], 0)
        self.assertEqual(group['company_variants'], ['示例公司乙', '示例公司甲'])

    def test_unknown_permission_never_becomes_ready(self):
        result = self.process_rows([row('A'), row('B', contact_permission='unknown')])
        self.assertEqual(result['groups'][0]['status'], 'needs_review')
        self.assertEqual(result['groups'][0]['reasons'], ['permission_unknown'])
        self.assertIsNone(result['groups'][0]['representative'])

    def test_representative_uses_latest_date_then_original_lexicographic_id(self):
        result = self.process_rows([
            row('Z', received_at='2026-12-01'),
            row('B', received_at='2026-12-03'), row('A', received_at='2026-12-03')])
        self.assertEqual(result['groups'][0]['representative']['values']['lead_id'], 'A')
        self.assertEqual(result['summary']['collapsed_eligible_duplicate_rows'], 2)
        self.assertEqual(result['groups'][0]['source_lead_ids'], ['Z', 'B', 'A'])

    def test_all_fields_required_and_invalid_rows_cannot_join_groups(self):
        rows = []
        for index, field in enumerate(FIELDS):
            values = row(str(index))
            values[field] = '  '
            rows.append(values)
        rows.extend([row('future', received_at='2026-12-05'),
                     row('bad-date', received_at='2026-2-03'),
                     row('impossible', received_at='2026-02-30'),
                     row('permission', contact_permission='maybe')])
        result = self.process_rows(rows)
        self.assertEqual(result['summary']['invalid_rows'], 11)
        self.assertEqual(result['groups'], [])
        self.assertEqual(len(result['source_rows']), 11)
        self.assertIn('future_date', [i['code'] for i in result['issues']])

    def test_source_fingerprint_is_exact_input_bytes(self):
        path = ROOT / 'data/leads_clean.csv'
        result = self.core().read_and_process(path, '2026-12-04')
        self.assertEqual(result['input']['sha256'], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(result['input']['name'], 'leads_clean.csv')
        self.assertEqual(result['as_of'], '2026-12-04')

    def test_non_string_as_of_and_bad_calendar_dates_are_input_errors(self):
        core = self.core()
        for value in [None, 20261204, '2026-2-04', '2026-02-30']:
            with self.subTest(value=value), self.assertRaises(core.InputError):
                core.read_and_process(ROOT / 'data/leads_clean.csv', value)

    def test_malformed_structure_encoding_and_quotes_are_input_errors(self):
        core = self.core()
        valid_header = ','.join(FIELDS) + '\n'
        cases = {
            'empty': b'',
            'duplicate_header': (','.join(FIELDS[:-1] + ['lead_id']) + '\n').encode(),
            'extra_header': (valid_header.rstrip() + ',extra\n').encode(),
            'missing_header': ','.join(FIELDS[:-1]).encode(),
            'bad_encoding': b'\xff\xfe',
            'open_quote': (valid_header + '"unfinished').encode(),
            'quote_tail': (valid_header + '"a"junk,b,c,d,e,2026-12-01,yes\n').encode(),
            'bare_quote': (valid_header + 'ab"c,b,c,d,e,2026-12-01,yes\n').encode(),
        }
        with tempfile.TemporaryDirectory() as directory:
            for name, content in cases.items():
                with self.subTest(name=name):
                    path = Path(directory) / (name + '.csv')
                    path.write_bytes(content)
                    with self.assertRaises(core.InputError):
                        core.read_and_process(path, '2026-12-04')

    def test_wrong_row_width_and_blank_record_are_retained_issues(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'width.csv'
            path.write_text(','.join(FIELDS) + '\n\nshort,row\n' +
                            'A,示例公司甲,demo-contact-001,ERP,示例来源,2026-12-01,yes,extra\n',
                            encoding='utf-8')
            result = self.core().read_and_process(path, '2026-12-04')
        self.assertEqual(result['summary']['input_rows'], 3)
        self.assertEqual(result['summary']['invalid_rows'], 3)
        self.assertEqual(result['groups'], [])
        self.assertEqual([i['code'] for i in result['issues']],
                         ['field_count', 'field_count', 'field_count'])
        self.assertEqual(result['source_rows'][2]['raw_fields'][-1], 'extra')

    def test_header_only_and_missing_file_are_input_errors(self):
        core = self.core()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'empty.csv'
            path.write_text(','.join(FIELDS) + '\n', encoding='utf-8')
            with self.assertRaises(core.InputError):
                core.read_and_process(path, '2026-12-04')
            with self.assertRaises(core.InputError):
                core.read_and_process(path.with_name('missing.csv'), '2026-12-04')

    def test_reordered_headers_map_invalid_rows_before_duplicate_detection(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'reordered.csv'
            path.write_text('company,lead_id,contact_ref,demand,source,received_at,contact_permission\n'
                            '示例公司甲,0001,demo-contact-001,ERP,示例来源,2026-12-01,yes\n'
                            '0001,0002\n', encoding='utf-8')
            result = self.core().read_and_process(path, '2026-12-04')
        self.assertEqual(result['summary']['valid_rows'], 1)
        self.assertEqual(result['source_rows'][1]['values']['lead_id'], '0002')
        self.assertEqual(result['source_rows'][0]['raw_fields'][0], '示例公司甲')
        self.assertEqual(result['groups'][0]['source_lead_ids'], ['0001'])

    def test_bom_and_quoted_multiline_values_are_preserved(self):
        values = row('0001', source='示例来源,"甲"\n第二行')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'bom.csv'
            with path.open('w', encoding='utf-8-sig', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator='\r\n')
                writer.writeheader()
                writer.writerow(values)
            result = self.core().read_and_process(path, '2026-12-04')
        self.assertEqual(result['source_rows'][0]['values'], values)
        self.assertEqual(result['summary']['valid_rows'], 1)

    def test_resource_limits_fail_as_input_errors(self):
        core = self.core()
        header = ','.join(FIELDS) + '\n'
        cases = [b'x' * (10 * 1024 * 1024 + 1),
                 (header + ('x' * 100_001) + ',b,c,d,e,2026-12-01,yes\n').encode(),
                 (header + '\n' * 50_001).encode()]
        with tempfile.TemporaryDirectory() as directory:
            for index, content in enumerate(cases):
                path = Path(directory) / f'limit-{index}.csv'
                path.write_bytes(content)
                with self.subTest(index=index), self.assertRaises(core.InputError):
                    core.read_and_process(path, '2026-12-04')


if __name__ == '__main__':
    unittest.main()
