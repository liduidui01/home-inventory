#!/usr/bin/env python3
"""Regression and size/performance checks using disposable synthetic households."""
import copy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import urllib.error
import urllib.request
from unittest.mock import patch

sys.dont_write_bytecode = True
import api as baseline

ROOT = Path(__file__).resolve().parents[1]
COUNT = 0


def check(value, message):
    global COUNT
    if not value:
        raise AssertionError(message)
    COUNT += 1
    print('PASS ' + message, flush=True)


def conditional(client, etag=None):
    headers = {'If-None-Match': etag} if etag else {}
    request = urllib.request.Request(client.url+'/api/v1/state', headers=headers)
    try:
        response = client.opener.open(request, timeout=20)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        body = response.read()
        return response.status, response.headers, body


def run_runtime_mode():
    for mode, expected in [('0', False), ('1', True)]:
        with patch.dict('os.environ', {'HOME_INVENTORY_PREVIEW': mode}):
            with baseline.server() as (url, _):
                client = baseline.Client(url)
                backup = client.call('/backup')
                backup['data']['settings'].append({'key': 'demo', 'value': '1'})
                client.call('/backup/restore', backup)
                check(client.state()['demo'] is expected,
                      'restored preview flag does not override runtime mode HOME_INVENTORY_PREVIEW='+mode)
                check(client.call('/backup')['data'] == backup['data'],
                      'runtime mode '+mode+' leaves the complete backup and historical demo setting untouched')


