#!/usr/bin/env python3
"""Task-010 fixed final handoff. Never bootstraps production or runs sudo.

No arguments: no operations. --preflight: read-only. --execute: approved final
freeze/export/verification only, ending before user sudo bootstrap.
"""
import hashlib
import http.client
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time
import uuid

HOME = Path('/Users/brownjeon')
PARENT = HOME / 'services/home-m4-api/migration-task-010'
WORK = PARENT / 'qdrant-final-20261118'
NATIVE = HOME / 'services/qdrant-native'
DATA = NATIVE / 'data/production-20261118'
SOURCE = HOME / 'services/qdrant_storage'
LIBRARY = PARENT / 'verify-qdrant-snapshot-91215b1e.py'
LIBRARY_SHA = '91215b1eb9d04635060af581cb9f061823734f9feee68dc82d1db4ca7dea8939'
ROOT_PLIST = Path('/Library/LaunchDaemons/com.miraclepenguin.qdrant.plist')
ROOT_SHA = '9f98175d35f94510d205e00c4977b148143df91b2165c2c976dc191320c86310'
PRODUCTION = NATIVE / 'config/production.yaml'
PRODUCTION_SHA = 'f80c84a10cfdcc1479c26ceb74615fbe58de64c27077a6d416c09765c3fa2ef0'
VERIFY_CONFIG = NATIVE / 'config/final-verify.yaml'
VERIFY_SHA = '00e730f4590adba0861f6a555746948b82cecb94a3f62c8aa48bdbd027a5e244'
GUI_LABEL = 'com.miraclepenguin.colima'
AGENT = HOME / ('Library/LaunchAgents/' + GUI_LABEL + '.plist')
AGENT_SHA = 'a1589dcef34b4b50ade4fa81dfa03bbd19f90817d89d9f74656c3686d68093d8'
SYSTEM_LABEL = 'com.miraclepenguin.qdrant'
EXPORTER = 'task010-qdrant-final-exporter-20261118'
OLD_NAME = 'home-m4-qdrant'
OLD_ID = '63d56c63618880bcb2847931ce43aa69e8380d59ddd891fdea1880d9b43fc4c7'
OWNER_KEY = 'home-m4-api.task010.final-owner'
REDIS = '/opt/homebrew/opt/redis/bin/redis-cli'
COLIMA = '/opt/homebrew/bin/colima'
DOCKER = '/opt/homebrew/bin/docker'
ENV = {'HOME': str(HOME), 'PATH': '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'}
REDIS_SCRIPT = ("local names=redis.call('SMEMBERS','kbindex'); local out={}; "
                "for _,n in ipairs(names) do out[n]={model=redis.call('HGET','kbcoll:'..n,'model'),"
                "dim=redis.call('HGET','kbcoll:'..n,'dim')}; end; return cjson.encode(out)")


def require(condition):
    if not condition:
        raise RuntimeError('task precondition failed')


def canon(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False).encode()


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()


def regular(path, uid=None, mode=None, expected=None):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode))
    require(all(not p.is_symlink() for p in path.parents))
    if uid is not None:
        require(info.st_uid == uid)
    if mode is not None:
        require(stat.S_IMODE(info.st_mode) == mode)
    if expected is not None:
        require(digest(path) == expected)
    return info


def protected(path):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == 501
            and stat.S_IMODE(info.st_mode) == 0o700)
    require(all(not p.is_symlink() for p in path.parents))


def load_library():
    regular(LIBRARY, uid=501, expected=LIBRARY_SHA)
    content = LIBRARY.read_bytes()
    require(hashlib.sha256(content).hexdigest() == LIBRARY_SHA)
    namespace = {'__name__': 'task010_verified_library', '__file__': str(LIBRARY)}
    exec(compile(content, str(LIBRARY), 'exec'), namespace)
    namespace['TEST_DEADLINE'] = time.monotonic() + namespace['TEST_SECONDS']
    namespace['TOTAL_BYTES'] = 0
    return namespace


def command(lib, args, **kwargs):
    return lib['run'](args, **kwargs)


def checked(lib, args, **kwargs):
    result = command(lib, args, **kwargs)
    require(result.returncode == 0)
    return result.stdout


def inspect(lib, target):
    values = json.loads(checked(lib, [DOCKER, 'inspect', target]))
    require(len(values) == 1)
    return values[0]


def id_valid(identity):
    return isinstance(identity, str) and re.fullmatch('[0-9a-f]{64}', identity) is not None


def disabled(lib, domain):
    return checked(lib, ['/bin/launchctl', 'print-disabled', domain]).decode()


def override(text, label):
    token = '"' + label + '"'
    lines = [line for line in text.splitlines() if token in line]
    if not lines:
        return None
    require(len(lines) == 1 and lines[0].count(token) == 1)
    match = re.fullmatch(r'\s*"' + re.escape(label)
                         + r'"\s*=>\s*(true|false|enabled|disabled)\s*[,;]?\s*', lines[0])
    require(match is not None)
    return match.group(1) in ('true', 'disabled')


def no_system(lib):
    result = command(lib, ['/bin/launchctl', 'print', 'system/' + SYSTEM_LABEL])
    require(result.returncode != 0 and
            ('Could not find service "' + SYSTEM_LABEL + '"').encode() in result.stderr)
    require(override(disabled(lib, 'system'), SYSTEM_LABEL) is None)


