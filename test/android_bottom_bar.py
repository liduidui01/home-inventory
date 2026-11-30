#!/usr/bin/env python3
"""Exercise display text and the bottom bar through touch on the owned API 26 AVD."""
import json
import re
import subprocess
import time
import urllib.request

from android_motion_frames import PACKAGE, SERIAL, Cdp, environment, setup


def main():
    adb = setup.TOOLS / 'sdk/platform-tools/adb'
    env = environment()

    def command(*parts):
        return subprocess.check_output([str(adb), '-s', SERIAL, *parts], env=env,
                                       text=True, timeout=45).strip()

    marker = setup.TOOLS / 'avd/HouseholdCheck26.owned'
    assert marker.read_text().strip() == 'Disposable synthetic household runtime checks'
    assert 'HouseholdCheck26' in command('emu', 'avd', 'name').splitlines()
    assert command('shell', 'getprop', 'ro.build.version.sdk') == '26'
    package = command('shell', 'dumpsys', 'package', PACKAGE)
    assert re.search(r'(?:pkgFlags|flags)=\[[^\]]*DEBUGGABLE', package)
    command('shell', 'am', 'start', '-W', '-n', PACKAGE+'/.MainActivity')
    pid = command('shell', 'pidof', PACKAGE).split()[0]
    port = int(command('forward', 'tcp:0', 'localabstract:webview_devtools_remote_'+pid))
    client = None
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(45):
            try:
                with opener.open(f'http://127.0.0.1:{port}/json/list', timeout=3) as response:
                    page = next((page for page in json.load(response) if page.get('url', '').startswith('https://localhost')), None)
                if page:
                    break
            except OSError:
                pass
            time.sleep(1)
        else:
            raise RuntimeError('The test WebView did not expose CDP')
        client = Cdp(page['webSocketDebuggerUrl'], port)
        client.socket.settimeout(55)
        client.wait("!!document.querySelector('.android-tabs button')", 90)
        client.js("location.hash='/reminders';true")
        client.call('Page.reload')
        client.wait("!!document.querySelector('.android-today') && !document.querySelector('.android-create-button').disabled", 90)
        status = command('shell', 'dumpsys', 'window', 'windows')
        focus = next((line.strip() for line in status.splitlines() if 'mCurrentFocus=' in line), '')
        assert PACKAGE in focus, 'System touch is blocked by the focused Android window: '+focus
        activity = status[status.index(PACKAGE+'.MainActivity}:'):].split('\n  Window #', 1)[0]
        frame = re.search(r'(?:mContentFrame=|^\s*content=)\[(\d+),(\d+)\]', activity, re.MULTILINE)
        assert frame, 'No app content-frame origin'
        offset_x, offset_y = map(int, frame.groups())

        client.js(r"""
          window.bottomTouches=[];window.displayTouches=0;window.gestureEffects=[];
          const bar=document.querySelector('.android-bottom-bar');
          const display='.android-today .android-topbar h1,.android-calendar-title span';
          document.addEventListener('pointerdown',event=>{
            if(event.target.closest(display))displayTouches++;
            if(!bar.contains(event.target))return;
            const button=event.target.closest('button');
            if(button)bottomTouches.push(button.textContent.trim()||button.getAttribute('aria-label'));
          });
          for(const type of ['contextmenu','dragstart','selectstart']){
            window.addEventListener(type,event=>{
              if((bar.contains(event.target)||event.target.closest(display))&&!event.defaultPrevented)gestureEffects.push(type);
            });
          }
          document.addEventListener('selectionchange',()=>{
            if(String(getSelection()))gestureEffects.push('selected text');
          });
          true
        """)

        def point(selector):
            coordinates = client.js(r"""(() => {
              const part=document.querySelector("""+json.dumps(selector)+r""");
              const r=part.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
              if(!(part.closest('button')||part).contains(document.elementFromPoint(x,y)))return null;
              return [x*devicePixelRatio,y*devicePixelRatio,30*devicePixelRatio];
            })()""")
            assert coordinates, 'Control is not hit-testable: '+selector
            x, y, distance = map(round, coordinates)
            return x+offset_x, y+offset_y, distance

        path = client.js('location.hash')
        checks = []
        for label, selector in [('待办页标题', '.android-today .android-topbar h1'),
                                ('日历月份', '.android-calendar-title span')]:
            x, y, _ = point(selector)
            count = client.js('displayTouches')
            command('shell', 'input', 'swipe', str(x), str(y), str(x), str(y), '700')
            client.wait(f'displayTouches === {count+1}', 10)
            assert client.js('location.hash') == path
            assert client.js('!String(getSelection()) && !gestureEffects.length'), (label, client.js('gestureEffects'))
            checks.append(f'{label} hold')
        for label, control, parts in [
            ('待办', '.android-tabs button:nth-child(1)', ['svg', 'span']),
            ('助手', '.android-tabs button:nth-child(2)', ['svg', 'span']),
            ('物品', '.android-tabs button:nth-child(3)', ['svg', 'span']),
            ('新增待办', '.android-create-button', ['svg']),
        ]:
            for part in parts:
                x, y, distance = point(control+' '+part)
                for end_y, duration, gesture in [(y, '700', 'hold'), (y-distance, '450', 'swipe')]:
                    count = client.js('bottomTouches.length')
                    command('shell', 'input', 'swipe', str(x), str(y), str(x), str(end_y), duration)
                    client.wait(f'bottomTouches.length === {count+1}', 10)
                    assert client.js('bottomTouches.slice(-1)[0]') == label
                    assert client.js('location.hash') == path, (label, part, gesture)
                    assert client.js("!document.querySelector('dialog[open]') && !String(getSelection()) && !gestureEffects.length"), (label, part, gesture, client.js('gestureEffects'))
                    checks.append(f'{label} {part} {gesture}')

        print(f'{len(checks)} system long-press and swipe checks passed.', flush=True)
        for index, target in [(2, '/assistant'), (3, '/items'), (1, '/reminders')]:
            selector = f'.android-tabs button:nth-child({index})'
            x, y, _ = point(selector+' svg')
            command('shell', 'input', 'tap', str(x), str(y))
            client.wait(f'location.hash === {json.dumps("#"+target)} && document.querySelector({json.dumps(selector)}).getAttribute("aria-current") === "page"', 30)
            checks.append('tap '+target)
        x, y, _ = point('.android-create-button svg')
        command('shell', 'input', 'tap', str(x), str(y))
        client.wait("!!document.querySelector('dialog[open] input')", 30)
        checks.append('tap +')
        command('shell', 'input', 'keyevent', '4')
        client.wait("!document.querySelector('dialog[open]')", 30)
        print(json.dumps({'version': re.search(r'\bversionName=(\S+)', package).group(1),
                          'webview': client.js('navigator.userAgent'), 'checks': checks}, ensure_ascii=False))
    finally:
        if client:
            client.close()
        command('forward', '--remove', 'tcp:'+str(port))


if __name__ == '__main__':
    main()
