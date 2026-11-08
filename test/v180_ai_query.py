#!/usr/bin/env python3
"""Actual read-only PHP query checks and portable Android golden results; synthetic only."""
import argparse
import copy
import json
import os
from pathlib import Path
import subprocess

from v170_ai_atomic import Fixture
from v180_prepare import expand_seed

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / 'test/fixtures/v180/query-golden.json'
COUNT = 0


def check(value, label):
    global COUNT
    assert value, label
    COUNT += 1
    print('PASS ' + label, flush=True)


class QueryFixture(Fixture):
    def raw(self, operation, **values):
        if operation != 'query':
            return super().raw(operation, **values)
        result = subprocess.run(['php', str(ROOT / 'test/v180_ai_query_probe.php')], cwd=ROOT,
                                env=dict(os.environ, HOME_INVENTORY_AI_TEST_DATA=str(self.directory)),
                                input=json.dumps(values), capture_output=True, text=True, timeout=20)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    def query(self, query, **values):
        return self.call('query', body=dict(version=1, generation=self.generation, query=query, **values), today='2026-11-06')


def golden_results(write):
    fixture = json.loads((ROOT / 'test/fixtures/v180/acceptance.json').read_text())
    document, series = expand_seed(fixture)
    with QueryFixture() as f:
        receipt = f.commit('v180_query_seed', document)
        ids = dict(zip([i['key'] for i in document['items']], receipt['item_ids'], strict=True))
        for key in fixture['seed']['archive_keys']:
            f.call('archive', id=ids[key])
        before = f.dump()
        golden = dict(version=1, reference_date=fixture['reference_date'], document=document,
                      archive_keys=fixture['seed']['archive_keys'], ids=ids, cases=[])
        for case in fixture['query_cases']:
            paging = {k: case[k] for k in ['page', 'page_size'] if k in case}
            result = f.query(case['query'], **paging)
            expected = case['expected']
            keys = list(expected.get('keys', []))
            for name in expected.get('include_series', []):
                keys += series[name]
            if 'series_slice' in expected:
                part = expected['series_slice']
                keys += series[part['id']][part['from']-1:part['to']]
            actual_ids = [i['id'] for i in result['items']]
            if expected.get('ordered'):
                check(actual_ids == sorted([ids[k] for k in keys], reverse=True), case['id'] + ' ordered page')
            elif len(keys) <= 60:
                check(set(actual_ids) == {ids[k] for k in keys}, case['id'] + ' matched actual records')
            check(result['matched_count'] == expected['matched_count'], case['id'] + ' true total')
            if 'quantity_by_unit' in expected:
                check(result['quantity_by_unit'] == expected['quantity_by_unit'], case['id'] + ' per-unit totals')
            provider = result['provider_context']
            check(provider['matched_count'] == result['matched_count'] and provider['shown_count'] == min(50, result['matched_count']) and provider['truncated'] == (result['matched_count'] > 50), case['id'] + ' bounded whole-result provider summary')
            assert f.dump() == before, 'Query changed SQLite rows'
            normalized = copy.deepcopy(result)
            normalized['generation'] = '$GENERATION'
            normalized['revision'] = '$REVISION'
            golden['cases'].append(dict(id=case['id'], query=case['query'], **paging, expected=normalized))
        first = f.query({'semantic_group': 'food'})
        second = f.query({'semantic_group': 'food'}, page=2)
        check(first['provider_context'] == second['provider_context'], 'page two does not become the provider context')
        check(len(first['items']) == 60 and len(second['items']) == 5, '60 per page and remaining page five')
        check(f.query({}, page=100)['items'] == [] and f.query({}, page=100)['matched_count'] == 70, 'empty page keeps total')
        archived = f.query({'scope': 'archived'})
        check([row['id'] for row in archived['items']] == [ids['rice_archived']] and bool(archived['items'][0]['archived_at']), 'explicit archive scope returns the archived local card')
        check(f.query({'scope': 'active', 'ids': [ids['rice_archived']]})['matched_count'] == 0, 'default active inventory never leaks archived records into its count')
        check(f.dump() == before, 'all seed queries leave every table and local state unchanged')
        if write:
            GOLDEN.write_text(json.dumps(golden, ensure_ascii=False, indent=2) + '\n')
            print('WROTE ' + str(GOLDEN))
        else:
            check(json.loads(GOLDEN.read_text()) == golden, 'committed golden matches fresh PHP query output')


