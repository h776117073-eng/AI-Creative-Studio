#!/usr/bin/env python3
"""Run a repository Python task or Jupyter notebook on a remote Google Colab VM using Google's Colab CLI.

Includes a background heartbeat thread to prevent 30s silence timeouts on long-running stages
and forwards GH_TOKEN (when present in the runner environment) for GitHub Release publishing.
"""
from __future__ import annotations

import json
import os
import pathlib
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output"
RESULT_FILE = OUTPUT_DIR / "colab_result.txt"
DEFAULT_SCRIPT = ROOT / "tasks" / "current_task.py"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_result(lines: list[str]) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    RESULT_FILE.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def notebook_to_python(nb_path: pathlib.Path) -> str:
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    blocks: list[str] = [
        "import json, os, shlex, subprocess, sys",
        "_ns = {'__name__': '__main__'}",
    ]
    for idx, cell in enumerate(nb.get("cells", [])):
        if cell.get("cell_type") != "code":
            continue
        src = "".join(cell.get("source", []))
        py_lines: list[str] = []
        for line in src.splitlines():
            s = line.lstrip()
            if s.startswith("%pip "):
                args = [a for a in shlex.split(s[5:]) if a != "-q"]
                py_lines.append(f"subprocess.run([sys.executable, '-m', 'pip'] + {args!r}, check=True)")
            elif s.startswith("!"):
                py_lines.append(f"subprocess.run({s[1:]!r}, shell=True, check=True)")
            else:
                py_lines.append(line)
        cell_code = "\n".join(py_lines)
        if cell_code.strip():
            blocks.append(f"print('\\n=== EXECUTING CELL {idx} ===', flush=True)")
            blocks.append(f"exec(compile({cell_code!r}, 'cell_{idx}', 'exec'), _ns)")
    blocks.append("print('\\n=== ALL CELLS COMPLETED SUCCESSFULLY ===', flush=True)")
    return "\n".join(blocks)


def wrap_with_heartbeat_and_env(inner_code: str, forwarded_env: dict[str, str]) -> str:
    # Future imports must be at module scope. Move them ahead of the wrapper body
    # rather than indenting them inside the generated try block.
    future_imports = []
    body_lines = []
    for line in inner_code.splitlines():
        if line.lstrip().startswith("from __future__ import "):
            future_imports.append(line.strip())
        else:
            body_lines.append(line)
    future_prefix = "\\n".join(dict.fromkeys(future_imports))
    if future_prefix:
        future_prefix += "\\n"
    # Secrets are injected into the ephemeral Colab script, never printed to logs.
    env_setup = "".join(
        f"os.environ[{key!r}] = {value!r}\\n"
        for key, value in forwarded_env.items()
        if value
    )
    return (
        future_prefix
        + "import os, sys, threading\\n"
        + env_setup
        + "_stop_hb = threading.Event()\\n"
        + "def _hb():\\n"
        + "    while not _stop_hb.wait(15):\\n"
        + "        print('[heartbeat] still running...', flush=True)\\n"
        + "threading.Thread(target=_hb, daemon=True).start()\\n"
        + "try:\\n"
        + "\\n".join("    " + ln for ln in body_lines)
        + "\\nfinally:\\n"
        + "    _stop_hb.set()\\n"
    )
