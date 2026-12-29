"""Exercise VPUD readiness and board rejection offline, without opening devices."""
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


class Firmware(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.proc = Path(tmp.name)
        self.task = self.proc / '31' / 'task'
        self.task.mkdir(parents=True)
        self.child = SimpleNamespace(pid=31, poll=Mock(return_value=None))
        self.owner = SimpleNamespace(poll=Mock(return_value=[]))
        self.clock = Mock(return_value=0)
        module = runpy.run_path(str(Path(__file__).with_name('vpud-local.py')))
        self.wait = module['wait_firmware']
        self.check = module['qualified']
        self.kernel = SimpleNamespace(release='7.3.0-x08c',
                                      version='#3 SMP PREEMPT Sat Dec 26 06:51:55 UTC 2026')
        env = patch.dict(self.wait.__globals__, {
            'Path': lambda name: self.proc / Path(name).relative_to('/proc'),
            'time': SimpleNamespace(monotonic=self.clock),
            'os': SimpleNamespace(uname=lambda: self.kernel)
        })
        env.start()
        self.addCleanup(env.stop)
        self.status()
        for tid in ('31', '32'):
            path = self.task / tid
            path.mkdir()
            (path / 'wchan').write_text('vcu_ipi_get\n')

    def status(self, threads=6, caps=1 << 17):
        (self.task.parent / 'status').write_text(f'Threads:\t{threads}\nCapEff:\t{caps:016x}\n')

    def test_requires_consecutive_samples(self):
        reader = self.task / '32' / 'wchan'
        def change(ms):
            self.assertEqual(ms, 20)
            tick = self.owner.poll.call_count
            if tick == 2:
                reader.unlink()
            elif tick == 3:
                reader.write_text('poll_schedule_timeout')
            elif tick == 4:
                reader.write_text('vcu_ipi_get')
            return tick > 5
        self.owner.poll.side_effect = change
        self.assertTrue(self.wait(self.child, self.owner))
        self.assertEqual(self.owner.poll.call_count, 5)

    def test_owner_exit_before_ready(self):
        self.owner.poll.side_effect = [[], [(0, 16)]]
        self.assertFalse(self.wait(self.child, self.owner))

    def test_timeout_few_threads(self):
        self.status(threads=5)
        self.clock.side_effect = [0, .01, .03, 2]
        with self.assertRaisesRegex(RuntimeError, 'timeout'):
            self.wait(self.child, self.owner)

    def test_capability_change(self):
        self.status(caps=(1 << 17) | 1)
        with self.assertRaisesRegex(RuntimeError, 'capabilities'):
            self.wait(self.child, self.owner)

    def test_child_exit(self):
        self.child.poll.side_effect = [None, 1]
        with self.assertRaisesRegex(RuntimeError, 'exited'):
            self.wait(self.child, self.owner)

    def test_scanout_must_remain_owned_by_bootloader(self):
        taint = self.proc / 'sys/kernel/tainted'
        taint.parent.mkdir(parents=True)
        taint.write_text('0\n')
        for name in ('ovl0@14007000', 'rdma0@14009000', 'rdma1@1400a000', 'wdma0@1400b000'):
            node = self.proc / 'device-tree/soc' / name / 'status'
            node.parent.mkdir(parents=True)
            node.write_bytes(b'disabled\0')
        irq = self.proc / 'interrupts'
        irq.write_text(' 186: 0 0 0 0 MT_CIRQ 49 Level 10203000.m4u\n')
        self.check()
        self.kernel.version='#4 SMP PREEMPT Sat, 26 Dec 2026 13:30:00 +0000'
        self.check()
        for i in range(4):
            counts = ' '.join(str(int(n == i)) for n in range(4))
            irq.write_text(f' 186: {counts} MT_CIRQ 49 Level 10203000.m4u\n')
            with self.assertRaisesRegex(RuntimeError, 'M4U'):
                self.check()
        node.write_bytes(b'okay\0')
        with self.assertRaisesRegex(RuntimeError, 'display'):
            self.check()
        taint.write_text('1\n')
        with self.assertRaisesRegex(RuntimeError, 'tainted'):
            self.check()
        self.kernel.version = 'previous'
        with self.assertRaisesRegex(RuntimeError, 'unqualified kernel'):
            self.check()


if __name__ == '__main__':
    unittest.main()
