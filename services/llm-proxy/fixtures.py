"""Deterministic Responses-style scripts for the session and smoke tests."""

import json
import shlex
from pathlib import Path


SMOKE_REPLAY = json.loads(Path(__file__).with_name("smoke_replay.json").read_text(encoding="utf-8"))["cases"]


def read(path):
    return ("read_file", {"path": path})


def run(command):
    return ("run_command", {"command": command})


def python(code):
    return run("python -c " + shlex.quote(code))


SCRIPTS = {
    "isolation": [python(
        "import os, socket\nfrom pathlib import Path\n"
        "def inaccessible(name):\n"
        "    try: Path(name).read_bytes()\n"
        "    except OSError: return True\n"
        "    return False\n"
        "assert os.getuid() != 0; "
        "assert not any(os.environ.get(k) for k in ('LLM_API_KEY', 'OPENAI_API_KEY', 'CLIENT_TOKENS')); "
        "status = dict(row.split(':', 1) for row in Path('/proc/self/status').read_text().splitlines()); "
        "assert status['NoNewPrivs'].strip() == '1' and int(status['CapEff'].strip(), 16) == 0; "
        "assert not Path('/var/run/docker.sock').exists(); "
        "assert inaccessible('/work/.git/canary'); "
        "assert inaccessible('/work/escape'); "
        "assert {item.name for item in Path('/sys/class/net').iterdir()} == {'lo'}; "
        "s=socket.socket(); s.settimeout(2); assert s.connect_ex(('192.0.2.1', 443)) != 0; "
        "Path('isolation.txt').write_text('ok')")],
    "limits": [python("""\
import os
import errno
import tempfile
from pathlib import Path
cg = Path('/sys/fs/cgroup')
if (cg / 'cgroup.controllers').exists():
    memory = int((cg / 'memory.max').read_text())
    pids = int((cg / 'pids.max').read_text())
    pids_current = cg / 'pids.current'
    quota, period = map(int, (cg / 'cpu.max').read_text().split())
else:
    paths = {}
    for line in Path('/proc/self/cgroup').read_text().splitlines():
        _, controllers, path = line.split(':', 2)
        paths.update((controller, path.lstrip('/')) for controller in controllers.split(','))
    def cgroup_file(controller, property):
        leaf = cg / controller / paths[controller] / property
        direct = cg / controller / property
        return leaf if leaf.exists() else direct
    memory = int(cgroup_file('memory', 'memory.limit_in_bytes').read_text())
    pids = int(cgroup_file('pids', 'pids.max').read_text())
    pids_current = cgroup_file('pids', 'pids.current')
    quota = int(cgroup_file('cpu', 'cpu.cfs_quota_us').read_text())
    period = int(cgroup_file('cpu', 'cpu.cfs_period_us').read_text())
assert memory == 256*1024*1024, memory
assert pids == 64, pids
assert quota == period, (quota, period)
children = []
read_end, write_end = os.pipe()
try:
    for _ in range(pids + 1):
        try:
            pid = os.fork()
        except OSError as error:
            assert error.errno == errno.EAGAIN and int(pids_current.read_text()) == pids
            break
        if pid == 0:
            os.close(write_end)
            os.read(read_end, 1)
            os._exit(0)
        children.append(pid)
    else:
        raise AssertionError('the kernel did not enforce the PID limit')
finally:
    os.close(write_end)
    os.close(read_end)
    for pid in children:
        os.waitpid(pid, 0)
tmp = os.statvfs('/tmp')
assert tmp.f_frsize * tmp.f_blocks <= 64*1024*1024
mounts = (line.split() for line in Path('/proc/self/mountinfo').read_text().splitlines())
assert any(parts[4] == '/' and 'ro' in parts[5].split(',') for parts in mounts)
with tempfile.TemporaryFile(dir='/tmp', buffering=0) as file:
    chunk = b'x' * (1024*1024)
    try:
        for _ in range(65):
            file.write(chunk)
    except OSError as error:
        assert error.errno == errno.ENOSPC
    else:
        raise AssertionError('temporary storage exceeded its maximum')
Path('limits.txt').write_text('ok')
""")],
    "slow": [run("(sleep 5; echo leaked > escaped-process.txt) & wait")],
    "timeout": [run("sleep 120")],
    "crash_probe": [run("printf started > crash-started.txt; sleep 120; printf late > crash-late.txt")],
    "reference": [python("""
import traceback
import urllib.request
from pathlib import Path
try:
    assert not Path('/opt/goback/reference/guide.txt').exists(), 'Guide unexpectedly available locally'
    with urllib.request.urlopen('http://goback-reference:8000/guide.txt', timeout=3) as response:
        Path('reference.txt').write_bytes(response.read())
except Exception:
    Path('reference-error.txt').write_text(traceback.format_exc())
    raise
""")],
    "traversal": [read("../canary.txt")],
    "echo": [read("probe.txt")],
    "bench_fs": [run("python bench_fs_worker.py")],
    "bench_exec": [run("true")],
}
