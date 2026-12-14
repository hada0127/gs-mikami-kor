#!/usr/bin/env python3
"""Headless libretro frontend (ctypes). No window, no audio device.

Used for QA of the PC Engine CD Korean patch: boot a CUE in a libretro core,
feed scripted input, read/poke RAM, save/load states, write PNG screenshots.
"""
import ctypes as C
from pathlib import Path

import numpy as np
from PIL import Image

ENV_GET_SYSTEM_DIR, ENV_SET_PIXEL_FORMAT, ENV_GET_VARIABLE = 9, 10, 15
ENV_GET_VARIABLE_UPDATE, ENV_GET_SAVE_DIR = 17, 31
ENV_GET_LOG_INTERFACE = 27
MEM_SYSTEM_RAM = 2
# libretro joypad ids. PCE: I = A(8), II = B(0)
JOY = {"b": 0, "y": 1, "select": 2, "start": 3, "up": 4, "down": 5, "left": 6,
       "right": 7, "a": 8, "x": 9, "l": 10, "r": 11, "i": 8, "ii": 0}


class GameInfo(C.Structure):
    _fields_ = [("path", C.c_char_p), ("data", C.c_void_p), ("size", C.c_size_t), ("meta", C.c_char_p)]


class AvInfo(C.Structure):
    _fields_ = [("base_w", C.c_uint), ("base_h", C.c_uint), ("max_w", C.c_uint), ("max_h", C.c_uint),
                ("aspect", C.c_float), ("fps", C.c_double), ("rate", C.c_double)]


class MemDesc(C.Structure):
    _fields_ = [("flags", C.c_uint64), ("ptr", C.c_void_p), ("offset", C.c_size_t), ("start", C.c_size_t),
                ("select", C.c_size_t), ("disconnect", C.c_size_t), ("len", C.c_size_t), ("addrspace", C.c_char_p)]


class MemMap(C.Structure):
    _fields_ = [("descriptors", C.POINTER(MemDesc)), ("num", C.c_uint)]


ENV_SET_MEMORY_MAPS = 36


class Variable(C.Structure):
    _fields_ = [("key", C.c_char_p), ("value", C.c_char_p)]


ENV = C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)
VID = C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)
AUD = C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t)
AUDB = C.CFUNCTYPE(None, C.c_int16, C.c_int16)
POLL = C.CFUNCTYPE(None)
INP = C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)
# retro_log_printf_t is variadic; the extra arguments are ignored (Beetle cores crash without a log callback)
LOG = C.CFUNCTYPE(None, C.c_int, C.c_char_p)
_LOG_CB = LOG(lambda level, fmt: None)