def run_api(url, directory):
    client = baseline.Client(url)
    # Enough rows to exercise the actual large-state wire path without private data.
    with sqlite3.connect(directory/'household.db') as database:
        database.executemany(
            "INSERT INTO items(name,category,quantity,purchased_date,updated_by) VALUES(?,'衣物',1,'2026-01-01',1)",
            [(f'合成物品 {i}',) for i in range(5000)])
    status, headers, body = conditional(client)
    etag = headers.get('ETag')
    check(status == 200 and etag and etag.startswith('"') and len(json.loads(body)['items']) == 5000,
          'full state supplies a strong ETag for a 5,000-item household')
    status, cached_headers, cached = conditional(client, etag)
    check(status == 304 and cached == b'' and cached_headers.get('ETag') == etag,
          'unchanged state returns 304 with no JSON payload')
    check('no-store' in cached_headers.get('Cache-Control', '').split(',')[0].strip(),
          'conditional state remains outside persistent HTTP caches')
    check(conditional(client, 'W/'+etag)[0] == 304 and conditional(client, '"not-current", '+etag)[0] == 304,
          'conditional reads support weak validators and ETag lists')
    print(f'Synthetic state transfer: 200 = {len(body):,} body bytes; 304 = {len(cached)} body bytes.', flush=True)

    item = client.call('/items', {'name': '缓存测试物品', 'quantity': 1, 'tags': ['0']}, status=201)['id']
    status, changed_headers, changed = conditional(client, etag)
    check(status == 200 and changed_headers.get('ETag') != etag,
          'successful mutation invalidates a previously held state validator')
    check(next(row for row in json.loads(changed)['items'] if row['id'] == item)['tags'] == ['0'],
          'a nonempty zero tag is retained instead of being dropped')
    previous = changed_headers['ETag']
    for quantity in [2, 3]:
        # Identical second-resolution timestamps must never stand in for content.
        with sqlite3.connect(directory/'household.db') as database:
            database.execute("UPDATE items SET quantity=?,updated_at='2026-01-01 00:00:00' WHERE id=?", (quantity, item))
        status, same_second_headers, raw = conditional(client, previous)
        check(status == 200 and same_second_headers['ETag'] != previous
              and next(row for row in json.loads(raw)['items'] if row['id'] == item)['quantity'] == quantity,
              'different writes with identical updated_at values invalidate state: quantity '+str(quantity))
        previous = same_second_headers['ETag']

    invite = client.call('/family/invite', {'name': '缓存测试家人'}, status=201)
    member = baseline.Client(url)
    member.call('/invitations/'+invite['token'], {})
    _, owner_headers, owner_body = conditional(client)
    status, member_headers, member_body = conditional(member, owner_headers['ETag'])
    check(status == 200 and member_headers['ETag'] != owner_headers['ETag']
          and json.loads(member_body)['current_member_id'] != json.loads(owner_body)['current_member_id'],
          'state validators cannot reuse another family member identity')
    check(conditional(member, member_headers['ETag'])[0] == 304,
          'each member can independently reuse an unchanged state validator')

    backup = client.call('/backup')
    client.call('/items/'+str(item), {'name': '恢复前临时名称', 'quantity': 9}, 'PUT')
    _, before_restore_headers, _ = conditional(client)
    client.call('/backup/restore', backup)
    status, _, restored = conditional(client, before_restore_headers['ETag'])
    check(status == 200 and next(row for row in json.loads(restored)['items'] if row['id'] == item)['quantity'] == 3,
          'complete backup restore invalidates stale state and restores the original quantity')

    unchanged = client.call('/backup')['data']
    invalid_backups = []
    for field, value in [('tags_json', 'invalid json'), ('tags_json', '[{"bad":"tag"}]'),
                         ('custom_json', '{"bad":["nested"]}'), ('due_date', '2026-02-30')]:
        bad = copy.deepcopy(backup)
        bad['data']['items'][-1][field] = value
        invalid_backups.append(bad)
    bad = copy.deepcopy(backup)
    bad['data']['metadata'][0]['fields_json'] = '{"not":"an array"}'
    invalid_backups.append(bad)
    for bad in invalid_backups:
        client.call('/backup/restore', bad, status=422)
    check(client.call('/backup')['data'] == unchanged,
          'damaged backup JSON, nested values and invalid dates never replace any current data')

    for bad in [
        {'name': '坏标签', 'tags': [{'unexpected': 'object'}]},
        {'name': '坏位置', 'location': {'unexpected': 'object'}},
        {'name': '坏自定义字段', 'custom_values': {'bad': []}},
        {'name': '含控制字符的坏日期', 'due_date': '2026-01-01\u0000'},
    ]:
        client.call('/items', bad, status=422)
    client.call('/metadata', {'kind': 'category', 'value': '坏字段', 'fields': [[]]}, status=422)
    client.call('/metadata', {'kind': 'category', 'value': '重复字段', 'custom_fields': [
        {'key': 'same', 'label': '甲'}, {'key': 'same', 'label': '乙'}]}, status=422)
    check(client.call('/backup')['data'] == unchanged,
          'malformed tags, optional fields and duplicate custom keys return clean errors without writes')
    client.call('/reminders', {'name': '坏备注提醒', 'due_date': '2026-01-01', 'note': []}, status=422)
    client.call('/lists', {'name': '坏备注清单', 'note': []}, status=422)
    listing = client.call('/lists', {'name': '验证清单'}, status=201)['id']
    before_entries = client.call('/backup')['data']
    client.call(f'/lists/{listing}/entries', {'item_id': [item], 'title': '坏物品标识'}, status=422)
    client.call(f'/lists/{listing}/entries', {'title': ['坏标题']}, status=422)
    check(client.call('/backup')['data'] == before_entries,
          'reminder notes and checklist fields reject malformed structures without warning-corrupted JSON')
    client.call(f'/lists/{listing}/entries', {'title': '0'}, status=201)
    check(client.state()['lists'][0]['entries'][0]['title'] == '0',
          'a nonempty zero checklist title is saved rather than treated as blank')

    reminder = client.call('/reminders', {'name': '极端周期测试', 'due_date': '2026-01-01',
                                         'period_unit': 'year', 'period_interval': 100000}, status=201)['id']
    before = client.call('/backup')['data']
    client.call(f'/reminders/{reminder}/complete', {}, status=422)
    check(client.call('/backup')['data'] == before,
          'out-of-range recurring dates cannot corrupt a reminder or append a completion log')

    # Object-only API parsing is still enforced after removing the duplicate decode.
    raw = urllib.request.Request(url+'/api/v1/items', data=b'[]',
                                 headers={'Content-Type': 'application/json'}, method='POST')
    try:
        client.opener.open(raw)
    except urllib.error.HTTPError as error:
        check(error.code == 422 and isinstance(json.loads(error.read())['error'], str),
              'request bodies must remain JSON objects after single-pass decoding')
    else:
        raise AssertionError('JSON arrays were accepted as API request objects')

    category_data = {'kind': 'category', 'value': '曾变更类型的分类', 'custom_fields': [
        {'key': 'size', 'label': '尺寸', 'type': 'text'}]}
    category = client.call('/metadata', category_data, status=201)['id']
    historical_item = {'name': '配置变更前的衣物', 'category': category_data['value'],
                       'custom_values': {'size': '大号'}}
    historical_id = client.call('/items', historical_item, status=201)['id']
    category_data['custom_fields'][0]['type'] = 'number'
    client.call(f'/metadata/{category}', category_data, 'PUT')
    changed_config_backup = client.call('/backup')
    client.call('/backup/restore', changed_config_backup)
    check(client.call('/backup')['data'] == changed_config_backup['data']
          and next(row for row in client.state()['items'] if row['id'] == historical_id)['custom_values']['size'] == '大号',
          'backup roundtrip preserves historical text after its category field becomes numeric')
    client.call('/items', historical_item, status=422)
    client.call(f'/items/{historical_id}', historical_item, 'PUT', status=422)
    check(client.call('/backup')['data'] == changed_config_backup['data'],
          'new and edited items still validate the current category type after historical restore')

    # v1.2 allowed these optional values without a length limit and automatically
    # registered their metadata. The exported data must remain losslessly usable.
    long_value = '历史长字段' * 100
    long_item = {'name': '旧版合法长字段', **{key: long_value for key in [
        'location', 'category', 'state', 'brand', 'unit', 'season']}, 'tags': [long_value]}
    long_id = client.call('/items', long_item, status=201)['id']
    long_backup = client.call('/backup')
    client.call('/backup/restore', long_backup)
    restored_item = next(row for row in client.state()['items'] if row['id'] == long_id)
    check(client.call('/backup')['data'] == long_backup['data']
          and all(restored_item[key] == value for key, value in long_item.items()),
          'long historical optional fields and automatically registered metadata roundtrip without truncation')
    version_one = copy.deepcopy(long_backup)
    version_one['version'] = 1
    del version_one['data']['import_sources']
    client.call('/backup/restore', version_one)
    check(client.call('/backup')['data'] == long_backup['data'],
          'version 1 backups retain long fields and historical custom values under schema 2')


