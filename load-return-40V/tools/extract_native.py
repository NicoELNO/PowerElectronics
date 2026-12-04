"""Export all adaptive samples of J2/OV/latch and a 100-ns engineering-view trace."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from raw_reader import header, iter_native

root = Path(__file__).resolve().parent
ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--case", type=Path, default=root / "native54")
ap.add_argument("--preview-until-ms", type=float)
ap.add_argument("--follow", action="store_true", help="Consume adaptive data as the native solver writes it, then authenticate its terminal record")
a = ap.parse_args()
if a.follow and a.preview_until_ms:
    ap.error("--follow and --preview-until-ms record different scopes")
d = a.case.resolve()
raw = d / "native.raw"
output = d / "preview" if a.preview_until_ms else d
output.mkdir(exist_ok=True)
cfg = json.loads((d / "conditions.json").read_text())
size = raw.stat().st_size
offset, names, ndeclared = header(raw)
idx = {name: k for k, name in enumerate(names)}
first = []
uniform = []
last = None
next_grid = 1
rows = 0
step = 1e-7
all_names = ["t_s", "j2_V", "latch_V", "ov_vgs_V", "choke_A", "command_V", "bus_V", "servo_V",
             "ov_comparator_V", "ov_differential_V", "ov_sink_A", "led_A", "primary_guard_V", "command_memory_V"]
for block in iter_native(raw, limit_bytes=size, follow_log=d / "case.log" if a.follow else None):
    endpoint = a.preview_until_ms * 1e-3 if a.preview_until_ms else np.inf
    done = block[-1, 0] > endpoint
    if done:
        block = block[block[:, 0] <= endpoint]
    if len(block) == 0:
        break
    x = lambda name: block[:, idx[name]]
    t = x("time")
    s0 = x("v(s0)")
    data = np.column_stack((t, x("v(out)") - s0, x("v(mem)"), x("v(fwovgate)") - s0, x("i(vprobe)"),
                            x("v(vcommand)"), x("v(bus)"), x("v(servo)") - s0, x("v(fwovout)") - s0,
                            x("v(fwovplus)") - x("v(fwovref)"), (x("v(fbk)") - x("v(fwovdrain)")) / 47.,
                            x("v(led_current_as_volts)"), x("v(guarded)"), x("v(fwcmdcap1)")))
    first.append(data[:, :4].copy())
    rows += len(t)
    if last is None:
        uniform.append(data[:1].copy())
    else:
        data = np.vstack((last, data))
    last = data[-1:].copy()
    stop_grid = int(data[-1, 0] / step) + 1
    if stop_grid > next_grid:
        grid = np.arange(next_grid, stop_grid, dtype=np.float64) * step
        uniform.append(np.column_stack([grid] + [np.interp(grid, data[:, 0], data[:, k]) for k in range(1, data.shape[1])]))
        next_grid = stop_grid
    if done:
        break
if not len(first):
    raise ValueError("No complete native samples")
core = np.concatenate(first)
del first
if uniform[-1][-1, 0] < last[0, 0]:
    uniform.append(last)
plot = np.concatenate(uniform)
del uniform
np.savez_compressed(output / "core_native.npz", **{name: core[:, k] for k, name in enumerate(all_names[:4])})
np.savez_compressed(output / "trace_100ns.npz", **{name: plot[:, k] for k, name in enumerate(all_names)})
e = float(core[-1, 0])
if a.follow:
    _, final_names, ndeclared = header(raw)
    assert final_names == names
    size = raw.stat().st_size
meta = dict(absolute_origin_s=cfg["absolute_origin_s"], restore_absolute_s=cfg["restore_absolute_s"],
            signal_columns_full_adaptive=all_names[:4], signal_columns_interpolated=all_names, gui_max_step_s=step,
            board_sha256=cfg["board_sha256"], case_sha256=cfg["case_sha256"], reference_lib_sha256=cfg["reference_lib_sha256"],
            ngspice_header_point_count=ndeclared, accepted_points=rows, true_local_end_s=e, true_absolute_end_s=e + cfg["absolute_origin_s"],
            true_after_restore_ms=1000 * (e + cfg["absolute_origin_s"] - cfg["restore_absolute_s"]),
            requested_absolute_end_s=cfg["requested_absolute_end_s"], preview=bool(a.preview_until_ms), last_values=dict(zip(all_names, last[0])),
            maxima={key: float(np.max(core[:, i])) for i, key in enumerate(all_names[:4]) if i},
            minima={key: float(np.min(core[:, i])) for i, key in enumerate(all_names[:4]) if i})
if not a.preview_until_ms:
    if ndeclared and ndeclared != rows:
        raise ValueError("Native point count differs from raw header")
    if raw.stat().st_size != size:
        raise ValueError("Simulation is still writing its native file")
    logs = (d / "case.log").read_text(encoding="latin1")
    meta["requested_end_reached"] = abs(meta["true_absolute_end_s"] - cfg["requested_absolute_end_s"]) < 1e-10
    meta["native_timestep_failure"] = "timestep too small" in logs.lower()
    for file in ("native.raw", "case.log", "case.cir", "reference.lib", "core_native.npz", "trace_100ns.npz"):
        with (d / file).open("rb") as f:
            meta["sha256_" + file] = hashlib.file_digest(f, "sha256").hexdigest()
(output / "native_receipt.json").write_text(json.dumps(meta, indent=2))
print(json.dumps({k: meta[k] for k in ["true_local_end_s", "true_absolute_end_s", "true_after_restore_ms", "accepted_points", "last_values"]}, indent=2))
