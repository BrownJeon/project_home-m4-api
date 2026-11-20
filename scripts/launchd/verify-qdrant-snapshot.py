#!/usr/bin/env python3
"""Task-010 isolated snapshot verification. No production service operations."""
import hashlib
import http.client
import io
import json
import math
import os
from pathlib import Path
import resource
import selectors
import signal
import socket
import stat
import subprocess
import sys
import time
import uuid
from urllib.parse import quote

HOME = Path('/Users/brownjeon')
NATIVE = HOME / 'services/qdrant-native'
BINARY = NATIVE / 'bin/qdrant-1.12.4'
BINARY_SHA = '9c35aa93e2bc44260e991e1b220cd59e3eed82e7ac12133ae33dabfdd6a8f9b9'
BACKUP = HOME / 'services/home-m4-api/migration-task-010/qdrant-online-backup-20261118'
SNAPSHOT = BACKUP / 'full-snapshot-2026-11-17-19-46-54.snapshot'
SNAPSHOT_SHA = '8bc0795b9bb6160a0b3fca9892770a220af53b28f38716936f2b4ccce3d201ba'
IMAGE = 'sha256:241edb9d7778327516ef218f8c74e1bd61b5ea42cd4f193cb8d0896199705636'
WORK = BACKUP / 'isolated-verification-20261118'
NAME = 'task010-qdrant-reference-20261118'
ENV = {'HOME': str(HOME), 'PATH': '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'}
DOCKER = '/opt/homebrew/bin/docker'
# Task limits: current collections have <5000 points. Exceeding a limit fails closed.
MAX_RESPONSE = 32 * 1024 * 1024
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_POINTS = 5000
MAX_PAGES = 64
TEST_SECONDS = 1800
READY_SECONDS = 120
TOTAL_BYTES = 0
TEST_DEADLINE = None
OWNER_KEY = 'home-m4-api.task010.snapshot-owner'


def require(value):
    if not value:
        raise RuntimeError('verification refused')


def run(args, input=b'', timeout=60):
    """Bound both pipe buffers and wall time, including Docker exec HTTP output."""
    if args[0] == DOCKER:
        args = [DOCKER, '--context', 'colima'] + args[1:]
    end = time.monotonic() + timeout
    process = subprocess.Popen(args, env=ENV, stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    selector = selectors.DefaultSelector()
    buffers = {'stdout': bytearray(), 'stderr': bytearray()}
    sent = 0
    try:
        for stream, label in ((process.stdout, 'stdout'), (process.stderr, 'stderr')):
            os.set_blocking(stream.fileno(), False)
            selector.register(stream, selectors.EVENT_READ, label)
        if input:
            os.set_blocking(process.stdin.fileno(), False)
            selector.register(process.stdin, selectors.EVENT_WRITE, 'stdin')
        else:
            process.stdin.close()
        while selector.get_map():
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('command deadline')
            for key, _ in selector.select(min(remaining, 1)):
                if key.data == 'stdin':
                    count = os.write(key.fileobj.fileno(), input[sent:sent + 65536])
                    sent += count
                    if sent == len(input):
                        selector.unregister(key.fileobj)
                        key.fileobj.close()
                    continue
                content = os.read(key.fileobj.fileno(), 65536)
                if not content:
                    selector.unregister(key.fileobj)
                    key.fileobj.close()
                    continue
                buffer = buffers[key.data]
                limit = MAX_RESPONSE + 65536 if key.data == 'stdout' else 65536
                require(len(buffer) + len(content) <= limit)
                buffer.extend(content)
        return subprocess.CompletedProcess(args, process.wait(timeout=max(0.01, end - time.monotonic())),
                                           bytes(buffers['stdout']), bytes(buffers['stderr']))
    finally:
        selector.close()
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
        for stream in (process.stdin, process.stdout, process.stderr):
            if not stream.closed:
                stream.close()


def remaining(deadline=None):
    end = TEST_DEADLINE if deadline is None else min(deadline, TEST_DEADLINE)
    value = end - time.monotonic()
    if value <= 0:
        raise TimeoutError('test deadline')
    return min(60, value)


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            if TEST_DEADLINE is not None and time.monotonic() >= TEST_DEADLINE:
                raise TimeoutError('hash deadline')
            digest.update(block)
    return digest.hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False).encode()


