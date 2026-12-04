"""End-to-end tests for output safety, exit status and byte verification."""

import csv
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_core import FIELDS, ROOT, row


OUTPUTS = {'summary.json', 'handoff.csv', 'issues.csv', 'report.md', 'report.html'}


class CliTests(unittest.TestCase):
    def run_cli(self, command, input_path, output_dir, as_of='2026-12-04'):
        return subprocess.run(
            [sys.executable, '-m', 'eastloom_leads', command, '--input', str(input_path),
             '--as-of', as_of, '--output-dir', str(output_dir)],
            cwd=ROOT, capture_output=True, text=True, encoding='utf-8')

    def write_rows(self, path, rows):
        with path.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator='\n')
            writer.writeheader()
            writer.writerows(rows)

    def test_process_retains_blocked_groups_and_uses_expected_exit_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            result = self.run_cli('process', ROOT / 'data/leads_demo.csv', base / 'demo')
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual({p.name for p in (base / 'demo').iterdir()}, OUTPUTS)
            payload = json.loads((base / 'demo/summary.json').read_text(encoding='utf-8'))
            handoffs = list(csv.DictReader(io.StringIO((base / 'demo/handoff.csv').read_text(encoding='utf-8'))))
            self.assertEqual(len(handoffs), 6)
            self.assertEqual(handoffs[2]['status'], 'do_not_contact')
            self.assertEqual(handoffs[2]['representative_lead_id'], '')
            self.assertEqual(handoffs[0]['representative_lead_id'], 'L002')
            self.assertEqual(json.loads(handoffs[0]['source_lead_ids']), ['L001', 'L002'])
            self.assertTrue(all(row['review_status'] == 'pending' for row in handoffs))
            for name in OUTPUTS:
                self.assertIn(payload['input']['sha256'], (base / 'demo' / name).read_text(encoding='utf-8'))
            clean = self.run_cli('process', ROOT / 'data/leads_clean.csv', base / 'clean')
            self.assertEqual(clean.returncode, 0, clean.stderr)
            clean_payload = json.loads((base / 'clean/summary.json').read_text(encoding='utf-8'))
            self.assertEqual(clean_payload['groups'][0]['representative']['values']['lead_id'], '0002')
            invalid = self.run_cli('process', base / 'missing.csv', base / 'missing')
            self.assertEqual(invalid.returncode, 1)
            self.assertFalse((base / 'missing').exists())
            self.assertNotIn('Traceback', invalid.stderr)

    def test_repeated_process_is_byte_deterministic_and_verify_succeeds(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            first = self.run_cli('process', ROOT / 'data/leads_demo.csv', base / 'one')
            second = self.run_cli('process', ROOT / 'data/leads_demo.csv', base / 'two')
            self.assertEqual(first.returncode, 2, first.stderr)
            self.assertEqual(second.returncode, 2, second.stderr)
            self.assertEqual({p.name: p.read_bytes() for p in (base / 'one').iterdir()},
                             {p.name: p.read_bytes() for p in (base / 'two').iterdir()})
            verified = self.run_cli('verify', ROOT / 'data/leads_demo.csv', base / 'one')
            self.assertEqual(verified.returncode, 0, verified.stderr)

    def test_verify_detects_each_artifact_edit_and_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'reports'
            processed = self.run_cli('process', ROOT / 'data/leads_demo.csv', output)
            self.assertEqual(processed.returncode, 2, processed.stderr)
            for name in sorted(OUTPUTS):
                with self.subTest(name=name):
                    artifact = output / name
                    original = artifact.read_bytes()
                    artifact.write_bytes(original + b'edited')
                    checked = self.run_cli('verify', ROOT / 'data/leads_demo.csv', output)
                    self.assertEqual(checked.returncode, 1, name)
                    self.assertIn(name, checked.stderr)
                    artifact.unlink()
                    missing = self.run_cli('verify', ROOT / 'data/leads_demo.csv', output)
                    self.assertEqual(missing.returncode, 1, name)
                    artifact.write_bytes(original)
            self.assertEqual(self.run_cli('verify', ROOT / 'data/leads_demo.csv', output).returncode, 0)

    def test_verify_detects_changed_input_and_as_of(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = base / 'input.csv'
            source.write_bytes((ROOT / 'data/leads_clean.csv').read_bytes())
            result = self.run_cli('process', source, base / 'out')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(self.run_cli('verify', source, base / 'out', '2026-12-05').returncode, 1)
            source.write_bytes(source.read_bytes().replace(b'0001', b'0009'))
            self.assertEqual(self.run_cli('verify', source, base / 'out').returncode, 1)

    def test_untrusted_fields_are_escaped_and_raw_json_remains_unchanged(self):
        dangerous_id = ' =HYPERLINK("demo")'
        company = '<script>alert("demo")</script>|[click](demo)\n新行'
        source = '<img src=x onerror=alert(1)> **demo**'
        values = row(dangerous_id, company, '\t@demo-contact-001', source=source)
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source_path = base / '<unsafe>.csv'
            self.write_rows(source_path, [values])
            processed = self.run_cli('process', source_path, base / 'out')
            self.assertEqual(processed.returncode, 0, processed.stderr)
            payload = json.loads((base / 'out/summary.json').read_text(encoding='utf-8'))
            self.assertEqual(payload['source_rows'][0]['values'], values)
            html = (base / 'out/report.html').read_text(encoding='utf-8')
            markdown = (base / 'out/report.md').read_text(encoding='utf-8')
            self.assertNotIn('<script>', html)
            self.assertNotIn('<img src=x', html)
            self.assertIn('&lt;script&gt;', html)
            self.assertNotIn('<script>', markdown)
            self.assertNotIn('[click](demo)', markdown)
            self.assertIn('\\|', markdown)
            handoffs = list(csv.DictReader(io.StringIO((base / 'out/handoff.csv').read_text(encoding='utf-8'))))
            self.assertEqual(handoffs[0]['representative_lead_id'], "'" + dangerous_id)
            self.assertEqual(handoffs[0]['contact_ref_normalized'], "'@demo-contact-001")
            self.assertEqual(payload['input']['sha256'], hashlib.sha256(source_path.read_bytes()).hexdigest())

    def test_issue_csv_also_protects_formula_cells(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = base / 'invalid.csv'
            self.write_rows(source, [row('+demo-id', company='')])
            processed = self.run_cli('process', source, base / 'out')
            self.assertEqual(processed.returncode, 2, processed.stderr)
            issues = list(csv.DictReader(io.StringIO((base / 'out/issues.csv').read_text(encoding='utf-8'))))
            self.assertEqual(issues[0]['lead_id'], "'+demo-id")

    def test_output_directory_errors_are_reported_without_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            blocked = base / 'is-a-file'
            blocked.write_text('demo', encoding='utf-8')
            result = self.run_cli('process', ROOT / 'data/leads_clean.csv', blocked)
            self.assertEqual(result.returncode, 1)
            self.assertNotIn('Traceback', result.stderr)

    def test_zero_group_and_zero_issue_csvs_have_explicit_source_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = base / 'invalid.csv'
            self.write_rows(source, [row('invalid', company='')])
            processed = self.run_cli('process', source, base / 'out')
            self.assertEqual(processed.returncode, 2, processed.stderr)
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            handoffs = list(csv.DictReader(io.StringIO((base / 'out/handoff.csv').read_text(encoding='utf-8'))))
            self.assertEqual(len(handoffs), 1)
            self.assertEqual(handoffs[0]['record_type'], 'metadata')
            self.assertEqual(handoffs[0]['group_id'], '')
            self.assertEqual(handoffs[0]['input_sha256'], digest)
            clean = self.run_cli('process', ROOT / 'data/leads_clean.csv', base / 'clean')
            self.assertEqual(clean.returncode, 0, clean.stderr)
            issues = list(csv.DictReader(io.StringIO((base / 'clean/issues.csv').read_text(encoding='utf-8'))))
            self.assertEqual(issues[0]['record_type'], 'metadata')
            self.assertEqual(issues[0]['code'], 'no_issues')

    def test_process_refuses_to_overwrite_its_input(self):
        for name in ['handoff.csv', 'issues.csv']:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                source = base / name
                original = (ROOT / 'data/leads_clean.csv').read_bytes()
                source.write_bytes(original)
                (base / 'sentinel.txt').write_bytes(b'unchanged')
                before = {path.name: path.read_bytes() for path in base.iterdir()}
                result = self.run_cli('process', source, base)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(source.read_bytes(), original)
                self.assertEqual({path.name: path.read_bytes() for path in base.iterdir()}, before)
                self.assertNotIn('Traceback', result.stderr)

    def test_preflight_rejects_all_hardlink_and_symlink_aliases_without_any_writes(self):
        for name in sorted(OUTPUTS):
            for kind in ['hardlink', 'symlink']:
                with self.subTest(name=name, kind=kind), tempfile.TemporaryDirectory() as directory:
                    base = Path(directory)
                    source = base / 'input.csv'
                    original = (ROOT / 'data/leads_clean.csv').read_bytes()
                    source.write_bytes(original)
                    output = base / 'out'
                    output.mkdir()
                    for artifact in OUTPUTS:
                        (output / artifact).write_bytes(b'previous output')
                    (output / name).unlink()
                    if kind == 'hardlink':
                        os.link(source, output / name)
                    else:
                        (output / name).symlink_to(source)
                    (output / 'sentinel.txt').write_bytes(b'unchanged')
                    before = {path.name: path.read_bytes() for path in output.iterdir()}
                    result = self.run_cli('process', source, output)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(source.read_bytes(), original)
                    self.assertEqual({path.name: path.read_bytes() for path in output.iterdir()}, before)
                    self.assertNotIn('Traceback', result.stderr)

    def test_invalid_no_row_is_visible_in_issues_and_never_joins_valid_group(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = base / 'invalid-no.csv'
            self.write_rows(source, [row('valid'), row('invalid-no', company='', contact_permission='no')])
            result = self.run_cli('process', source, base / 'out')
            self.assertEqual(result.returncode, 2, result.stderr)
            payload = json.loads((base / 'out/summary.json').read_text(encoding='utf-8'))
            self.assertEqual(payload['groups'][0]['status'], 'ready_for_review')
            self.assertEqual(payload['groups'][0]['source_lead_ids'], ['valid'])
            issues = list(csv.DictReader(io.StringIO((base / 'out/issues.csv').read_text(encoding='utf-8'))))
            self.assertIn('contact_permission', issues[0])
            self.assertEqual(issues[0]['contact_permission'], 'no')
            self.assertEqual(issues[0]['contact_ref'], 'demo-contact-001')


if __name__ == '__main__':
    unittest.main()
