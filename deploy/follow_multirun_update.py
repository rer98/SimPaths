"""(C) Copyright 2026, by Ross Richardson

Operator launcher for qualified MultiRun drain releases. Freeze this file as
follow.py before packaging. It runs under the SSH operator account and uses
the installed coordinator to pause starts, drain and verify the replacement.
@author ross richardson
"""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from uuid import UUID

ROOT = '/opt/simpaths-online'
PYTHON = ROOT + '/venv/bin/python'
IMPORTS = "import sys;sys.path[:0]=['/opt/simpaths-online/SimPaths','/opt/simpaths-online/JAS-mine-web'];"
CLI = [PYTHON, '-I', '-B', '-c', IMPORTS +
       'from deploy.multirun.application_update import main;raise SystemExit(main())',
       '--config', '/etc/simpaths-online/multirun.toml']

# The operator receives only counts, the candidate's state and a backup decision.
# A reconnect must still be able to read a receipt during a later backup.
LOOKUP = IMPORTS + """
import json
from pathlib import Path
from datetime import datetime
from deploy.multirun.application_update import configured_queue
from jasmine_web.batch.update_admission import status
_,queue=configured_queue(Path('/etc/simpaths-online/multirun.toml'))
with queue._connection() as c:
    c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
    row=c.execute('''SELECT id::text AS reference,state,reason,started_at,finished_at,verification
        FROM deployment_updates WHERE pool_id=%s AND candidate=%s
        ORDER BY requested_at DESC,id DESC LIMIT 1''',(queue.pool_id,sys.argv[1])).fetchone()
    state=status(queue,connection=c,private=False)
result=dict(row=row, paused=state['admissions_paused'], active=bool(state['current']),
            waiting={k:v for k,v in state['waiting'].items() if v})
if not row and sys.argv[2]=='start':
    from deploy.multirun import backup_schedule as schedule
    cfg=schedule.load_config(Path('/etc/simpaths-online/backup.toml'))
    backup=schedule.load_status(schedule.existing_directory(cfg['backup']['directory']))
    incident=backup['incident']
    latest=backup['last_success']
    if (not latest or latest['config']!=cfg['_digest'] or
            (incident and not incident.get('resolved_at'))):
        raise SystemExit('Review the backup configuration, last success and incidents before deployment.')
    start=datetime.fromisoformat(latest.get('capture_started_at') or latest['finished_at'])
    result['due']=start.timestamp()+3600*cfg['backup']['interval_hours']
    result['pending']=bool(backup['current'])
print(json.dumps(result,default=str))
"""


def snapshot(candidate, mode):
    command = ['sudo', '-u', 'simpaths-online', '--', 'timeout', '90',
               PYTHON, '-I', '-B', '-c', LOOKUP, candidate, mode]
    # During replacement the installed modules may briefly be unavailable.
    # Retry only the read, never a start whose acknowledgement may have been lost.
    for attempt in range(3):
        try:
            return json.loads(subprocess.check_output(command, text=True))
        except subprocess.CalledProcessError:
            if mode != 'existing' or attempt == 2:
                raise
            time.sleep(5)


def backup_clear(state):
    if state['paused'] or state['active']:
        raise SystemExit('Another update or pause owns admissions. Review its status.')
    if state['pending'] or state['due'] <= time.time() + 120:
        return False
    for unit in ('simpaths-executor.service', 'simpaths-multirun.service', 'simpaths-backup.timer'):
        subprocess.run(['systemctl', 'is-active', '--quiet', unit], check=True, timeout=10)
    active = subprocess.check_output(['systemctl', 'show', 'simpaths-backup.service',
                                      '--property=ActiveState', '--value'], text=True, timeout=10)
    return active.strip() == 'inactive' and state['due'] > time.time() + 120


