"""A simulated mouse for --demo and the tests. It speaks the real report format."""
from . import actions
from .mouse import ALL_KEYS, OK, build_report, checksum


class DemoTransport:
    connection = "Demo"
    MEMORY = 124 * 1024

    def __init__(self):
        self.asleep = False
        self.sent = []
        self.reply = bytes(90)
        special = bytes([0x07, 1, 1, 0, 0, 0, 0])
        self.buttons = {(layer, k): actions.factory(k & 0xFF) or special
                        for layer in (0, 1) for k in ALL_KEYS}
        self.macros, self.used = {}, 0  # deleted macros keep their space, as on the mouse
        self.values = {(0x00, 0x01): [1, 1], (0x07, 0x00): [0, 199], (0x07, 0x04): [0, 0],
                       (0x00, 0x05): [1], (0x00, 0x39): [3], (0x07, 0x03): [1, 0x2C],
                       (0x02, 0x30): [1, 0], (0x02, 0x16): [1, 0], (0x02, 0x17): [1, 0],
                       (0x04, 0x05): [0, 6, 64, 6, 64, 0, 0]}
        stages = [1, 3, 5]
        for i, dpi in enumerate((400, 800, 1600, 3200, 6400), 1):
            stages += [i, dpi >> 8, dpi & 255, dpi >> 8, dpi & 255, 0, 0]
        self.values[0x04, 0x06] = stages
        self.effects = {z: [3, 0, 0, 0, 0, 0, 0, 0, 0, 0] for z in (1, 4, 5)}
        self.brightness = {z: 200 for z in (1, 4, 5)}

    def send(self, report):
        self.sent.append(report)
        assert len(report) == 90 and report[88] == checksum(report)
        size, cls, cmd = report[5:8]
        args = list(report[8:88])
        if self.asleep:
            return self._answer(4, cls, cmd, size, args)
        write, key = cmd < 0x80, (cls, cmd & 0x7F)
        if key == (0x02, 0x0C):
            slot = (args[0], args[1] | args[2] << 8)
            if write:
                self.buttons[slot] = bytes(args[3:10])
            args[3:10] = self.buttons[slot]
        elif key == (0x0F, 0x02):
            if write:
                self.effects[args[1]] = args[2:12]
            args[2:12] = self.effects[args[1]]
        elif key == (0x0F, 0x04):
            if write:
                self.brightness[args[1]] = args[2]
            args[2] = self.brightness[args[1]]
        elif cls == 0x06:
            if not self._macro(cmd, args):
                return self._answer(3, cls, cmd, size, args)
        elif key in self.values:
            if write:
                self.values[key] = args[:size]
            args = self.values[key]
        else:
            return self._answer(5, cls, cmd, size, args)
        if cls == 0x0F and not write:
            args[0] = 0  # a real V3 Pro doesn't repeat the storage byte here
        self._answer(OK, cls, cmd, size, args)

    def _macro(self, cmd, args):
        mid, number = args[0] << 8 | args[1], int.from_bytes(bytes(args[2:6]), "big")
        if cmd == 0x8E:
            args[2:14] = [*self.MEMORY.to_bytes(4, "big"),
                          *(self.MEMORY - self.used).to_bytes(4, "big"), 0, 0, 0, 0]
        elif cmd == 0x08:
            if mid in self.macros:
                return False
            self.macros[mid] = bytearray(number)
            self.used += -(-number // 256) * 256
        elif mid not in self.macros:
            return False
        elif cmd == 0x88:
            args[2:6] = len(self.macros[mid]).to_bytes(4, "big")
        elif cmd == 0x89:
            args[7:7 + args[6]] = self.macros[mid][number:number + args[6]]
        elif cmd == 0x09:
            self.macros[mid][number:number + args[6]] = bytes(args[7:7 + args[6]])
        elif cmd == 0x03:
            del self.macros[mid]
        else:
            return False
        return True

    def _answer(self, status, cls, cmd, size, args):
        self.reply = bytes([status]) + build_report(cls, cmd, size, args)[1:]

    def receive(self):
        return self.reply

    def close(self):
        pass
