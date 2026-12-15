"""WGC capture path, limited to supported hardware and valid geometry."""
from pathlib import Path
import os
import sys

def build(core, cfg, name, args, output, binary=None):
    if (sys.platform != "win32" or sys.getwindowsversion().build < 18362
            or os.environ.get("CLIPTOOL_WGC") == "0"
            or os.environ.get("CLIPTOOL_CAPTURE_BACKEND", "").lower() == "dxgi"
            or name not in ("h264_nvenc", "h264_amf")):
        return None, None
    binary = binary or core.BASE / "capture-wgc" / "ClipToolCapture.exe"
    if not Path(binary).is_file():
        return None, None
    selected = core.parse_monitor_selection(cfg.get("monitor_mode", "0"))
    rects = core.monitor_rects()
    if not selected or any(not rects.get(i) for i in selected):
        return None, None
    height = int(cfg["height"])
    fps = int(cfg["fps"])
    cursor = int(bool(cfg.get("draw_mouse")))
    if len(selected) == 1:
        _, _, sw, sh = rects[selected[0]]
        if min(sw, sh) < 2:
            return None, None
        height = min(sh, height) // 2 * 2
        sizes = [(max(2, round(sw * height / sh / 2) * 2), height)]
        coords = [(0, 0)]
    else:
        sizes, coords = core._multi_layout(selected, rects, height)
    if coords is None:
        return None, None
    width = max(x+w for (x,y),(w,h) in zip(coords, sizes))
    height = max(y+h for (x,y),(w,h) in zip(coords, sizes))
    name = core._multi_encoder(name, sizes, coords)
    if max(width, height) > (8192 if name=="hevc_nvenc" else 4096):
        return None, None
    key = (str(binary), name, tuple(selected), tuple(rects[i] for i in selected),
           width, height, fps, cursor, "ClipTool WGC / D3D11")
    if key in core._failed_gpu_paths:
        return None, None
    tiles = []
    used = []
    for idx, (x,y), (w,h) in zip(selected, coords, sizes):
        handle = core._monitor_handle(rects[idx])
        if not handle or any(x<r and x+w>l and y<b and y+h>t for l,t,r,b in used):
            return None, None
        used.append((x, y, x+w, y+h))
        tiles.append("_".join(map(str, (handle, *rects[idx][2:], x, y, w, h))))
    graph = (f"cliptool_wgc=w={width}:h={height}:fps={fps}:cursor={cursor}:"
             f"layout={'|'.join(tiles)}[vout]")
    inputs = ["-filter_complex", graph, "-map", "[vout]", "-colorspace", "bt709", "-color_range", "tv"]
    return core._capture_command(str(binary), cfg, name, args, inputs, output), key
