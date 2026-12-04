"""Read synthetic CSV records, validate them, and apply explicit group rules."""

from collections import Counter, defaultdict
import csv
from datetime import date
import hashlib
import io
from pathlib import Path
import re
import unicodedata


FIELDS = ('lead_id', 'company', 'contact_ref', 'demand', 'source',
          'received_at', 'contact_permission')
MAX_INPUT_BYTES = 10 * 1024 * 1024
MAX_ROWS = 50_000
MAX_FIELD_CHARS = 100_000


class InputError(ValueError):
    """A file-level input or parameter problem prevents safe processing."""


def normalize(value: str) -> str:
    """Exact comparison key; original input strings remain in lineage."""
    return ' '.join(unicodedata.normalize('NFKC', value).strip().casefold().split())


def strict_date(value: str) -> date:
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
        raise InputError('Date must use YYYY-MM-DD exactly.')
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise InputError('Date must be a real calendar date.') from error


def _check_csv_quotes(text: str) -> None:
    """Reject bare or trailing quote characters that csv.reader can accept."""
    state = 'start'
    for char in text:
        if state == 'quoted':
            if char == '"':
                state = 'closed'
        elif state == 'closed':
            if char == '"':
                state = 'quoted'
            elif char == ',':
                state = 'start'
            elif char in '\r\n':
                state = 'start'
            else:
                raise InputError('Malformed CSV: characters after a closing quote.')
        elif char == '"':
            if state != 'start':
                raise InputError('Malformed CSV: quote inside an unquoted field.')
            state = 'quoted'
        elif char == ',' or char in '\r\n':
            state = 'start'
        else:
            state = 'unquoted'
    if state == 'quoted':
        raise InputError('Malformed CSV: unclosed quoted field.')


def _read_rows(path: Path) -> tuple[bytes, list[str], list[list[str]]]:
    try:
        with path.open('rb') as stream:
            raw = stream.read(MAX_INPUT_BYTES + 1)
    except OSError as error:
        raise InputError(f'Cannot read input: {error.strerror or error.__class__.__name__}.') from error
    if len(raw) > MAX_INPUT_BYTES:
        raise InputError('Input exceeds the 10 MiB limit.')
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError as error:
        raise InputError('Input must be UTF-8 CSV.') from error
    if '\x00' in text:
        raise InputError('NUL characters are not supported in CSV.')
    _check_csv_quotes(text)
    try:
        reader = csv.reader(io.StringIO(text, newline=''), strict=True)
        header = next(reader, None)
        if header is None:
            raise InputError('CSV is empty; a header and records are required.')
        if len(header) != len(set(header)):
            raise InputError('CSV header contains duplicate names.')
        if set(header) != set(FIELDS) or len(header) != len(FIELDS):
            raise InputError('CSV header must contain exactly the seven documented field names.')
        rows = []
        for values in reader:
            if len(rows) >= MAX_ROWS:
                raise InputError('Input exceeds the 50,000 record limit.')
            if any(len(value) > MAX_FIELD_CHARS for value in values):
                raise InputError('A field exceeds the 100,000 character limit.')
            rows.append(values)
    except csv.Error as error:
        raise InputError(f'Malformed CSV: {error}.') from error
    if not rows:
        raise InputError('CSV must contain at least one data record.')
    return raw, header, rows


def _issue(row_number: int, values: dict, field: str, code: str, message: str) -> dict:
    return {'row_number': row_number, 'lead_id': values.get('lead_id', ''),
            'contact_ref': values.get('contact_ref', ''),
            'contact_permission': values.get('contact_permission', ''),
            'field': field, 'code': code, 'message': message}


