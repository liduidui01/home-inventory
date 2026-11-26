#!/usr/bin/env python3
"""Archive the exact Git blobs of an annotated application release tag.

Reading blobs avoids checkout/export line-ending conversion on Windows .bat files.
No working-tree files, private data, or generated installation packages are read.
"""
import argparse
import datetime as dt
import io
import json
from pathlib import Path
import re
import subprocess
import zipfile

ROOT=Path(__file__).resolve().parents[1]

def git(*args,input=None):
    return subprocess.check_output(['git',*args],cwd=ROOT,input=input)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('tag');parser.add_argument('--check',action='store_true',help='Validate without writing an archive');args=parser.parse_args()
    if not re.fullmatch(r'shijian-v\d+\.\d+\.\d+',args.tag):parser.error('Use the annotated application tag, for example shijian-v1.0.0')
    if git('cat-file','-t',args.tag).strip()!=b'tag':raise ValueError('Release tag must be annotated')
    commit=git('rev-parse',args.tag+'^{}').decode().strip()
    version=json.loads(git('show',args.tag+':web/package.json'))['version']
    if args.tag!='shijian-v'+version:raise ValueError('Tag does not match application version')
    raw=git('ls-tree','-rz','--full-tree',commit)
    rows=[]
    for entry in raw.split(b'\0'):
        if not entry:continue
        metadata,name=entry.split(b'\t',1);mode,kind,oid=metadata.split();name=name.decode()
        if kind!=b'blob':raise ValueError('Review non-blob release entry: '+name)
        if name.startswith(('.private/','.release/','dist/')) or name=='备忘.log' or (name.startswith('data/') and name!='data/.gitkeep'):raise ValueError('Private or runtime file in release tree: '+name)
        rows.append((name,int(mode,8),oid))
    blobs=io.BytesIO(git('cat-file','--batch',input=b'\n'.join(oid for _,_,oid in rows)+b'\n'))
    stamp=dt.datetime.fromtimestamp(int(git('show','-s','--format=%ct',commit)),dt.timezone.utc).timetuple()[:6]
    output=ROOT/'dist'/('v'+version)/('时笺-源码-v'+version+'.zip')
    if not args.check:output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and not args.check:
        with zipfile.ZipFile(output) as previous:
            if previous.comment.decode()!=commit:raise ValueError('Existing archive belongs to another commit; preserve it for review')
    with zipfile.ZipFile(io.BytesIO() if args.check else output,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
        archive.comment=commit.encode()
        for name,mode,oid in rows:
            actual,kind,size=blobs.readline().split()
            if actual!=oid or kind!=b'blob':raise ValueError('Unexpected Git object response')
            content=blobs.read(int(size))
            if len(content)!=int(size) or blobs.read(1)!=b'\n':raise ValueError('Incomplete Git blob')
            info=zipfile.ZipInfo(name,stamp);info.create_system=3;info.external_attr=mode<<16;info.compress_type=zipfile.ZIP_DEFLATED
            archive.writestr(info,content)
    print(('Validated without writing: ' if args.check else '')+str(output)+'\nCommit: '+commit+'\nExact tracked files: '+str(len(rows)))

if __name__=='__main__':main()