def request(candidate, upload, deployed):
    """Only backup and service readiness gate a new drain. The pool can be busy."""
    staged = False
    deadline = time.monotonic() + 21600
    while time.monotonic() < deadline:
        state = snapshot(candidate, 'start')
        if state['row']:
            return
        if not backup_clear(state):
            print('Waiting for backup clearance. Admissions unchanged.', flush=True)
            time.sleep(60)
            continue
        if staged:
            # Retain the launch gap between the five-minute backup timer checks.
            # Recheck after every wait, including when staging took a long time.
            phase = time.time() % 300
            if not 95 <= phase < 210:
                delay = 1 + (95 - phase) % 300
                print('Waiting', round(delay), 'seconds between backup checks. Admissions unchanged.', flush=True)
                time.sleep(delay)
                continue
            print('Requesting graceful drain. Current reservations', state['waiting'], flush=True)
            action = ['start', '--package', deployed]
        else:
            action = ['stage', '--source', str(upload / 'package')]
        result = subprocess.run(['sudo', '--', *CLI, *action, '--candidate', candidate],
                                capture_output=True, text=True)
        if result.returncode:
            if snapshot(candidate, 'existing')['row']:
                return
            if not staged and result.stderr.strip() == (
                    'Application-update operation failed: BlockingIOError. '
                    'Inspect private update status and its journal before retrying.'):
                print('Waiting for the staging lock. Admissions unchanged.', flush=True)
                time.sleep(30)
                continue
            raise SystemExit(result.stderr.strip() or 'Review application update status.')
        print(result.stdout.strip(), flush=True)
        if staged:
            return
        info = json.loads(result.stdout)
        if info['candidate'] != candidate or info['mode'] != 'drain' or info['package'] != deployed:
            raise SystemExit('Expected the qualified drain package. No start requested.')
        staged = True
    raise SystemExit('No clear deployment window. Check status before retrying.')


def lock_error(journal, unit):
    """Only recognise the coordinator's own error in its latest launch."""
    messages = journal.splitlines()
    marker = 'Starting ' + unit + ' '
    latest = next((i for i in reversed(range(len(messages))) if messages[i].startswith(marker)), None)
    if latest is None:
        return None
    errors = [line for line in messages[latest+1:] if line.startswith('Application-update operation failed:')]
    for kind in ('BlockingIOError', 'LockNotAvailable'):
        if errors == [f'Application-update operation failed: {kind}. Inspect private update status and its journal before retrying.']:
            return kind
    return None


def resume_unstarted(candidate, reference, unit, deployed):
    """Resume the recorded drain with the installed coordinator's exact-reference entry point."""
    state = json.loads(subprocess.check_output(['sudo', '--', *CLI, 'status'], text=True))
    current = state['current']
    if not (state['admissions_paused'] and current and current['reference'] == reference
            and current['candidate'] == candidate and current['mode'] == 'drain'
            and current['state'] in ('pending', 'draining') and current['started_at'] is None):
        raise SystemExit('The pending update changed. Check its current record before continuing.')
    subprocess.run(['sudo', '--', 'test', '!', '-e', deployed + '/install-progress.json'], check=True)
    plan = subprocess.check_output(['sudo', '--', 'cat', deployed + '/plan.json'])
    if sha256(plan).hexdigest() != candidate:
        raise SystemExit('The staged plan differs from the qualified release.')
    # The installed coordinator repeats these checks under its lock.
    for name, hashes in json.loads(plan)['targets'].items():
        target = ROOT + '/' + name
        if subprocess.check_output(['sudo', '--', 'sha256sum', target], text=True).split()[0] != hashes['before']:
            raise SystemExit('The installed file differs from the previous release: ' + name)
    subprocess.run(['sudo', '--', 'systemd-run', '--quiet', '--collect', '--unit=' + unit,
                    '--property=Type=exec', '--property=RuntimeMaxSec=88200',
                    '--property=StandardOutput=journal', '--property=StandardError=journal',
                    *CLI, 'run', '--package', deployed, '--candidate', candidate, '--reference', reference,
                    '--wait-seconds', '86400', '--poll-seconds', '5'], check=True)


