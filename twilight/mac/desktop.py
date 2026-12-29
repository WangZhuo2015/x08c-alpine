"""macOS development host. Private socketpair, no listener or device discovery."""
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import sys
import time

from registry import APPS, adapter, cases, installed


class Desktop:
    def __init__(self, args, state):
        import home
        self.page = ''
        self.initial = args.page
        self.check = args.command == 'check'
        self.passed = set()
        self.failed = False
        self.done = False
        self.routes = installed()
        self.inputs = {name: getattr(args, flag) for name, (_, flag, _) in APPS.items()}
        if self.initial not in ('home', 'wifi', *self.routes) or any(
                path and name not in self.routes for name, path in self.inputs.items()):
            raise ValueError('请求的应用未安装')
        self.services = {}
        self.errors = set()
        home.ROOT = state
        state.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.home = home.Home(self.now_playing, self, enabled=self.routes)

    def service(self, route):
        if route not in self.services:
            try:
                self.services[route] = adapter(route)(self.inputs[route])
                self.errors.discard(route)
            except Exception:
                # An invalid file in one app must not prevent other pages opening.
                self.errors.add(route)
                raise ValueError('本地资料无法读取，请检查文件格式和权限') from None
        return self.services[route]

    def now_playing(self):
        music = self.services.get('music')
        return music.call('music.status', {}) if music else None

    def status(self):
        def loaded(route):
            return bool(getattr(self.services.get(route), 'loaded', False))
        return dict(local=True, wifi=False, paired=loaded('muse'), camera=False,
                    direct=loaded('camera'), volume=None)

    def set_level(self, value):
        raise ValueError('Mac 离线工作区不修改系统音量')

    def dispatch(self, op, args):
        if op == 'shell.ready':
            return dict(page=self.initial, local=True, apps=self.routes,
                        params={'history': True} if self.initial == 'muse' else {})
        if op == 'shell.page':
            if args.get('page') not in ('home','wifi',*self.routes):
                raise ValueError('页面不存在')
            self.page = args['page']
            if self.check:
                print('route', self.page,flush=True)
            return
        if op == 'shell.present':
            page = args.get('page')
            if self.check and page in ('pass','fail','error','done'):
                print(args,flush=True)
                if page == 'pass':
                    self.passed.add(args['name'])
                if page in ('fail','error'):
                    self.failed = True
                self.done = page in ('error','done')
            return
        if op in ('home.portrait','ime.close','muse.detach','camera.cancel','music.cancel'):
            return False
        if op == 'ime.query':
            return []
        if op == 'wifi.list':
            return dict(networks=[],hint='离线工作区不扫描或修改网络')
        name = op.split('.')[0]
        if name == self.page and name == 'home':
            return self.home.call(op,args)
        if name == self.page and name in self.routes:
            return self.service(name).call(op,args)
        raise ValueError('当前页面不支持此操作')

    def serve(self, conn, proc):
        import home
        notified = next_tick = 0
        end = time.monotonic()+60
        buf = bytearray()
        def send(**packet):
            raw = json.dumps(packet,ensure_ascii=False,allow_nan=False).encode()+b'\n'
            if len(raw)>5*1024*1024:
                raw = json.dumps(dict(id=packet['id'],error='内容过大，请分页读取')).encode()+b'\n'
            conn.sendall(raw)
        while not self.done:
            if self.check and time.monotonic()>end:
                raise TimeoutError('Tauri WebView timeout on '+self.page)
            if time.monotonic() >= next_tick:
                next_tick = time.monotonic()+.5
                deadline = home.timer_value()
                if 0 < deadline <= time.time() and deadline != notified:
                    send(event='home.elapsed',value={})
                    notified = deadline
            if not select.select([conn],[],[],.4)[0]:
                if proc.poll() is not None:
                    break
                continue
            chunk = conn.recv(65536)
            if not chunk:
                break
            buf.extend(chunk)
            while b'\n' in buf:
                line,_,buf = buf.partition(b'\n')
                msg = json.loads(line)
                try:
                    value = self.dispatch(msg['op'],msg['args'])
                    send(id=msg['id'],value=value)
                except (ValueError,KeyError,TypeError,IndexError,OSError) as exc:
                    # Never pass file paths, parser exceptions, or imported values to the UI.
                    reason = ('本地资料无法读取，请检查文件格式和权限' if self.page in self.errors
                              else 'Mac 离线模式无法执行此操作')
                    send(id=msg['id'],error=reason)
                    if self.check:
                        print('RPC error',msg['op'],type(exc).__name__,flush=True)
                        self.failed = True
        if self.check:
            expected = {'ipc', *cases(self.routes)}
            if not self.done or self.failed or self.passed != expected:
                raise SystemExit('WebView regression failed. Missing '+str(expected-self.passed))
        elif proc.wait(timeout=5):
            raise SystemExit('Tauri exited unexpectedly')


def launch(tw, target, args):
    if sys.platform != 'darwin':
        raise SystemExit('Mac host requires macOS')
    sys.path[:0] = [str(tw/'service'),str(tw.parent/'apps')]
    check = args.command == 'check'
    web = tw/'web'
    with (web/'shell.css').open('a') as css:
        css.write('\nbody {cursor:default} button:enabled {cursor:pointer}\n')
    if check:
        folder = web/'checks'
        folder.mkdir()
        for src in [tw/'tests/suite.mjs',*(tw/'tests').glob('*.cases.mjs')]:
            (folder/(src.stem+'.js')).write_text(src.read_text().replace('../web/','../').replace(".mjs'",".js'"))
        with (web/'shell.js').open('a') as script:
            script.write('\nwindow.__TWILIGHT_CASES__='+json.dumps(cases(installed()))+'\n')
            script.write((tw/'mac/check.js').read_text())
    state = tw.parent/'state' if check else Path.home()/'Library/Application Support/TwilightLocal'
    if check:
        import runpy
        runpy.run_path(str(tw/'tests/desktop_boundaries.py'))['validate'](tw.parent/'isolation')
        for route in installed():
            runpy.run_path(str(tw/'tests'/f'{route}_import.py'))['validate'](tw.parent)
        print('PASS local data boundaries', installed(), flush=True)
    try:
        desktop = Desktop(args,state)
    except (ValueError,TypeError,KeyError,AttributeError,OSError,OverflowError) as exc:
        raise SystemExit(f'无法载入本地资料，请检查文件格式与权限 ({type(exc).__name__})') from None
    from build_env import build_env
    env = build_env(target)
    if check:
        subprocess.run(['cargo','test','--locked'],check=True,cwd=tw/'src-tauri',env=env)
    subprocess.run(['cargo','build','--locked'],check=True,cwd=tw/'src-tauri',env=env)
    binary = target/'debug/x08-twilight'
    payload = binary.read_bytes()
    if any(path in payload for path in (b'/Users/', b'/Volumes/', b'/var/folders/', os.fsencode(Path.home())+b'/')):
        raise SystemExit('Build includes a local path')
    del payload
    # The WebView process needs no developer environment, tokens or shell configuration.
    env = {k: os.environ[k] for k in ('HOME','TMPDIR','LANG','__CF_USER_TEXT_ENCODING')
           if k in os.environ}
    parent, child = socket.socketpair()
    with parent, child:
        if check:
            env['TWILIGHT_WEBVIEW_TEST'] = '1'
        proc = subprocess.Popen([target/'debug/x08-twilight'],stdin=child,cwd=tw,env=env)
        child.close()
        try:
            desktop.serve(parent,proc)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
