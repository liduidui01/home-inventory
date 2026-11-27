#!/usr/bin/env python3
"""Exercise flexible reminders through the public API on an isolated household."""
import copy

from api import Client, check, server


def run(url):
    client = Client(url)

    def request(action, ids, values, request_id):
        return dict(client.call('/ui/context'), action=action, ids=ids,
                    values=values, request_id=request_id)

    def commit(payload, status=200):
        return client.call('/ui/actions', payload, status=status)

    def undo(payload):
        return client.call('/ui/actions/'+payload['request_id']+'/undo',
                           {'generation': payload['generation']})

    def reminder(record_id):
        return next(row for row in client.state()['reminders'] if row['id'] == record_id)

    def create(name, request_id):
        payload = request('save_reminder', [], {'name': name}, request_id)
        return payload, commit(payload)['results'][0]['id']

    original = client.call('/backup')
    check(original['version'] == 4, 'households without new reminder fields can still export a v4 snapshot')
    first, a = create('记下更换滤芯', 'v117-first')
    check(commit(first)['results'][0]['id'] == a and len(client.state()['reminders']) == 1,
          'retrying a lost receipt does not create another reminder')
    row = reminder(a)
    check((row['due_date'], row['reminder_time'], row['days_left'], row['attention']) == ('', '', None, False),
          'a name alone saves with no date, clock or calendar alert')
    _, b = create('记下换电池', 'v117-second')
    reorder = request('reorder_reminder', [b], {'anchor': a, 'date': '', 'position': 'before'}, 'v117-sort')
    check(commit(reorder)['can_undo'] and commit(reorder)['status'] == 'committed' and
          [reminder(b)['sort_order'], reminder(a)['sort_order']] == [0, 1],
          'reordering is persistent, reversible and safe to retry')
    snapshot = client.call('/backup')
    check(snapshot['version'] == 5, 'backup version identifies optional scheduling and manual order')
    check(undo(reorder)['status'] == 'undone' and reminder(a)['sort_order'] is None,
          'undo restores the original implicit order')
    client.call(f'/reminders/{a}', {'name': row['name'], 'due_date': '2027-02-03'}, 'PUT')
    check(reminder(a)['reminder_time'] == '', 'adding a date does not add a clock')
    client.call(f'/reminders/{a}', {'name': row['name'], 'due_date': '2027-02-03', 'reminder_time': '17:30'}, 'PUT')
    check(reminder(a)['reminder_time'] == '17:30', 'an explicitly selected clock is saved')
    commit(request('reorder_reminder', [b], {'anchor': a, 'date': '', 'position': 'before'}, 'v117-invalid-sort'), 422)
    client.call('/reminders', {'name': '无日期时刻', 'reminder_time': '17:30'}, status=422)
    client.call('/reminders', {'name': '无日期重复', 'period_unit': 'week'}, status=422)
    complete = request('complete', [b], {}, 'v117-check')
    commit(complete)
    check(reminder(b)['done'] and client.call('/backup')['data']['reminder_logs'][0]['scheduled_date'] == '',
          'completing an undated reminder records its completion without adding a scheduled date')
    undo(complete)
    check(not reminder(b)['done'] and not client.call('/backup')['data']['reminder_logs'],
          'undo reopens the reminder and removes the completion log')
    disposable, _ = create('误新增的待办', 'v117-undo-add')
    undo(disposable)
    check(len(client.state()['reminders']) == 2, 'undo of creation removes the new reminder')
    invalid = copy.deepcopy(snapshot)
    invalid['data']['reminders'][0]['reminder_time'] = '17:30'
    before = client.call('/backup')['data']
    client.call('/backup/validate', invalid, status=422)
    check(client.call('/backup')['data'] == before, 'validation of a bad backup has no live effects')
    preview = client.call('/backup/validate', snapshot)
    client.call('/settings', {'family_name': '核对时另一处改动'}, 'PUT')
    client.call('/backup/restore', dict(snapshot, expected_revision=preview['revision']), status=422)
    check(client.state()['family_name'] == '核对时另一处改动', 'a confirmed restore cannot replace changes made after preview')
    preview = client.call('/backup/validate', snapshot)
    client.call('/backup/restore', dict(snapshot, expected_revision=preview['revision']))
    check(client.call('/backup')['data'] == snapshot['data'], 'new snapshot restores both undated reminders and their order')
    client.call('/backup/restore', original)
    check(not client.state()['reminders'], 'old snapshot can replace a household using new reminder fields')

    document = {'format': 'household-import', 'version': 1, 'reminders': [{'name': '整理文件中的待办'}]}
    pending_import = client.call('/household-import/preview', {'document': document})
    check(pending_import['can_commit'] and pending_import['records']['reminders'][0]['reminder_time'] == '',
          'household import previews an undated task without proposing a clock')
    client.call('/household-import/commit', {'document': document, 'hash': pending_import['hash']})
    plan = {'version': 4, 'generation': client.call('/ui/context')['generation'],
            'operations': [{'resource': 'reminders', 'action': 'create', 'values': {'name': '助手记下的待办'}}]}
    preview = client.call('/ai/household/preview', plan)
    receipt = client.call('/ai/household/commit', dict(plan, request_id='v117-ai-task', preview_hash=preview['hash']))
    row = reminder(receipt['results'][0]['id'])
    check(row['due_date'] == row['reminder_time'] == '' and len(client.state()['reminders']) == 2,
          'assistant and local file import use the same optional schedule contract')

    repeat_id = client.call('/reminders', {'name': '每周归整', 'due_date': '2026-09-10',
                                          'period_unit': 'week', 'note': '原安排'}, status=201)['id']
    client.call(f'/reminders/{repeat_id}/complete', {})
    log = client.call('/reminder-completions')[0]
    path = f"/reminder-completions/{log['id']}"
    guard = dict(generation=client.call('/ui/context')['generation'], expected_name=log['name'], expected_note=log['note'])
    future = reminder(repeat_id)
    client.call(path, dict(guard, name='旧记录', note='单次备注', expected_name='别的记录'), 'PUT', status=422)
    client.call(path, dict(guard, name='旧记录', note='单次备注'), 'PUT')
    edited = client.call('/reminder-completions')[0]
    check(edited['id'] == log['id'] and edited['completed_at'] == log['completed_at'] and
          edited['scheduled_date'] == log['scheduled_date'] and edited['reminder_id'] != repeat_id and
          reminder(edited['reminder_id'])['done'] and reminder(repeat_id) == future,
          'editing an old recurring completion preserves the time and next reminder')
    before_delete = client.call('/backup')
    client.call('/backup/validate', before_delete)
    client.call(path, dict(guard, expected_name=edited['name'], expected_note=edited['note']), 'DELETE')
    check(not client.call('/reminder-completions') and reminder(repeat_id) == future,
          'deleting a single completion preserves the recurring task')
    client.call(f'/reminders/{repeat_id}/complete', {})
    earlier = client.call('/reminder-completions')[0]
    last_due = reminder(repeat_id)['due_date']
    client.call(f'/reminders/{repeat_id}', {'name': future['name'], 'note': future['note'], 'due_date': last_due}, 'PUT')
    client.call(f'/reminders/{repeat_id}/complete', {})
    last = client.call('/reminder-completions')[0]
    client.call(f"/reminder-completions/{last['id']}", guard, 'DELETE')
    check(client.call('/reminder-completions') == [earlier] and reminder(repeat_id)['due_date'] == earlier['scheduled_date'],
          'deleting the last occurrence of a retired series leaves its other completion visible')


if __name__ == '__main__':
    with server() as (url, _):
        run(url)
