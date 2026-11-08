#!/usr/bin/env python3
"""HTTP type/identity/receipt checks for confirmed PHP mutations; synthetic only."""
import json
import sqlite3
import api

COUNT=0
def check(value,label):
    global COUNT
    assert value,label
    COUNT+=1
    print('PASS '+label,flush=True)


def main():
    with api.server() as (url,directory):
        client=api.Client(url)
        context=client.call('/ai/context');generation=context['generation']
        check(context['supported_operations'][-2:]==['update_items','archive_items'],'PHP context exposes only its actually implemented mutation capabilities')
        a=client.call('/items',dict(name='合成橘子',quantity=5,unit='个',location='冰箱'),status=201)['id']
        b=client.call('/items',dict(name='合成香蕉',quantity=3,unit='个',location='冰箱'),status=201)['id']
        plan=dict(version=2,generation=generation,operation='update_items',updates=[dict(id=a,changes=dict(quantity=4))])
        before=client.call('/backup')['data'];preview=client.call('/ai/actions/preview',plan)
        check(preview['records']['items'][0]['before']['quantity']==5 and preview['records']['items'][0]['after']['quantity']==4 and client.call('/backup')['data']==before,'HTTP preview has a real comparison and zero family writes')
        body=dict(plan,request_id='http_update',preview_hash=preview['hash']);result=client.call('/ai/actions/commit',body)
        check(result['version']==2 and result['operation']=='update_items' and result['items'][0]['quantity']==4 and result['can_undo'],'HTTP commit persists a confirmed sparse update and durable receipt')
        check(client.call('/ai/actions/http_update?generation='+generation)==result,'HTTP receipt query finds the actual durable result')
        stable=client.call('/backup')['data'];again=client.call('/ai/actions/commit',body)
        check(again==result and client.call('/backup')['data']==stable,'HTTP retry is idempotent without a second batch')
        undone=client.call('/ai/actions/http_update/undo',dict(generation=generation))
        check(undone['status']=='undone' and next(i for i in client.state()['items'] if i['id']==a)['quantity']==5,'HTTP undo restores original quantity')
        before=client.call('/backup')['data']
        invalid=[{**plan,'updates':{}},{**plan,'updates':[dict(id=a,changes=[])]},{**plan,'updates':[dict(id=a,changes=dict(custom_values=[]))]},{**plan,'updates':[dict(id=a,changes=dict(tags={}))]},{**plan,'updates':[dict(id=a,changes=dict(photo=None))]}]
        for value in invalid:client.call('/ai/actions/preview',value,status=422)
        check(client.call('/backup')['data']==before,'HTTP rejects object/array confusion and forbidden patch fields without writes')
        archive=dict(version=2,generation=generation,operation='archive_items',ids=[a,b]);preview=client.call('/ai/actions/preview',archive)
        result=client.call('/ai/actions/commit',dict(archive,request_id='http_archive',preview_hash=preview['hash']))
        check(len(result['items'])==2 and all(i['archived_at'] for i in result['items']),'HTTP archive commits all selected records together')
        before=client.call('/backup')['data'];bad={**archive,'ids':{},'request_id':'bad','preview_hash':preview['hash']}
        client.call('/ai/actions/commit',bad,status=422)
        check(client.call('/backup')['data']==before,'HTTP archive cannot confuse object IDs with a valid array')
        cancelled=client.call('/ai/actions/http_cancel/cancel',archive)
        check(cancelled==dict(cancelled=True,request_id='http_cancel',generation=generation,operation='archive_items') and client.call('/backup')['data']==before,'HTTP cancel acknowledges a durable nonce without editing household rows')
        late=client.call('/ai/actions/commit',dict(archive,request_id='http_cancel',preview_hash=preview['hash']),status=409)
        absent=client.call('/ai/actions/http_cancel?generation='+generation,status=409)
        check(late['code']==absent['code']=='AI_REQUEST_CANCELLED','HTTP late commit and result lookup agree on the cancelled nonce')
        completed=client.call('/ai/actions/http_archive/cancel',archive)
        check(not completed['cancelled'] and completed['receipt']['id']=='http_archive','HTTP cancel of a completed commit returns its receipt instead of undoing')
        client.call('/ai/actions/bad_cancel/cancel',{**plan,'updates':[dict(id=a,changes=dict(custom_values=[]))]},status=422)
        check(client.call('/backup')['data']==before,'HTTP cancel uses the same strict object/array input contract')
        invited=client.call('/family/invite',dict(name='合成失效成员'),status=201)
        guest=api.Client(url,owner=False);guest.call('/invitations/'+invited['token'],{})
        member=invited['member_id'];client.call('/family/members/'+str(member),method='DELETE')
        revoked_snapshot=client.call('/backup')['data']
        guest.call('/ai/actions/preview',archive,status=403)
        guest.call('/ai/actions/http_archive?generation='+generation,status=401)
        guest.call('/ai/actions/http_archive/undo',dict(generation=generation),status=401)
        check(client.call('/backup')['data']==revoked_snapshot,'removed member cannot preview, query or undo an old operation')
    print(f'{COUNT} PHP mutation HTTP checks passed (synthetic only).')


if __name__=='__main__':main()
