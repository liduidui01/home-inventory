#!/usr/bin/env python3
"""Focused UI checks on the existing marked API 26 synthetic debug fixture only."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import time
import urllib.parse
import urllib.request
import android_runtime as runtime

ROOT=Path(__file__).resolve().parents[1]


class Cdp:
    def __init__(self,url,port):
        parsed=urllib.parse.urlsplit(url)
        self.socket=socket.create_connection(('127.0.0.1',port),timeout=20)
        key=base64.b64encode(os.urandom(16)).decode()
        self.socket.sendall((f'GET {parsed.path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
        headers=b''
        while not headers.endswith(b'\r\n\r\n'):
            part=self.socket.recv(1)
            if not part:raise RuntimeError('Local CDP handshake closed')
            headers+=part
            if len(headers)>65536:raise RuntimeError('Oversized local WebSocket handshake')
        expected=base64.b64encode(hashlib.sha1((key+'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest())
        assert headers.startswith(b'HTTP/1.1 101') and expected.lower() in headers.lower(),'Local CDP handshake failed'
        self.sequence=0

    def read(self,size):
        result=b''
        while len(result)<size:
            part=self.socket.recv(size-len(result))
            if not part:raise RuntimeError('Local CDP socket closed')
            result+=part
        return result

    def send(self,payload,opcode=1):
        mask=os.urandom(4);size=len(payload)
        prefix=bytes([0x80|opcode,0x80|size]) if size<126 else bytes([0x80|opcode,0xfe])+struct.pack('!H',size) if size<65536 else bytes([0x80|opcode,0xff])+struct.pack('!Q',size)
        self.socket.sendall(prefix+mask+bytes(value^mask[index%4] for index,value in enumerate(payload)))

    def receive(self):
        chunks=[]
        while True:
            first,second=self.read(2);size=second&127
            if size==126:size=struct.unpack('!H',self.read(2))[0]
            if size==127:size=struct.unpack('!Q',self.read(8))[0]
            if size>8*1024*1024:raise RuntimeError('Oversized local CDP frame')
            mask=self.read(4) if second&128 else None;payload=self.read(size)
            if mask:payload=bytes(value^mask[index%4] for index,value in enumerate(payload))
            opcode=first&15
            if opcode==8:raise RuntimeError('Local CDP socket closed')
            if opcode==9:self.send(payload,10);continue
            if opcode==10:continue
            assert opcode in (0,1),'Unexpected local CDP frame'
            chunks.append(payload)
            if first&128:return json.loads(b''.join(chunks))

    def call(self,method,**params):
        self.sequence+=1;sequence=self.sequence
        self.send(json.dumps({'id':sequence,'method':method,'params':params}).encode())
        while True:
            message=self.receive()
            if message.get('id')!=sequence:continue
            if 'error' in message:raise RuntimeError('Local CDP method failed: '+method)
            return message.get('result',{})

    def js(self,expression):
        result=self.call('Runtime.evaluate',expression=expression,returnByValue=True,awaitPromise=True)
        if 'exceptionDetails' in result:raise RuntimeError('UI check expression failed')
        return result.get('result',{}).get('value')

    def wait(self,expression,timeout=30):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if self.js(expression):return
            time.sleep(.2)
        raise RuntimeError('UI check timed out: '+expression)

    def close(self):self.socket.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--adb-port',type=int,default=5039)
    parser.add_argument('--output',type=Path,default=ROOT/'.release/v181-android-ui-api26.json')
    args=parser.parse_args();env=runtime.environment();tools=runtime.setup.TOOLS
    if not 1024<=args.adb_port<=65535:parser.error('adb port must be 1024..65535')
    output=args.output.resolve()
    if not output.is_relative_to(ROOT/'.release'):parser.error('UI evidence must remain under .release')
    env['ADB_SERVER_SOCKET']=f'tcp:{args.adb_port}';env['ANDROID_ADB_SERVER_PORT']=str(args.adb_port)
    marker=tools/'avd/HouseholdCheck26.owned'
    assert marker.is_file() and marker.read_text().strip()=='Disposable synthetic household runtime checks'
    adb=str(tools/'sdk/platform-tools/adb');serial='emulator-5582'
    def command(*parts,check=True):return subprocess.run([adb,'-s',serial,*parts],env=env,capture_output=True,text=True,timeout=30,check=check)
    def focused_window():
        return '\n'.join(line.strip() for line in command('shell','dumpsys','window','windows').stdout.splitlines() if 'mCurrentFocus=' in line)
    def ime_shown():
        return 'mInputShown=true' in command('shell','dumpsys','input_method').stdout
    def require_responsive_foreground():
        focused=focused_window()
        assert 'Application Not Responding' not in focused,'System ANR overlay blocks actual native input: '+focused
        return focused
    assert 'HouseholdCheck26' in command('emu','avd','name').stdout.splitlines()
    assert command('shell','getprop','ro.build.version.sdk').stdout.strip()=='26'
    assert command('shell','getprop','ro.hardware').stdout.strip() in ('ranchu','goldfish')
    package=command('shell','dumpsys','package','app.homeinventory').stdout
    assert re.search(r'(?:pkgFlags|flags)=\[[^\]]*DEBUGGABLE',package),'Refusing a release application'
    command('shell','am','start','-n','app.homeinventory/.MainActivity')
    report={'serial':serial,'avd':'HouseholdCheck26','api':26,'adb_port':args.adb_port,'provider_calls_made':False,'configuration_saved':False,'checks':{},'picker_cancel_steps':{},'conditional_checks_not_run':[],'limitations':[]}
    port=None;cdp=None
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        deadline=time.monotonic()+60;pages=[]
        while time.monotonic()<deadline:
            pid=command('shell','pidof','app.homeinventory',check=False).stdout.strip().split()
            if pid:
                if port is None:port=int(command('forward','tcp:0','localabstract:webview_devtools_remote_'+pid[0]).stdout.strip())
                try:
                    with opener.open(f'http://127.0.0.1:{port}/json/list',timeout=5) as response:pages=json.load(response)
                    pages=[page for page in pages if page.get('type')=='page' and page.get('url','').startswith('https://localhost')]
                    if pages:break
                except (OSError,ValueError):pass
            time.sleep(.5)
        assert pages,'Debug WebView CDP unavailable on the owned fixture'
        cdp=Cdp(pages[0]['webSocketDebuggerUrl'],port)
        report['webview_user_agent']=cdp.js('navigator.userAgent')
        cdp.wait("!!document.querySelector('.mobile-home #home-search')",120)
        cdp.js("location.hash='/settings?section=ai'")
        cdp.wait("!!document.querySelector('.ai-connection-settings') && document.querySelector('.ai-connection-settings').getAttribute('aria-busy')==='false' && !!document.querySelector('.relay-workspace,.ai-availability')",60)
        report['checks']['settings_open']=True
        report['checks']['settings_width_fits']=cdp.js('document.documentElement.scrollWidth<=innerWidth+1')
        assert report['checks']['settings_width_fits'],'AI settings overflow the actual WebView'
        configurable=cdp.js("!!document.querySelector('.relay-workspace')")
        report['checks']['native_ai_available']=configurable
        if configurable:
            def open_detail():
                cdp.js("(function(){var e=document.querySelector('.relay-profile')||document.querySelector('.relay-add');e.click();return true})()")
                cdp.wait("!!document.querySelector('.relay-workspace.has-detail')")
            def discard_if_needed():
                if cdp.js("!!document.querySelector('dialog[open]')"):
                    cdp.js("(function(){var e=[].slice.call(document.querySelectorAll('dialog[open] button')).filter(function(e){return e.textContent.trim()==='放弃修改'})[0];if(e)e.click();return !!e})()")
            open_detail();command('shell','input','keyevent','4');cdp.wait("!document.querySelector('.relay-workspace.has-detail') || !!document.querySelector('dialog[open]')");discard_if_needed()
            cdp.wait("!document.querySelector('.relay-workspace.has-detail') && location.hash==='#/settings?section=ai'")
            report['checks']['detail_native_back_to_list']=True
            open_detail();cdp.js("document.querySelector('.relay-back').click()");cdp.wait("!document.querySelector('.relay-workspace.has-detail') || !!document.querySelector('dialog[open]')");discard_if_needed()
            cdp.wait("!document.querySelector('.relay-workspace.has-detail') && location.hash==='#/settings?section=ai'")
            report['checks']['detail_button_back_to_list']=True
        else:
            report['native_ai_availability_message']=cdp.js("(document.querySelector('.ai-availability')||{}).textContent||''")
            report['conditional_checks_not_run']=['detail_native_back_to_list','detail_button_back_to_list']
            report['limitations'].append('Native AI bridge unavailable on this system WebView; profile detail checks were not run.')
        cdp.js("document.querySelector('.relay-heading-tools .ai-guide-entry>button').click()")
        cdp.wait("!!document.querySelector('dialog[open] .ai-guide-frame')")
        assets=cdp.js("Promise.all(['html','md'].map(function(format){return fetch(new URL('ai-connection-guide.'+format,location.href)).then(function(r){return r.text().then(function(t){return {format:format,ok:r.ok,bytes:t.length}})})}))")
        assert all(asset['ok'] and asset['bytes']>1000 for asset in assets),'Offline guide assets missing'
        report['checks']['offline_guide_assets']=assets
        report['checks']['guide_width_fits']=cdp.js("(function(){var f=document.querySelector('.ai-guide-frame').getBoundingClientRect();return f.left>=-1&&f.right<=innerWidth+1&&document.documentElement.scrollWidth<=innerWidth+1})()")
        assert report['checks']['guide_width_fits'],'Guide overflows actual WebView'
        for label,check_name in [('下载离线 HTML','html_picker_cancel'),('下载 Markdown','markdown_picker_cancel')]:
            cdp.js("(function(){[].slice.call(document.querySelectorAll('.ai-guide-actions button')).filter(function(b){return b.textContent.trim()==="+json.dumps(label)+"})[0].click();return true})()")
            deadline=time.monotonic()+30;picker=False
            while time.monotonic()<deadline:
                focused=require_responsive_foreground()
                if 'com.android.documentsui' in focused:picker=True;break
                time.sleep(.3)
            assert picker,'Guide download did not open the real system document picker'
            steps=[]
            before_ime=ime_shown()
            command('shell','input','keyevent','4');time.sleep(.5)
            focused=require_responsive_foreground();after_ime=ime_shown()
            steps.append({'native_back':1,'ime_before':before_ime,'ime_after':after_ime,'focused_window_after':focused})
            # DocumentsUI's filename editor consumes the first Back to hide its IME.
            if 'com.android.documentsui' in focused and before_ime and not after_ime:
                command('shell','input','keyevent','4');time.sleep(.5)
                steps.append({'native_back':2,'focused_window_after':require_responsive_foreground(),'ime_after':ime_shown()})
            report['picker_cancel_steps'][check_name]=steps
            cdp.wait("!!document.querySelector('dialog[open] .ai-guide-frame') && [].slice.call(document.querySelectorAll('.ai-guide-actions button')).every(function(b){return !b.disabled})")
            assert not cdp.js("!!document.querySelector('dialog[open] .action-error')"),'Cancelling picker produced an app error'
            report['checks'][check_name]=True
        require_responsive_foreground();command('shell','input','keyevent','4')
        cdp.wait("!document.querySelector('dialog[open]') && location.hash==='#/settings?section=ai'")
        report['checks']['guide_native_back_preserves_settings']=True
        report['passed']=True
    except Exception as error:
        report['passed']=False;report['error']=str(error)
        raise
    finally:
        output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps(report,ensure_ascii=False))
        if cdp:cdp.close()
        if port is not None:command('forward','--remove','tcp:'+str(port),check=False)


if __name__=='__main__':main()