PHP = r"""
<?php
require 'server/Store.php';
class MeasuredStore extends Household\Store {
    public int $queries=0;
    public function run(string $sql,array $args=[]):PDOStatement {
        $this->queries++;
        return parent::run($sql,$args);
    }
}
$directory=sys_get_temp_dir().'/household-quality-'.bin2hex(random_bytes(6));
mkdir($directory);
try {
    $store=new MeasuredStore($directory);
    $store->transaction(function()use($store){
        $insert=$store->db->prepare("INSERT INTO items(name,category,quantity,due_date,purchased_date,price,updated_by) VALUES(?,'衣物',1,'2027-01-01','2025-01-01',100,1)");
        for($i=0;$i<5000;$i++)$insert->execute(['合成物品'.$i]);
        for($i=0;$i<200;$i++){
            $store->run('INSERT INTO lists(name) VALUES(?)',['合成清单'.$i]);
            $store->run('INSERT INTO list_entries(list_id,title) VALUES(?,?)',[$store->db->lastInsertId(),'合成项目']);
        }
    });
    $times=[];
    for($i=0;$i<5;$i++){
        $store->queries=0;$started=hrtime(true);$state=$store->state();
        $times[]=(hrtime(true)-$started)/1e6;
    }
    sort($times);
    $stateReport=['items'=>count($state['items']),'lists'=>count($state['lists']),'queries'=>$store->queries,'median_ms'=>$times[2]];
    $records=[];
    for($i=0;$i<5000;$i++)$records[]=['name'=>'合成衬衫'.$i,'quantity'=>1,'category'=>'衣物','purchased_date'=>'2026-01-01'];
    $before=(int)$store->db->query('SELECT total_changes()')->fetchColumn();
    $store->queries=0;$started=hrtime(true);$preview=$store->previewImport(['records'=>$records]);
    $previewReport=['records'=>count($preview['records']),'errors'=>count($preview['errors']),'queries'=>$store->queries,'ms'=>(hrtime(true)-$started)/1e6,
                    'writes'=>(int)$store->db->query('SELECT total_changes()')->fetchColumn()-$before];
    echo json_encode(['state'=>$stateReport,'preview'=>$previewReport]),PHP_EOL;
}finally{
    unset($store);
    foreach(glob($directory.'/*') as $file)unlink($file);
    rmdir($directory);
}
"""


def run_performance():
    result = subprocess.run(['php'], cwd=ROOT, input=PHP.lstrip().encode(),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    report = json.loads(result.stdout)
    check(report['state']['items'] == 5000 and report['state']['lists'] == 200
          and report['state']['queries'] <= 10,
          'large household state uses a bounded query count rather than a query per checklist')
    check(report['preview']['records'] == 5000 and not report['preview']['errors']
          and report['preview']['queries'] <= 8,
          'large import preview does not issue repeated metadata and duplicate queries per row')
    check(report['preview']['writes'] == 0,
          'preview performs zero database writes, including rolled-back trial writes')
    print('Synthetic backend measurements: '+json.dumps(report), flush=True)


if __name__ == '__main__':
    run_runtime_mode()
    run_performance()
    with baseline.server() as (url, directory):
        run_api(url, directory)
    print(f'{COUNT} backend quality checks passed; all synthetic databases removed.')
