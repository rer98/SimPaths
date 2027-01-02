"""(C) Copyright 2026, by Ross Richardson
Real JVM tests for MultiRun sampling, publication of numeric logs and failure isolation.
@author ross richardson
"""
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
import zipfile

from . import java_review
from .test_java_review import STUBS


class ObserverReliabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        classes = cls.root/'classes'
        classes.mkdir()
        sources = []
        for name, body in STUBS.items():
            file = cls.root/name
            file.parent.mkdir(exist_ok=True, parents=True)
            file.write_text('/* (C) Copyright 2026, by Ross Richardson. Fictional model. @author ross richardson */\n'+body)
            sources.append(file)
        subprocess.run(['javac', '--release', '17', '-proc:none', '-d', classes, *sources], check=True, timeout=30)
        cls.model = cls.root/'model.jar'
        with zipfile.ZipFile(cls.model, 'w') as jar:
            for file in sorted(classes.rglob('*.class')):
                jar.write(file, file.relative_to(classes).as_posix())
            # A stale embedded launcher must not win over a prepared, verified observer.
            jar.writestr('simpaths/experiment/SimPathsPerformanceRun.class', b'stale')
        cls.model_hash = java_review.file_hash(cls.model)
        cls.observer = java_review.prepare(cls.root, cls.model)
        cls.path = f'{cls.observer}:{cls.model}:{classes}'
        probes = Path(__file__).resolve().parents[1]/'acceptance'
        subprocess.run(['javac', '--release', '17', '-proc:none', '-cp', cls.path, '-d', classes,
                        probes/'ObserverOutput.java', probes/'ObserverReliability.java'], check=True, timeout=30)

    def setUp(self):
        self.work = self.root/self._testMethodName
        self.work.mkdir()

    def launch(self, mode, interval=300, timeout=10):
        cmd = ['java', '-Xmx64m', '-XX:ActiveProcessorCount=2', f'-Dsimpaths.performance.seconds={interval}',
               f'-Dsimpaths.performance.directory={self.work}', '-cp', self.path,
               'simpaths.experiment.SimPathsPerformanceRun', 'ObserverReliability', mode]
        result = subprocess.run(cmd, cwd=self.work, capture_output=True, text=True, timeout=timeout)
        self.assertNotIn('UNEXPECTED WRITER', result.stderr)
        self.assertNotIn('INTERRUPTED APPEND', result.stderr)
        self.assertNotIn('AssertionError', result.stderr)
        if mode == 'torn-throw':
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('fixture-science-failure', result.stderr)
            return []
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines()[-1], 'RESULT 42')
        if mode == 'interrupt':
            self.assertIn('INTERRUPT VERIFIED', result.stderr)
        if mode == 'final-stall':
            self.assertIn('FINAL APPEND REACHED', result.stderr)
        from jasmine_web.batch.performance_trace import java_samples
        rows, offsets = [], {}
        for _ in range(24):
            chunk = java_samples(self.work, offsets)
            if not chunk:
                break
            rows.extend(chunk)
        else:
            self.fail('Unbounded numeric observations')
        self.assertTrue(rows)
        first = rows[0]['sequence']
        self.assertEqual([r['sequence'] for r in rows], list(range(first, first+len(rows))))
        for field in ('elapsed_ms', 'dropped'):
            values = [r[field] for r in rows]
            self.assertEqual(values, sorted(values))
        return rows

    def test_periodic_tick_and_model_capture_continue_during_blocked_append(self):
        rows = self.launch('periodic', interval=5, timeout=20)
        self.assertEqual([r['phase'] for r in rows[:4]], ['setup', 'annual', 'output', 'output'])
        self.assertGreaterEqual(rows[3]['elapsed_ms'], 5000)
        self.assertEqual(rows[2]['population_observed_ms'], rows[3]['population_observed_ms'])
        self.assertEqual(rows[3]['population'], 3)
        self.assertEqual(rows[-1]['phase'], 'finished')
        self.assertIn('between_repetitions', [r['phase'] for r in rows])
        self.assertEqual(rows[-1]['dropped'], 0)

    def test_saturation_is_bounded_and_drops_reach_next_success_and_finish(self):
        rows = self.launch('full')
        self.assertEqual([r['phase'] for r in rows],
                         ['setup', 'annual'] + ['output']*64 + ['between_repetitions', 'finished'])
        self.assertEqual([r['dropped'] for r in rows], [0]*66 + [16, 16])

    def test_shutdown_with_no_room_for_stop_signal_still_reports_final_drops(self):
        rows = self.launch('full-drain')
        self.assertEqual([r['phase'] for r in rows], ['setup', 'annual'] + ['output']*64 + ['finished'])
        self.assertEqual([r['dropped'] for r in rows], [0]*66 + [16])

    def test_log_rotation_preserves_newest_order_and_reader_cursor(self):
        rows = self.launch('rotation', timeout=45)
        for name in ('.performance-java.previous', '.performance-java.jsonl'):
            path = self.work/name
            self.assertTrue(0 < path.stat().st_size <= 1024**2)
        self.assertGreater(rows[0]['sequence'], 0)  # At least two rotations, oldest log retired.
        self.assertEqual(rows[-1]['sequence'], 9001)
        self.assertEqual(rows[-1]['phase'], 'finished')
        self.assertEqual(rows[-1]['dropped'], 0)

    def test_failed_append_leaves_partial_log_and_preserves_success(self):
        rows = self.launch('torn')
        self.assertEqual([r['phase'] for r in rows], ['setup'])
        self.assertTrue((self.work/'.performance-java.jsonl').read_bytes().endswith(b'\n{'))

    def test_failed_append_preserves_exception(self):
        self.launch('torn-throw')

    def test_shutdown_drain_uses_one_writer_and_orders_the_final_marker(self):
        rows = self.launch('drain')
        self.assertEqual([r['phase'] for r in rows],
                         ['setup', 'annual', 'output', 'between_repetitions', 'finished'])
        self.assertEqual(rows[-1]['repetition'], 1)

    def test_blocked_writer_does_not_hang_shutdown(self):
        self.assertEqual([r['phase'] for r in self.launch('stalled', timeout=7)], ['setup'])

    def test_blocked_final_append_does_not_hang_shutdown(self):
        self.assertEqual([r['phase'] for r in self.launch('final-stall', timeout=7)], ['setup'])

    def test_interrupted_hook_leaves_partial_coverage(self):
        rows = self.launch('interrupt')
        self.assertNotIn('finished', [r['phase'] for r in rows])

    def test_launch_receipt_identifies_verified_observer_ahead_of_bundled_class(self):
        from .container_adapter import ContainerExecution, SimPathsContainerAdapter
        from jasmine_web.batch.performance_review import set_control
        from jasmine_web.batch.performance_trace import ReviewTrace
        adapter = object.__new__(SimPathsContainerAdapter)
        adapter.prepared = self.root
        adapter.receipt = dict(identity=dict(model=dict(sha256=self.model_hash)))
        lease = SimpleNamespace(attempt_id='fixture', job_id='job', configuration_id='sample',
                                specification={}, resources=dict(cpu_millis=2000, memory_mib=5120))
        request = self.work/'request'
        request.mkdir()
        ordinary = 'java -Xmx64m -cp /inputs/model.jar simpaths.experiment.SimPathsMultiRun helper'
        (request/'run.sh').write_text(ordinary)
        command = ContainerExecution('image', ('/bin/sh', '/request/run.sh', '64m'), str(self.root))
        trace = ReviewTrace(Mock(), self.root)
        set_control(self.root, True, java=True, sample_seconds=15)
        selected = trace.prepare_launch(lease, adapter, request, command)
        self.assertTrue(selected.argv[-2].endswith('/run-reviewed.sh'))
        receipt = json.loads((self.work/'performance-launch.json').read_bytes())
        self.assertEqual(receipt['java_mode'], 'enabled')
        self.assertEqual(receipt['java_observer_fingerprint'], hashlib.sha256(self.observer.read_bytes()).hexdigest())
        runner = (request/'run-reviewed.sh').read_text()
        self.assertEqual((request/'run.sh').read_text(), ordinary)
        self.assertIn('/request/performance-observer.jar:/inputs/model.jar', runner)
        argv = shlex.split(runner)
        argv[argv.index('-cp')+1] = f'{request}/performance-observer.jar:{self.model}'
        argv.insert(1, f'-Dsimpaths.performance.directory={self.work}')
        result = subprocess.run(argv, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'both repetitions completed')
        self.assertEqual(java_review.file_hash(self.model), self.model_hash)
