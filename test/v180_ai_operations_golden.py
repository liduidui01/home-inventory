#!/usr/bin/env python3
"""Actual PHP v2 wire fixtures for the later Android implementation, no private data."""
import argparse
import json
from pathlib import Path
from v180_ai_operations import MutationFixture

ROOT=Path(__file__).resolve().parents[1]
TARGET=ROOT/'test/fixtures/v180/operations-golden.json'


def normalized(value,key=''):
    if key=='generation':return '0'*32
    if key=='revision':return '1'*64
    if key=='hash':return '2'*64
    if key in ['created_at','updated_at','undone_at','archived_at'] and value is not None:
        return '2026-11-07T09:00:00+08:00' if 'T' in value else '2026-11-07 09:00:00'
    if isinstance(value,dict):return {k:normalized(v,k) for k,v in value.items()}
    if isinstance(value,list):return [normalized(v) for v in value]
    return value


def public(row):
    result=dict(row);result['tags']=json.loads(result.pop('tags_json'));result['custom_values']=json.loads(result.pop('custom_json'))
    return result


def create():
    result=dict(version=1,synthetic=True,normalization='generation=0*32, revision=1*64, preview hash=2*64; audit timestamps fixed; actual request document_hash retained',cases=[])
    cases=[('quantity',dict(quantity=3),[0]),('custom_subfield',dict(custom_values={'warranty':'2028-10-01'}),[0]),('clear_move',dict(location='合成新位置',due_date=None,min_quantity=None,tags=[],custom_values={'warranty':''}),[0]),('archive',None,[0,1]),('mixed_no_op',dict(quantity=2),[0,1]),('no_op',dict(quantity=2),[0])]
    for name,changes,indices in cases:
        with MutationFixture() as f:
            ids=f.seed();rows=f.call('backup')['data']['items']
            if 'document' not in result:
                items=[]
                for row in rows:
                    item=public(row)
                    for key in ['id','archived_at','created_at','updated_at','updated_by']:item.pop(key,None)
                    items.append(item)
                result['document']=dict(format='household-import',version=1,metadata=[dict(kind='category',value='电子产品',fields=['purchase','brand','note'],custom_fields=[dict(key='warranty',label='保修日期',type='date')])],items=items)
            plan=f.plan([ids[index] for index in indices],changes);preview=f.call('preview',body=plan)
            case=dict(id=name,plan={k:v for k,v in plan.items() if k!='generation'},preview=normalized(preview))
            if preview['can_commit']:
                receipt=f.call('commit',body={**plan,'request_id':'golden_'+name,'preview_hash':preview['hash']})
                case['receipt']=normalized(receipt)
                case['undo']=normalized(f.call('undo',id='golden_'+name,body=dict(generation=f.generation)))
                case['after_undo_items']=normalized([public(f.item(item)) for item in ids])
            result['cases'].append(case)
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--write',action='store_true');args=parser.parse_args()
    result=create()
    if args.write:TARGET.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    assert json.loads(TARGET.read_text())==result,'PHP operation golden changed'
    print(f'{len(result["cases"])} actual PHP operation wire goldens verified (synthetic only).')


if __name__=='__main__':main()
