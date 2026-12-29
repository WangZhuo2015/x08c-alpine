"""Offline master attenuation tests. No actual card, pairing, profile or web UI."""
import asyncio
import io
import json
import os
from pathlib import Path
import runpy
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import volume_control as vc
import muse_audio as audio
import muse_call as call

app=runpy.run_path(str(Path(__file__).resolve().with_name('apple-music')))
Master=app['MasterVolume']


class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder=Path(tmp.name)
        paths=patch.multiple(vc,LIVE=folder/'live',SAVED=folder/'saved',OWNER=os.geteuid())
        paths.start()
        self.addCleanup(paths.stop)

    def test_key_service(self):
        self.assertEqual(vc.status(),100)
        self.assertEqual(vc.increase(),100)
        self.assertEqual(vc.decrease(),95)
        self.assertEqual(vc.LIVE.stat().st_mode&0o777,0o644)
        self.assertFalse(vc.SAVED.exists())
        for _ in range(24):vc.decrease()
        self.assertEqual(vc.status(),0)
        self.assertEqual(vc.save(),0)
        with patch.object(vc,'_put') as write:
            self.assertEqual(vc.save(),0)
            write.assert_not_called()
        self.assertEqual(vc.increase(),5)
        vc.LIVE.unlink()
        self.assertEqual(vc.status(),0)
        self.assertEqual(vc.increase(),5)
        self.assertEqual(vc.save(),5)
        vc.LIVE.unlink()
        self.assertEqual(vc.status(),5)

    def test_slider(self):
        self.assertEqual(vc.set_level(-10),0)
        self.assertEqual(vc.increase(),5)
        self.assertEqual(vc.set_level(40),40)
        self.assertEqual(vc.decrease(),35)
        self.assertFalse(vc.SAVED.exists())
        self.assertEqual(vc.save(),35)
        with patch.object(vc,'_put') as write:
            self.assertEqual(vc.set_level(35),35)
            for bad in (True,60.0,'90',None):
                with self.assertRaises(ValueError):vc.set_level(bad)
            write.assert_not_called()
        self.assertEqual(vc.set_level(150),100)
        self.assertEqual(vc.status(),100)

    def test_unsafe(self):
        vc.SAVED.write_text('70')
        for data in ('101','-1','99999999','', '50%'):
            vc.LIVE.write_text(data)
            self.assertEqual(vc.status(),0)
            with self.assertRaises(OSError):vc.save()
        vc.LIVE.unlink()
        vc.LIVE.symlink_to(vc.SAVED)
        self.assertEqual(vc.status(),0)
        self.assertEqual(vc.increase(),5)
        self.assertEqual(vc.SAVED.read_text(),'70')
        vc.LIVE.chmod(0o666)
        self.assertEqual(vc.status(),0)
        with patch.object(vc,'OWNER',os.geteuid()+1),self.assertRaises(PermissionError):
            vc.increase()

    def test_repeats(self):
        jobs=[threading.Thread(target=vc.decrease) for _ in range(14)]
        for thread in jobs:thread.start()
        for thread in jobs:thread.join()
        self.assertEqual(vc.status(),30)

    def test_duplex(self):
        asyncio.run(self._duplex())

    async def _duplex(self):
        class Sink:
            def __init__(self,_):self.sent=bytearray()
            def move(self,data):
                total=min(self.limit,len(data))
                self.sent.extend(data[:total])
                return total
            def queued(self):return 0
            def close(self):pass
            def reset(self):pass
        raw=struct.pack('<h',24000)*1440
        vc.LIVE.write_text('50')
        with call.Duplex(Sink) as duplex:
            duplex.target=240
            duplex.flush()
            self.assertEqual(duplex.gain,120)
            duplex.write(raw)
            first=bytes(duplex.out)
            duplex.speaker.limit=0
            duplex.play()
            self.assertEqual(duplex.gain,120)
            duplex.speaker.limit=3840
            duplex.play()
            self.assertEqual(duplex.speaker.sent,call.attenuate(first[:3840],120,120))
            self.assertTrue(any(duplex.speaker.sent))
            vc.LIVE.write_text('0')
            duplex.play()
            self.assertFalse(any(duplex.speaker.sent[3840:]))
            self.assertEqual(duplex.target,240)
            vc.LIVE.write_text('100')
            duplex.play()
            self.assertEqual(duplex.speaker.sent[7680:],call.attenuate(first[7680:],0,240))
            self.assertEqual(duplex.gain,240)
            self.assertFalse(duplex.out)

    def test_blocks(self):
        frame=struct.pack('<hh',-32768,32767)*480
        dst=io.BytesIO()
        with patch.object(vc,'status',side_effect=[100,50,0,100]):
            audio._pump(io.BytesIO(frame*4),dst,48000)
        self.assertEqual(dst.getvalue(),frame+struct.pack('<hh',-16384,16383)*480+bytes(len(frame))+frame)
        dst=io.BytesIO()
        audio._pump(io.BytesIO(frame),dst,16000)
        self.assertEqual(dst.getvalue(),struct.pack('<hh',-6000,5999)*480)
        with self.assertRaises(ValueError):audio._pump(io.BytesIO(b'x'),dst,48000)

    def test_speech(self):
        # A local byte copier stands in for the decoder. The synthetic sink
        # checks every sample including the end of a multi-pipe-length clip.
        decoder=[sys.executable,'-IB','-c','import shutil,sys;shutil.copyfileobj(sys.stdin.buffer,sys.stdout.buffer)']
        sink='import sys;data=sys.stdin.buffer.read();sys.exit(data!=bytes(160000))'
        packet=struct.pack('<hh',4000,-4000)*40000
        async def stream():
            for i in range(0,len(packet),5611):yield packet[i:i+5611]
        vc.LIVE.write_text('0')
        with patch.object(audio,'check_speaker'),patch.object(audio,'_decoder',return_value=decoder), \
                patch.object(audio,'_aplay',return_value=[sys.executable,'-IB','-c',sink]):
            audio.play_mp3(packet)
            self.assertEqual(asyncio.run(audio.play_stream(stream(),lambda:True)),0)
            self.assertEqual(asyncio.run(audio.play_stream(stream(),lambda:False)),2)
            async def interrupted():
                started=asyncio.Event()
                async def waiting():
                    yield packet[:8192]
                    started.set()
                    await asyncio.sleep(5)
                task=asyncio.create_task(audio.play_stream(waiting(),lambda:True))
                await asyncio.wait_for(started.wait(),2)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):await task
            asyncio.run(interrupted())
            def taps():
                for _ in range(500):
                    time.sleep(.01)
                    yield None
            self.assertTrue(audio._preview(packet,taps()))

    def test_music(self):
        folder=Path('/tmp/music-test')
        sink='unix:'+str(folder/'audio')
        master=Master(folder,vc.status)
        user=SimpleNamespace(pw_uid=999,pw_gid=1000)
        owner=SimpleNamespace(st_uid=999,st_mode=stat.S_IFDIR|0o700)
        sock=SimpleNamespace(st_uid=999,st_mode=stat.S_IFSOCK|0o700)
        with patch.dict(os.environ,PULSE_SERVER=sink,XDG_RUNTIME_DIR=str(folder)), \
                patch('pwd.getpwnam',return_value=user),patch.object(subprocess,'run') as run, \
                patch.object(Path,'lstat',new=lambda p:owner if p==folder else sock), \
                patch.multiple(os,getuid=lambda:999,geteuid=lambda:999,getgid=lambda:1000,
                               getegid=lambda:1000,getgroups=lambda:[]):
            with patch.object(os,'geteuid',return_value=0):self.assertFalse(master.sync())
            with patch.dict(os.environ,PULSE_SERVER='tcp:example'):self.assertFalse(master.sync())
            with patch.object(sock,'st_uid',0):self.assertFalse(master.sync())
            with patch.object(owner,'st_mode',stat.S_IFDIR|0o777):self.assertFalse(master.sync())
            run.assert_not_called()
            self.assertTrue(master.sync())
            self.assertTrue(master.sync())
            run.assert_called_once()
            self.assertLessEqual(run.call_args.kwargs['timeout'],1)
            self.assertEqual(run.call_args.args[0],['/usr/bin/pactl','--server='+sink,'set-sink-volume','x08_mono','1.00'])
            vc.LIVE.write_text('45')
            run.side_effect=subprocess.TimeoutExpired('pactl',.65)
            self.assertFalse(master.sync())
            run.side_effect=None
            self.assertTrue(master.sync())
            self.assertEqual(run.call_args.args[0][-1],'0.45')
            self.assertEqual(run.call_count,3)