def boundaries():
    with QueryFixture() as f:
        document = dict(format='household-import', version=1, metadata=[], items=[
            dict(name='ＡＰＰＬＥ　ＣＡＦÉ', quantity=0.1, unit='个', category='电子产品', location='厨房2 / 抽屉', tags=['ＮＦＣ']),
            dict(name='apple cafe\u0301', quantity=0.2, unit='个', category='水果', location='厨房 / 冰箱', purchased_date='2026-01-01', due_date='2026-11-06', reminder_days=0),
            dict(name='未分类苹果手机', quantity=1, unit='台', category='未分类', location='厨房 / 冰箱 / 上层'),
            dict(name='未分类牛奶', quantity=2, unit='瓶', category='未分类', location='厨房 / 冰箱'),
            dict(name='牛奶护肤品', quantity=1, unit='瓶', category='护肤', location='浴室'),
            dict(name='合成饮料(示例)', quantity=3, unit='瓶', category='饮料(示例)', location='厨房')])
        receipt = f.commit('v180_query_boundaries', document)
        ids = receipt['item_ids']
        f.execute('UPDATE items SET category=? WHERE id=?', ('电子产品', ids[0]))
        f.execute('UPDATE items SET category=? WHERE id=?', ('水果', ids[1]))
        f.execute('UPDATE items SET category=? WHERE id=?', ('护肤', ids[4]))
        f.execute('UPDATE items SET category=? WHERE id=?', ('饮料(示例)', ids[5]))
        f.execute('INSERT INTO item_photos(item_id,mime,data,hash) VALUES(?,?,?,?)', (ids[0], 'image/jpeg', b'synthetic-not-a-real-photo', 'c'*64))
        before = f.dump()
        rows = lambda query: [i['id'] for i in f.query(query)['items']]
        check(set(rows({'text': '  apple\n CAFÉ '})) == set(ids[:2]), 'NFKC, lowercase, composed/decomposed and whitespace keyword intersection')
        check(rows({'text': 'nfc'}) == [ids[0]], 'Unicode normalized tags are searchable')
        check(set(rows({'location': '厨房/冰箱'})) == set(ids[1:4]), 'location includes descendants but excludes similarly named sibling')
        check(set(rows({'semantic_group': 'electronics'})) == {ids[0], ids[2]}, 'explicit electronics and uncategorized phone are electronics')
        check(set(rows({'semantic_group': 'food'})) == {ids[1], ids[3], ids[5]}, 'food synonyms and unknown milk without electronics or skincare')
        check(rows({'ids': []}) == [] and rows({'categories': []}) == [], 'explicit empty filters return zero rows')
        check(rows({'ids': [ids[1], ids[1]], 'categories': ['水果']}) == [ids[1]], 'filter intersection and duplicate normalization')
        check(f.query({'ids': ids[:2]})['quantity_by_unit'] == {'个': 0.3}, 'small decimal totals exclude binary accumulation noise')
        check(rows({'status': 'expiring', 'due_from': '2026-11-06', 'due_to': '2026-11-06'}) == [ids[1]], 'today date and zero-day expiry window are inclusive')
        check(rows({'status': 'expired'}) == [], 'due today is not already expired')
        check(rows({'purchased_from': '2026-01-01', 'purchased_to': '2026-01-01', 'quantity_min': .2, 'quantity_max': .2}) == [ids[1]], 'inclusive purchase and quantity ranges exclude unknown dates')
        result = f.query({'ids': [ids[0]]})
        check(result['items'][0]['photo_hash'] == 'c'*64, 'local card has hash without loading a photo')
        allowed = set('id name category location state brand quantity unit min_quantity due_date purchased_date reminder_days reminder_time tags'.split())
        check(set(result['provider_context']['items'][0]) == allowed and set(result['items'][0]) == allowed | {'archived_at', 'photo_hash'}, 'provider and local rows have exact privacy whitelists')
        revision = result['revision']
        check(f.query({}, revision=revision)['revision'] == revision, 'same-revision pagination succeeds')
        check(f.dump() == before, 'Unicode, summary and photo queries perform zero SQLite writes')
        invalid = [dict(sql='SELECT *'), dict(text=None), dict(text='a'*501), dict(text='x\x00'), dict(ids={}), dict(ids=[True]), dict(ids=[0]), dict(ids=[9007199254740992]), dict(categories=['']), dict(location='厨房//抽屉'), dict(due_from='2026-02-30'), dict(due_from='0000-01-01'), dict(due_from='2026-11-07', due_to='2026-11-06'), dict(quantity_min=True), dict(quantity_min=-1), dict(quantity_min=2, quantity_max=1), dict(scope=' active'), dict(status='unknown'), dict(semantic_group='medicine')]
        for q in invalid:
            f.failed('query', body=dict(version=1, generation=f.generation, query=q), today='2026-11-06')
        for paging in [dict(page=None), dict(page=0), dict(page=1000001), dict(page_size=61), dict(revision='x')]:
            f.failed('query', body=dict(version=1, generation=f.generation, query={}, **paging), today='2026-11-06')
        check(f.dump() == before, str(len(invalid)+5) + ' invalid inputs rejected without writes')
        f.failed('query', 'AI_STALE_GENERATION', body=dict(version=1, generation='f'*32, query={}), today='2026-11-06')
        f.failed('query', 'AI_ACCESS_DENIED', body=dict(version=1, generation=f.generation, query={}), member_id=9999, today='2026-11-06')
        check(f.dump() == before, 'stale generation and removed actor cannot read or write')
        f.execute('UPDATE items SET quantity=4 WHERE id=?', (ids[0],))
        changed = f.dump()
        f.failed('query', 'AI_QUERY_CHANGED', body=dict(version=1, generation=f.generation, query={}, revision=revision), today='2026-11-06')
        check(f.dump() == changed, 'pagination refuses changed family revision without writes')
        f.execute('UPDATE items SET name=? WHERE id=?', ('旧物品\x01\u0085保留文字', ids[0]))
        check(rows({'text': '旧物品 保留文字'}) == [ids[0]], 'legacy database normalization does not impose request-only validation')
        check(rows({'text': '没有这件物品'}) == [], 'unmatched legacy control text cannot break an unrelated inventory query')


