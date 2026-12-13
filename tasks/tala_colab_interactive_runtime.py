#!/usr/bin/env python3
"""Start a dedicated CPU-first Colab Blender GUI session for Tala. Never touches other sessions."""
import os, sys, time, json, shutil, subprocess, urllib.request, pathlib, platform, socket
from pathlib import Path

SESSION_ROOT = Path("/content/tala_interactive_colab_20261213")
if SESSION_ROOT.exists():
    raise RuntimeError(f"Refusing to overwrite existing workspace: {SESSION_ROOT}")
SESSION_ROOT.mkdir(parents=True)
LOG = SESSION_ROOT / "runtime.log"

def run(cmd, **kwargs):
    print("$", " ".join(map(str, cmd)), flush=True)
    return subprocess.run(cmd, check=True, text=True, **kwargs)

print("TALA_COLAB_RUNTIME_PREFLIGHT")
print("Platform:", platform.platform())
print("Python:", sys.version.split()[0])
print("CPU cores:", os.cpu_count())
print("RAM bytes:", shutil.disk_usage("/content").free, "free disk bytes")
gpu = subprocess.run(["bash", "-lc", "nvidia-smi"], capture_output=True, text=True)
print("GPU:", gpu.stdout[:2000] if gpu.returncode == 0 else "No GPU attached; CPU-first session.")

# Dedicated workspace only. No global process/session stop commands.
run(["apt-get", "update", "-qq"])
run(["apt-get", "install", "-y", "-qq",
     "xvfb", "x11vnc", "openbox", "novnc", "websockify", "xauth",
     "libxi6", "libxxf86vm1", "libxfixes3", "libxrender1", "libgl1",
     "libglu1", "libxkbcommon0", "libsm6", "libegl1", "libglx0",
     "libglvnd0", "libgl1-mesa-dri", "curl", "git"])

repo = SESSION_ROOT / "AI-Creative-Studio"
run(["git", "clone", "--depth", "1", "--filter=blob:none", "--sparse",
     "https://github.com/h776117073-eng/AI-Creative-Studio.git", str(repo)])
run(["git", "-C", str(repo), "sparse-checkout", "set",
     "outputs/character_3d_rigged/rigged/character_rigged.blend",
     "assets/tala_front_apose.jpg", "assets/tala_character_references",
     "tala_character/interactive_sculpt_workspace.py"])

source_blend = repo / "outputs/character_3d_rigged/rigged/character_rigged.blend"
setup_script = repo / "tala_character/interactive_sculpt_workspace.py"
refs = SESSION_ROOT / "references"
refs.mkdir()
shutil.copy2(repo / "assets/tala_front_apose.jpg", refs / "tala_front_apose.jpg")
refs_src = repo / "assets/tala_character_references"
for name in ("tala_identity_reference.webp", "tala_neutral_geometry_reference.webp"):
    src = refs_src / name
    if src.exists():
        shutil.copy2(src, refs / name)
if not source_blend.is_file() or source_blend.stat().st_size < 1_000_000:
    raise RuntimeError("The original Tala BLEND file did not download completely.")
if not setup_script.is_file():
    raise RuntimeError("The non-destructive Blender workspace setup script is missing.")

blender_root = SESSION_ROOT / "blender-4.2.3-linux-x64"
blender = blender_root / "blender"
if not blender.exists():
    archive = SESSION_ROOT / "blender-4.2.3-linux-x64.tar.xz"
    urllib.request.urlretrieve(
        "https://download.blender.org/release/Blender4.2/blender-4.2.3-linux-x64.tar.xz",
        archive)
    run(["tar", "-xf", str(archive), "-C", str(SESSION_ROOT)])
    archive.unlink(missing_ok=True)
version = subprocess.run([str(blender), "--version"], capture_output=True, text=True, check=True)
print(version.stdout.splitlines()[0], flush=True)
if "4.2.3" not in version.stdout:
    raise RuntimeError("Unexpected Blender version.")

working_blend = SESSION_ROOT / "TALA_Sculpt_Working.blend"
prep = subprocess.run(
    [str(blender), "--background", str(source_blend),
     "--python", str(setup_script), "--",
     "--output", str(working_blend), "--references", str(refs)],
    capture_output=True, text=True)
print(prep.stdout[-6000:], flush=True)
if prep.returncode:
    print(prep.stderr[-6000:], flush=True)
    raise RuntimeError("Blender sculpt workspace preparation failed.")
if not working_blend.is_file() or working_blend.stat().st_size < 1_000_000:
    raise RuntimeError("Working BLEND copy was not created.")

display = ":99"
gui_env = os.environ.copy()
gui_env["DISPLAY"] = display
gui_env["LIBGL_ALWAYS_SOFTWARE"] = "1"
gui_env["BLENDER_USER_CONFIG"] = str(SESSION_ROOT / "blender-config")
(SESSION_ROOT / "blender-config").mkdir()
processes = {}

def start(name, cmd):
    log_path = SESSION_ROOT / f"{name}.log"
    handle = open(log_path, "w")
    p = subprocess.Popen(cmd, stdout=handle, stderr=subprocess.STDOUT,
                         env=gui_env, start_new_session=True)
    time.sleep(2)
    if p.poll() is not None:
        raise RuntimeError(f"{name} exited during startup; inspect {log_path}")
    processes[name] = {"pid": p.pid, "log": str(log_path)}
    return p

start("xvfb", ["Xvfb", display, "-screen", "0", "1600x1000x24", "-ac"])
start("openbox", ["openbox"])
start("x11vnc", ["x11vnc", "-display", display, "-forever", "-shared",
                 "-localhost", "-nopw", "-rfbport", "5900"])
start("websockify", ["websockify", "--web=/usr/share/novnc", "6080", "localhost:5900"])

gui_log = open(SESSION_ROOT / "blender_gui.log", "w")
blender_gui = subprocess.Popen(
    [str(blender), "--window-geometry", "1600", "1000", "0", "0", str(working_blend)],
    stdout=gui_log, stderr=subprocess.STDOUT, env=gui_env, start_new_session=True)
time.sleep(8)
if blender_gui.poll() is not None:
    raise RuntimeError("Blender GUI exited during startup; inspect blender_gui.log.")
processes["blender_gui"] = {"pid": blender_gui.pid, "log": str(SESSION_ROOT / "blender_gui.log")}

# Verify the local noVNC web endpoint before declaring the runtime ready.
for _ in range(10):
    try:
        with socket.create_connection(("127.0.0.1", 6080), timeout=2):
            break
    except OSError:
        time.sleep(1)
else:
    raise RuntimeError("noVNC port 6080 did not start.")

status = {
    "status": "TALA_INTERACTIVE_BLENDER_READY",
    "session_workspace": str(SESSION_ROOT),
    "working_blend": str(working_blend),
    "working_blend_bytes": working_blend.stat().st_size,
    "blender_version": version.stdout.splitlines()[0],
    "references": [p.name for p in refs.iterdir()],
    "display": display,
    "novnc_port": 6080,
    "processes": processes,
    "source_preserved": True,
    "other_sessions_touched": False,
}
(SESSION_ROOT / "runtime_status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
print("TALA_INTERACTIVE_BLENDER_READY")
print(json.dumps(status, indent=2), flush=True)
