"""Per-user state: the single-instance lock and the boxes we've paired with."""
import errno
import fcntl
import json
import os


class AlreadyRunning(Exception):
    def __init__(self, pid):
        super().__init__(pid)
        self.pid = pid


def state_dir():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser(
        "~/.local/state")
    return os.path.join(base, "onn-remote")


def boxes_path():
    return os.path.join(state_dir(), "boxes.json")


def load_boxes(path=None):
    """{address: name} of TV boxes that paired with this computer."""
    try:
        with open(path or boxes_path()) as f:
            data = json.load(f)
        return {str(k): str(v) for k, v in data.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def save_boxes(boxes, path=None):
    path = path or boxes_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(boxes, f, indent=2, sort_keys=True)
    os.replace(tmp, path)


def remember_box(address, name, path=None):
    boxes = load_boxes(path)
    if boxes.get(address) != name:
        boxes[address] = name
        save_boxes(boxes, path)


def forget_boxes(addresses, path=None):
    boxes = load_boxes(path)
    for a in addresses:
        boxes.pop(a, None)
    save_boxes(boxes, path)


def lock_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and os.path.isdir(runtime):
        return os.path.join(runtime, "onn-remote.lock")
    return f"/tmp/onn-remote-{os.getuid()}.lock"


def acquire_lock(path=None):
    """Hold an exclusive lock for this process's lifetime. Two instances
    would fight over the same BlueZ advertisement and agent."""
    path = path or lock_path()
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        if e.errno not in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
            raise
        try:
            pid = int(os.pread(fd, 32, 0).decode().strip() or 0)
        except ValueError:
            pid = 0
        os.close(fd)
        raise AlreadyRunning(pid) from None
    os.ftruncate(fd, 0)
    os.pwrite(fd, str(os.getpid()).encode(), 0)
    return fd
