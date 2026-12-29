"""Private Xvfb regression for the 1280x800 Tauri window.

Run once normally for direct scanout and once with --xwd for the fallback.
Add --soak for repeated edge drags, resizes and verified repaints.
No LCD, actual input device, network, music account, settings writes,
second copy of the desktop service or screenshots.
"""
import contextlib
import json
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0, '/x08/twilight/service')
import window
from Xlib import X
from Xlib.ext.xtest import fake_input

NATIVE = (0, 0, 1280, 800)


def geometry(w):
    g = w.get_geometry()
    return g.x, g.y, g.width, g.height


def wait_for(check, timeout=2):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return
        time.sleep(.012)
    raise AssertionError('no response within %.2fs' % timeout)


def check(folder=None, probe=False, direct=True, soak=False):
    with contextlib.ExitStack() as stack:
        rt = window.Runtime(stack, folder, direct=direct)
        rt.clients()
        display = rt.client
        root = display.screen().root
        ready = threading.Event()
        frames = []
        home = dict(volume=30, wifi=True, now=int(time.time()*1000))
        channel = rt.channel

        def send(**msg):
            channel.sendall(json.dumps(msg).encode()+b'\n')

        def run():
            with channel.makefile('rb') as src:
                for line in src:
                    msg = json.loads(line)
                    if msg == {'swap':True}:
                        frames.append(time.monotonic())
                        continue
                    op = msg['op']
                    if op == 'shell.present':
                        ready.set()
                    value = home if op == 'home.status' else {'page':'home'}
                    send(id=msg['id'], value=value)

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        stack.callback(worker.join, 1)
        stack.callback(channel.shutdown, 2)
        wait_for(lambda: ready.is_set() and (not direct or len(frames) > 1), 12)
        time.sleep(.45)
        w, = [w for w in root.query_tree().children
              if w.get_attributes().map_state == X.IsViewable and w.get_geometry().width > 700]
        # Observe the native window on this independent client. Testing only
        # its final geometry would let a resize followed by auto-repair pass.
        w.change_attributes(event_mask=X.StructureNotifyMask)
        display.sync()

        def events():
            changes = []
            damaged = False
            while display.pending_events():
                event = display.next_event()
                if event.type == X.ConfigureNotify and event.window.id == w.id:
                    changes.append((event.x, event.y, event.width, event.height))
                if not direct and getattr(event, 'damage', None) == rt.damage:
                    damaged = True
            if damaged:
                display.damage_subtract(rt.damage)
                display.flush()
                frames.append(time.monotonic())
            return changes

        def updated(before, history=None):
            changes = events()
            if history is not None:
                history.extend(changes)
            return len(frames) > before

        def report(step):
            events()
            hints = w.get_wm_normal_hints()
            print(step, geometry(w), 'hints', (hints.flags, hints.min_width, hints.max_width),
                  'frames', len(frames), flush=True)

        def drag(x, y, dx, dy):
            events()
            fake_input(display, X.MotionNotify, x=x, y=y)
            fake_input(display, X.ButtonPress, 1)
            display.sync()
            time.sleep(.048)
            for i in range(1, 10):
                fake_input(display, X.MotionNotify, x=x+round(dx*i/9), y=y+round(dy*i/9))
                display.sync()
                time.sleep(.024)
            fake_input(display, X.ButtonRelease, 1)
            display.sync()
            time.sleep(.21)
            display.sync()
            changes = events()
            if not probe:
                assert all(g == NATIVE for g in changes), ((x, y, dx, dy), changes)
                assert geometry(w) == NATIVE, ((x, y, dx, dy), geometry(w))

        def repaint():
            events()
            before = len(frames)
            home['volume'] = 90-home['volume']
            send(event='home.status', value=home)
            wait_for(lambda: updated(before), 1)
            assert geometry(w) == NATIVE

        report('boot-direct' if direct else 'boot-xwd')
        assert geometry(w) == NATIVE
        drag(1279, 385, -189, 0)
        report('east')
        if probe:
            before = len(frames)
            home['volume'] = 65
            send(event='home.status', value=home)
            time.sleep(.45)
            report('refresh')
            print('new frames after volume event', len(frames)-before)
            return
        repaint()
        edges = [(0,385,183,0), (640,799,0,-120), (400,0,0,63),
                 (0,0,130,88), (1279,0,-135,85), (0,799,140,-89),
                 (1278,799,-221,-114), (1275,385,-189,0), (1279,385,-189,0)]
        # These independent geometry changes never come from the real display service.
        faults = [(0,0,1091,800), (0,0,1280,754), (37,19,1280,800),
                  (0,0,1410,845), (-40,19,897,702)]
        times = []
        started = time.monotonic()
        batches = 40 if soak else 1
        moves = edges if soak else edges * 2
        resizes = faults if soak else faults * 3
        for batch in range(batches):
            # Interleave edge input and external changes. A first success
            # must not mask a later stall or a dead frame notification path.
            for edge in moves:
                drag(*edge)
                if soak:
                    repaint()
            if not batch:
                report('edges')
            for x,y,width,height in resizes:
                before = len(frames)
                then = time.monotonic()
                changes = []
                w.configure(x=x, y=y, width=width, height=height)
                display.sync()
                wait_for(lambda: geometry(w) == NATIVE and updated(before, changes), 1)
                assert (x, y, width, height) in changes and changes[-1] == NATIVE, changes
                times.append(round(1000*(time.monotonic()-then)))
                repaint()
        if soak:
            print('elapsed_s', round(time.monotonic()-started,1), 'edge_drags', 1+batches*len(edges),
                  'verified_repaints', 1+batches*(len(edges)+len(faults)), flush=True)
        report('recovered')
        print('repairs',len(times),'max_ms',max(times))


if __name__ == '__main__':
    check(probe='--probe' in sys.argv, direct='--xwd' not in sys.argv, soak='--soak' in sys.argv)