def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    log: list[str] = []
    started = time.monotonic()
    log.append(f"Started UTC: {utc_now()}")

    temp_script: pathlib.Path | None = None
    try:
        credential_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
        if not credential_path or not pathlib.Path(credential_path).is_file():
            raise RuntimeError(
                "GOOGLE_APPLICATION_CREDENTIALS is not set to an existing ADC JSON file. "
                "Check that the COLAB_CREDENTIALS Actions secret contains Google ADC credentials."
            )

        cli = shutil.which("colab")
        if not cli:
            raise RuntimeError(
                "Google Colab CLI executable 'colab' was not found. "
                "Install the google-colab-cli package in the workflow."
            )

        requested_path = os.environ.get("SCRIPT_PATH", "").strip()
        inline_code = os.environ.get("TASK_CODE", "")
        if requested_path:
            candidate = (ROOT / requested_path).resolve()
            if candidate == ROOT or ROOT not in candidate.parents:
                raise ValueError("script_path must resolve to a file inside this repository.")
            if not candidate.is_file() or candidate.suffix.lower() not in {".py", ".ipynb"}:
                raise FileNotFoundError(f"script_path must name an existing .py or .ipynb file: {requested_path}")
            if candidate.suffix.lower() == ".ipynb":
                raw_code = notebook_to_python(candidate)
            else:
                raw_code = candidate.read_text(encoding="utf-8")
            task_label = str(candidate.relative_to(ROOT))
        elif inline_code.strip():
            raw_code = inline_code
            task_label = "workflow_dispatch.task_code"
        elif DEFAULT_SCRIPT.is_file():
            raw_code = DEFAULT_SCRIPT.read_text(encoding="utf-8")
            task_label = "tasks/current_task.py"
        else:
            raise FileNotFoundError("No task_code or script_path was supplied and tasks/current_task.py is missing.")

        forwarded_env = {
            "GH_TOKEN": os.environ.get("GH_TOKEN", "").strip() or os.environ.get("GITHUB_TOKEN", "").strip(),
            "CHAR_01_IMAGE_B64": os.environ.get("CHAR_01_IMAGE_B64", "").strip(),
            "CHAR_02_IMAGE_B64": os.environ.get("CHAR_02_IMAGE_B64", "").strip(),
        }
        wrapped_code = wrap_with_heartbeat_and_env(raw_code, forwarded_env)
        redaction_values = [value for value in forwarded_env.values() if value]
        fd, temp_name = tempfile.mkstemp(prefix="colab_task_", suffix=".py", dir=OUTPUT_DIR)
        os.close(fd)
        temp_script = pathlib.Path(temp_name)
        temp_script.write_text(wrapped_code, encoding="utf-8")

        timeout = int(os.environ.get("COLAB_TIMEOUT_SECONDS", "900"))
        if timeout < 30:
            timeout = 30
        gpu = os.environ.get("COLAB_GPU", "T4").strip().upper()
        allowed = {"T4", "L4", "A100", "H100"}
        if gpu not in allowed:
            raise ValueError("This production pipeline requires a GPU accelerator: T4, L4, A100, or H100.")
        fallback_order = [x.strip().upper() for x in os.environ.get("COLAB_GPU_FALLBACKS", "H100,A100,L4,T4").split(",") if x.strip()]
        gpu_candidates = []
        for candidate in [gpu] + fallback_order:
            if candidate in allowed and candidate not in gpu_candidates:
                gpu_candidates.append(candidate)


        log.extend([
            f"Task: {task_label}",
            "Requested accelerator: " + gpu,
            "GPU fallback order: " + ",".join(gpu_candidates),
            "Execution backend: official googlecolab/google-colab-cli (headless remote runtime)",
            f"Timeout seconds: {timeout}",
            "Starting remote Colab task; credentials are not written to the task output.",
            "Only GPU allocation/capacity failures may advance to the next accelerator tier.",
        ])
        print("\n".join(log), flush=True)

        try:
            # The official CLI command is "ls", not "list". This production run owns
            # the remote runtime and may stop stale sessions before acquiring a GPU.
            for pre_cmd in ([cli, "--auth=adc", "ls"], [cli, "--auth=adc", "stop"]):
                try:
                    pre = subprocess.run(pre_cmd, cwd=str(ROOT), text=True, capture_output=True, timeout=45, check=False, env=os.environ.copy())
                    print("[colab_bridge] " + " ".join(pre_cmd[1:]) + " -> rc=" + str(pre.returncode) + ": " + (pre.stdout or "").strip() + " " + (pre.stderr or "").strip(), flush=True)
                except Exception as pre_exc:
                    print("[colab_bridge] pre-cmd warning: " + str(pre_exc), flush=True)

            proc = None
            last_allocation_error = ""
            max_attempts_per_gpu = 2
            retry_wait_sec = 45
            selected_gpu = None
            for gpu_index, gpu_choice in enumerate(gpu_candidates):
                for local_attempt in range(1, max_attempts_per_gpu + 1):
                    command = [cli, "--auth=adc", "run", "--gpu", gpu_choice, str(temp_script)]
                    t_attempt = time.monotonic()
                    proc = subprocess.run(command, cwd=str(ROOT), text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False, env=os.environ.copy())
                    combined_out = (proc.stdout or "") + "\\n" + (proc.stderr or "")
                    elapsed_attempt = time.monotonic() - t_attempt
                    if proc.returncode == 0:
                        selected_gpu = gpu_choice
                        last_allocation_error = ""
                        log.append("GPU " + gpu_choice + " task completed with exit code 0.")
                        break
                    transient_allocation = any(marker.lower() in combined_out.lower() for marker in ("Service Unavailable", "Connection was lost", "Allocation refused", "no capacity", "quota exceeded", "failed to allocate", "Backend rejected accelerator", "not have quota or entitlement", "accelerator is not available"))
                    if not transient_allocation or elapsed_attempt >= 300:
                        last_allocation_error = ""
                        break
                    last_allocation_error = combined_out[-12000:]
                    if local_attempt < max_attempts_per_gpu:
                        msg = "[colab_bridge] transient allocation/transport failure on " + gpu_choice + "; retrying in " + str(retry_wait_sec) + " seconds."
                    elif gpu_index < len(gpu_candidates) - 1:
                        msg = "[colab_bridge] " + gpu_choice + " unavailable; falling back to " + gpu_candidates[gpu_index + 1] + "."
                    else:
                        msg = "[colab_bridge] all configured GPU tiers exhausted."
                    print(msg, flush=True)
                    log.append(msg)
                    try:
                        subprocess.run([cli, "--auth=adc", "stop"], cwd=str(ROOT), text=True, capture_output=True, timeout=45, check=False, env=os.environ.copy())
                    except Exception as stop_exc:
                        log.append("Runtime stop warning: " + str(stop_exc))
                    time.sleep(retry_wait_sec)
                if selected_gpu:
                    break
                if not last_allocation_error:
                    break
                if gpu_index < len(gpu_candidates) - 1:
                    log.append("Advancing after allocation-only failure to " + gpu_candidates[gpu_index + 1])
            stdout = proc.stdout or ""
            stderr = proc.stderr or ""
            for secret_value in redaction_values:
                stdout = stdout.replace(secret_value, "***REDACTED***")
                stderr = stderr.replace(secret_value, "***REDACTED***")
            if stdout:
                print("===== Colab stdout / CLI output =====", flush=True)
                print(stdout, end="" if stdout.endswith("\n") else "\n", flush=True)
                log.extend(["===== Colab stdout / CLI output =====", stdout.rstrip()])
            if stderr:
                print("===== Colab stderr =====", file=sys.stderr, flush=True)
                print(stderr, end="" if stderr.endswith("\n") else "\n", file=sys.stderr, flush=True)
                log.extend(["===== Colab stderr =====", stderr.rstrip()])
            log.append("Selected accelerator: " + str(selected_gpu or gpu))
            log.append(f"Exit code: {proc.returncode}")
            if proc.returncode != 0:
                log.append("RESULT: FAILED — Colab CLI returned a non-zero exit code.")
                raise RuntimeError(f"Colab CLI exited with code {proc.returncode}. See captured stdout/stderr above.")
            log.append("RESULT: CLI returned success. Review the captured remote output to verify task-level success.")
            return_code = 0
        except subprocess.TimeoutExpired as exc:
            out = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            for secret_value in redaction_values:
                out = out.replace(secret_value, "***REDACTED***")
                err = err.replace(secret_value, "***REDACTED***")
            log.extend(["RESULT: TIMEOUT", f"Timeout after {timeout} seconds.", out, err])
            raise RuntimeError(f"Colab execution exceeded {timeout} seconds.") from exc

        log.append(f"Elapsed seconds: {time.monotonic() - started:.1f}")
        log.append(f"Finished UTC: {utc_now()}")
        write_result(log)
        return return_code

    except Exception as exc:
        log.extend([
            f"RESULT: FAILED — {type(exc).__name__}: {exc}",
            traceback.format_exc(),
            f"Finished UTC: {utc_now()}",
        ])
        write_result(log)
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        print(f"Full diagnostic log: {RESULT_FILE}", flush=True)
        return 1
    finally:
        if temp_script is not None:
            try:
                temp_script.unlink(missing_ok=True)
            except OSError:
                pass


if __name__ == "__main__":
    sys.exit(main())