def protected(path):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == 501
            and stat.S_IMODE(info.st_mode) == 0o700)
    for parent in path.parents:
        require(not parent.is_symlink())


def private_write(path, content):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(content)


def private_log(path):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(fd, 0o600)
        return os.fdopen(fd, 'wb')
    except BaseException:
        os.close(fd)
        raise


def ports_free():
    for port in (16333, 16334):
        result = run(['/usr/sbin/lsof', '-nP', '-iTCP:' + str(port)])
        require(result.returncode == 1 and not result.stdout and not result.stderr)


def verify_native_listeners(process):
    require(process.poll() is None)
    result = run(['/usr/sbin/lsof', '-nP', '-a', '-p', str(process.pid),
                  '-iTCP', '-sTCP:LISTEN', '-Fpn'])
    require(result.returncode == 0 and not result.stderr)
    addresses = set()
    owners = set()
    for line in result.stdout.decode('ascii').splitlines():
        if line.startswith('p'):
            owners.add(int(line[1:]))
        elif line.startswith('n'):
            addresses.add(line[1:])
    require(owners == {process.pid}
            and addresses == {'127.0.0.1:16333', '127.0.0.1:16334'})
    for port in (16333, 16334):
        result = run(['/usr/sbin/lsof', '-nP', '-a', '-iTCP:' + str(port),
                      '-sTCP:LISTEN', '-Fp'])
        require(result.returncode == 0 and not result.stderr)
        owners = {int(line[1:]) for line in result.stdout.decode('ascii').splitlines()
                  if line.startswith('p')}
        require(owners == {process.pid})
    require(process.poll() is None)


class FakeSocket:
    def __init__(self, content):
        self.content = content

    def makefile(self, *args, **kwargs):
        return io.BytesIO(self.content)


