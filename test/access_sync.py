#!/usr/bin/env python3
"""Authorization/revocation and atomic snapshot tests, synthetic temporary data only."""
import copy
import concurrent.futures
import json
import hashlib
import secrets
import subprocess
import sqlite3
import api

def check(value,message): api.check(value,message)

with api.server() as (url,directory):
    owner=api.Client(url);guest=api.Client(url,owner=False)
    guest.call('/state',status=401)
    guest.call('/auth/owner',{'token':'bad'},status=403)
    check(owner.state()['can_manage_members'],'trusted local bootstrap grants management without a nickname role')
    invite=owner.call('/family/invite',{'name':'家人甲'},status=201)
    guest.call('/invitations/'+invite['token'],{})
    check(not guest.state()['can_manage_members'],'invitation grants member access, never manager access')
    guest.call('/family/invite',{'name':'越权'},status=403)
    guest.call('/family/switch',{'member_id':1},status=403)
    guest.call('/family/members/1',method='DELETE',status=403)
    guest.call('/sync/status',status=403)
    guest.call('/sync/undo',{'expected_revision':'0'*64},status=403)
    guest.call('/backup/restore',owner.call('/backup'),status=403)
    owner.call('/family/members/1',method='DELETE',status=422)
    check(True,'member cannot invite, remove or switch to creator; creator is protected')
    creator_backup=owner.call('/backup')
    forged_creator=copy.deepcopy(creator_backup);creator_token=secrets.token_hex(24)
    next(m for m in forged_creator['data']['members'] if m['id']==1)['invite_token']=creator_token
    owner.call('/backup/restore',forged_creator)
    stranger=api.Client(url,owner=False);stranger.call('/invitations/'+creator_token,{},status=422)
    owner.call('/backup/restore',creator_backup)
    check(True,'a backup cannot turn the protected creator record into an invitation identity')
    item=guest.call('/items',{'name':'保留的家庭物品'},status=201)['id']
    original=owner.call('/backup')
    def cli(operation,**body):
        result=subprocess.run(['php','server/sync-cli.php'],input=json.dumps(dict(operation=operation,**body)).encode(),capture_output=True,env=dict(api.os.environ,HOME_INVENTORY_DATA=str(directory)),cwd=api.ROOT)
        value=json.loads(result.stdout)
        if not value['ok']: raise ValueError(value['error'])
        return value['data']
    devices=[]
    for i in range(2):
        d=dict(id=secrets.token_hex(16),secret=secrets.token_hex(32),name='合成手机'+str(i),member_id=invite['member_id'])
        cli('bind',**d);devices.append(d)
    check(len(cli('status')['devices'])==2,'multiple devices can belong to the same active member')
    owner.call('/family/switch',{'member_id':invite['member_id']})
    check(owner.state()['can_manage_members'],'manager nickname switching never changes the trusted management identity')
    owner.call('/family/members/'+str(invite['member_id']),method='DELETE')
    guest.call('/state',status=403)
    guest.call('/items',{'name':'已移除成员的写入'},status=401)
    guest.call('/invitations/'+invite['token'],{},status=422)
    check(not cli('status')['devices'],'removing a member revokes every bound device')
    for d in devices:
        try:cli('authenticate',**d)
        except ValueError:pass
        else:raise AssertionError('revoked device accepted')
    check(owner.call('/items/'+str(item)+'/history')[0]['member_name']=='家人甲','removal retains item and original history attribution')
    after_removal=owner.state()
    check(after_removal['current_member_id']==1 and after_removal['can_manage_members'],
          'manager returns to creator attribution after removing its selected nickname without losing management')
    creator_item=owner.call('/items',{'name':'管理员移除成员后的合成记录'},status=201)['id']
    check(owner.call('/items/'+str(creator_item)+'/history')[0]['member_name']=='我',
          'the next manager write is attributed to creator rather than the removed nickname')
    owner.call('/backup/restore',original)
    check(all(m['id']!=invite['member_id'] for m in owner.state()['members']),'older snapshot cannot resurrect revoked membership')
    guest.call('/state',status=401)
    replay=copy.deepcopy(original)
    replay_member=next(m for m in replay['data']['members'] if m['id']==invite['member_id'])
    replay_member['id']=900
    replay_member['invite_token']=invite['token']
    for row in replay['data']['items']:
        if row['updated_by']==invite['member_id']:row['updated_by']=900
    for row in replay['data']['item_history']:
        if row['member_id']==invite['member_id']:row['member_id']=900
    owner.call('/backup/restore',replay)
    stranger=api.Client(url,owner=False)
    stranger.call('/invitations/'+invite['token'],{},status=422)
    check(True,'moving a revoked invitation token to another member id cannot restore access')
    owner.call('/backup/restore',original)
    pending=owner.call('/family/invite',{'name':'未加入家人'},status=201)
    owner.call('/family/members/'+str(pending['member_id']),method='DELETE')
    guest.call('/invitations/'+pending['token'],status=422)
    check(True,'pending invitation can be revoked before joining')
    def must_fail(operation,**body):
        try:cli(operation,**body)
        except ValueError:return
        raise AssertionError(operation+' unexpectedly succeeded')
    fresh_device=dict(id=secrets.token_hex(16),secret=secrets.token_hex(32),name='待绑定手机')
    must_fail('approveDevice',**fresh_device,member_id=1)
    must_fail('approveDevice',**fresh_device,member_id=invite['member_id'])
    pending_bind=owner.call('/family/invite',{'name':'通过电脑批准的家人'},status=201)
    approved=cli('approveDevice',**fresh_device,member_id=pending_bind['member_id'])
    check(approved['member_name']=='通过电脑批准的家人' and cli('authenticate',**fresh_device)['member_id']==approved['member_id'],
          'approval activates a pending member and binds a device without granting creator authority')
    another=owner.call('/family/invite',{'name':'另一位家人'},status=201)
    must_fail('approveDevice',**fresh_device,member_id=another['member_id'])
    check(next(m for m in owner.state()['members'] if m['id']==another['member_id'])['status']=='pending',
          'an active device cannot silently change members and failed approval rolls back pending activation')
    created_device=dict(id=secrets.token_hex(16),secret=secrets.token_hex(32),name='新建绑定家人')
    created=cli('approveDevice',**created_device,member_id=0)
    check(created['member_id']>1 and cli('authenticate',**created_device)['member_id']==created['member_id'],
          'approved new-device flow creates and activates a non-manager member atomically')
    before=owner.call('/backup')['data'];status=cli('status')
    incoming=copy.deepcopy(owner.call('/backup'));incoming['data']['items'][0]['name']='从另一台设备收到的物品'
    request=dict(transfer_id=secrets.token_hex(16),expected_revision=status['revision'],snapshot=incoming,source='合成手机')
    result=cli('apply',**request)
    check(result['applied'] and owner.state()['items'][0]['name']=='从另一台设备收到的物品','complete valid snapshot replaces household data')
    point=cli('status')['recovery']
    check(point['source']=='合成手机' and 'snapshot' not in point,'recovery metadata does not expose another full copy')
    cli('apply',**request)
    check(cli('status')['recovery']==point,'retry with same transfer id does not replace the recovery point')
    bad=copy.deepcopy(incoming);bad['data']['items'][0]['quantity']=-1
    current=owner.call('/backup')['data']
    for payload in [dict(request,transfer_id=secrets.token_hex(16),snapshot=bad),dict(request,transfer_id=secrets.token_hex(16))]:
        try:cli('apply',**payload)
        except ValueError:pass
        else:raise AssertionError('invalid or stale transfer accepted')
    check(owner.call('/backup')['data']==current and cli('status')['recovery']==point,'corrupt and stale transfers preserve current data and previous recovery')
    pending_request=dict(transfer_id=secrets.token_hex(16),expected_revision=cli('status')['revision'],snapshot=incoming,source='已解绑手机',device_auth=fresh_device)
    cli('unbind',id=fresh_device['id'])
    must_fail('apply',**pending_request)
    check(owner.call('/backup')['data']==current and cli('status')['recovery']==point,
          'revocation after staging is rechecked under the apply write transaction and preserves recovery')
    check(not any('local' in name for name in owner.call('/backup')['data']),'authorization, recovery and receipts stay outside family exports')
    cli('undo',expected_revision=cli('status')['revision'])
    check(owner.call('/backup')['data']==before and cli('status')['recovery'] is None,'undo restores exactly one prior snapshot and consumes the recovery point')
    guest.call('/state',status=401)
    check(True,'undo does not re-enable a removed member')
    # Stage two independent uploads against one revision. Exactly one can commit.
    revision=cli('status')['revision']
    contenders=[]
    for number in range(2):
        snapshot=copy.deepcopy(owner.call('/backup'))
        snapshot['data']['items'][0]['name']='合成并发覆盖'+str(number)
        contenders.append(dict(operation='apply',transfer_id=secrets.token_hex(16),expected_revision=revision,
                               snapshot=snapshot,source='并发合成设备',device_auth=created_device))
    def submit(body):
        response=subprocess.run(['php','server/sync-cli.php'],input=json.dumps(body).encode(),capture_output=True,
                                env=dict(api.os.environ,HOME_INVENTORY_DATA=str(directory)),cwd=api.ROOT,timeout=30)
        return json.loads(response.stdout)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(submit,contenders))
    check(sum(r['ok'] for r in results)==1 and any('本地数据已经变化' in r.get('error','') for r in results),
          'two concurrent uploads sharing a revision cannot both commit')
    cli('undo',expected_revision=cli('status')['revision'])
    check(owner.call('/backup')['data']==before,'concurrent loser never replaces the winner recovery point')
    # Force a failure after replacing family rows and saving recovery, before
    # persisting the receipt. This is a genuine SQLite transaction rollback.
    with sqlite3.connect(directory/'household.db') as database:
        database.execute("CREATE TRIGGER synthetic_fail_receipt BEFORE INSERT ON local_state WHEN NEW.key LIKE 'receipt:%' BEGIN SELECT RAISE(ABORT,'synthetic receipt failure'); END")
    must_fail('apply',transfer_id=secrets.token_hex(16),expected_revision=cli('status')['revision'],
              snapshot=incoming,source='提交尾部故障合成设备',device_auth=created_device)
    with sqlite3.connect(directory/'household.db') as database:database.execute('DROP TRIGGER synthetic_fail_receipt')
    check(owner.call('/backup')['data']==before and cli('status')['recovery'] is None,
          'late database failure rolls back both replaced family data and the new recovery point')
    # Invitation credentials are never sent to ordinary devices or members.
    pending_local=owner.call('/family/invite',{'name':'只在电脑管理的待加入家人'},status=201)
    ordinary_invite=owner.call('/family/invite',{'name':'可导出资料的普通家人'},status=201)
    ordinary=api.Client(url,owner=False)
    ordinary.call('/invitations/'+ordinary_invite['token'],{})
    ordinary.call('/invitations/'+ordinary_invite['token'],{},status=422)
    check(all(m['invite_token'] is None for m in ordinary.call('/backup')['data']['members']),
          'ordinary member exports contain family data but no reusable invitation credentials')
    shared=cli('snapshot')
    check(all(m['invite_token'] is None for m in shared['data']['members']) and
          next(m for m in owner.call('/backup')['data']['members'] if m['id']==pending_local['member_id'])['invite_token']==pending_local['token'],
          'network snapshot redacts invitation secrets while owner private backup preserves pending invitation')
    shared['data']['members']=[m for m in shared['data']['members'] if m['id']!=pending_local['member_id']]
    forged_token=secrets.token_hex(24)
    shared['data']['members'].append({'id':12345,'name':'远端不能创建电脑邀请','joined_at':None,'invite_token':forged_token,'created_at':'2026-01-01 00:00:00'})
    cli('apply',transfer_id=secrets.token_hex(16),expected_revision=cli('status')['revision'],snapshot=shared,source='合成手机',device_auth=created_device)
    check(owner.call('/invitations/'+pending_local['token'])['member_id']==pending_local['member_id'] and
          next(m for m in owner.state()['members'] if m['id']==pending_local['member_id'])['status']=='pending',
          'redacted snapshot missing pending row preserves this computer invitation and member identity')
    ordinary.call('/invitations/'+forged_token,{},status=422)
    check(True,'a remote snapshot cannot install a new reusable computer invitation')
    consumed_replay=copy.deepcopy(owner.call('/backup'))
    replay_member=next(m for m in consumed_replay['data']['members'] if m['id']==ordinary_invite['member_id'])
    replay_member['invite_token']=ordinary_invite['token']
    owner.call('/backup/restore',consumed_replay)
    ordinary.call('/invitations/'+ordinary_invite['token'],{},status=422)
    check(True,'consumed invitations remain unusable after manual private backup replay')
    restored_pending=copy.deepcopy(owner.call('/backup'));restored_token=secrets.token_hex(24)
    restored_pending['data']['members'].append({'id':23456,'name':'旧备份恢复的待加入邀请','joined_at':None,'invite_token':restored_token,'created_at':'2026-01-01 00:00:00'})
    owner.call('/backup/restore',restored_pending)
    older_shared=cli('snapshot')
    older_shared['data']['members']=[m for m in older_shared['data']['members'] if m['id']!=23456]
    cli('apply',transfer_id=secrets.token_hex(16),expected_revision=cli('status')['revision'],snapshot=older_shared,source='旧手机快照',device_auth=created_device)
    check(owner.call('/invitations/'+restored_token)['name']=='旧备份恢复的待加入邀请',
          'pending invitations imported from an old private backup also survive a later redacted phone snapshot')
    active_member_id=created['member_id']
    no_member_snapshot=copy.deepcopy(owner.call('/backup'))
    no_member_snapshot['data']['members']=[m for m in no_member_snapshot['data']['members'] if m['id']!=active_member_id]
    # This member has not authored any household rows, so this models a phone
    # that paired but has not pulled the computer roster yet.
    cli('apply',transfer_id=secrets.token_hex(16),expected_revision=cli('status')['revision'],snapshot=no_member_snapshot,
        source='尚未下载成员目录的手机',device_auth=created_device)
    check(cli('authenticate',**created_device)['member_id']==active_member_id and
          any(m['id']==active_member_id and m['joined_at'] for m in owner.state()['members']),
          'first phone upload missing its newly approved active member preserves bound-device access')
    old_join_state=copy.deepcopy(owner.call('/backup'))
    next(m for m in old_join_state['data']['members'] if m['id']==active_member_id)['joined_at']=None
    cli('apply',transfer_id=secrets.token_hex(16),expected_revision=cli('status')['revision'],snapshot=old_join_state,
        source='成员加入前的旧手机快照',device_auth=created_device)
    check(cli('authenticate',**created_device)['member_id']==active_member_id,
          'an old null joined_at snapshot cannot deactivate an approved bound member')
    # Model a network request whose preliminary authentication was valid, but
    # whose grant is revoked before the later read/write CLI operation starts.
    cli('authenticate',**created_device)
    cli('unbind',id=created_device['id'])
    must_fail('snapshot',device_auth=created_device)
    check(True,'network snapshot export rechecks a just-revoked device within its own read transaction')
    rotated_device=dict(created_device,secret=secrets.token_hex(32))
    cli('approveDevice',**rotated_device,member_id=active_member_id)
    must_fail('unbind',id=created_device['id'],device_auth=created_device)
    check(cli('authenticate',**rotated_device)['member_id']==active_member_id,
          'a delayed old-credential unbind cannot revoke a newly approved binding')
    must_fail('unbind',id=fresh_device['id'],device_auth=rotated_device)
    check(cli('authenticate',**rotated_device)['member_id']==active_member_id,
          'an authenticated device cannot use network unbind to revoke another device')
    check(all(m['invite_token'] is None for m in cli('snapshot',device_auth=rotated_device)['data']['members']),
          'current device credentials permit a complete but invitation-redacted network snapshot')
    cli('unbind',id=rotated_device['id'],device_auth=rotated_device)
    must_fail('authenticate',**rotated_device)
    check(True,'a current authenticated device can safely revoke its own binding')
    # Simulate a persisted manager session from a different launcher generation.
    # The test writes only this disposable server's own session file.
    jar=next(handler.cookiejar for handler in owner.opener.handlers if isinstance(handler,api.urllib.request.HTTPCookieProcessor))
    sid=next(cookie.value for cookie in jar if cookie.name=='HOUSEHOLDSID')
    session_file=directory/('sess_'+sid)
    contents=session_file.read_text()
    issuer=hashlib.sha256(api.TOKENS[url].encode()).hexdigest()
    if issuer not in contents:raise AssertionError('manager issuer missing from test session')
    session_file.write_text(contents.replace(issuer,'0'*64))
    owner.call('/state',status=401)
    owner.call('/auth/owner',{'token':api.TOKENS[url]})
    check(owner.state()['can_manage_members'],'stale manager sessions cannot survive launcher identity rotation or fall back to creator access')
print(str(api.COUNT)+' access/snapshot checks passed; temporary database removed.')