def read_and_process(input_path: Path, as_of: str) -> dict:
    """Return the canonical, JSON-serializable result without writing files."""
    cutoff = strict_date(as_of)
    try:
        path = Path(input_path)
    except TypeError as error:
        raise InputError('Input must be a filesystem path.') from error
    raw, header, records = _read_rows(path)
    source_rows = []
    for number, fields in enumerate(records, start=2):
        mapping = dict(zip(header, fields))
        values = {field: mapping.get(field, '') for field in FIELDS}
        source_rows.append({'row_number': number, 'raw_fields': fields,
                            'values': values, 'valid': False, 'issues': []})

    identifiers = Counter(normalize(row['values']['lead_id']) for row in source_rows
                          if normalize(row['values']['lead_id']))
    issues = []
    for row in source_rows:
        values, number = row['values'], row['row_number']
        found = []
        if len(row['raw_fields']) != len(FIELDS):
            found.append(_issue(number, values, '*', 'field_count',
                                f'Expected 7 fields; found {len(row["raw_fields"])}.'))
        else:
            for field in FIELDS:
                if not normalize(values[field]):
                    found.append(_issue(number, values, field, 'required', 'Required field is blank.'))
            if normalize(values['received_at']):
                try:
                    received = strict_date(values['received_at'])
                    if received > cutoff:
                        found.append(_issue(number, values, 'received_at', 'future_date',
                                            'Received date is later than as_of.'))
                except InputError:
                    found.append(_issue(number, values, 'received_at', 'invalid_date',
                                        'Expected a real YYYY-MM-DD date.'))
            permission = normalize(values['contact_permission'])
            if permission and permission not in {'yes', 'no', 'unknown'}:
                found.append(_issue(number, values, 'contact_permission', 'invalid_permission',
                                    'Allowed values: yes, no, unknown.'))
        identifier = normalize(values['lead_id'])
        if identifier and identifiers[identifier] > 1:
            found.append(_issue(number, values, 'lead_id', 'duplicate_lead_id',
                                'Every occurrence of a repeated normalized lead_id is invalid.'))
        row['issues'] = found
        row['valid'] = not found
        issues.extend(found)

    buckets = defaultdict(list)
    for row in source_rows:
        if row['valid']:
            buckets[normalize(row['values']['contact_ref'])].append(row)
    groups = []
    for number, (contact, rows) in enumerate(sorted(buckets.items()), start=1):
        companies = sorted({row['values']['company'] for row in rows})
        demands = sorted({row['values']['demand'] for row in rows})
        permissions = {normalize(row['values']['contact_permission']) for row in rows}
        reasons = []
        if len({normalize(value) for value in companies}) > 1:
            reasons.append('company_conflict')
        if len({normalize(value) for value in demands}) > 1:
            reasons.append('demand_conflict')
        if 'no' in permissions:
            reasons.append('permission_no')
        if 'unknown' in permissions:
            reasons.append('permission_unknown')
        status = ('do_not_contact' if 'no' in permissions else
                  'needs_review' if reasons else 'ready_for_review')
        representative = None
        collapsed = 0
        if status == 'ready_for_review':
            selected = min(rows, key=lambda row: (-strict_date(row['values']['received_at']).toordinal(),
                                                  row['values']['lead_id']))
            representative = {'row_number': selected['row_number'], 'values': selected['values']}
            collapsed = len(rows) - 1
        groups.append({
            'group_id': f'G{number:03d}', 'contact_ref_normalized': contact,
            'status': status, 'review_status': 'pending', 'reasons': reasons,
            'company_variants': companies, 'demand_variants': demands,
            'permission_values': sorted(permissions),
            'source_row_numbers': [row['row_number'] for row in rows],
            'source_lead_ids': [row['values']['lead_id'] for row in rows],
            'sources': [row['values']['source'] for row in rows],
            'representative': representative,
            'collapsed_eligible_duplicate_rows': collapsed,
        })
    invalid_count = sum(not row['valid'] for row in source_rows)
    counts = Counter(group['status'] for group in groups)
    return {
        'schema_version': 1, 'version': '0.1.0', 'data_mode': 'synthetic',
        'review_status': 'pending', 'as_of': as_of,
        'input': {'name': path.name, 'sha256': hashlib.sha256(raw).hexdigest()},
        'summary': {
            'input_rows': len(source_rows), 'invalid_rows': invalid_count,
            'valid_rows': len(source_rows) - invalid_count, 'groups': len(groups),
            'ready_for_review': counts['ready_for_review'],
            'do_not_contact': counts['do_not_contact'], 'needs_review': counts['needs_review'],
            'collapsed_eligible_duplicate_rows': sum(g['collapsed_eligible_duplicate_rows'] for g in groups),
        },
        'groups': groups, 'issues': issues, 'source_rows': source_rows,
    }