class Emu:
    def __init__(self, core, game, sysdir, options=None):
        self.core = C.CDLL(str(core))
        self.fmt = 0
        self.frame = None
        self.keys = set()
        self.nframe = 0
        self.maps = {}
        self.options = {k.encode(): v.encode() for k, v in (options or {}).items()}
        self._keep = []
        self._sysdir = C.c_char_p(str(sysdir).encode())
        self._cbs = (ENV(self._env), VID(self._video), AUDB(lambda l, r: None), AUD(lambda d, n: n),
                     POLL(lambda: None), INP(self._input))
        c = self.core
        c.retro_set_environment(self._cbs[0])
        c.retro_set_video_refresh(self._cbs[1])
        c.retro_set_audio_sample(self._cbs[2])
        c.retro_set_audio_sample_batch(self._cbs[3])
        c.retro_set_input_poll(self._cbs[4])
        c.retro_set_input_state(self._cbs[5])
        c.retro_init()
        self._path = C.c_char_p(str(game).encode())
        info = GameInfo(self._path.value, None, 0, None)
        if not c.retro_load_game(C.byref(info)):
            raise RuntimeError("retro_load_game failed")
        c.retro_get_memory_data.restype = C.c_void_p
        c.retro_get_memory_size.restype = C.c_size_t
        c.retro_serialize_size.restype = C.c_size_t
        c.retro_serialize.restype = C.c_bool
        c.retro_unserialize.restype = C.c_bool

    def _env(self, cmd, data):
        cmd &= 0xFFFF
        if cmd in (ENV_GET_SYSTEM_DIR, ENV_GET_SAVE_DIR):
            C.cast(data, C.POINTER(C.c_char_p))[0] = self._sysdir
            return True
        if cmd == ENV_GET_LOG_INTERFACE:
            C.cast(data, C.POINTER(C.c_void_p))[0] = C.cast(_LOG_CB, C.c_void_p).value
            return True
        if cmd == ENV_SET_PIXEL_FORMAT:
            self.fmt = C.cast(data, C.POINTER(C.c_uint))[0]
            return True
        if cmd == ENV_SET_MEMORY_MAPS:
            m = C.cast(data, C.POINTER(MemMap))[0]
            self.maps = {}
            for i in range(m.num):
                d = m.descriptors[i]
                self.maps[d.start] = (d.ptr, d.len)
            return True
        if cmd == ENV_GET_VARIABLE_UPDATE:
            C.cast(data, C.POINTER(C.c_bool))[0] = False
            return True
        if cmd == ENV_GET_VARIABLE:
            var = C.cast(data, C.POINTER(Variable))[0]
            val = self.options.get(var.key)
            if val is None:
                return False
            p = C.c_char_p(val)
            self._keep.append(p)
            C.cast(data, C.POINTER(Variable))[0].value = p.value
            return True
        return False

    def _video(self, data, w, h, pitch):
        if not data:
            return
        self.frame = (C.string_at(data, pitch * h), w, h, pitch)

    def _input(self, port, dev, idx, bid):
        return int(port == 0 and dev == 1 and bid in self.keys)

    def run(self, n=1, keys=()):
        self.keys = {JOY[k] for k in keys}
        for _ in range(n):
            self.core.retro_run()
            self.nframe += 1
        self.keys = set()

    def press(self, key, hold=4, after=20):
        self.run(hold, [key] if isinstance(key, str) else key)
        self.run(after)

    def image(self):
        raw, w, h, pitch = self.frame
        a = np.frombuffer(raw, dtype=np.uint8).reshape(h, pitch)
        if self.fmt == 2:
            v = a[:, :2 * w].copy().view("<u2")
            rgb = np.stack([(v >> 11 & 31) * 255 // 31, (v >> 5 & 63) * 255 // 63, (v & 31) * 255 // 31], axis=2)
        else:
            rgb = a[:, :4 * w].reshape(h, w, 4)[:, :, [2, 1, 0]]
        return Image.fromarray(rgb.astype(np.uint8))

    def shot(self, path, scale=2):
        im = self.image()
        if scale != 1:
            im = im.resize((im.width * scale, im.height * scale), Image.NEAREST)
        im.save(path)
        return path

    def ram(self, kind=MEM_SYSTEM_RAM):
        size = self.core.retro_get_memory_size(kind)
        ptr = self.core.retro_get_memory_data(kind)
        return (C.c_ubyte * size).from_address(ptr)

    def mem(self, start):
        """Live view of a mapped region: 0x1F0000 work RAM, 0x100000 CD RAM, 0xD0000 card RAM (bank*0x2000)."""
        ptr, n = self.maps[start]
        return (C.c_ubyte * n).from_address(ptr)

    def save_state(self, path=None):
        n = self.core.retro_serialize_size()
        buf = C.create_string_buffer(n)
        if not self.core.retro_serialize(buf, n):
            raise RuntimeError("serialize failed")
        data = buf.raw
        if path:
            Path(path).write_bytes(data)
        return data

    def load_state(self, src):
        data = Path(src).read_bytes() if not isinstance(src, (bytes, bytearray)) else bytes(src)
        buf = C.create_string_buffer(data, len(data))
        if not self.core.retro_unserialize(buf, len(data)):
            raise RuntimeError("unserialize failed")

    def close(self):
        self.core.retro_unload_game()
        self.core.retro_deinit()
