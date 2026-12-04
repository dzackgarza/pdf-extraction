"""GPU route acceptance at the real CLI and generated notebook boundaries."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PDF = ROOT / "fixtures" / "lorem.pdf"


def run_cli(command: str, *args: str, cwd: Path, env: dict[str, str] | None = None):
    return subprocess.run(
        [sys.executable, "-m", f"pdf_extraction.cli.{command}", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.mark.parametrize(
    "flags",
    [
        ("--no-enable-gpu",),
        ("--device", "cpu"),
        ("--accelerator", "CPU"),
        ("--accelerator", "TpuV5e"),
    ],
)
@pytest.mark.parametrize("prepare", [False, True])
def test_kaggle_rejects_cpu_before_preparation_or_auth(
    tmp_path: Path, flags: tuple[str, ...], prepare: bool
):
    job = tmp_path / "job"
    result = run_cli(
        "mineru",
        "--pdf",
        str(PDF),
        "--owner",
        "someone",
        "--job-dir",
        str(job),
        *(("--prepare-only",) if prepare else ()),
        *flags,
        cwd=tmp_path,
    )
    assert result.returncode != 0
    assert "GPU-only" in result.stderr
    assert "local MinerU with -d cpu" in result.stderr
    assert not job.exists()


def prepare_job(tmp_path: Path) -> Path:
    job = tmp_path / "job"
    result = run_cli(
        "mineru",
        "--pdf",
        str(PDF),
        "--owner",
        "someone",
        "--job-dir",
        str(job),
        "--prepare-only",
        "--device",
        "cuda:0",
        "--accelerator",
        "T4",
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    return job


@pytest.mark.parametrize("command", ["submit", "batch"])
@pytest.mark.parametrize(
    "defect", ["metadata_cpu", "device_cpu", "legacy", "machine_cpu", "tpu"]
)
def test_prepared_submission_rejects_incompatible_bundle(
    tmp_path: Path, command: str, defect: str
):
    job = prepare_job(tmp_path)
    kernel = job / "kernel"
    metadata_file = kernel / "kernel-metadata.json"
    metadata = json.loads(metadata_file.read_text())
    notebook_file = kernel / "notebook.ipynb"
    notebook = json.loads(notebook_file.read_text())
    if defect == "metadata_cpu":
        metadata["enable_gpu"] = False
    elif defect == "machine_cpu":
        metadata["machine_shape"] = "CPU"
    elif defect == "tpu":
        metadata["enable_tpu"] = True
    elif defect == "device_cpu":
        notebook["cells"][-1]["source"] = notebook["cells"][-1]["source"].replace(
            "'-d', 'cuda:0'", "'-d', 'cpu'"
        )
    else:
        notebook["cells"][-1]["source"] = "\n".join(
            line
            for line in notebook["cells"][-1]["source"].splitlines()
            if not line.startswith("subprocess.run([venv_python, '-c',")
        )
    metadata_file.write_text(json.dumps(metadata))
    notebook_file.write_text(json.dumps(notebook))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    marker = tmp_path / "provider-called"
    kaggle_cli = bin_dir / "kaggle"
    kaggle_cli.write_text(f"#!/bin/sh\ntouch {marker}\nexit 0\n")
    kaggle_cli.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = str(bin_dir) + os.pathsep + env["PATH"]
    args = ("submit", "all", str(job)) if command == "batch" else (str(job),)
    result = run_cli(command, *args, cwd=tmp_path, env=env)
    assert result.returncode != 0, result.stdout + result.stderr
    assert "GPU-only" in result.stdout + result.stderr
    assert "Regenerate the prepared bundle" in result.stdout + result.stderr
    assert not marker.exists()
    assert json.loads((job / "status.json").read_text())["phase"] == "failed"


@pytest.mark.parametrize("command", ["submit", "batch"])
def test_prepared_cuda_bundle_reaches_provider(tmp_path: Path, command: str):
    job = prepare_job(tmp_path)
    kernel = job / "kernel"
    metadata = json.loads((kernel / "kernel-metadata.json").read_text())
    assert metadata["enable_gpu"] is True and metadata["machine_shape"] == "T4"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    marker = tmp_path / "provider-args"
    kaggle_cli = bin_dir / "kaggle"
    kaggle_cli.write_text(
        f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {marker}\necho 'Kernel version 1 successfully pushed.  Please check progress at https://www.kaggle.com/code/someone/lorem'\nexit 0\n"
    )
    kaggle_cli.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = str(bin_dir) + os.pathsep + env["PATH"]
    args = ("submit", "all", str(job)) if command == "batch" else (str(job),)
    result = run_cli(command, *args, cwd=tmp_path, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert marker.read_text().splitlines() == ["kernels", "push", "-p", str(kernel)]
    assert json.loads((job / "status.json").read_text())["phase"] == "submitted"


def test_generated_notebook_stops_before_mineru_when_cuda_preflight_fails(
    tmp_path: Path,
):
    job = prepare_job(tmp_path)
    notebook = json.loads((job / "kernel" / "notebook.ipynb").read_text())
    run_cell = notebook["cells"][-1]["source"]
    import shutil

    inputs = tmp_path / "input"
    inputs.mkdir()
    shutil.copy2(PDF, inputs / PDF.name)
    (tmp_path / "torch.py").write_text(
        "from types import SimpleNamespace\ndef device(name): return SimpleNamespace(type=name.split(':')[0])\ncuda = SimpleNamespace(is_available=lambda: False)\n"
    )
    (tmp_path / "mineru.py").write_text(
        "from pathlib import Path\nPath('mineru-started').touch()\n"
    )
    local_source = (
        run_cell.replace("/kaggle/input", str(inputs))
        .replace("/kaggle/working/venv/bin/python", sys.executable)
        .replace("/kaggle/working", str(tmp_path))
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(tmp_path)
    result = subprocess.run(
        [sys.executable, "-c", local_source],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert "requires a working CUDA GPU" in result.stderr
    assert not (tmp_path / "mineru-started").exists()
    assert '"event": "mineru_start"' not in result.stdout


@pytest.mark.parametrize(
    "recipe,remaining",
    [
        ("kaggle-extract-pdf", ("cpu",)),
        ("kaggle-prepare-pdf", ("cpu",)),
        ("kaggle-extract-pdf", ("", "huggingface", "30", "", "", "0")),
        ("kaggle-prepare-pdf", ("", "huggingface", "", "0")),
    ],
)
def test_just_gpu_routes_reject_cpu(recipe: str, remaining: tuple[str, ...]):
    result = subprocess.run(
        ["just", recipe, str(PDF), "someone", "auto", "en", "pipeline", *remaining],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode != 0
    assert "GPU-only" in result.stderr, result.stdout + result.stderr
    assert "local MinerU with -d cpu" in result.stderr


@pytest.mark.parametrize("command", ["submit", "batch"])
@pytest.mark.parametrize("exit_code", [0, 1])
def test_prepared_gpu_allocation_refusal_fails_without_retry(
    tmp_path: Path, command: str, exit_code: int
):
    job = prepare_job(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    marker = tmp_path / "pushes"
    cli = bin_dir / "kaggle"
    cli.write_text(
        f"#!/bin/sh\necho push >> {marker}\necho 'Kernel push error: GPU quota exhausted'\necho 'GPU provider diagnostic' >&2\nexit {exit_code}\n"
    )
    cli.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = str(bin_dir) + os.pathsep + env["PATH"]
    args = ("submit", "all", str(job)) if command == "batch" else (str(job),)
    result = run_cli(command, *args, cwd=tmp_path, env=env)
    assert result.returncode != 0
    combined = result.stdout + result.stderr
    assert "GPU quota exhausted" in combined and "GPU provider diagnostic" in combined
    assert "GPU-only" in combined
    assert marker.read_text().splitlines() == ["push"]
    assert json.loads((job / "status.json").read_text())["phase"] == "failed"


def test_manual_batch_stops_on_first_gpu_provider_refusal(tmp_path: Path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    jobs = [prepare_job(first), prepare_job(second)]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    marker = tmp_path / "pushes"
    cli = bin_dir / "kaggle"
    cli.write_text(
        f"#!/bin/sh\necho push >> {marker}\necho 'Kernel push error: GPU quota exhausted'\necho 'GPU provider diagnostic' >&2\nexit 0\n"
    )
    cli.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = str(bin_dir) + os.pathsep + env["PATH"]
    result = run_cli(
        "batch", "submit", "all", *(str(job) for job in jobs), cwd=tmp_path, env=env
    )
    assert result.returncode != 0
    assert "GPU quota exhausted" in result.stdout + result.stderr
    assert "GPU provider diagnostic" in result.stdout + result.stderr
    assert marker.read_text().splitlines() == ["push"]
    assert json.loads((jobs[0] / "status.json").read_text())["phase"] == "failed"
    assert json.loads((jobs[1] / "status.json").read_text())["phase"] == "prepared"
