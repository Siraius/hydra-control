"""Find the mouse and exchange raw 90-byte reports with it through hidraw."""
import fcntl
import os
from pathlib import Path

VENDOR = 0x1532
# product id -> (label, USB interface that normally accepts settings)
PRODUCTS = {0x00E7: ("Cable", 0), 0x00E8: ("Wireless", 3)}
REPORT_LEN = 90


def _ioc(number, length):
    """_IOC(_IOC_READ | _IOC_WRITE, 'H', number, length) from linux/hidraw.h."""
    return (3 << 30) | (length << 16) | (ord("H") << 8) | number


class HidrawTransport:
    def __init__(self, path, connection):
        self.path = str(path)
        self.connection = connection
        self._fd = os.open(self.path, os.O_RDWR | os.O_CLOEXEC)

    def send(self, report):
        buf = bytearray(b"\0" + bytes(report))  # leading byte: report id 0
        fcntl.ioctl(self._fd, _ioc(0x06, len(buf)), buf, True)

    def receive(self):
        buf = bytearray(REPORT_LEN + 1)
        n = fcntl.ioctl(self._fd, _ioc(0x07, len(buf)), buf, True)
        return bytes(buf[1:n])

    def close(self):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None


def find_nodes(sys_root="/sys/class/hidraw", dev_root="/dev"):
    """Return [(path, connection label)] best candidate first; cable before wireless."""
    found = []
    root = Path(sys_root)
    for entry in sorted(root.iterdir()) if root.is_dir() else []:
        try:
            uevent = (entry / "device" / "uevent").read_text()
            hid_id = next(l for l in uevent.splitlines() if l.startswith("HID_ID="))
            _bus, vendor, product = (int(p, 16) for p in hid_id[7:].split(":"))
        except (OSError, StopIteration, ValueError):
            continue
        if vendor != VENDOR or product not in PRODUCTS:
            continue
        label, preferred = PRODUCTS[product]
        try:
            iface_dir = (entry / "device").resolve().parent
            iface = int((iface_dir / "bInterfaceNumber").read_text(), 16)
        except (OSError, ValueError):
            iface = -1
        order = (label != "Cable", iface != preferred, iface)
        found.append((order, Path(dev_root) / entry.name, label))
    return [(path, label) for _order, path, label in sorted(found)]
