"""(C) Copyright 2026, by Ross Richardson

VM configuration, credential, proxy-probe and sampled-capacity boundary tests.
No mail delivery, live PostgreSQL, Docker operations or simulation data required.
@author ross richardson
"""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

from deploy._workflow import frontend_path
from .vm_config import load_config
from .vm_web import main, private_text
from .vm_boundary import privacy_checks
from .vm_capacity import summary

TEMPLATE = Path(__file__).with_name('vm')/'multirun.toml.example'


class VMConfigTests(unittest.TestCase):
    def test_validation_workers_are_explicit_bounded_and_require_enforced_private_scopes(self):
        self.assertFalse(self.config().validation_enabled)
        block='\n[validation]\nenabled = true\ntimeout_seconds = 10800\n'
        with self.assertRaisesRegex(ValueError,'private delegated'):self.config(self.text+block)
        throughput=(TEMPLATE.parent/'throughput.toml.example').read_text().replace(
            'sha256:REPLACE_WITH_64_HEXADECIMAL_DIGITS','sha256:'+'a'*64)
        self.assertTrue(self.config(throughput+block).validation_enabled)
        for bad in ('0','10801','true','"10800"'):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                self.config(throughput+block.replace('10800',bad))

    def test_administrator_access_is_explicit_bounded_and_separate_from_ordinary_approval(self):
        self.assertEqual(self.config().administration,dict(enabled=False,emails=[]))
        original=self.text
        start=original.index('[administration]')
        base=original[:start]+original[original.index('[service]',start):]
        block='\n[administration]\nenabled = true\nemails = ["admin@example.org", "second@example.org"]\n'
        self.assertEqual(self.config(base+block).administration['emails'],['admin@example.org','second@example.org'])
        for old,new in (('enabled = true','enabled = 1'),
                        ('["admin@example.org", "second@example.org"]','[]'),
                        ('"second@example.org"','"admin@example.org"'),
                        ('"admin@example.org"','"Admin@example.org"'),
                        ('"admin@example.org"','123'),
                        ('"admin@example.org"','"missing-domain"')):
            with self.subTest(new=new),self.assertRaises(ValueError):self.config(base+block.replace(old,new))

    def test_compute_capacity_configuration_is_explicit_and_preserves_host_scope(self):
        self.assertFalse(self.config().compute_capacity['enabled'])
        block='\n[compute_capacity]\nenabled = true\ncgroup = "/sys/fs/cgroup/system.slice"\nreserve_cpu_millis = 0\nreserve_memory_mib = 0\n'
        self.assertTrue(self.config(self.text+block).compute_capacity['enabled'])
        for old,new in (('enabled = true','enabled = 1'),('reserve_cpu_millis = 0','reserve_cpu_millis = -1'),
                        ('reserve_memory_mib = 0','reserve_memory_mib = true'),
                        ('/sys/fs/cgroup/system.slice','/tmp/untrusted')):
            with self.subTest(new=new),self.assertRaises(ValueError):self.config(self.text+block.replace(old,new))

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.text = TEMPLATE.read_text().replace('sha256:REPLACE_WITH_64_HEXADECIMAL_DIGITS', 'sha256:'+'a'*64)
        self.path = self.root/'settings.toml'

    def config(self, text=None):
        self.path.write_text(text or self.text)
        return load_config(self.path)

    def test_per_account_publication_byte_policy_and_older_configuration(self):
        self.assertEqual(self.config().visualiser_per_owner_publication_mib, 0)
        explicit = self.text.replace('[visualiser]', '[visualiser]\nper_owner_publication_mib = 20480')
        self.assertEqual(self.config(explicit).visualiser_per_owner_publication_mib, 20480)
        for value in ('-1', 'true', '131073'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.config(explicit.replace('per_owner_publication_mib = 20480', 'per_owner_publication_mib = '+value))

    def test_queue_timing_defaults_and_bounds(self):
        defaults = self.config()
        self.assertEqual((defaults.lease_seconds, defaults.retry_delay_seconds), (60,30))
        for lease, delay in ((5,1), (300,86400), (4,30), (301,30), (60,0), (60,86401), ('true',30)):
            with self.subTest(lease=lease, delay=delay):
                config = self.text.replace('[pool]', f'[pool]\nlease_seconds = {lease}\nretry_delay_seconds = {delay}')
                if (lease,delay) in ((5,1),(300,86400)):
                    options = self.config(config)
                    self.assertEqual((options.lease_seconds, options.retry_delay_seconds), (lease,delay))
                else:
                    with self.assertRaises(ValueError):
                        self.config(config)

    def test_operational_metrics_are_bounded_opt_in_and_checks_have_no_side_effects(self):
        options=self.config()
        self.assertTrue(options.operational_metrics)
        self.assertEqual((options.metrics_sample_seconds,options.metrics_retention_days,options.metrics_max_rows),(15,30,20000))
        legacy=self.text[:self.text.index('[monitoring]')]+self.text[self.text.index('[pool]'):]
        self.assertFalse(self.config(legacy).operational_metrics)
        for old,new in (('sample_seconds = 15','sample_seconds = 0'),
                        ('retention_days = 30','retention_days = 365'),
                        ('max_rows = 20000','max_rows = 2000000'),
                        ('enabled = true','enabled = 1')):
            with self.subTest(new=new),self.assertRaises(ValueError):self.config(self.text.replace(old,new,1))

    def test_monitoring_exports_validate_budgets_and_require_explicit_private_mail(self):
        self.assertFalse(self.config().monitoring_exports['enabled'])
        text=self.text.replace('[monitoring_exports]\nenabled = false','[monitoring_exports]\nenabled = true')
        self.assertTrue(self.config(text).monitoring_exports['enabled'])
        for old,new in (('part_mib = 2','part_mib = 9'),('mail_enabled = false','mail_enabled = true'),
                        ('enabled = true\nmail_enabled','enabled = 1\nmail_enabled')):
            with self.subTest(new=new),self.assertRaises(ValueError):self.config(text.replace(old,new))

    def test_configuration_check_has_no_side_effects_and_scales_runtime(self):
        options = self.config()
        self.assertEqual(options.capacity, dict(cpu_millis=3000, memory_mib=6144, storage_mib=13312))
        self.assertEqual(options.runtime_per_repetition_minutes, 60)
        self.assertEqual(options.workspace_quota_socket,Path('/run/jasmine-workspace-quotas/broker.sock'))
        self.assertEqual(options.workspace_guard,Path('/usr/local/libexec/jasmine-workspace-guard'))
        with patch('socket.socket', side_effect=AssertionError('No network')), redirect_stdout(io.StringIO()):
            self.assertEqual(main(['check', '--config', str(self.path)]), 0)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['settings.toml'])

    def test_visualiser_defaults_keep_thirty_day_results_and_one_week_idle_pressure(self):
        settings=self.config()
        self.assertEqual((settings.visualiser_summary_hours,settings.visualiser_cache_hours,
                          settings.visualiser_idle_hours),(720,720,168))

    def test_one_week_chart_pressure_policy_preserves_storage_admission_and_existing_explicit_settings(self):
        text=(TEMPLATE.parent/'throughput.toml.example').read_text().replace(
            'sha256:REPLACE_WITH_64_HEXADECIMAL_DIGITS','sha256:'+'a'*64)
        settings=self.config(text)
        self.assertTrue(settings.visualiser_storage_pressure)
        self.assertEqual(settings.visualiser_idle_hours,168)
        self.assertEqual((settings.visualiser_cache_hours,settings.visualiser_summary_hours),(720,720))
        self.assertEqual((settings.visualiser_cache_mib,settings.visualiser_cache_max_mib),(16384,16384))
        self.assertEqual(self.config(text.replace('idle_hours = 168','idle_hours = 72')).visualiser_idle_hours,72)
        self.assertEqual(self.config(text.replace('idle_hours = 168\n','')).visualiser_idle_hours,168)

    def test_visualiser_periods_are_independent_and_can_outlast_raw_retention(self):
        text=self.text.replace('summary_hours = 720','summary_hours = 336')
        settings=self.config(text)
        self.assertEqual(settings.visualiser_summary_hours,336)
        self.assertEqual(settings.visualiser_cache_hours,720)
        with self.assertRaises(ValueError):self.config(text.replace('summary_hours = 336','summary_hours = 8761'))

    def test_automatic_chart_limit_is_independent_of_the_preparation_switch(self):
        default='automatic_limit = 9'
        self.assertIn(default,self.text)
        self.assertEqual(self.config(self.text.replace(default,'')).visualiser_automatic_limit,9)
        for value in (1,60,129,1025):
            options=self.config(self.text.replace(default,f'automatic_limit = {value}'))
            self.assertEqual(options.visualiser_automatic_limit,value)
            self.assertFalse(options.visualiser_automatic)
        for bad in ('0','1026','true','"60"','60.5'):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                self.config(self.text.replace(default,'automatic_limit = '+bad))

    def test_throughput_candidate_is_explicit_and_protects_non_model_work(self):
        text=(TEMPLATE.parent/'throughput.toml.example').read_text().replace(
            'sha256:REPLACE_WITH_64_HEXADECIMAL_DIGITS','sha256:'+'a'*64)
        options=self.config(text)
        self.assertTrue(options.adaptive_cpu)
        self.assertTrue(options.lend_idle_interactive_cpu)
        self.assertTrue(options.visualiser_automatic)
        self.assertEqual(options.visualiser_automatic_limit,129)
        self.assertEqual(options.visualiser_max_workers,2)
        self.assertEqual(options.visualiser_seed_workers,2)
        self.assertTrue(options.visualiser_handover)
        self.assertTrue(options.visualiser_storage_pressure)
        self.assertEqual(options.visualiser_cache_max_mib,16384)
        self.assertEqual(options.visualiser_memory_mib,2560)
        self.assertEqual(options.runtime_per_repetition_minutes,240)
        self.assertEqual(options.capacity['cpu_millis']-options.holdback['cpu_millis']-
                         options.visualiser_cpu_millis,8000)
        self.assertEqual(options.capacity['memory_mib']-options.holdback['memory_mib']-
                         options.visualiser_memory_mib-options.growth_memory_mib,30720)
        for old,new in (('hard_limits = true','hard_limits = false'),
                        ('summaries = true','summaries = false'),
                        ('runtime_per_repetition_minutes = 240','runtime_per_repetition_minutes = 60'),
                        ('cache_mib = 16384','cache_mib = 256'),
                        ('memory_mib = 40448','memory_mib = 10000'),
                        ('max_workers = 2','max_workers = 3'),
                        ('seed_workers = 2','seed_workers = 3')):
            with self.subTest(new=new),self.assertRaises(ValueError):self.config(text.replace(old,new))
        legacy=self.config()
        self.assertFalse(legacy.adaptive_cpu)
        self.assertFalse(legacy.lend_idle_interactive_cpu)
        self.assertFalse(legacy.visualiser_automatic)
        self.assertEqual(legacy.visualiser_seed_workers,1)
        self.assertFalse(legacy.visualiser_handover)
        self.assertFalse(legacy.visualiser_storage_pressure)

    def test_idle_cpu_loans_require_adaptive_scheduling_and_a_cpu_holdback(self):
        text=(TEMPLATE.parent/'throughput.toml.example').read_text().replace(
            'sha256:REPLACE_WITH_64_HEXADECIMAL_DIGITS','sha256:'+'a'*64)
        for old,new in (('lend_idle_interactive_cpu = true','lend_idle_interactive_cpu = 1'),
                        ('adaptive_cpu = true','adaptive_cpu = false'),
                        ('hold_cpu_millis = 2000','hold_cpu_millis = 0')):
            with self.subTest(new=new),self.assertRaises(ValueError):self.config(text.replace(old,new))
        self.assertFalse(self.config(text.replace('lend_idle_interactive_cpu = true',
            'lend_idle_interactive_cpu = false')).lend_idle_interactive_cpu)

    def test_storage_pressure_requires_consistent_approved_budgets(self):
        text=(TEMPLATE.parent/'throughput.toml.example').read_text().replace(
            'sha256:REPLACE_WITH_64_HEXADECIMAL_DIGITS','sha256:'+'a'*64)
        for old,new in (('cache_max_mib = 16384','cache_max_mib = 8192'),
                        ('cache_mib = 16384','cache_mib = 13000'),
                        ('summary_cache_max_mib = 12288','summary_cache_max_mib = 65536'),
                        ('summary_cache_max_mib = 12288','summary_cache_max_mib = 4096'),
                        ('storage_pressure = true','storage_pressure = 1'),
                        ('idle_hours = 168','idle_hours = 0'),
                        ('warning_seconds = 300','warning_seconds = 0'),
                        ('filesystem_headroom_mib = 16384','filesystem_headroom_mib = 0')):
            with self.subTest(new=new),self.assertRaises(ValueError):self.config(text.replace(old,new))

    def test_handover_requires_bounded_automatic_preparation(self):
        text=(TEMPLATE.parent/'throughput.toml.example').read_text().replace(
            'sha256:REPLACE_WITH_64_HEXADECIMAL_DIGITS','sha256:'+'a'*64)
        for old,new in (('handover = true','handover = 1'),('automatic = true','automatic = false'),
                        ('hard_limits = true','hard_limits = false'),('summaries = true','summaries = false')):
            with self.subTest(new=new),self.assertRaises(ValueError):self.config(text.replace(old,new))

    def test_seed_parallelism_requires_scoped_automatic_reusable_summaries(self):
        text=(TEMPLATE.parent/'throughput.toml.example').read_text().replace(
            'sha256:REPLACE_WITH_64_HEXADECIMAL_DIGITS','sha256:'+'a'*64)
        for old,new in (('hard_limits = true','hard_limits = false'),
                        ('automatic = true','automatic = false'),('summaries = true','summaries = false'),
                        ('seed_workers = 2','seed_workers = true')):
            with self.subTest(new=new),self.assertRaises(ValueError):self.config(text.replace(old,new))
        one=self.config(text.replace('seed_workers = 2','seed_workers = 1'))
        self.assertEqual(one.visualiser_seed_workers,1)

    def test_recovery_is_operator_opt_in_and_unknown_or_invalid_settings_fail(self):
        self.assertFalse(self.config().recovery_enabled)
        legacy=re.sub(r'(?ms)^\[recovery\]\n.*?(?=^\[|\Z)','',self.text)
        self.assertFalse(self.config(legacy).recovery_enabled)
        configured=self.config(legacy+'\n[recovery]\nenabled = true\nmax_memory_mib = 8192\n')
        self.assertTrue(configured.recovery_enabled)
        self.assertEqual(configured.recovery_max_heap_mib,4096)
        for setting in ('pressure_percent = 99','storage_multiplier = 0','max_heap_mib = true','unlimited = true'):
            with self.assertRaises(ValueError): self.config(legacy+'\n[recovery]\n'+setting+'\n')
        for value in ('1.3','2.0','4.0'):
            fractional=self.config(legacy+'\n[recovery]\nenabled = true\nstorage_multiplier = '+value+'\n')
            self.assertEqual(fractional.recovery_storage_multiplier,float(value))
        for value in ('0.9','4.1','nan','inf','true','"1.3"'):
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.config(legacy+'\n[recovery]\nenabled = true\nstorage_multiplier = '+value+'\n')

    def test_storage_wait_email_opt_in_and_hour_threshold_are_validated(self):
        defaults=self.config()
        self.assertFalse(defaults.storage_wait_emails)
        self.assertEqual(defaults.storage_wait_hours,6)
        legacy=re.sub(r'(?m)^storage_wait_(emails|hours) = .*\n','',self.text)
        self.assertEqual(self.config(legacy).storage_wait_hours,6)
        configured=self.text.replace('storage_wait_emails = false','storage_wait_emails = true')
        with self.assertRaisesRegex(ValueError,'require notification delivery'):
            self.config(configured)
        configured=configured.replace(
            'enabled = false\nretention_cleanup = false\nadmin_email = ""',
            'enabled = true\nretention_cleanup = false\nadmin_email = "admin@example.org"')
        for hours in (1,6,24,168,720):
            options=self.config(configured.replace('storage_wait_hours = 6',f'storage_wait_hours = {hours}'))
            self.assertTrue(options.storage_wait_emails)
            self.assertEqual(options.storage_wait_hours,hours)
        for value in ('0','-1','721','true','1.5','"6"'):
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.config(configured.replace('storage_wait_hours = 6','storage_wait_hours = '+value))

    def test_untrusted_or_accidentally_incompatible_configuration_is_rejected(self):
        replacements = [('https://multirun.example.org', 'http://multirun.example.org'),
            ('https://multirun.example.org', 'https://user:secret@multirun.example.org'),
            ('https://multirun.example.org', 'https://multirun.example.org/path'),
            ('https://multirun.example.org', 'https://multirun.example.org:443'),
            ('port = 5002', 'port = true'), ('cpu_millis = 3000', 'cpu_millis = 1000'),
            ('per_user_active = 1', 'per_user_active = 111'),
            ('private_root = "/srv/simpaths-online/private"', 'private_root = "/tmp/private"'),
            ('state = "/srv/simpaths-online/private/multirun"', 'state = "/srv/elsewhere"'),
            ('retention_cleanup = false', 'retention_cleanup = true'),
            ('max_configurations = 100', 'max_configurations = 1026'),
            ('max_repetitions = 12', 'max_repetitions = 1001'),
            ('runtime_budget_multiplier = 3', 'runtime_budget_multiplier = 4'),
            ('max_repetitions = 12', 'max_repetitions = 1000\nunknown_limit = 1'),
            ('preview = false', 'preview = true'),
            ('prepared = []', 'prepared = ["/tmp/inputs"]'),
            ('prepared = []', 'prepared = [{id="bad"}]'),
            ('cache_gib = 10', 'cache_gib = 0'),
            ('quota_socket = "/run/jasmine-workspace-quotas/broker.sock"', 'quota_socket = "relative/socket"'),
            ('quota_socket = "/run/jasmine-workspace-quotas/broker.sock"', 'quota_socket = "/run/'+('a'*101)+'"'),
            ('guard = "/usr/local/libexec/jasmine-workspace-guard"', 'guard = "../guard"')]
        for old, new in replacements:
            with self.subTest(new=new), self.assertRaises(ValueError):
                self.config(self.text.replace(old, new))
        with self.assertRaises(ValueError):
            self.config(self.text+'\n[unknown]\nvalue = 1\n')
        with self.assertRaises(ValueError):
            self.config(self.text.replace('max_repetitions = 12', 'max_repetitions = 1000')
                .replace('runtime_per_repetition_minutes = 60', 'runtime_per_repetition_minutes = 1440'))

    def test_interactive_headroom_keeps_a_batch_workload_possible(self):
        configured = self.config(self.text.replace('cpu_millis = 3000', 'cpu_millis = 6000\nhold_cpu_millis = 2000')
            .replace('memory_mib = 6144', 'memory_mib = 16384\nhold_memory_mib = 8192')
            .replace('storage_mib = 13312', 'storage_mib = 32768\nhold_storage_mib = 10240'))
        self.assertEqual(configured.holdback, dict(cpu_millis=2000, memory_mib=8192, storage_mib=10240))
        with self.assertRaises(ValueError):
            self.config(self.text.replace('cpu_millis = 3000', 'cpu_millis = 3000\nhold_cpu_millis = 2000'))

    def test_credential_permissions_links_and_bounded_contents(self):
        file = self.root/'credential'
        file.write_text('secret value\n'); file.chmod(0o600)
        self.assertEqual(private_text(file), 'secret value')
        linked = self.root/'link'; linked.symlink_to(file)
        with self.assertRaises(ValueError): private_text(linked)
        file.chmod(0o644)
        with self.assertRaises(ValueError): private_text(file)
        file.chmod(0o600)
        for value in ('', 'one\ntwo', 'x'*8193):
            file.write_text(value)
            with self.assertRaises(ValueError): private_text(file)
        file.write_text('secret')
        os.link(file, self.root/'hardlink')
        with self.assertRaises(ValueError): private_text(file)

    def test_remote_database_needs_verified_tls_and_never_prints_credentials(self):
        old = list(sys.path); self.addCleanup(lambda: setattr(sys, 'path', old))
        sys.path.insert(0, str(frontend_path()))
        from .vm_web import database_dsn
        options = self.config()
        options.dsn_file = self.root/'dsn'
        options.dsn_file.touch(mode=0o600)
        for value in ('dbname=sample user=sample host=127.0.0.1 password=PRIVATE_SECRET',
                      'dbname=sample user=sample host=database.example.org sslmode=verify-full'):
            options.dsn_file.write_text(value)
            self.assertEqual(database_dsn(options), value)
        for value in ('dbname=sample user=sample host=database.example.org password=PRIVATE_SECRET',
                      'dbname=sample user=sample hostaddr=192.0.2.1 password=PRIVATE_SECRET',
                      'invalid password=PRIVATE_SECRET'):
            options.dsn_file.write_text(value)
            with self.assertRaises(ValueError) as error: database_dsn(options)
            self.assertNotIn('PRIVATE_SECRET', str(error.exception))

    def test_smtp_checks_and_verification_mail_use_online_brand_without_console_codes(self):
        old = list(sys.path); self.addCleanup(lambda: setattr(sys, 'path', old))
        sys.path.insert(0, str(frontend_path()))
        from .vm_web import check_smtp, verification_mail
        env = dict(SMTP_HOST='smtp.example.org', SMTP_FROM_EMAIL='team@example.org')
        check_smtp(env)
        for changes in (dict(SMTP_HOST=''), dict(SMTP_USE_TLS='false'), dict(SMTP_PORT='0'),
                        dict(SMTP_LOGIN_EMAIL='only-login')):
            with self.subTest(changes=changes), self.assertRaises(ValueError): check_smtp({**env, **changes})
        import asyncio
        with patch.dict(os.environ, env), patch('jasmine_web.contact.deliver_email') as send:
            asyncio.run(verification_mail('user@example.org', '123456'))
            message = send.call_args.args[0]
            self.assertIn('SimPaths Online', message['Subject'])
            self.assertEqual(message['To'], 'user@example.org')
            self.assertIn('123456', message.get_content())

    def test_private_paths_are_checked_anonymously_and_while_signed_in(self):
        calls = []
        def get(path, **kwargs):
            calls.append((path, kwargs['cookie']))
            if path == '/api/session':
                return 200, {'Cache-Control': 'no-store'}, b'{"signed_in":true}'
            return 404, {}, b'Not found'
        checks = privacy_checks(get, 'test.txt', b'PRIVATE', cookie='owner', other_cookie='other')
        self.assertGreater(len(checks), 30)
        self.assertIn(('/execution/test.txt', 'owner'), calls)
        for status, body in ((200, b'PRIVATE'), (200, b'<html>directory listing</html>'), (302, b'')):
            def leak(path, **kwargs): return status, {}, body
            with self.assertRaises(ValueError): privacy_checks(leak, 'test.txt', b'PRIVATE')

    def test_provider_ranges_and_cross_owner_aggregate_denials_are_required(self):
        old = list(sys.path); self.addCleanup(lambda: setattr(sys, 'path', old))
        sys.path.insert(0, str(frontend_path()))
        row = dict(year=2019, scenario='baseline', module='Health', variable='MCS',
            variable_value='Mean', stratifier='Overall', stratifier_value='Overall', metric_type='mean',
            n_runs=3, total_sample=36, min_sample=12, mean_sample=12, mean_value=20,
            sd_value=10, lower_ci=8.7, upper_ci=31.3)
        aggregate = dict(format='simpaths.visualiser.v1', backend={}, experiment='experiment',
            configurations=[dict(id='baseline', name='Fictional baseline', role='Baseline',
                dataset='fictional', model='a'*64, runs=[dict(folder='Baseline/run_1', seed='606')])],
            data=dict(rows=[row], comparison_available=False, notice='Test'))
        calls = []
        def get(path, cookie='', headers=None, **kwargs):
            calls.append((path, cookie, headers))
            value = None
            if path == '/api/visualiser/key/catalogue' and cookie == 'owner':return (404,{},b'Legacy fixture')
            if path == '/api/session': value = dict(signed_in=True)
            if path == '/api/results/experiment' and cookie == 'owner':
                value = dict(configurations=[dict(id='restricted', state='succeeded', output_state='retained',
                    downloadable=False, visualisable=True)])
            if path == '/api/visualiser/key/data' and cookie == 'owner': value = aggregate
            return (200, {'Cache-Control': 'no-store'}, json.dumps(value).encode()) if value else (403, {}, b'Denied')
        privacy_checks(get, 'test.txt', b'PRIVATE', cookie='owner', other_cookie='other',
            experiment='experiment', restricted_job='restricted', visualiser_key='key')
        self.assertIn(('/downloads/restricted', 'owner', {'Range':'bytes=0-63'}), calls)
        self.assertIn(('/api/visualiser/key/data', 'other', None), calls)
        aggregate['data']['rows'][0]['id_Person'] = 'private'
        with self.assertRaises(ValueError):
            privacy_checks(get, 'test.txt', b'PRIVATE', cookie='owner', visualiser_key='key')

    def test_capacity_summary_keeps_transient_peak_after_working_files_are_released(self):
        first = dict(attempts=[dict(attempt='one', retained_workspace_bytes=100, elapsed_seconds=None)],
            private_storage=dict(free_bytes=200), download_cache_bytes=10,
            visualiser_cache_bytes=0, docker_stats_unavailable=False)
        last = deepcopy(first)
        last['attempts'][0].update(retained_workspace_bytes=2, elapsed_seconds=60)
        last['private_storage']['free_bytes'] = 300
        result = summary([first, last])
        self.assertEqual(result['attempts'][0]['peak_workspace_bytes'], 100)
        self.assertEqual(result['attempts'][0]['retained_workspace_bytes'], 2)
        self.assertEqual(result['attempts'][0]['elapsed_seconds'], 60)
        self.assertEqual(result['minimum_free_bytes'], 200)


if __name__ == '__main__':
    unittest.main()