def follow(candidate, upload, deployed):
    last = None
    retries = 0
    reference = None
    deadline = time.monotonic() + 88200
    while time.monotonic() < deadline:
        state = snapshot(candidate, 'existing')
        row = state['row']
        if not row:
            print('No recorded update for this candidate.', flush=True)
            raise SystemExit(24)
        if reference is None:
            reference = str(UUID(row['reference']))
        if reference != row['reference']:
            raise SystemExit('Update reference changed. Review its status.')
        if row['state'] == 'complete':
            if (not re.fullmatch('[0-9a-f]{64}', row.get('verification') or '') or
                    not row['finished_at'] or datetime.fromisoformat(row['finished_at']).tzinfo is None):
                raise SystemExit('Missing coordinator verification. Review the update.')
            receipt = {k: row[k] for k in ('state', 'reference', 'verification', 'finished_at')}
            receipt['candidate'] = candidate
            with (upload / 'verified.json').open('x') as stream:
                json.dump(receipt, stream)
            print('PASSED: MultiRun update verified at', row['finished_at'], flush=True)
            return
        unit = 'simpaths-application-update-' + reference + '.service'
        if row['state'] == 'failed' and row['reason'] in ('install_failed', 'verification_failed'):
            if not subprocess.run(['systemctl', 'is-active', '--quiet', unit], timeout=10).returncode:
                print('Checking for automatic rollback.', flush=True)
                time.sleep(10)
                continue
        if row['state'] not in ('pending', 'draining', 'installing') or not state['paused']:
            raise SystemExit('Review update ' + reference + ' in state ' + row['state'])
        progress = (row['state'], state['waiting'])
        if progress != last:
            print('Update', reference, row['state'], 'admissions paused, reservations', state['waiting'], flush=True)
            last = progress
        service = subprocess.run(['systemctl', 'show', '--property=ActiveState', '--value', unit],
                                 capture_output=True, text=True, timeout=15)
        if service.stdout.strip() in ('inactive', 'failed'):
            # The unit may have completed between the database and systemd reads.
            current = snapshot(candidate, 'existing')['row']
            if current != row:
                continue
            journal = subprocess.check_output(['sudo', '--', 'journalctl', '--no-pager', '--output=cat',
                                               '--unit=' + unit, '--lines=40'], text=True)
            if (retries >= 3 or row['state'] == 'installing' or row['started_at'] is not None
                    or not lock_error(journal, unit)):
                raise SystemExit('Coordinator stopped. Inspect ' + unit + ' before continuing.')
            retries += 1
            print('Resuming the same unstarted drain after lock contention.', flush=True)
            resume_unstarted(candidate, reference, unit, deployed)
        time.sleep(30)
    raise SystemExit('Review the pending update. The admission pause has not been cancelled.')


def main(args):
    if len(args) == 2 and args[0] == 'prepare':
        # Only prepare new packages. Never replace a previously qualified launcher.
        target = Path(args[1]) / 'follow.py'
        source = Path(__file__).read_bytes()
        with target.open('xb') as out:
            out.write(source)
        print('Include', target, 'in the qualification checks. SHA-256', sha256(source).hexdigest())
        return
    if len(args) < 3 or args[0] not in ('start', 'existing') or args[3:] not in ([], CLI):
        raise SystemExit('Use prepare RELEASE_DIRECTORY or start|existing CANDIDATE UPLOAD_DIRECTORY')
    mode, candidate, directory = args[:3]
    upload = Path(directory)
    if not re.fullmatch('[0-9a-f]{64}', candidate) or not upload.is_absolute():
        raise SystemExit('Require a reviewed candidate and an absolute upload directory.')
    deployed = ROOT + '/application-updates/' + candidate
    subprocess.run(['sudo', '-v'], check=True)
    if mode == 'start':
        request(candidate, upload, deployed)
    follow(candidate, upload, deployed)


if __name__ == '__main__':
    main(sys.argv[1:])
