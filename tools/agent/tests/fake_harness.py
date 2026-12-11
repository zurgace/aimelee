"""A stand-in for Brawl Online Dolphin's harness server (protocol v1, JSON lines over TCP), with a
fake memory, for the pplus_* tests. Stdlib only."""

import json
import socket
import threading


class FakeHarness:
    """Serves one client at a time on 127.0.0.1 in a thread. `mem` is {addr: bytearray};
    `pads` records pad_set per port; `version` is what ping says; `on_frame(n)` runs when a
    frame passes (wait_frame / frame_advance), to make the fake game move."""

    def __init__(self, version=1, refuse=False):
        self.version, self.refuse = version, refuse
        self.mem = {}
        self.pads = {}
        self.log = []
        self.polls = 100
        self.paused = False
        self.on_frame = None
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def close(self):
        self.sock.close()

    def write(self, addr, data):
        self.mem[addr] = bytearray(data)

    def _read(self, addr, n):
        for base, buf in self.mem.items():
            if base <= addr and addr + n <= base + len(buf):
                return bytes(buf[addr - base:addr - base + n])
        raise ValueError(f"unmapped {addr:#x}+{n}")

    def _tick(self, n=1):
        for _ in range(n):
            self.polls += 1
            if self.on_frame:
                self.on_frame(self.polls)

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                f = conn.makefile("rwb")
                if self.refuse:
                    f.write(b'{"id": null, "ok": false, "error": "another harness client is already connected"}\n')
                    f.flush()
                    continue
                for line in f:
                    req = json.loads(line)
                    self.log.append(req)
                    try:
                        res = self._handle(req)
                        out = {"id": req["id"], "ok": True, "result": res}
                    except Exception as e:  # noqa: BLE001  (the error goes back to the client)
                        out = {"id": req["id"], "ok": False, "error": str(e)}
                    f.write(json.dumps(out).encode() + b"\n")
                    f.flush()
                    if req["cmd"] == "quit":
                        break

    def _handle(self, req):
        cmd = req["cmd"]
        if cmd == "ping":
            return {"pong": True, "version": self.version}
        if cmd == "status":
            return {"state": "paused" if self.paused else "running", "frame": self.polls,
                    "input_polls": self.polls, "game_id": "RSBE01"}
        if cmd == "read_mem":
            return {"hex": self._read(req["addr"], req["len"]).hex()}
        if cmd == "pad_set":
            self.pads[req["port"]] = req
            return {}
        if cmd == "pad_clear":
            self.pads.pop(req["port"], None)
            return {}
        if cmd == "wait_frame":
            if self.paused:
                raise ValueError("timeout")
            self._tick(max(0, req["input_polls"] - self.polls))
            return {"frame": self.polls, "input_polls": self.polls}
        if cmd == "pause":
            self.paused = True
            return {}
        if cmd == "resume":
            self.paused = False
            return {}
        if cmd == "frame_advance":
            if not self.paused:
                raise ValueError("not paused")
            self._tick(req.get("n", 1))
            return {"frame": self.polls}
        if cmd == "quit":
            return {}
        raise ValueError(f"unknown command {cmd}")
