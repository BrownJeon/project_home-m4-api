#!/usr/bin/env python3
"""Task-012 only: isolated collection recovery; live HTTP is explicitly read-only."""
import datetime as dt
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import socket
import stat
import subprocess
import sys
import time
from urllib.parse import quote

HOME = Path('/Users/brownjeon')
BASE = HOME / 'services/home-m4-api'
WORK = BASE / 'restore-task-012-20261118'
ROOT = HOME / 'services/qdrant-native'
LIB = BASE / 'migration-task-010/verify-qdrant-snapshot-91215b1e.py'
LIB_SHA = '91215b1eb9d04635060af581cb9f061823734f9feee68dc82d1db4ca7dea8939'
BINARY = ROOT / 'bin/qdrant-1.12.4'
BIN_SHA = '9c35aa93e2bc44260e991e1b220cd59e3eed82e7ac12133ae33dabfdd6a8f9b9'
RECEIPT = BASE / 'backup-task-011/execution-receipt.json'
ENV = {'HOME': str(HOME), 'PATH': '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'}


def require(value):
    if not value:
        raise RuntimeError('verification refused')


def ident(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def open_dir(path):
    require(path.is_absolute() and '..' not in path.parts)
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in path.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def open_source(path):
    parent = open_dir(path.parent)
    try:
        before = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        require(stat.S_ISREG(before.st_mode) and before.st_uid == 501)
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        require(ident(os.fstat(fd)) == ident(before))
        return parent, fd, before
    except BaseException:
        if 'fd' in locals():
            os.close(fd)
        os.close(parent)
        raise


def read_file(path, deadline, limit=None, target=None):
    parent, fd, before = open_source(path)
    hashed, data, copied = hashlib.sha256(), bytearray(), None
    seen = 0
    try:
        if target is not None:
            copied = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            os.fchmod(copied, 0o600)
        while True:
            require(time.monotonic() < deadline)
            block = os.read(fd, 1024 * 1024)
            if not block:
                break
            require(seen + len(block) <= before.st_size)
            if limit is not None:
                require(seen + len(block) <= limit)
            seen += len(block)
            hashed.update(block)
            if limit is not None:
                require(len(data) + len(block) <= limit)
                data.extend(block)
            if copied is not None:
                offset = 0
                while offset < len(block):
                    offset += os.write(copied, block[offset:])
        require(seen == before.st_size)
        require(ident(os.fstat(fd)) == ident(before))
        require(ident(os.stat(path.name, dir_fd=parent, follow_symlinks=False)) == ident(before))
        if copied is not None:
            os.fsync(copied)
            os.fchmod(copied, 0o400)
        return bytes(data), hashed.hexdigest(), ident(before)
    finally:
        os.close(fd)
        os.close(parent)
        if copied is not None:
            os.close(copied)


class Difference(Exception):
    """A live/snapshot difference; concurrent-write causation is unproven."""


class Check:
    def __init__(self):
        self.end = time.monotonic() + 1800
        content, hashed, _ = read_file(LIB, self.end, limit=128 * 1024)
        require(hashed == LIB_SHA)
        spec = importlib.util.spec_from_loader('task012_readonly_comparison', loader=None)
        self.v = importlib.util.module_from_spec(spec)
        exec(compile(content, str(LIB), 'exec'), self.v.__dict__)
        self.v.TEST_DEADLINE, self.v.TOTAL_BYTES = self.end, 0
        self.v.api = self.api
        original_run = self.v.run
        def readonly_run(args, **kwargs):
            allowed = (args[0] == '/usr/sbin/lsof' or args == ['/usr/bin/crontab', '-l'] or
                (len(args) == 3 and args[:2] == ['/bin/launchctl', 'print'] and args[2] in {
                    'system/com.miraclepenguin.' + service for service in ('ollama', 'redis', 'qdrant')}))
            require(allowed and time.monotonic() < self.end)
            kwargs['timeout'] = min(30, self.end - time.monotonic(), kwargs.get('timeout', 30))
            return original_run(args, **kwargs)
        self.v.run = readonly_run
        self.names, self.inputs, self.sources = set(), {}, {}
        self.process, self.log, self.events = None, None, None
        self.created = False
        self.result = {'status': 'failed', 'phase': 'preflight', 'collections': []}

    def stage(self, phase, **values):
        self.result['phase'] = phase
        if self.events is not None:
            self.events.write(self.v.canonical({'phase': phase, **values}) + b'\n')
            self.events.flush()
        print(json.dumps({'phase': phase, **values}), flush=True)

    def http(self, port, method, path, body=None, deadline=None):
        end = min(self.end, deadline or self.end)
        require(time.monotonic() < end)
        encoded = b'' if body is None else self.v.canonical(body)
        require(len(encoded) <= 1024 * 1024)
        connection = http.client.HTTPConnection('127.0.0.1', port,
                                                timeout=min(60, end - time.monotonic()))
        try:
            connection.request(method, path, body=encoded,
                headers={'Content-Type': 'application/json', 'Connection': 'close'})
            transport = connection.sock
            response = connection.getresponse()
            data = bytearray()
            while True:
                require(time.monotonic() < end)
                transport.settimeout(min(60, end - time.monotonic()))
                block = response.read1(min(65536, self.v.MAX_RESPONSE + 1 - len(data)))
                if not block:
                    break
                data.extend(block)
                require(len(data) <= self.v.MAX_RESPONSE)
                if response.isclosed():
                    break
            require(response.status == 200 and response.length in (None, 0))
            self.v.TOTAL_BYTES += len(data)
            require(self.v.TOTAL_BYTES <= self.v.MAX_TOTAL_BYTES)
            return json.loads(data)
        finally:
            connection.close()

    def api(self, kind, unused, method, path, body=None, deadline=None):
        require(kind in ('reference', 'native'))
        allowed = {('GET', '/collections'), ('GET', '/aliases')}
        for name in self.names:
            prefix = '/collections/' + quote(name, safe='')
            allowed.update({('GET', prefix), ('GET', prefix + '/snapshots')})
            allowed.update(('POST', prefix + '/points/' + route) for route in ('count', 'scroll', 'search'))
        if kind == 'native':
            for name, copied in self.inputs.items():
                route = '/collections/' + quote(name, safe='') + '/snapshots/recover?wait=true'
                if (method, path) == ('PUT', route):
                    require(body == {'location': copied.as_uri(), 'priority': 'snapshot'})
                    require(self.process is not None and self.process.poll() is None)
                    self.v.verify_native_listeners(self.process)
                    allowed.add(('PUT', route))
        require((method, path) in allowed)
        value = self.http(6333 if kind == 'reference' else 16333, method, path, body, deadline)
        require(value.get('status') == 'ok')
        return value['result']

    def guards(self):
        out = {}
        for service in ('ollama', 'redis', 'qdrant'):
            response = self.v.run(['/bin/launchctl', 'print', 'system/com.miraclepenguin.' + service])
            require(response.returncode == 0)
            text = response.stdout.decode()
            require(re.search(r'\bstate = running\b', text))
            out[service] = [int(re.search(r'\n\s*' + key + r' = (\d+)\b', text).group(1))
                            for key in ('pid', 'runs')]
        cron = self.v.run(['/usr/bin/crontab', '-l'])
        require(cron.returncode == 0)
        out['cron_sha256'] = hashlib.sha256(cron.stdout).hexdigest()
        out['backup_script_sha256'] = read_file(ROOT / 'backup_qdrant.sh', self.end, limit=128 * 1024)[1]
        deep = self.http(8000, 'GET', '/health/deep')
        require(all(deep.get(key) is True for key in ('ollama', 'redis', 'qdrant')))
        out['deep_ok'] = True
        return out

    def execute(self):
        require(not os.path.lexists(WORK))
        self.v.ports_free()
        require(read_file(BINARY, self.end)[1] == BIN_SHA)
        before = self.guards()
        self.result['guards_before'] = before
        names = self.api('reference', None, 'GET', '/collections')['collections']
        self.names = {row['name'] for row in names}
        require(len(self.names) == len(names) == 13)
        require(all(isinstance(n, str) and re.fullmatch('[A-Za-z0-9_.-]+', n)
                    and n not in ('.', '..') for n in self.names))
        aliases = self.api('reference', None, 'GET', '/aliases')['aliases']
        require(not aliases)
        receipt = json.loads(read_file(RECEIPT, self.end, limit=1024 * 1024)[0])
        start, finish = [dt.datetime.fromisoformat(receipt[key]) for key in ('target_kst', 'completed_kst')]
        require(start.tzinfo is not None and finish.tzinfo is not None and finish >= start)
        expected_total, total, initial_counts = 1663616512, 0, {}
        for name in sorted(self.names):
            prefix = '/collections/' + quote(name, safe='')
            initial_counts[name] = self.api('reference', None, 'POST', prefix + '/points/count', {'exact': True})['count']
            require(0 < initial_counts[name] <= 5000)
            selected = []
            for snapshot in self.api('reference', None, 'GET', prefix + '/snapshots'):
                filename = snapshot['name']
                require(re.fullmatch(r'[A-Za-z0-9_.-]+\.snapshot', filename) and '..' not in filename)
                path = ROOT / 'snapshots' / name / filename
                parent, fd, info = open_source(path)
                os.close(fd); os.close(parent)
                if start.timestamp() - 2 <= info.st_mtime <= finish.timestamp() + 2:
                    require(info.st_size == snapshot['size'])
                    selected.append((path, ident(info)))
            require(len(selected) == 1)
            self.sources[name] = selected[0]
            total += selected[0][1][2]
        require(total == expected_total)
        WORK.mkdir(mode=0o700)
        os.chmod(WORK, 0o700)
        self.created = True
        for folder in ('data', 'snapshots', 'config', 'logs', 'input'):
            (WORK / folder).mkdir(mode=0o700)
        self.events = self.v.private_log(WORK / 'stages.jsonl')
        self.v.private_write(WORK / 'baseline.json', self.v.canonical({'guards': before,
            'counts': initial_counts, 'receipt': receipt, 'total_snapshot_bytes': total}))
        source_rows = {}
        self.result['source_rows'] = source_rows
        for index, (name, (path, metadata)) in enumerate(sorted(self.sources.items())):
            copied = WORK / 'input' / ('%02d.snapshot' % index)
            _, hashed, actual = read_file(path, self.end, target=copied)
            source_rows[name] = {'path': str(path), 'sha256': hashed, 'identity': actual,
                                 'copied_path': str(copied)}
            require(actual == metadata and read_file(copied, self.end)[1] == hashed)
            self.inputs[name] = copied
            self.stage('input-copied', collection_hashed_id=hashlib.sha256(name.encode()).hexdigest())
        config = ('telemetry_disabled: true\nstorage:\n  storage_path: ' + str(WORK / 'data')
                  + '\n  snapshots_path: ' + str(WORK / 'snapshots')
                  + '\nservice:\n  host: 127.0.0.1\n  http_port: 16333\n  grpc_port: 16334\n'
                  + 'cluster:\n  enabled: false\n')
        self.v.private_write(WORK / 'config/isolated.yaml', config.encode())
        self.log = self.v.private_log(WORK / 'logs/native.log')
        def child_limits():
            self.v.native_child_limits()
            os.nice(10)
        self.v.ports_free()
        self.process = subprocess.Popen([str(BINARY), '--config-path', str(WORK / 'config/isolated.yaml'),
            '--disable-telemetry'], cwd=WORK, env=ENV, stdin=subprocess.DEVNULL,
            stdout=self.log, stderr=self.log, preexec_fn=child_limits)
        self.v.private_write(WORK / 'native-pid.json', self.v.canonical({'pid': self.process.pid}))
        self.v.ready('native', None, self.process)
        self.v.verify_native_listeners(self.process)
        for name, copied in sorted(self.inputs.items()):
            self.stage('recover', collection_hashed_id=hashlib.sha256(name.encode()).hexdigest())
            self.api('native', None, 'PUT', '/collections/' + quote(name, safe='')
                     + '/snapshots/recover?wait=true', {'location': copied.as_uri(), 'priority': 'snapshot'})
        restored_names = {row['name'] for row in self.api('native', None, 'GET', '/collections')['collections']}
        require(restored_names == self.names)
        require(self.api('native', None, 'GET', '/aliases')['aliases'] == aliases)
        self.v.private_write(WORK / 'sources.json', self.v.canonical(source_rows))
        private_rows, queries, expected_queries = {}, 0, 0
        for name in sorted(self.names):
            hashed = hashlib.sha256(name.encode()).hexdigest()
            self.stage('compare', collection_hashed_id=hashed)
            left, count, logical, samples = self.v.inventory('reference', None, name)
            right, restored, other, _ = self.v.inventory('native', None, name)
            private_rows[name] = {'live_schema': left, 'restored_schema': right, 'live_count': count,
                                  'restored_count': restored, 'live_digest': logical, 'restored_digest': other}
            if left != right or count != restored or logical != other:
                self.v.private_write(WORK / 'difference.json', self.v.canonical(private_rows))
                raise Difference()
            require(len(samples) == min(count, 3))
            params = left['config']['params']
            dense = params.get('vectors') or {}
            sparse = params.get('sparse_vectors') or {}
            fields = ({''} if 'size' in dense else set(dense)) | set(sparse)
            for sample in samples:
                if isinstance(sample, list):
                    require('size' in dense and not sparse and len(sample) > 0)
                else:
                    require(isinstance(sample, dict) and set(sample) == fields and bool(fields))
            expected = len(samples) * len(fields)
            vectors = self.v.vector_queries(samples)
            require(len(vectors) == expected and (count == 0 or expected > 0))
            ties = self.v.search_compare(None, name, vectors)
            queries += len(vectors)
            expected_queries += expected
            self.result['collections'].append({'collection_hashed_id': hashed, 'count': count,
                'digest_match': True, 'search_match': True if count else None,
                'query_count': len(vectors), 'tie_count': ties})
        self.v.private_write(WORK / 'comparison.json', self.v.canonical(private_rows))
        require(queries == expected_queries)
        self.result.update(query_count=queries, expected_query_count=expected_queries,
                           point_count=sum(r['count'] for r in self.result['collections']))
        self.result['status'] = 'passed'

    def finish(self):
        forced, cleanup = False, True
        if self.process is not None:
            try:
                if self.process.poll() is None:
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=30)
                    except subprocess.TimeoutExpired:
                        forced = True
                        if self.process.poll() is None:
                            self.process.kill()
                        self.process.wait(timeout=10)
                cleanup = self.process.poll() == 0
                self.result['native_exit_code'] = self.process.poll()
            except Exception:
                cleanup = False
        for stream in (self.log, self.events):
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    cleanup = False
        # Cleanup/observations get their own bounded budget after any test timeout.
        self.end = time.monotonic() + 180
        self.v.TEST_DEADLINE = self.end
        observations = {'sources': {}, 'guards': None}
        try:
            self.v.ports_free()
        except Exception:
            cleanup = False
        for name, (path, selected_identity) in self.sources.items():
            try:
                _, hashed, metadata = read_file(path, self.end)
                row = self.result.get('source_rows', {}).get(name)
                unchanged = (metadata == selected_identity
                             and (row is None or hashed == row['sha256']))
                observations['sources'][name] = {'sha256': hashed, 'identity': metadata,
                                                  'identity_unchanged': metadata == selected_identity,
                                                  'precopy_sha_available': row is not None,
                                                  'sha_match': hashed == row['sha256'] if row else None,
                                                  'unchanged': unchanged}
                require(unchanged)
            except Exception as error:
                cleanup = False
                observations['sources'][name] = {'errorclass': type(error).__name__}
        try:
            if 'guards_before' in self.result:
                observations['guards'] = self.guards()
                require(observations['guards'] == self.result['guards_before'])
        except Exception:
            cleanup = False
        self.result['post_observations'] = observations
        self.result.update(cleanup_ok=cleanup, forced_termination=forced,
                           normal_termination=(self.process.poll() == 0 and not forced)
                           if self.process is not None else None)
        if not cleanup or forced:
            self.result['status'] = 'failed'
        if self.created:
            self.v.private_write(WORK / 'result.json', self.v.canonical(self.result))
        print(json.dumps({k: v for k, v in self.result.items()
                          if k not in ('source_rows', 'guards_before', 'post_observations')}), flush=True)


def main():
    if sys.argv[1:] != ['--execute']:
        print('Usage: verify-qdrant-collection-backups.py --execute (M4 only); no operations performed')
        return 0 if sys.argv[1:] in ([], ['--help']) else 2
    check = None
    try:
        require(sys.platform == 'darwin' and os.getuid() == os.geteuid() == 501)
        require(socket.gethostname().split('.')[0] == 'm4-api-server')
        check = Check()
        check.execute()
    except (Exception, KeyboardInterrupt) as error:
        if check is None:
            print(json.dumps({'status': 'failed', 'errorclass': type(error).__name__}))
        else:
            check.result.update(status='comparison-difference-timing-unproven' if isinstance(error, Difference)
                                else 'failed', errorclass=type(error).__name__)
    finally:
        if check is not None:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            try:
                check.finish()
            except Exception as error:
                check.result['status'] = 'failed'
                print(json.dumps({'status': 'failed', 'phase': 'result-save-failed',
                                  'errorclass': type(error).__name__}))
    return 0 if check is not None and check.result['status'] == 'passed' else 1


if __name__ == '__main__':
    def interrupted(signum, frame):
        raise InterruptedError('interrupted')
    signal.signal(signal.SIGTERM, interrupted)
    sys.exit(main())
