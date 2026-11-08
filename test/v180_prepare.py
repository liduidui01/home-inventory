#!/usr/bin/env python3
"""Verify synthetic v1.8 seeds against the existing v1.7 PHP store, not future APIs."""
import copy
import datetime as dt
from decimal import Decimal
import json
from pathlib import Path
import sqlite3

from v170_ai_atomic import Fixture

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / 'test/fixtures/v180/acceptance.json'


def expand_seed(fixture):
    document = copy.deepcopy(fixture['seed']['document'])
    series_keys = {}
    for series in fixture['seed']['series']:
        keys = []
        for index in range(1, series['count'] + 1):
            key = series['prefix'] + f'{index:02}'
            document['items'].append(dict(series['template'], key=key,
                                          name=series['name_prefix'] + f'{index:02}'))
            keys.append(key)
        series_keys[series['id']] = keys
    return document, series_keys


def oracle_rows(rows, query, today):
    """Small independent seed oracle; deliberately covers fixture queries only."""
    selected = [r for r in rows if query.get('scope') == 'all' or r['archived_at'] is None]
    group = query.get('semantic_group')
    if group:
        category = {'food': '食品', 'electronics': '电子产品'}[group]
        selected = [r for r in selected if r['category'] == category]
    if query.get('text'):
        selected = [r for r in selected if query['text'] in r['name']]
    status = query.get('status')
    if status == 'low_stock':
        selected = [r for r in selected if r['min_quantity'] is not None
                    and r['quantity'] <= r['min_quantity']]
    elif status == 'expired':
        selected = [r for r in selected if r['due_date'] and r['due_date'] < str(today)]
    elif status == 'expiring':
        selected = [r for r in selected if r['due_date'] and
                    0 <= (dt.date.fromisoformat(r['due_date']) - today).days <= r['reminder_days']]
    return sorted(selected, key=lambda r: (r['purchased_date'] or '', r['id']), reverse=True)


def main():
    fixture = json.loads(PATH.read_text())
    assert fixture['synthetic'] is True and fixture['version'] == 1
    document, series = expand_seed(fixture)
    keys = [row['key'] for row in document['items']]
    assert len(keys) == len(set(keys)) == fixture['seed']['expected']['items']
    cases = fixture['query_cases'] + fixture['planned_cases']
    assert len({case['id'] for case in cases}) == len(cases)
    assert {case['stage'] for case in fixture['planned_cases']} == set(range(2, 11))
    assert all(key in keys for key in fixture['seed']['archive_keys'])

    with Fixture() as household:
        receipt = household.commit('v180_synthetic_seed', document)
        ids = dict(zip(keys, receipt['item_ids'], strict=True))
        for key in fixture['seed']['archive_keys']:
            household.call('archive', id=ids[key])
        with sqlite3.connect(household.directory / 'household.db') as db:
            db.row_factory = sqlite3.Row
            rows = [dict(row) for row in db.execute('SELECT * FROM items')]
            assert db.execute('PRAGMA user_version').fetchone()[0] == 4
        by_id = {row['id']: row for row in rows}
        for source in document['items']:
            actual = by_id[ids[source['key']]]
            assert actual['name'] == source['name']
            assert Decimal(str(actual['quantity'])) == Decimal(str(source['quantity']))
            assert actual['unit'] == source['unit']
            for field in ['purchased_date', 'due_date', 'min_quantity']:
                assert actual[field] == source.get(field), (source['key'], field)
        expected = fixture['seed']['expected']
        assert len(rows) == expected['items']
        assert sum(row['archived_at'] is None for row in rows) == expected['active']
        assert sum(row['archived_at'] is not None for row in rows) == expected['archived']
        today = dt.date.fromisoformat(fixture['reference_date'])
        for case in fixture['query_cases']:
            matches = oracle_rows(rows, case['query'], today)
            wanted = case['expected']
            assert len(matches) == wanted['matched_count'], case['id']
            size = case.get('page_size', 60)
            offset = (case.get('page', 1) - 1) * size
            actual_ids = [row['id'] for row in matches[offset:offset + size]]
            expected_keys = list(wanted['keys'])
            for identifier in wanted.get('include_series', []):
                expected_keys.extend(series[identifier])
            if 'series_slice' in wanted:
                part = wanted['series_slice']
                subset = series[part['id']][part['from'] - 1:part['to']]
                expected_keys.extend(reversed(subset) if part['order'] == 'id_desc' else subset)
            expected_ids = [ids[key] for key in expected_keys]
            if wanted.get('ordered'):
                assert actual_ids == expected_ids, case['id']
            else:
                assert {row['id'] for row in matches} == set(expected_ids), case['id']
            if 'quantity_by_unit' in wanted:
                quantities = {}
                for row in matches:
                    unit = row['unit']
                    quantities[unit] = quantities.get(unit, Decimal(0)) + Decimal(str(row['quantity']))
                assert quantities == {u: Decimal(str(q)) for u, q in wanted['quantity_by_unit'].items()}, case['id']
            if 'provider_max_items' in wanted:
                assert len(matches) > wanted['provider_max_items']
            print('PASS seed expectation ' + case['id'])
        backup = household.call('backup')
        assert backup['version'] == 4 and 'local_state' not in backup['data']
        assert 'v180_synthetic_seed' not in json.dumps(backup)
        household.call('restore', body=backup)
        assert household.call('backup')['data'] == backup['data']
        assert household.call('context')['generation'] != household.generation
    print(f"Preparation verified: {len(keys)} synthetic items, {len(fixture['query_cases'])} seed expectations, "
          f"v4 backup round-trip; {len(fixture['planned_cases'])} future cases NOT executed.")


if __name__ == '__main__':
    main()