def root_and_configs():
    info = regular(ROOT_PLIST, uid=0, mode=0o644, expected=ROOT_SHA)
    require(info.st_gid == 0)
    root = plistlib.loads(ROOT_PLIST.read_bytes())
    require(root['Label'] == SYSTEM_LABEL and root['UserName'] == 'brownjeon')
    require(root['ProgramArguments'] == [str(NATIVE / 'bin/qdrant-1.12.4'),
            '--config-path', str(PRODUCTION), '--disable-telemetry'])
    require(root['SoftResourceLimits']['NumberOfFiles'] == 65536
            and root['HardResourceLimits']['NumberOfFiles'] == 65536)
    regular(PRODUCTION, uid=501, expected=PRODUCTION_SHA)
    regular(VERIFY_CONFIG, uid=501, expected=VERIFY_SHA)
    # The hashes freeze the complete YAML; these fields bind it to our new data.
    for path in (PRODUCTION, VERIFY_CONFIG):
        text = path.read_text()
        require(re.search(r'^\s*storage_path:\s*[\'\"]?' + re.escape(str(DATA))
                          + r'[\'\"]?\s*$', text, re.MULTILINE) is not None)


def old_metadata(lib, old):
    require(old['Id'] == OLD_ID)
    require(old['Name'] == '/' + OLD_NAME and old['Image'] == lib['IMAGE'])
    require(old['State']['Running'] and not old['State'].get('OOMKilled'))
    host = old['HostConfig']
    require(host['RestartPolicy']['Name'] == 'unless-stopped')
    require(host['Ulimits'] == [{'Name': 'nofile', 'Hard': 65536, 'Soft': 65536}])
    require({(m['Source'], m['Destination'], m['RW']) for m in old['Mounts']}
            == {(str(SOURCE), '/qdrant/storage', True)})
    require(host['PortBindings'] == {
        '6333/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '6333'}],
        '6334/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '6334'}]})


def ports(lib, empty=False, include_dns=False):
    for port in ((6333, 6334, 53) if include_dns else (6333, 6334)):
        args = (['/usr/sbin/lsof', '-nP', '-i:' + str(port), '-Fpn'] if empty else
                ['/usr/sbin/lsof', '-nP', '-a', '-iTCP:' + str(port), '-sTCP:LISTEN', '-FpcuLn'])
        result = command(lib, args)
        if empty:
            require(result.returncode == 1 and not result.stdout and not result.stderr)
        else:
            require(result.returncode == 0 and not result.stderr)
            addresses = [line[1:] for line in result.stdout.decode().splitlines() if line.startswith('n')]
            require(addresses and all(address == '127.0.0.1:' + str(port) for address in addresses))
            require({line[1:] for line in result.stdout.decode().splitlines() if line.startswith('c')}
                    == {'ssh'})
            require({line[1:] for line in result.stdout.decode().splitlines() if line.startswith('u')}
                    == {'501'})


def production_api(lib, method, path, body=None):
    encoded = b'' if body is None else canon(body)
    connection = http.client.HTTPConnection('127.0.0.1', 6333, timeout=lib['remaining']())
    try:
        connection.request(method, path, body=encoded, headers={'Content-Type': 'application/json',
                                                               'Connection': 'close'})
        transport = connection.sock
        response = connection.getresponse()
        data = bytearray()
        while True:
            transport.settimeout(lib['remaining']())
            chunk = response.read1(min(65536, lib['MAX_RESPONSE'] + 1 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
            require(len(data) <= lib['MAX_RESPONSE'])
            if response.isclosed():
                break
        require(response.status == 200 and len(data) <= lib['MAX_RESPONSE']
                and response.length in (None, 0))
        lib['TOTAL_BYTES'] += len(data)
        require(lib['TOTAL_BYTES'] <= lib['MAX_TOTAL_BYTES'])
        value = json.loads(data)
        require(value['status'] == 'ok')
        return value['result']
    finally:
        connection.close()


def baseline(lib):
    names = sorted(c['name'] for c in production_api(lib, 'GET', '/collections')['collections'])
    require(len(names) == 13)
    out = {}
    for name in names:
        path = '/collections/' + lib['quote'](name, safe='')
        info = production_api(lib, 'GET', path)
        count = production_api(lib, 'POST', path + '/points/count', {'exact': True})['count']
        require(info['status'] == 'green' and 0 <= count < 5000)
        out[name] = {'schema': {'config': info['config'], 'payload_schema': info['payload_schema']},
                     'count': count}
    return out


def redis_meta(lib):
    result = checked(lib, [REDIS, '--raw', 'EVAL_RO', REDIS_SCRIPT, '0'])
    value = json.loads(result)
    require(isinstance(value, dict) and len(value) == 13)
    for row in value.values():
        require(isinstance(row, dict) and set(row) == {'model', 'dim'})
        require(all(isinstance(v, str) or v is False for v in row.values()))
    return value


def relations(meta, rows):
    out = {}
    for name in set(meta) | set(rows):
        present = name in meta and name in rows
        matches = False
        if present:
            vectors = rows[name]['schema']['config']['params']['vectors']
            sizes = ([vectors['size']] if 'size' in vectors else
                     [v['size'] for v in vectors.values()])
            matches = str(meta[name]['dim']) in {str(size) for size in sizes}
        out[name] = {'present': present, 'dimension_match': matches}
    return out


def open_directory(path):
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


def identity(info):
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def walk_error(error):
    raise error


def row(info, directory=False):
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
    return {'kind': 'directory' if directory else 'file',
            'bytes': 0 if directory else info.st_size, 'identity': identity(info)}


def scan_tree(root, hashes=False):
    fd = open_directory(root)
    result = {}
    declared = {'.': row(os.fstat(fd), directory=True)}
    try:
        for directory, directories, files, parent in os.fwalk(
                '.', dir_fd=fd, follow_symlinks=False, onerror=walk_error):
            relative = str(Path(directory))
            require(row(os.fstat(parent), directory=True) == declared[relative])
            result[relative] = declared[relative]
            for name in directories:
                declared[str(Path(directory) / name)] = row(
                    os.stat(name, dir_fd=parent, follow_symlinks=False), directory=True)
            for name in files:
                info = os.stat(name, dir_fd=parent, follow_symlinks=False)
                value = row(info)
                opened = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                try:
                    require(row(os.fstat(opened)) == value)
                    hashed = hashlib.sha256()
                    if hashes:
                        while True:
                            block = os.read(opened, 1024 * 1024)
                            if not block:
                                break
                            hashed.update(block)
                        value['sha256'] = hashed.hexdigest()
                    require(identity(os.fstat(opened)) == identity(info))
                    require(identity(os.stat(name, dir_fd=parent, follow_symlinks=False)) == identity(info))
                finally:
                    os.close(opened)
                result[str(Path(directory) / name)] = value
        require(set(declared) == {name for name, value in result.items() if value['kind'] == 'directory'})
        return result
    finally:
        os.close(fd)


def destination_directory(root_fd, relative):
    fd = os.dup(root_fd)
    try:
        for part in Path(relative).parts:
            require(part not in ('..', '/'))
            try:
                os.mkdir(part, mode=0o700, dir_fd=fd)
            except FileExistsError:
                pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            require(info.st_uid == 501 and stat.S_IMODE(info.st_mode) == 0o700)
        return fd
    except BaseException:
        os.close(fd)
        raise


def copy_tree(source, destination, manifest):
    source_fd = open_directory(source)
    destination_fd = None
    visited = set()
    try:
        destination_fd = open_directory(destination)
        info = os.fstat(destination_fd)
        require(info.st_uid == 501 and stat.S_IMODE(info.st_mode) == 0o700)
        for directory, directories, files, parent in os.fwalk(
                '.', dir_fd=source_fd, follow_symlinks=False, onerror=walk_error):
            relative = str(Path(directory))
            require(row(os.fstat(parent), directory=True) == manifest[relative])
            visited.add(relative)
            target = destination_directory(destination_fd, directory)
            try:
                for name in directories:
                    info = os.stat(name, dir_fd=parent, follow_symlinks=False)
                    require(row(info, directory=True) == manifest[str(Path(directory) / name)])
                for name in files:
                    relative = str(Path(directory) / name)
                    expected = manifest[relative]
                    info = os.stat(name, dir_fd=parent, follow_symlinks=False)
                    require(row(info) == {k: v for k, v in expected.items() if k != 'sha256'})
                    src = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                    dst = None
                    try:
                        require(row(os.fstat(src)) == row(info))
                        dst = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                      0o600, dir_fd=target)
                        os.fchmod(dst, 0o600)
                        hashed = hashlib.sha256()
                        while True:
                            block = os.read(src, 1024 * 1024)
                            if not block:
                                break
                            hashed.update(block)
                            offset = 0
                            while offset < len(block):
                                offset += os.write(dst, block[offset:])
                        require(hashed.hexdigest() == expected['sha256'])
                        require(identity(os.fstat(src)) == identity(info))
                        require(identity(os.stat(name, dir_fd=parent, follow_symlinks=False)) == identity(info))
                        os.fsync(dst)
                    finally:
                        os.close(src)
                        if dst is not None:
                            os.close(dst)
                    visited.add(relative)
            finally:
                os.close(target)
        require(visited == set(manifest))
    finally:
        os.close(source_fd)
        if destination_fd is not None:
            os.close(destination_fd)


def content_tree(manifest):
    return {path: {key: value for key, value in row.items() if key != 'identity'}
            for path, row in manifest.items()}


def data_boundary():
    protected(NATIVE / 'data')
    require(DATA == NATIVE / 'data/production-20261118')
    actual = DATA.resolve()
    for forbidden in (SOURCE.resolve(), PARENT.resolve(), (NATIVE / 'snapshots').resolve()):
        require(os.path.commonpath([str(actual), str(forbidden)]) not in (str(actual), str(forbidden)))


def preflight():
    """Read-only checks; no directories, snapshots, policies or jobs are changed."""
    require(sys.platform == 'darwin' and os.getuid() == os.geteuid() == 501)
    require(socket.gethostname().split('.')[0] == 'm4-api-server')
    protected(PARENT)
    protected(NATIVE)
    protected(NATIVE / 'snapshots')
    data_boundary()
    require(not os.path.lexists(WORK) and not os.path.lexists(DATA))
    lib = load_library()
    context = json.loads(checked(lib, [DOCKER, 'context', 'inspect', 'colima']))
    require(len(context) == 1 and context[0]['Endpoints']['docker']['Host']
            == 'unix:///Users/brownjeon/.colima/default/docker.sock')
    root_and_configs()
    regular(NATIVE / 'bin/qdrant-1.12.4', uid=501, expected=lib['BINARY_SHA'])
    no_system(lib)
    lib['ports_free']()
    old = inspect(lib, OLD_NAME)
    old_metadata(lib, old)
    running = checked(lib, [DOCKER, 'ps', '-q', '--no-trunc']).decode().split()
    require(running == [old['Id']])
    require(not checked(lib, [DOCKER, 'ps', '-aq', '--filter', 'name=^/' + EXPORTER + '$']).strip())
    ports(lib)
    regular(AGENT, uid=501, expected=AGENT_SHA)
    agent = plistlib.loads(AGENT.read_bytes())
    require(agent['Label'] == GUI_LABEL and 'Disabled' not in agent)
    gui = command(lib, ['/bin/launchctl', 'print', 'gui/501/' + GUI_LABEL])
    require(gui.returncode == 0 and b'state = running' not in gui.stdout
            and re.search(rb'\n\s*pid = [1-9]', gui.stdout) is None)
    require(override(disabled(lib, 'gui/501'), GUI_LABEL) in (None, False))
    files = scan_tree(SOURCE)
    total = sum(row['bytes'] for row in files.values())
    require(shutil.disk_usage(PARENT).free >= total * 5 + 2 * 1024 ** 3)
    rows = baseline(lib)
    meta = redis_meta(lib)
    relation = relations(meta, rows)
    require(all(row['present'] for row in relation.values()))
    return {'lib': lib, 'old': old, 'baseline': rows, 'meta': meta,
            'relation': relation, 'storage_bytes': total,
            'storage_files': sum(r['kind'] == 'file' for r in files.values())}


def child_identity(lib, identity):
    original_state(lib, 'unless-stopped', True)
    script = r'''set -e
found=0
for p in /proc/[0-9]*; do
  [ "$(readlink "$p/exe" 2>/dev/null || :)" = /qdrant/qdrant ] || continue
  found=$((found+1)); pid=${p##*/}
done
[ "$found" = 1 ]
line=$(cat /proc/$pid/stat); rest=${line##*) }; set -- $rest
printf '%s\n%s\n' "$pid" "${20}"
cat /proc/$pid/cmdline
'''
    data = checked(lib, [DOCKER, 'exec', identity, '/bin/bash', '-c', script])
    pid, ticks, commandline = data.split(b'\n', 2)
    require(pid.isdigit() and ticks.isdigit() and commandline.endswith(b'\0'))
    arguments = [value.decode() for value in commandline[:-1].split(b'\0')]
    require(arguments and arguments[0] in ('./qdrant', '/qdrant/qdrant'))
    return {'pid': pid.decode(), 'start_ticks': ticks.decode(), 'args': arguments}


def original_state(lib, expected_policy, running=None):
    old = inspect(lib, OLD_ID)
    require(old['Id'] == OLD_ID and old['Name'] == '/' + OLD_NAME
            and old['Image'] == lib['IMAGE'])
    require({(m['Source'], m['Destination'], m['RW']) for m in old['Mounts']}
            == {(str(SOURCE), '/qdrant/storage', True)})
    require(old['HostConfig']['RestartPolicy']['Name'] == expected_policy)
    if running is not None:
        require(old['State']['Running'] is running)
    return old


def stop_original(lib, old, child, policy_updated):
    identity = old['Id']
    original_state(lib, 'unless-stopped', True)
    checked(lib, [DOCKER, 'update', '--restart=no', identity])
    original_state(lib, 'no', True)
    policy_updated()
    script = r'''set -e
pid=$1; ticks=$2; shift 2
[ "$(readlink /proc/$pid/exe)" = /qdrant/qdrant ]
line=$(cat /proc/$pid/stat); rest=${line##*) }; read -r -a fields <<< "$rest"
[ "${fields[19]}" = "$ticks" ]
exec 4</proc/$pid/cmdline
for expected in "$@"; do
  IFS= read -r -d '' actual <&4
  [ "$actual" = "$expected" ]
done
if IFS= read -r -d '' extra <&4; then exit 1; fi
[ "$(readlink /proc/$pid/exe)" = /qdrant/qdrant ]
line=$(cat /proc/$pid/stat); rest=${line##*) }; read -r -a fields <<< "$rest"
[ "${fields[19]}" = "$ticks" ]
kill -TERM "$pid"
'''
    checked(lib, [DOCKER, 'exec', identity, '/bin/bash', '-c', script,
                  'task010-stop', child['pid'], child['start_ticks']] + child['args'])
    original_state(lib, 'no')
    require(checked(lib, [DOCKER, 'wait', identity], timeout=120).strip() == b'0')
    state = original_state(lib, 'no', False)['State']
    require(not state['Running'] and state['ExitCode'] == 0
            and not state['OOMKilled'] and state['Pid'] == 0)
    return state


class Transition:
    def __init__(self, preparation):
        self.preparation = preparation
        self.lib = preparation['lib']
        self.work = HOME / 'services/home-m4-api/migration-task-010/qdrant-final-20261118'
        self.frozen = self.work / 'frozen-storage'
        self.snapshots = self.work / 'snapshots'
        self.nonce = uuid.uuid4().hex
        self.container = None
        self.create_attempted = False
        self.native = None
        self.attach = None
        self.logs = []
        self.state = {'phase': 'prepared', 'ready_for_user_sudo': False,
                      'original_changed': False, 'cleanup_ok': None}
        self.sequence = 0
        self.created = False

    def save(self, phase, **values):
        self.state.update(values)
        self.state['phase'] = phase
        if self.created:
            self.lib['private_write'](self.work / ('state-%03d.json' % self.sequence), canon(self.state))
            self.sequence += 1
        # Names, raw metadata and errors are deliberately confined to private files.
        public = {'phase': phase, 'ready_for_user_sudo': self.state['ready_for_user_sudo']}
        public.update({k: v for k, v in values.items() if isinstance(v, (int, bool))})
        public.update({k: v for k, v in values.items()
                       if k == 'collection_hashed_id' and re.fullmatch('[0-9a-f]{64}', v)})
        print(json.dumps(public), flush=True)

    def write(self, name, value):
        self.lib['private_write'](self.work / name, canon(value))

    def logfile(self, name):
        stream = self.lib['private_log'](self.work / name)
        self.logs.append(stream)
        return stream

    def own_exporter(self, target):
        meta = inspect(self.lib, target)
        require(id_valid(meta['Id']) and meta['Name'] == '/' + EXPORTER
                and meta['Image'] == self.lib['IMAGE'])
        config = meta['Config']
        require(config['Labels'].get(OWNER_KEY) == self.nonce)
        require(config['Entrypoint'] == ['/qdrant/qdrant'] and config['WorkingDir'] == '/qdrant'
                and config['Cmd'] == ['--disable-telemetry'])
        require(set(config.get('Env', [])) == {
            'QDRANT__STORAGE__STORAGE_PATH=/qdrant/storage',
            'QDRANT__STORAGE__SNAPSHOTS_PATH=/qdrant/snapshots',
            # Docker image may supply PATH; accept only its inspected image defaults below.
        } | set(self.image_environment))
        host = meta['HostConfig']
        require(host['NetworkMode'] == 'none' and not host['PortBindings']
                and host['RestartPolicy']['Name'] == 'no' and host['LogConfig']['Type'] == 'none'
                and host['Ulimits'] == [{'Name': 'nofile', 'Hard': 65536, 'Soft': 65536}]
                and not meta.get('NetworkSettings', {}).get('Ports'))
        require({(m['Source'], m['Destination'], m['RW']) for m in meta['Mounts']} == {
            (str(self.frozen), '/qdrant/storage', True),
            (str(self.snapshots), '/qdrant/snapshots', True)})
        return meta

    def setup(self):
        self.work.mkdir(mode=0o700)
        os.chmod(self.work, 0o700)
        self.created = True
        self.write('ownership.json', {'nonce': self.nonce, 'label': OWNER_KEY,
                                      'container_name': EXPORTER})
        self.write('original-inspect.json', self.preparation['old'])
        self.write('baseline.json', {key: self.preparation[key]
                                    for key in ('baseline', 'meta', 'relation')})
        self.lib['private_write'](self.work / 'colima-agent-original.plist', AGENT.read_bytes())
        require(digest(self.work / 'colima-agent-original.plist') == AGENT_SHA)
        for path in (self.frozen, self.snapshots, self.work / 'logs'):
            path.mkdir(mode=0o700)
        image = json.loads(checked(self.lib, [DOCKER, 'image', 'inspect', self.lib['IMAGE']]))
        require(len(image) == 1 and image[0]['Id'] == self.lib['IMAGE']
                and image[0]['Architecture'] == 'arm64')
        self.image_environment = image[0]['Config'].get('Env') or []
        require(not any(e.startswith('QDRANT__') for e in self.image_environment))
        self.child = child_identity(self.lib, self.preparation['old']['Id'])
        self.write('old-child-identity.json', self.child)
        self.write('listener-before.json', {
            'tcp53': checked(self.lib, ['/usr/sbin/lsof', '-nP', '-a', '-iTCP:53',
                                       '-sTCP:LISTEN', '-Fpcn']).decode(),
            'tcp6333': checked(self.lib, ['/usr/sbin/lsof', '-nP', '-a', '-iTCP:6333',
                                         '-sTCP:LISTEN', '-Fpcn']).decode(),
            'tcp6334': checked(self.lib, ['/usr/sbin/lsof', '-nP', '-a', '-iTCP:6334',
                                         '-sTCP:LISTEN', '-Fpcn']).decode()})
        self.save('artifacts-prepared')

    def disable_gui(self):
        # Last drift check before any original-service change.
        regular(AGENT, uid=501, expected=AGENT_SHA)
        root_and_configs()
        no_system(self.lib)
        require(redis_meta(self.lib) == self.preparation['meta'])
        require(baseline(self.lib) == self.preparation['baseline'])
        self.save('gui-disable-attempt', original_changed=True)
        checked(self.lib, ['/bin/launchctl', 'disable', 'gui/501/' + GUI_LABEL])
        require(override(disabled(self.lib, 'gui/501'), GUI_LABEL) is True)
        self.save('gui-disabled-not-booted-out', original_changed=True)
        require(child_identity(self.lib, self.preparation['old']['Id']) == self.child)
        checked(self.lib, ['/bin/launchctl', 'disable', 'gui/501/' + GUI_LABEL])
        self.state['original_changed'] = True
        require(override(disabled(self.lib, 'gui/501'), GUI_LABEL) is True)
        self.save('gui-disabled-only')

    def freeze(self):
        self.save('original-stop-attempt', restart_update_attempted=True)
        state = stop_original(self.lib, self.preparation['old'], self.child,
            lambda: self.save('original-restart-policy-no', last_known_original_policy='no'))
        self.write('original-stopped.json', state)
        self.save('original-gracefully-stopped')
        self.state['last_known_original_policy'] = 'no'
        original_state(self.lib, 'no', False)
        before = scan_tree(SOURCE, hashes=True)
        started = time.monotonic()
        copy_tree(SOURCE, self.frozen, before)
        after = scan_tree(SOURCE, hashes=True)
        copied = scan_tree(self.frozen, hashes=True)
        require(before == after and content_tree(before) == content_tree(copied))
        self.original_manifest = before
        file_count = sum(r['kind'] == 'file' for r in before.values())
        self.write('cold-manifest.json', {'entries': before, 'file_count': file_count,
                                         'bytes': sum(r['bytes'] for r in before.values()),
                                         'copy_seconds': time.monotonic() - started,
                                         'copy_verified_at_unix': time.time(),
                                         'copy_role': 'exporter-working-copy',
                                         'exporter_may_change_working_copy_physically': True,
                                         'original_source_is_preserved_asset': str(SOURCE),
                                         'physical_immutability_of_working_copy_claimed': False})
        self.save('cold-copy-verified', file_count=file_count,
                  storage_bytes=sum(r['bytes'] for r in before.values()))

    def export(self):
        self.save('exporter-create-attempt')
        self.create_attempted = True
        result = checked(self.lib, [DOCKER, 'create', '--pull', 'never', '--name', EXPORTER,
            '--label', OWNER_KEY + '=' + self.nonce, '--network', 'none', '--restart', 'no',
            '--log-driver', 'none', '--ulimit', 'nofile=65536:65536',
            '--entrypoint', '/qdrant/qdrant', '--workdir', '/qdrant',
            '--env', 'QDRANT__STORAGE__STORAGE_PATH=/qdrant/storage',
            '--env', 'QDRANT__STORAGE__SNAPSHOTS_PATH=/qdrant/snapshots',
            '--mount', 'type=bind,src=' + str(self.frozen) + ',dst=/qdrant/storage',
            '--mount', 'type=bind,src=' + str(self.snapshots) + ',dst=/qdrant/snapshots',
            self.lib['IMAGE'], '--disable-telemetry']).decode().strip()
        require(id_valid(result) and self.own_exporter(result)['Id'] == result)
        self.container = result
        self.write('exporter-id.json', {'id': result})
        stream = self.logfile('logs/exporter.log')
        self.attach = subprocess.Popen([DOCKER, '--context', 'colima', 'start', '-a', result],
            env=ENV, stdin=subprocess.DEVNULL, stdout=stream, stderr=stream)
        self.write('exporter-client-pid.json', {'pid': self.attach.pid})
        self.lib['ready']('reference', result, self.attach)
        self.save('exporter-ready')
        snapshot = self.lib['api']('reference', result, 'POST', '/snapshots?wait=true')
        name = snapshot['name']
        require(isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9_.-]+\.snapshot', name)
                is not None and '..' not in name)
        path = self.snapshots / name
        info = regular(path)
        require(info.st_size > 0)
        self.snapshot = path
        self.snapshot_sha = digest(path)
        self.write('final-snapshot.json', {'path': str(path), 'sha256': self.snapshot_sha,
                                          'bytes': info.st_size})
        self.save('final-snapshot-created', snapshot_bytes=info.st_size)

    def compare(self):
        data_boundary()
        require(not os.path.lexists(DATA))
        root_and_configs()
        self.lib['ports_free']()
        stream = self.logfile('logs/native.log')
        data_boundary()
        self.native = subprocess.Popen([str(NATIVE / 'bin/qdrant-1.12.4'), '--config-path',
            str(VERIFY_CONFIG), '--storage-snapshot', str(self.snapshot), '--disable-telemetry'],
            cwd=NATIVE, env=ENV, stdin=subprocess.DEVNULL, stdout=stream, stderr=stream,
            preexec_fn=self.lib['native_child_limits'])
        self.write('native-pid.json', {'pid': self.native.pid})
        self.lib['ready']('native', self.container, self.native)
        self.lib['verify_native_listeners'](self.native)
        api = self.lib['api']
        names = [sorted(row['name'] for row in api(kind, self.container, 'GET', '/collections')['collections'])
                 for kind in ('reference', 'native')]
        require(names[0] == names[1] == sorted(self.preparation['baseline']))
        aliases = [api(kind, self.container, 'GET', '/aliases')['aliases']
                   for kind in ('reference', 'native')]
        require(sorted(aliases[0], key=canon) == sorted(aliases[1], key=canon))
        frozen_rows = {}
        self.results = []
        for name in names[0]:
            hashed = hashlib.sha256(name.encode()).hexdigest()
            self.save('collection-compare', collection_hashed_id=hashed)
            left, count, value, samples = self.lib['inventory']('reference', self.container, name)
            right, other_count, other_value, _ = self.lib['inventory']('native', self.container, name)
            require(left == right and count == other_count and value == other_value)
            require(left == self.preparation['baseline'][name]['schema'])
            queries = self.lib['vector_queries'](samples)
            ties = self.lib['search_compare'](self.container, name, queries)
            frozen_rows[name] = {'schema': left, 'count': count}
            self.results.append({'name': name, 'collection_hashed_id': hashed, 'count': count,
                                 'digest': value, 'digest_match': True,
                                 'search_match': True if queries else None, 'tie_count': ties})
        self.write('comparison-private.json', {'collections': self.results,
                                               'rows': frozen_rows, 'aliases': aliases[0]})
        expected_relation = self.preparation['relation']
        for index in range(3):
            meta = redis_meta(self.lib)
            require(meta == self.preparation['meta'])
            relation = relations(meta, frozen_rows)
            require(relation == expected_relation)
            self.write('redis-observation-%d.json' % index, {'meta': meta, 'relation': relation})
            if index < 2:
                time.sleep(2)
        self.rows = frozen_rows
        self.save('frozen-native-equivalence-verified', collection_count=len(self.results),
                  point_count=sum(r['count'] for r in self.results))

    def cleanup(self):
        ok = True
        forced = False
        unknown = False
        if self.native is not None:
            try:
                if self.native.poll() is None:
                    self.native.terminate()
                    try:
                        self.native.wait(timeout=30)
                    except subprocess.TimeoutExpired:
                        forced = True
                        if self.native.poll() is None:
                            self.native.kill()
                        self.native.wait(timeout=10)
                self.state['native_exit'] = self.native.poll()
                ok = ok and self.native.poll() == 0
            except Exception:
                ok = False
        if self.create_attempted and self.container is None:
            unknown = True
            try:
                meta = self.own_exporter(EXPORTER)
                self.container = meta['Id']
                self.write('recovered-exporter-id.json', {'id': self.container})
            except Exception:
                pass
        if self.container is not None:
            try:
                self.own_exporter(self.container)
                checked(self.lib, [DOCKER, 'stop', '--time', '20', self.container])
                final = self.own_exporter(self.container)['State']
                self.state['exporter_exit'] = final['ExitCode']
                self.state['exporter_oom'] = bool(final['OOMKilled'])
                forced = forced or final['ExitCode'] == 137 or bool(final['OOMKilled'])
                ok = ok and not final['Running'] and final['ExitCode'] == 0 and not final['OOMKilled']
                checked(self.lib, [DOCKER, 'rm', self.container])
                unknown = False
                self.container = None
                self.create_attempted = False
            except Exception:
                ok = False
        if self.attach is not None:
            try:
                try:
                    self.attach.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.state['attach_client_forced'] = True
                    ok = False
                    if self.attach.poll() is None:
                        self.attach.terminate()
                    try:
                        self.attach.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        if self.attach.poll() is None:
                            self.attach.kill()
                        self.attach.wait(timeout=5)
                self.state['attach_exit'] = self.attach.poll()
                ok = ok and self.attach.poll() == 0
            except Exception:
                ok = False
        for stream in self.logs:
            try:
                stream.close()
            except Exception:
                ok = False
        try:
            self.lib['ports_free']()
        except Exception:
            ok = False
        self.state.update(cleanup_ok=ok and not unknown and not forced,
                          forced_termination=forced, cleanup_unresolved=unknown)
        return self.state['cleanup_ok']

    def retire_vm(self):
        require(self.state['cleanup_ok'])
        require(scan_tree(SOURCE, hashes=True) == self.original_manifest)
        self.write('source-preservation-after-exporter.json', {
            'source': str(SOURCE), 'identity_and_sha256_match': True,
            'verified_at_unix': time.time(),
            'working_copy_physical_immutability_claimed': False})
        self.state['original_source_preserved_after_exporter'] = True
        require(redis_meta(self.lib) == self.preparation['meta'])
        old = original_state(self.lib, 'no', False)
        require(old['State']['ExitCode'] == 0 and not old['State']['OOMKilled'])
        self.write('retired-container-before-vm-stop.json', old)
        self.lib['ports_free']()
        self.save('colima-stop-attempt')
        checked(self.lib, [COLIMA, 'stop'], timeout=180)
        status = command(self.lib, [COLIMA, 'status'])
        require(status.returncode != 0 and any(token in (status.stdout + status.stderr).lower()
                for token in (b'not running', b'stopped')))
        ports(self.lib, empty=True, include_dns=True)
        self.save('colima-stopped-and-ports-free')
        require(override(disabled(self.lib, 'gui/501'), GUI_LABEL) is True)
        regular(AGENT, uid=501, expected=AGENT_SHA)
        require(digest(self.work / 'colima-agent-original.plist') == AGENT_SHA)
        self.save('gui-bootout-attempt')
        checked(self.lib, ['/bin/launchctl', 'bootout', 'gui/501/' + GUI_LABEL])
        gone = command(self.lib, ['/bin/launchctl', 'print', 'gui/501/' + GUI_LABEL])
        require(gone.returncode != 0 and ('Could not find service "' + GUI_LABEL + '"').encode()
                in gone.stderr)
        target = self.work / 'colima-disabled.plist'
        require(not os.path.lexists(target))
        regular(AGENT, uid=501, expected=AGENT_SHA)
        os.rename(AGENT, target)
        os.chmod(target, 0o600)
        regular(target, uid=501, mode=0o600, expected=AGENT_SHA)
        require(not os.path.lexists(AGENT))
        self.save('gui-agent-preserved-after-vm-stop')

    def receipt(self):
        root_and_configs()
        no_system(self.lib)
        self.lib['ports_free']()
        ports(self.lib, empty=True, include_dns=True)
        require(self.native is not None and self.native.poll() == 0)
        info = DATA.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == 501)
        require(all(not p.is_symlink() for p in DATA.parents))
        require(digest(self.snapshot) == self.snapshot_sha)
        require(override(disabled(self.lib, 'gui/501'), GUI_LABEL) is True)
        require(not os.path.lexists(AGENT))
        require(self.state['cleanup_ok'])
        receipt = {
            'snapshot_path': str(self.snapshot), 'snapshot_sha256': self.snapshot_sha,
            'collections': self.results, 'rows': self.rows,
            'old_container_id': OLD_ID, 'old_image_id': self.lib['IMAGE'],
            'original_restart_policy': self.preparation['old']['HostConfig']['RestartPolicy'],
            'retired_restart_policy': 'no', 'restore_original_policy_on_rollback': True,
            'old_vm_and_data_retained': True, 'retention_minimum_days': 14,
            'source_identity_and_hash_rechecked_after_exporter':
                self.state['original_source_preserved_after_exporter'],
            'cold_copy_role': 'exporter-working-copy',
            'cold_copy_physical_immutability_claimed': False,
            'actual_publication_time': None, 'retention_starts_from_actual_publication': True,
            'deletion_requires_separate_approval': True,
            'root_plist_sha256': ROOT_SHA, 'production_config_sha256': PRODUCTION_SHA,
            'production_data': str(DATA), 'production_started': False,
            'redis_multiple_observations_matched': True,
            'atomicity_or_no_inflight_writes_proven': False,
            'user_sudo_bootstrap_required': True,
        }
        self.write('ready-receipt.json', receipt)
        self.save('READY_FOR_USER_SUDO_BOOTSTRAP', ready_for_user_sudo=True)

    def failure_observation(self):
        observation = {'observed': False,
                       'last_known_policy': self.state.get('last_known_original_policy',
                                                            'unless-stopped')}
        try:
            old = inspect(self.lib, OLD_ID)
            require(old['Id'] == OLD_ID and old['Image'] == self.lib['IMAGE'])
            observation = {'observed': True, 'running': old['State']['Running'],
                           'exit_code': old['State']['ExitCode'], 'oom': old['State']['OOMKilled'],
                           'restart_policy': old['HostConfig']['RestartPolicy']['Name']}
            self.write('failure-original-inspect.json', old)
        except Exception:
            pass
        observation['cold_copy_allowed'] = (observation.get('observed') is True
            and observation.get('running') is False and observation.get('exit_code') == 0
            and observation.get('oom') is False)
        observation['automatic_original_restart_or_force_kill'] = False
        observation['restart_no_may_remain'] = (self.state.get('restart_update_attempted') is True
                                                 and not observation['observed'])
        self.write('failure-original-state.json', observation)
        self.state['original_observation'] = observation
        self.save('failed-original-state-recorded', original_observed=observation['observed'],
                  original_running=observation.get('running') is True,
                  original_policy_no=observation.get('restart_policy') == 'no',
                  restart_no_may_remain=observation['restart_no_may_remain'],
                  cold_copy_allowed=observation['cold_copy_allowed'])


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(json.dumps({'phase': 'no-execution-requested', 'service_changes': False}))
        return 0
    if args not in (['--execute'], ['--preflight']):
        print(json.dumps({'phase': 'invalid-arguments', 'service_changes': False}))
        return 2
    transition = None
    succeeded = False
    try:
        preparation = preflight()
        if args == ['--preflight']:
            print(json.dumps({'phase': 'preflight-passed', 'service_changes': False,
                              'collection_count': len(preparation['baseline']),
                              'storage_files': preparation['storage_files'],
                              'storage_bytes': preparation['storage_bytes']}))
            return 0
        transition = Transition(preparation)
        transition.setup()
        transition.disable_gui()
        transition.freeze()
        transition.export()
        transition.compare()
        require(transition.cleanup())
        transition.save('own-test-processes-cleanly-stopped')
        transition.retire_vm()
        transition.receipt()
        succeeded = True
    except (Exception, KeyboardInterrupt) as error:
        if transition is not None:
            transition.state['errorclass'] = type(error).__name__
            transition.state['ready_for_user_sudo'] = False
        print(json.dumps({'phase': 'failed', 'ready_for_user_sudo': False,
                          'errorclass': type(error).__name__}), flush=True)
    finally:
        if transition is not None:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            needs_cleanup = (transition.container is not None or transition.create_attempted
                or any(p is not None and p.poll() is None for p in (transition.native, transition.attach)))
            if needs_cleanup or transition.state['cleanup_ok'] is None:
                if not transition.cleanup():
                    succeeded = False
                    transition.state['ready_for_user_sudo'] = False
            if transition.created:
                try:
                    if not succeeded:
                        transition.failure_observation()
                    transition.save('complete' if succeeded else 'failed-state-preserved')
                except Exception:
                    succeeded = False
                    print(json.dumps({'phase': 'state-save-failed', 'ready_for_user_sudo': False}))
    return 0 if succeeded else 1


if __name__ == '__main__':
    def interrupted(signum, frame):
        raise InterruptedError('task interrupted')

    signal.signal(signal.SIGTERM, interrupted)
    sys.exit(main())