def api(kind, container, method, path, body=None, deadline=None):
    global TOTAL_BYTES
    encoded = b'' if body is None else canonical(body)
    require(len(encoded) <= 1024 * 1024)
    if kind == 'native':
        connection = http.client.HTTPConnection('127.0.0.1', 16333, timeout=remaining(deadline))
        try:
            connection.request(method, path, body=encoded,
                               headers={'Content-Type': 'application/json', 'Connection': 'close'})
            transport = connection.sock
            response = connection.getresponse()
            status = response.status
            data = bytearray()
            while True:
                transport.settimeout(remaining(deadline))
                chunk = response.read1(min(65536, MAX_RESPONSE + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
                require(len(data) <= MAX_RESPONSE)
                if response.isclosed():
                    break
            content = bytes(data)
            require(response.length in (None, 0))
        finally:
            connection.close()
    else:
        request = (f'{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\n'
                   f'Content-Type: application/json\r\nContent-Length: {len(encoded)}\r\n'
                   'Connection: close\r\n\r\n').encode() + encoded
        result = run([DOCKER, 'exec', '-i', container, '/bin/bash', '-c',
                      'set -e; exec 3<>/dev/tcp/127.0.0.1/6333; cat >&3; cat <&3'],
                     input=request, timeout=remaining(deadline))
        require(result.returncode == 0)
        response = http.client.HTTPResponse(FakeSocket(result.stdout))
        response.begin()
        status, content = response.status, response.read(MAX_RESPONSE + 1)
        require(response.length in (None, 0))
    require(len(content) <= MAX_RESPONSE)
    TOTAL_BYTES += len(content)
    require(TOTAL_BYTES <= MAX_TOTAL_BYTES)
    remaining(deadline)
    require(status == 200)
    parsed = json.loads(content)
    require(parsed.get('status') == 'ok')
    return parsed['result']


def ready(kind, container, process):
    deadline = time.monotonic() + READY_SECONDS
    while time.monotonic() < deadline:
        remaining(deadline)
        if process is not None:
            require(process.poll() is None)
        try:
            return api(kind, container, 'GET', '/collections', deadline=deadline)
        except InterruptedError:
            raise
        except Exception:
            time.sleep(min(1, max(0, deadline - time.monotonic())))
    raise TimeoutError('readiness timeout')


def inventory(kind, container, name):
    prefix = '/collections/' + quote(name, safe='')
    info = api(kind, container, 'GET', prefix)
    require(info['status'] == 'green')
    count = api(kind, container, 'POST', prefix + '/points/count', {'exact': True})['count']
    require(isinstance(count, int) and 0 <= count <= MAX_POINTS)
    identities = set()
    cursors = set()
    samples = []
    xor = total = seen = 0
    offset = None
    for _ in range(MAX_PAGES):
        remaining()
        body = {'limit': 256, 'with_payload': True, 'with_vector': True}
        if offset is not None:
            body['offset'] = offset
        batch = api(kind, container, 'POST', prefix + '/points/scroll', body)
        points = batch['points']
        require(isinstance(points, list) and len(points) <= 256)
        require(points or (count == 0 and offset is None))
        for point in points:
            identity = canonical(point['id'])
            require(identity not in identities)
            identities.add(identity)
            seen += 1
            require(seen <= count)
            number = int.from_bytes(hashlib.sha256(canonical(point)).digest(), 'big')
            xor ^= number
            total = (total + number) % (1 << 256)
            if len(samples) < 3:
                samples.append(point.get('vector'))
        next_offset = batch.get('next_page_offset')
        if next_offset is None:
            break
        cursor = canonical(next_offset)
        require(points and next_offset != offset and cursor not in cursors)
        cursors.add(cursor)
        offset = next_offset
    else:
        raise RuntimeError('page limit')
    require(seen == count)
    digest = hashlib.sha256(canonical({'count': seen, 'xor': hex(xor), 'sum': hex(total)})).hexdigest()
    return {'config': info['config'], 'payload_schema': info['payload_schema']}, count, digest, samples


def vector_queries(samples):
    queries = []
    for vector in samples:
        if isinstance(vector, list):
            queries.append(vector)
        elif isinstance(vector, dict):
            queries.extend({'name': name, 'vector': value} for name, value in sorted(vector.items()))
        else:
            raise RuntimeError('missing vector')
    return queries


def search_compare(container, name, queries):
    tie_count = 0
    path = '/collections/' + quote(name, safe='') + '/points/search'
    for vector in queries:
        body = {'vector': vector, 'limit': 5, 'params': {'exact': True},
                'with_payload': False, 'with_vector': False}
        left = api('reference', container, 'POST', path, body)
        right = api('native', container, 'POST', path, body)
        require(len(left) == len(right))
        for a, b in zip(left, right):
            require(math.isclose(a['score'], b['score'], rel_tol=1e-5, abs_tol=1e-5))
        lmap = {canonical(p['id']): p for p in left}
        rmap = {canonical(p['id']): p for p in right}
        for identity in lmap.keys() & rmap.keys():
            require(math.isclose(lmap[identity]['score'], rmap[identity]['score'],
                                 rel_tol=1e-5, abs_tol=1e-5))
        # Different boundary IDs are allowed only at the common cutoff score.
        for side, other in ((lmap, rmap), (rmap, lmap)):
            for identity in side.keys() - other.keys():
                require(left and right)
                score = side[identity]['score']
                require(math.isclose(score, left[-1]['score'], rel_tol=1e-5, abs_tol=1e-5)
                        and math.isclose(score, right[-1]['score'], rel_tol=1e-5, abs_tol=1e-5))
                tie_count += 1
    return tie_count


def inspect_owned(target, nonce):
    result = run([DOCKER, 'inspect', target])
    require(result.returncode == 0)
    records = json.loads(result.stdout)
    require(len(records) == 1)
    meta = records[0]
    identity = meta['Id']
    require(len(identity) == 64 and all(c in '0123456789abcdef' for c in identity))
    require(meta['Name'] == '/' + NAME and meta['Image'] == IMAGE)
    require(meta['Config']['Labels'].get(OWNER_KEY) == nonce)
    require(meta['Config']['Entrypoint'] == ['/qdrant/qdrant']
            and meta['Config']['WorkingDir'] == '/qdrant')
    host = meta['HostConfig']
    require(host['NetworkMode'] == 'none' and not host.get('PortBindings')
            and host['RestartPolicy']['Name'] == 'no'
            and host['LogConfig']['Type'] == 'none'
            and not meta.get('NetworkSettings', {}).get('Ports'))
    require(host['Ulimits'] == [{'Name': 'nofile', 'Hard': 65536, 'Soft': 65536}])
    mounts = {(m['Source'], m['Destination'], m['RW']) for m in meta['Mounts']}
    require(mounts == {(str(WORK / 'reference-storage'), '/qdrant/storage', True),
                       (str(SNAPSHOT), '/qdrant/migration.snapshot', False)})
    return meta


def native_child_limits():
    resource.setrlimit(resource.RLIMIT_NOFILE, (65536, 65536))


def main():
    global TEST_DEADLINE, TOTAL_BYTES
    TEST_DEADLINE = time.monotonic() + TEST_SECONDS
    TOTAL_BYTES = 0
    container = None
    process = None
    reference_process = None
    output = {'status': 'failed', 'stage': 'preflight', 'collections': []}
    log = None
    reference_log = None
    created = False
    attempted = False
    nonce = uuid.uuid4().hex
    events = None

    def phase(value, identity=None):
        output['stage'] = value
        output['phase'] = value
        output['collection_hashed_id'] = identity
        if events is not None:
            events.write(canonical({'phase': value, 'collection_hashed_id': identity,
                                    'monotonic': time.monotonic()}) + b'\n')
            events.flush()
            os.fsync(events.fileno())
    try:
        require(sys.platform == 'darwin' and os.getuid() == os.geteuid() == 501)
        require(socket.gethostname().split('.')[0] == 'm4-api-server')
        require(IMAGE.startswith('sha256:') and len(IMAGE) == 71
                and all(char in '0123456789abcdef' for char in IMAGE[7:]))
        context = run([DOCKER, 'context', 'inspect', 'colima'])
        require(context.returncode == 0)
        context_meta = json.loads(context.stdout)
        require(len(context_meta) == 1 and context_meta[0]['Endpoints']['docker']['Host']
                == 'unix:///Users/brownjeon/.colima/default/docker.sock')
        protected(NATIVE)
        protected(BACKUP)
        for path in (BINARY, SNAPSHOT):
            info = path.lstat()
            require(stat.S_ISREG(info.st_mode) and info.st_uid == 501)
            for parent in path.parents:
                require(not parent.is_symlink())
        require(SNAPSHOT.stat().st_size == 250267136 and sha(SNAPSHOT) == SNAPSHOT_SHA)
        require(sha(BINARY) == BINARY_SHA)
        version = run([str(BINARY), '--version'])
        require(version.returncode == 0 and version.stdout.strip() == b'qdrant 1.12.4')
        image = run([DOCKER, 'image', 'inspect', IMAGE])
        require(image.returncode == 0)
        image_meta = json.loads(image.stdout)
        require(len(image_meta) == 1 and image_meta[0]['Id'] == IMAGE
                and image_meta[0]['Architecture'] == 'arm64')
        ports_free()
        require(not os.path.lexists(WORK))
        existing = run([DOCKER, 'container', 'ls', '-aq', '--filter', 'name=^/' + NAME + '$'])
        require(existing.returncode == 0 and not existing.stdout.strip())
        WORK.mkdir(mode=0o700)
        created = True
        os.chmod(WORK, 0o700)
        event_fd = os.open(WORK / 'events.jsonl', os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        os.fchmod(event_fd, 0o600)
        events = os.fdopen(event_fd, 'wb')
        phase('workspace-created')
        private_write(WORK / 'stage-workspace.json', canonical(output))
        private_write(WORK / 'ownership.json', canonical({'label': OWNER_KEY, 'nonce': nonce,
                                                         'name': NAME, 'image': IMAGE}))
        for name in ('reference-storage', 'test-native-storage', 'config', 'snapshots', 'logs'):
            (WORK / name).mkdir(mode=0o700)
        config = ('storage:\n  storage_path: ' + str(WORK / 'test-native-storage')
                  + '\n  snapshots_path: ' + str(WORK / 'snapshots')
                  + '\nservice:\n  host: 127.0.0.1\n  http_port: 16333\n  grpc_port: 16334\n'
                  + 'telemetry_disabled: true\n')
        private_write(WORK / 'config/native.yaml', config.encode())
        phase('container-create-attempt')
        attempted = True
        result = run([DOCKER, 'create', '--pull', 'never', '--name', NAME, '--network', 'none',
                      '--label', OWNER_KEY + '=' + nonce, '--log-driver', 'none',
                      '--ulimit', 'nofile=65536:65536',
                      '--restart', 'no', '--entrypoint', '/qdrant/qdrant', '--workdir', '/qdrant',
                      '--mount', 'type=bind,src=' + str(WORK / 'reference-storage') + ',dst=/qdrant/storage',
                      '--mount', 'type=bind,src=' + str(SNAPSHOT) + ',dst=/qdrant/migration.snapshot,readonly',
                      IMAGE, '--storage-snapshot', '/qdrant/migration.snapshot', '--disable-telemetry'])
        candidate = result.stdout.decode().strip()
        require(result.returncode == 0 and len(candidate) == 64
                and all(char in '0123456789abcdef' for char in candidate))
        require(inspect_owned(candidate, nonce)['Id'] == candidate)
        container = candidate
        private_write(WORK / 'container-id', container.encode())
        phase('container-created')
        private_write(WORK / 'stage-container.json', canonical(output))
        reference_log = private_log(WORK / 'logs/reference.log')
        reference_process = subprocess.Popen(
            [DOCKER, '--context', 'colima', 'start', '-a', container],
            env=ENV, stdin=subprocess.DEVNULL, stdout=reference_log, stderr=reference_log)
        private_write(WORK / 'reference-client-pid', str(reference_process.pid).encode())
        log = private_log(WORK / 'logs/native.log')
        process = subprocess.Popen([str(BINARY), '--config-path', str(WORK / 'config/native.yaml'),
                                    '--storage-snapshot', str(SNAPSHOT), '--disable-telemetry'],
                                   cwd=NATIVE, env=ENV, stdout=log, stderr=log,
                                   preexec_fn=native_child_limits)
        private_write(WORK / 'native-pid', str(process.pid).encode())
        phase('native-started')
        private_write(WORK / 'stage-native.json', canonical(output))
        phase('reference-ready')
        lnames = sorted(p['name'] for p in ready('reference', container, reference_process)['collections'])
        phase('native-ready')
        rnames = sorted(p['name'] for p in ready('native', container, process)['collections'])
        verify_native_listeners(process)
        require(lnames == rnames)
        phase('comparing-aliases')
        aliases = [api(kind, container, 'GET', '/aliases')['aliases']
                   for kind in ('reference', 'native')]
        require(sorted(aliases[0], key=canonical) == sorted(aliases[1], key=canonical))
        private = []
        for name in lnames:
            identity = hashlib.sha256(name.encode()).hexdigest()
            phase('reference-scroll', identity)
            lc, ln, ld, lp = inventory('reference', container, name)
            phase('native-scroll', identity)
            rc, rn, rd, _ = inventory('native', container, name)
            require(lc == rc and ln == rn and ld == rd)
            queries = vector_queries(lp)
            phase('exact-search', identity)
            ties = search_compare(container, name, queries)
            row = {'collection_hashed_id': hashlib.sha256(name.encode()).hexdigest(),
                   'count': ln, 'digest_match': True, 'search_match': True if queries else None,
                   'tie_count': ties}
            output['collections'].append(row)
            private.append({'name': name, 'schema': lc, 'digest': ld, **row})
        private_write(WORK / 'private-result.json', canonical({'collections': private, 'aliases': aliases[0]}))
        output['status'] = 'passed'
        phase('comparison-complete')
    except (Exception, KeyboardInterrupt) as error:
        output['errorclass'] = type(error).__name__
    finally:
        # Cleanup remains bounded but must survive the interrupt that ended testing.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        cleanup = True
        forced = False
        normal = True
        unresolved = False
        if process is not None and process.poll() is None:
            try:
                process.send_signal(signal.SIGTERM)
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    if process.poll() is None:
                        forced = True
                        process.kill()
                    process.wait(timeout=10)
            except Exception:
                cleanup = False
        if process is not None:
            output['native_exit_code'] = process.poll()
            normal = process.poll() == 0
            if process.poll() in (-signal.SIGKILL, 137):
                forced = True
        if log is not None:
            try:
                log.close()
            except Exception:
                cleanup = False
        # A timed-out create may have succeeded server-side. Adopt only our nonce
        # plus exact image/name/mounts; never delete an unidentified container.
        cleanup_before_recovery = cleanup
        if attempted and container is None:
            unresolved = True
            cleanup = False
            try:
                possible = run([DOCKER, 'container', 'ls', '-aq', '--no-trunc',
                                '--filter', 'name=^/' + NAME + '$'])
                require(possible.returncode == 0)
                if possible.stdout.strip():
                    meta = inspect_owned(NAME, nonce)
                    container = meta['Id']
                    private_write(WORK / 'recovered-container-id', container.encode())
            except Exception:
                unresolved = True
                cleanup = False
        if container is not None:
            try:
                meta = inspect_owned(container, nonce)
                stopped = run([DOCKER, 'stop', '--time', '20', container])
                if stopped.returncode == 0:
                    final = inspect_owned(container, nonce)
                    state = final['State']
                    output['reference_exit_code'] = state['ExitCode']
                    output['reference_oom'] = bool(state.get('OOMKilled'))
                    require(not state['Running'])
                    normal = normal and state['ExitCode'] == 0 and not state.get('OOMKilled')
                    forced = forced or state['ExitCode'] in (137, -signal.SIGKILL) or bool(state.get('OOMKilled'))
                removed = run([DOCKER, 'rm', container]) if stopped.returncode == 0 else None
                removed_ok = removed is not None and removed.returncode == 0
                if unresolved and removed_ok:
                    unresolved = False
                    cleanup = cleanup_before_recovery
                else:
                    cleanup = cleanup and removed_ok
            except Exception:
                cleanup = False
        client_forced = False
        if reference_process is not None:
            try:
                try:
                    reference_process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    if reference_process.poll() is None:
                        client_forced = True
                        reference_process.terminate()
                    try:
                        reference_process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        if reference_process.poll() is None:
                            reference_process.kill()
                        reference_process.wait(timeout=5)
                output['reference_client_exit_code'] = reference_process.poll()
                normal = normal and reference_process.poll() == 0 and not client_forced
            except Exception:
                cleanup = False
        output['reference_client_forced_termination'] = client_forced
        if reference_log is not None:
            try:
                reference_log.close()
            except Exception:
                cleanup = False
        if created:
            try:
                ports_free()
            except Exception:
                cleanup = False
        output['cleanup_ok'] = cleanup
        output['cleanup_unresolved'] = unresolved
        output['forced_termination'] = forced
        output['normal_termination'] = normal and not forced
        output['total_api_bytes'] = TOTAL_BYTES
        if not cleanup or forced or not normal:
            output['status'] = 'failed'
        if events is not None:
            try:
                events.write(canonical({'phase': 'cleanup-complete',
                                        'cleanup_ok': cleanup, 'unresolved': unresolved,
                                        'forced_termination': forced}) + b'\n')
                events.flush()
                os.fsync(events.fileno())
                events.close()
            except Exception:
                output['status'] = 'failed'
        if created:
            try:
                private_write(WORK / 'status.json', canonical(output))
            except Exception:
                output['status'] = 'failed'
                output['errorclass'] = 'ResultWriteError'
        print(json.dumps(output))
    return 0 if output['status'] == 'passed' else 1


if __name__ == '__main__':
    def interrupted(signum, frame):
        raise InterruptedError('verification interrupted')

    signal.signal(signal.SIGTERM, interrupted)
    sys.exit(main())
