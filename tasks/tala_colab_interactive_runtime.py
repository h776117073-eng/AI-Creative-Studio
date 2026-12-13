#!/usr/bin/env python3
"""Start a dedicated CPU-first Colab Blender GUI session for Tala. Never touches other sessions."""
import os, sys, time, json, shutil, subprocess, urllib.request, platform, socket, threading
from pathlib import Path

SESSION_ROOT = Path("/content/tala_interactive_colab_20261213")
if SESSION_ROOT.exists():
    raise RuntimeError(f"Refusing to overwrite existing workspace: {SESSION_ROOT}")
SESSION_ROOT.mkdir(parents=True)

# Colab CLI disconnects silent jobs; keep a lightweight heartbeat during downloads and installs.
_hb_stop = threading.Event()
def _heartbeat():
    while not _hb_stop.wait(12):
        print("[heartbeat] Tala Blender setup still running.", flush=True)
threading.Thread(target=_heartbeat, daemon=True).start()

def run(cmd, **kwargs):
    print("$", " ".join(map(str, cmd)), flush=True)
    p = subprocess.run(cmd, text=True, capture_output=True, **kwargs)
    if p.stdout:
        print(p.stdout[-5000:], flush=True)
    if p.returncode:
        if p.stderr:
            print(p.stderr[-8000:], flush=True)
        raise RuntimeError(f"Command failed ({p.returncode}): {' '.join(map(str, cmd))}")
    if p.stderr:
        # Preserve useful diagnostics without dumping long apt progress streams.
        tail = p.stderr[-1500:]
        if tail.strip():
            print(tail, flush=True)
    return p

def download(url, target):
    target = Path(target)
    print("DOWNLOAD_START", target.name, url, flush=True)
    last = {"pct": -10}
    def hook(blocks, block_size, total):
        if total > 0:
            pct = min(100, int(blocks * block_size * 100 / total))
            if pct >= last["pct"] + 10:
                last["pct"] = pct
                print("DOWNLOAD_PROGRESS", target.name, pct, flush=True)
    urllib.request.urlretrieve(url, target, reporthook=hook)
    if not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError(f"Download failed or produced an empty file: {target}")
    print("DOWNLOAD_DONE", target.name, target.stat().st_size, flush=True)
    return target

try:
    print("TALA_COLAB_RUNTIME_PREFLIGHT")
    print("Platform:", platform.platform())
    print("Python:", sys.version.split()[0])
    print("CPU cores:", os.cpu_count())
    print("Free disk bytes:", shutil.disk_usage("/content").free)
    gpu = subprocess.run(["bash", "-lc", "nvidia-smi"], capture_output=True, text=True)
    print("GPU:", gpu.stdout[:2000] if gpu.returncode == 0 else "No GPU attached; CPU-first session.")

    # Dedicated workspace only. No global process/session stop commands.
    run(["apt-get", "update", "-qq"])
    run(["apt-get", "install", "-y", "-qq",
         "xvfb", "x11vnc", "openbox", "novnc", "websockify", "xauth",
         "libxi6", "libxxf86vm1", "libxfixes3", "libxrender1", "libgl1",
         "libglu1", "libxkbcommon0", "libsm6", "libegl1", "libglx0",
         "libglvnd0", "libgl1-mesa-dri", "curl", "git"])

    # Fetch only the exact source asset and Tala reference files; no sparse Git checkout.
    base = "https://raw.githubusercontent.com/h776117073-eng/AI-Creative-Studio/main/"
    source_blend = download(base + "outputs/character_3d_rigged/rigged/character_rigged.blend",
                            SESSION_ROOT / "character_rigged.blend")
    setup_script = download(base + "tala_character/interactive_sculpt_workspace.py",
                            SESSION_ROOT / "interactive_sculpt_workspace.py")
    refs = SESSION_ROOT / "references"
    refs.mkdir()
    ref_names = ("tala_front_apose.jpg",
                 "tala_identity_reference.webp",
                 "tala_neutral_geometry_reference.webp")
    ref_paths = {
        "tala_front_apose.jpg": "assets/tala_front_apose.jpg",
        "tala_identity_reference.webp": "assets/tala_character_references/tala_identity_reference.webp",
        "tala_neutral_geometry_reference.webp": "assets/tala_character_references/tala_neutral_geometry_reference.webp",
    }
    for name in ref_names:
        download(base + ref_paths[name], refs / name)

    if source_blend.stat().st_size < 1_000_000:
        raise RuntimeError("The original Tala BLEND file did not download completely.")

    blender_root = SESSION_ROOT / "blender-4.2.3-linux-x64"
    blender = blender_root / "blender"
    if not blender.exists():
        archive = download(
            "https://download.blender.org/release/Blender4.2/blender-4.2.3-linux-x64.tar.xz",
            SESSION_ROOT / "blender-4.2.3-linux-x64.tar.xz")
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
        print("PROCESS_STARTED", name, p.pid, flush=True)
        return p

    start("xvfb", ["Xvfb", display, "-screen", "0", "1600x1000x24", "-ac"])
    start("openbox", ["openbox"])
    start("x11vnc", ["x11vnc", "-display", display, "-forever", "-shared",
                     "-localhost", "-nopw", "-rfbport", "5900"])
    start("websockify", ["websockify", "--web=/usr/share/novnc", "0.0.0.0:8765", "localhost:5900"])

    gui_log = open(SESSION_ROOT / "blender_gui.log", "w")
    blender_gui = subprocess.Popen(
        [str(blender), "--window-geometry", "1600", "1000", "0", "0", str(working_blend)],
        stdout=gui_log, stderr=subprocess.STDOUT, env=gui_env, start_new_session=True)
    time.sleep(8)
    if blender_gui.poll() is not None:
        raise RuntimeError("Blender GUI exited during startup; inspect blender_gui.log.")
    processes["blender_gui"] = {"pid": blender_gui.pid, "log": str(SESSION_ROOT / "blender_gui.log")}
    print("PROCESS_STARTED", "blender_gui", blender_gui.pid, flush=True)

    # Verify the local noVNC web endpoint before declaring the runtime ready.
    for _ in range(15):
        try:
            with socket.create_connection(("127.0.0.1", 8765), timeout=2):
                break
        except OSError:
            time.sleep(1)
    else:
        raise RuntimeError("noVNC port 8765 did not start.")
    import urllib.request as _url
    with _url.urlopen("http://127.0.0.1:8765/vnc.html", timeout=15) as response:
        if response.status != 200:
            raise RuntimeError(f"Local noVNC returned HTTP {response.status}")

    status = {
        "status": "TALA_INTERACTIVE_BLENDER_READY",
        "session_workspace": str(SESSION_ROOT),
        "working_blend": str(working_blend),
        "working_blend_bytes": working_blend.stat().st_size,
        "blender_version": version.stdout.splitlines()[0],
        "references": [p.name for p in refs.iterdir()],
        "display": display,
        "novnc_port": 8765,
        "processes": processes,
        "source_preserved": True,
        "other_sessions_touched": False,
    }
    (SESSION_ROOT / "runtime_status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
    print("TALA_INTERACTIVE_BLENDER_READY")
    print(json.dumps(status, indent=2), flush=True)
finally:
    _hb_stop.set()
