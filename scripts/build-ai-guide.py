#!/usr/bin/env python3
"""Render the reviewed, deliberately small Markdown guide without runtime dependencies."""
from pathlib import Path
from html import escape
import re
import json
ROOT=Path(__file__).resolve().parents[1]

def inline(text):
    text=escape(text)
    text=re.sub(r'`([^`]+)`',r'<code>\1</code>',text)
    return re.sub(r'\[([^\]]+)\]\((https://[^\s)]+)\)',r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>',text)

def render(source):
    output=[];toc=[];lines=source.splitlines();i=0
    while i<len(lines):
        line=lines[i];i+=1
        if not line.strip():continue
        if line.startswith('#'):
            m=re.fullmatch(r'(#{1,3}) (.+)',line)
            if not m:raise ValueError('Unsupported heading')
            n=len(m[1]);anchor='section-'+str(len(toc)+1) if n==2 else ''
            if n==2:toc.append((anchor,m[2]))
            output.append(f'<h{n}'+(f' id="{anchor}"' if anchor else '')+'>'+inline(m[2])+f'</h{n}>')
        elif line.startswith('|'):
            rows=[line]
            while i<len(lines) and lines[i].startswith('|'):rows.append(lines[i]);i+=1
            output.append('<div class="table-wrap"><table>')
            for k,row in enumerate(rows):
                if k==1:
                    if not re.fullmatch(r'[| :\-]+',row):raise ValueError('Invalid table separator')
                    continue
                tag='th' if k==0 else 'td'
                output.append('<tr>'+''.join(f'<{tag}>'+inline(cell.strip())+f'</{tag}>' for cell in row.strip('|').split('|'))+'</tr>')
            output.append('</table></div>')
        elif re.match(r'\d+\. ',line):
            output.append('<ol>')
            while True:
                output.append('<li>'+inline(re.sub(r'^\d+\. ','',line))+'</li>')
                if i>=len(lines) or not re.match(r'\d+\. ',lines[i]):break
                line=lines[i];i+=1
            output.append('</ol>')
        else:output.append('<p>'+inline(line)+'</p>')
    nav='<nav aria-label="章节目录">'+''.join(f'<a href="#{a}">{inline(t)}</a>' for a,t in toc)+'</nav>'
    return nav+'<main>'+''.join(output)+'</main>'

def main():
    version=json.loads((ROOT/'web/package.json').read_text())['version']
    source=(ROOT/'docs/AI-CONNECTION-GUIDE.md').read_text()
    body=render(source)
    css='''*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:24px}body{margin:0;background:#f7f8f4;color:#253c34;font:16px/1.85 system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif}header{background:#235d4c;color:white;padding:32px max(20px,calc((100vw - 1120px)/2));display:flex;align-items:center;gap:24px}header div{flex:1}header strong{font-size:24px}header p{margin:4px 0 0;font-size:14px;color:#def0e6}button{font:inherit;min-height:44px;padding:8px 16px;border:1px solid #fff8;border-radius:8px;background:transparent;color:inherit;cursor:pointer}.layout{max-width:1160px;margin:auto;padding:28px 20px;display:grid;grid-template-columns:225px minmax(0,1fr);gap:36px}nav{align-self:start;position:sticky;top:20px;display:grid;gap:4px}nav a{padding:8px 12px;border-radius:8px;text-decoration:none;font-size:14px}a{color:#226b53;text-underline-offset:4px}a:focus-visible,button:focus-visible{outline:3px solid #b29a35;outline-offset:3px}nav a:hover{background:#e5eee4}main{min-width:0;background:white;border:1px solid #dbe5da;border-radius:16px;padding:28px 32px}h1{font-size:26px;line-height:1.5;margin:0 0 18px}h2{font-size:22px;line-height:1.5;margin:38px 0 14px;padding-top:12px;border-top:1px solid #e1e8de}h3{font-size:18px;line-height:1.6;margin:24px 0 12px}p{margin:12px 0}ol{padding-left:25px}li{padding:5px 0 5px 5px}code{font:13px/1.7 ui-monospace,Consolas,monospace;padding:3px 5px;border-radius:4px;background:#f0f4ed;overflow-wrap:anywhere}.table-wrap{overflow-x:auto;margin:18px 0}table{border-collapse:collapse;width:100%;font-size:14px;line-height:1.7}td,th{border:1px solid #d9e3d7;padding:12px;text-align:left;min-width:110px;vertical-align:top}th{background:#edf3e9;color:#235d4c}svg{display:block;width:100%;height:auto;max-width:560px;margin:18px auto}footer{padding:8px 20px 32px;text-align:center;font-size:13px;color:#62766a}@media(max-width:760px){header{padding:24px 18px;gap:12px}header strong{font-size:20px}.layout{display:block;padding:18px 12px}nav{position:static;margin-bottom:18px;grid-template-columns:1fr 1fr;gap:4px}nav a{font-size:13px;padding:8px}main{padding:20px 16px;border-radius:12px}h1{font-size:23px}h2{font-size:20px}body{font-size:15px}}@media print{body{background:white;color:#111}header{background:white;color:#111;padding:0 0 16px}header p{color:#555}button,nav,footer{display:none}.layout{display:block;max-width:none;padding:0}main{padding:0;border:0}h2,h3{break-after:avoid}table{font-size:11px}a{color:inherit}tr{break-inside:avoid}}'''
    diagram='''<svg viewBox="0 0 560 68" role="img" aria-label="站点创建令牌，填写应用连接，再选择模型"><rect width="160" height="64" rx="10" fill="#e6f0e5"/><rect x="200" width="160" height="64" rx="10" fill="#e6f0e5"/><rect x="400" width="160" height="64" rx="10" fill="#e6f0e5"/><g fill="#235d4c" font-size="16" text-anchor="middle"><text x="80" y="38">1 创建令牌</text><text x="280" y="38">2 填写连接</text><text x="480" y="38">3 选择模型</text><text x="180" y="38">→</text><text x="380" y="38">→</text></g></svg>'''
    body=body.replace('<main>','<main>'+diagram,1)
    html='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="referrer" content="no-referrer"><title>家中物品 · AI 连接配置指南</title><style>'+css+'</style><header><div><strong>把 AI 接进你的家庭助手</strong><p>从一份密钥，到第一次使用 · v'+version+'</p></div><button type="button" id="print">打印 / PDF</button></header><div class="layout">'+body+'</div><footer>离线公共指南 · 不含个人配置或密钥 · 2026-11-16</footer><script>document.getElementById("print").addEventListener("click",function(){window.print()})</script></html>\n'
    for folder in ['web/public','docs']:
        target=ROOT/folder;target.mkdir(exist_ok=True)
        (target/'ai-connection-guide.html').write_text(html)
    (ROOT/'web/public/ai-connection-guide.md').write_text(source)
    print('AI guide generated from one Markdown source (offline HTML + Markdown).')
if __name__=='__main__':main()