def http_checks():
    import api
    with api.server() as (url, directory):
        owner = api.Client(url)
        context = owner.call('/ai/context')
        check(context['intent_version'] == 2 and context['supported_operations'] == ['ask', 'query', 'add_items', 'setup_draft', 'update_items', 'archive_items'], 'HTTP advertises only executable PHP operations')
        owner.call('/items', dict(name='HTTP合成牛奶', quantity=2, category='食品'), status=201)
        body = dict(version=1, generation=context['generation'], query={})
        before = owner.call('/backup')
        result = owner.call('/ai/query', body)
        check(result['matched_count'] == 1 and result['provider_context']['matched_count'] == 1, 'HTTP local query returns actual inventory')
        check(owner.call('/backup') == before, 'HTTP query leaves family backup unchanged')
        for query in [[], None, dict(ids={}), dict(categories={})]:
            owner.call('/ai/query', dict(body, query=query), status=400)
        check(True, 'HTTP rejects damaged query/list object structure')
        guest = api.Client(url, owner=False)
        check(guest.call('/ai/query', body, status=401)['code'] == 'AUTH_REQUIRED', 'HTTP unauthenticated request rejected')
        invited = owner.call('/family/invite', {'name': 'HTTP查询成员'}, status=201)
        token = invited['token']
        member = api.Client(url, owner=False)
        joined = member.call('/invitations/' + token, {})
        member.call('/ai/query', body)
        owner.call('/family/members/' + str(joined['member_id']), method='DELETE')
        check(member.call('/ai/query', body, status=403)['code'] == 'MEMBER_REMOVED', 'HTTP revoked member cannot continue querying')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--write-golden', action='store_true')
    parser.add_argument('--http', action='store_true')
    args = parser.parse_args()
    if args.http:
        http_checks()
    else:
        golden_results(args.write_golden)
        boundaries()
    print(str(COUNT) + ' PHP local-query checks passed (synthetic only).')


if __name__ == '__main__':
    main()