def virtual():
    """Optional board-only check, in a network-free namespace on a null sink."""
    import pwd
    user=pwd.getpwnam('music')
    assert not os.getuid() and user.pw_uid and user.pw_gid
    os.unshare(os.CLONE_NEWNET)
    os.setgroups([])
    os.setgid(user.pw_gid)
    os.setuid(user.pw_uid)
    os.chdir('/tmp')
    os.umask(0o077)
    os.environ.clear()
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
        run=Path(tmp)
        os.environ.update(PATH='/usr/bin:/bin',HOME=tmp,XDG_RUNTIME_DIR=tmp,
                          PULSE_SERVER='unix:'+str(run/'audio'),USER='music',LOGNAME='music',LANG='C.UTF-8')
        pulse=subprocess.Popen(app['pulse_command'](run,virtual=True),stderr=subprocess.DEVNULL)
        level=55
        master=Master(run,lambda:level)
        try:
            for _ in range(80):
                if (run/'audio').is_socket():break
                assert pulse.poll() is None
                time.sleep(.05)
            assert app['select_speaker']() and master.start()
            for level in (55,20,0,100):
                deadline=time.monotonic()+2
                while True:
                    sinks=json.loads(subprocess.check_output(['pactl','--format=json','list','sinks'],timeout=2))
                    levels={s['name']:max(c['value'] for c in s['volume'].values()) for s in sinks}
                    if abs((levels['x08_mono']/65536)**3-level/100)<.001:break
                    assert time.monotonic()<deadline,levels
                    time.sleep(.04)
                assert levels['x08_pcm']==65536,levels
                print('PASS private mono factor',level,levels)
        finally:
            master.close()
            pulse.terminate()
            pulse.wait(timeout=4)


if __name__=='__main__':
    if sys.argv[1:]==['--pulse-null']:virtual()
    else:unittest.main()
