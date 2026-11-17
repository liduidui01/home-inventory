#!/usr/bin/env python3
"""Export the concise user guide as an offline HTML page and plain text."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]

def main():
    version=json.loads((ROOT/'web/package.json').read_text())['version']
    source=(ROOT/'docs/USER-GUIDE.md').read_text()
    if not source.startswith(f'# 家中物品 v{version} 使用指南\n'):
        raise ValueError('Update the user guide for the current application version before exporting')
    spec=importlib.util.spec_from_file_location('guide_renderer',ROOT/'scripts/build-ai-guide.py')
    renderer=importlib.util.module_from_spec(spec);spec.loader.exec_module(renderer)
    body=renderer.render(source)
    css='''*{box-sizing:border-box}html{scroll-padding-top:16px}body{margin:0;background:#f5f5f7;color:#1d1d1f;font:16px/1.85 system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif}.layout{max-width:1000px;margin:auto;padding:28px 20px}nav{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 20px}nav a{display:inline-flex;align-items:center;min-height:44px;padding:6px 12px;border:1px solid #e3e4e8;border-radius:8px;text-decoration:none;background:#fff;font-size:14px}a{color:#0066cc}a:focus-visible{outline:3px solid #0066cc;outline-offset:3px}main{background:#fff;padding:28px 32px;border:1px solid #e3e4e8;border-radius:12px;min-width:0}h1{font-size:28px;line-height:1.5;margin-top:0}h2{font-size:22px;border-top:1px solid #e3e4e8;padding-top:24px;margin-top:30px}h3{font-size:18px}p,li{overflow-wrap:anywhere}li{padding:4px 0}ol{padding-left:24px}code{font-family:Consolas,monospace;font-size:14px;overflow-wrap:anywhere}.table-wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:15px}th,td{border:1px solid #e3e4e8;padding:10px 12px;text-align:left;vertical-align:top}th{background:#eaf2ff}footer{color:#636366;font-size:13px;padding:16px 0}@media(max-width:600px){.layout{padding:14px 10px}main{padding:18px 16px}h1{font-size:24px}h2{font-size:20px}th,td{padding:8px}nav a{font-size:13px}}@media print{body{background:white}.layout{max-width:none;padding:0}nav,footer{display:none}main{padding:0;border:0}h2,h3{break-after:avoid}tr{break-inside:avoid}.table-wrap{overflow:visible}a{color:inherit}}'''
    html='<!doctype html>\n<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>家中物品 · 使用指南</title><style>'+css+'</style></head><body><div class="layout">'+body+'<footer>家中物品 v'+version+' · 离线使用说明</footer></div></body></html>\n'
    plain=[]
    for line in source.splitlines():
        if re.fullmatch(r'\|[ :|\-]+\|',line):continue
        line=re.sub(r'^#{1,3} ','',line).replace('`','')
        if line.startswith('|'):line=' ｜ '.join(cell.strip() for cell in line.strip('|').split('|'))
        plain.append(line)
    folder=ROOT/'dist'/f'v{version}';folder.mkdir(parents=True,exist_ok=True)
    outputs={f'使用说明-v{version}.html':html,f'使用说明-v{version}.txt':'\n'.join(plain)+'\n'}
    for name,text in outputs.items():(folder/name).write_text(text)
    manifest=folder/f'SHA256SUMS-v{version}.txt'
    if manifest.exists():
        entries=dict((line.split('  ',1)[1],line.split('  ',1)[0]) for line in manifest.read_text().splitlines() if line)
        for name in outputs:
            with (folder/name).open('rb') as stream:entries[name]=hashlib.file_digest(stream,'sha256').hexdigest()
        manifest.write_text(''.join(digest+'  '+name+'\n' for name,digest in entries.items()))
    print('User guide exported: '+str(folder))

if __name__=='__main__':main()
