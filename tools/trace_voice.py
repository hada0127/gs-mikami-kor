#!/usr/bin/env python3
"""Repeatable preview-menu trace with diagnostic Beetle PCE Fast."""
import argparse
import ctypes as C
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from retro import AUD, AvInfo, Emu


def trace(emu, state, out, selection, frames):
    emu.load_state(state)
    ram = emu.ram()
    cd = emu.mem(0x100000)
    samples = [0]
    pcm = bytearray()

    def audio(_data, count):
        samples[0] += count
        pcm.extend(C.string_at(_data, count * 4))
        return count

    callback = AUD(audio)
    emu._keep.append(callback)
    emu.core.retro_set_audio_sample_batch(callback)
    emu.press("i")
    emu.run(330)
    for _ in range(selection):
        emu.press("down")
    emu.shot(out / "selected.png", 1)
    baseline = bytes(ram)
    events = []
    selected = (0x10, 0x11, 0xF8, 0xFF, 0xC01, 0xC02, 0xC0A)
    previous = None
    for frame in range(frames):
        emu.run(1, ["i"] if frame < 4 else [])
        state_now = tuple(ram[x] for x in selected)
        if state_now != previous or frame % 60 == 0:
            events.append({"frame": frame, "samples": samples[0],
                           "ram": {f"{x:04x}": ram[x] for x in selected},
                           "cdram_0000_0040": bytes(cd[:0x40]).hex() if frame % 60 == 0 else None})
            previous = state_now
        if frame in (0, 60, 300, 600, 1200, frames - 1):
            emu.shot(out / f"frame-{frame:04d}.png", 1)
    (out / "trace.json").write_text(json.dumps({
        "selection": selection, "frames": frames, "samples": samples[0],
        "baseline_ram_sha256": __import__("hashlib").sha256(baseline).hexdigest(),
        "events": events,
        "core_trace": "../core-trace.log"
    }, indent=2) + "\n")
    (out / "audio.pcm").write_bytes(pcm)


def deep(emu, state, out, selection, frames):
    """Per-frame audio counts, physical access flags (1 write, 2 read), exec counts and VDC/VCE snapshots (trace2 core)."""
    emu.load_state(state)
    samples = [0]
    pcm = bytearray()

    def audio(_data, count):
        samples[0] += count
        pcm.extend(C.string_at(_data, count * 4))
        return count

    callback = AUD(audio)
    emu._keep.append(callback)
    emu.core.retro_set_audio_sample_batch(callback)
    written = np.zeros(0x200000, np.uint8)
    execd = np.zeros(0x200000, np.uint32)
    vram = np.zeros(0x10000, np.uint16)
    sat = np.zeros(0x100, np.uint16)
    pal = np.zeros(0x200, np.uint16)
    regs = np.zeros(12, np.uint16)
    ptr = lambda a: a.ctypes.data_as(C.c_void_p)
    emu.core.retro_diag_take(ptr(written), ptr(execd))
    log = {k: [] for k in ("frame", "samples", "wr_frame", "wr_addr", "wr_flag", "ex_frame", "ex_addr", "ex_count")}
    snaps = {k: [] for k in ("bat", "sat", "pal", "regs")}
    vhash = []
    script = [("i", 4), (None, 350)] + [("down", 4), (None, 20)] * selection + [("i", 4)]
    keys = [k for k, n in script for _ in range(n)] + [None] * frames
    for frame, key in enumerate(keys):
        emu.run(1, [key] if key else [])
        emu.core.retro_diag_take(ptr(written), ptr(execd))
        emu.core.retro_diag_vdc(ptr(vram), ptr(sat), ptr(pal), ptr(regs))
        w = np.flatnonzero(written)
        x = np.flatnonzero(execd)
        log["frame"].append(emu.nframe)
        log["samples"].append(samples[0])
        log["wr_frame"].append(np.full(len(w), emu.nframe, np.uint32))
        log["wr_addr"].append(w.astype(np.uint32))
        log["wr_flag"].append(written[w])
        log["ex_frame"].append(np.full(len(x), emu.nframe, np.uint32))
        log["ex_addr"].append(x.astype(np.uint32))
        log["ex_count"].append(execd[x])
        snaps["bat"].append(vram[:0x2000].copy())
        snaps["sat"].append(sat.copy())
        snaps["pal"].append(pal.copy())
        snaps["regs"].append(regs.copy())
        vhash.append(vram.copy() if frame % 30 == 0 else None)
        if frame % 30 == 0:
            emu.shot(out / f"f{emu.nframe:05d}.png", 1)
    np.savez_compressed(out / "deep.npz",
                        frame=np.array(log["frame"], np.uint32), samples=np.array(log["samples"], np.uint64),
                        wr_frame=np.concatenate(log["wr_frame"]), wr_addr=np.concatenate(log["wr_addr"]),
                        wr_flag=np.concatenate(log["wr_flag"]),
                        ex_frame=np.concatenate(log["ex_frame"]), ex_addr=np.concatenate(log["ex_addr"]),
                        ex_count=np.concatenate(log["ex_count"]),
                        bat=np.array(snaps["bat"]), sat=np.array(snaps["sat"]), pal=np.array(snaps["pal"]),
                        regs=np.array(snaps["regs"]),
                        vram_every30=np.array([v for v in vhash if v is not None]))
    np.save(out / "cdram_end.npy", np.frombuffer(bytes(emu.mem(0x100000)), np.uint8))
    (out / "audio.pcm").write_bytes(pcm)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path, default=Path(".work/voice/mednafen_pce_fast_trace_libretro.so"))
    parser.add_argument("--cue", type=Path, default=Path(".work/jp.cue"))
    parser.add_argument("--bios-dir", type=Path, default=Path(".work/system"))
    parser.add_argument("--state", type=Path, default=Path(".work/voice/research/bonus.state"))
    parser.add_argument("--out", type=Path, default=Path(".work/voice/wp1"))
    parser.add_argument("--frames", type=int, default=2100)
    parser.add_argument("--deep", type=int, nargs="*", help="selections for per-frame write/exec/VDC capture")
    parser.add_argument("--pcs", default="0xE012", help="PCE_TRACE_PCS list")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    os.environ["PCE_TRACE"] = str((args.out / "core-trace.log").resolve())
    # Syscard3 bank 0 begins with three-byte JMP vectors; $E012 is vector 6.
    os.environ["PCE_TRACE_PCS"] = args.pcs
    emu = Emu(args.core, args.cue, args.bios_dir)
    try:
        info = AvInfo()
        emu.core.retro_get_system_av_info(C.byref(info))
        (args.out / "av.json").write_text(json.dumps({"fps": info.fps, "sample_rate": info.rate}) + "\n")
        if args.deep is not None:
            for selection in args.deep:
                directory = args.out / f"deep-{selection}"
                directory.mkdir(exist_ok=True)
                deep(emu, args.state, directory, selection, args.frames)
                print(f"deep {selection}: {directory / 'deep.npz'}", flush=True)
            return
        for selection in range(4):
            directory = args.out / f"selection-{selection}"
            directory.mkdir(exist_ok=True)
            trace(emu, args.state, directory, selection, args.frames)
            print(f"selection {selection}: {args.frames} frames, {directory / 'trace.json'}", flush=True)
    finally:
        emu.close()


if __name__ == "__main__":
    main()
