"""Tests of the Kaggle MinerU route: the notebook environment and the poller."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from pdf_extraction.mineru import kaggle

LOREM_PDF = Path(__file__).parent.parent / "fixtures" / "lorem.pdf"


def test_notebook_environment_resolves_on_kaggle_python(tmp_path: Path) -> None:
    """The torch and MinerU requirements resolve for the Kaggle image's Python."""
    requirements = tmp_path / "requirements.in"
    requirements.write_text(
        "\n".join([*kaggle.TORCH_REQUIREMENTS, kaggle.MINERU_REQUIREMENT]) + "\n"
    )
    result = subprocess.run(
        [
            "uv",
            "pip",
            "compile",
            str(requirements),
            "--python-version",
            kaggle.NOTEBOOK_PYTHON,
            "--python-platform",
            "x86_64-manylinux_2_28",
            "--extra-index-url",
            kaggle.TORCH_INDEX_URL,
            "--index-strategy",
            "unsafe-best-match",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


class FailedKernelApi:
    """Kaggle API boundary for a kernel whose run ended in status error."""

    def __init__(
        self,
        log: str,
        *,
        status: str = "error",
        files: list[SimpleNamespace] | None = None,
    ) -> None:
        self.log = log
        self.status = status
        self.files = files

    def kernels_status(self, kernel_ref: str) -> SimpleNamespace:
        return SimpleNamespace(
            status=f"KernelWorkerStatus.{self.status.upper()}",
            failure_message="GPU setup failed",
        )

    def dataset_create_new(self, **kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(status="ready", error=None)

    def dataset_status(self, dataset_ref: str) -> str:
        return "ready"

    def kernels_push(self, **kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(error=None)

    def validate_kernel_string(self, kernel_ref: str) -> None:
        assert "/" in kernel_ref

    @contextmanager
    def build_kaggle_client(self):
        response = SimpleNamespace(log=self.log, files=self.files, next_page_token=None)
        client = SimpleNamespace(list_kernel_session_output=lambda request: response)
        yield SimpleNamespace(kernels=SimpleNamespace(kernels_api_client=client))


def test_poller_reports_entire_failed_kernel_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A kernel in status error ends the run with the kernel's entire log."""
    monkeypatch.setattr(
        sys, "argv", ["pdf-mineru", "--pdf", str(LOREM_PDF), "--job-dir", str(tmp_path)]
    )
    args = kaggle.parse_args()
    args.device = "cuda"
    manifest = kaggle.prepare_job("someone", args)
    log_tail = "subprocess.CalledProcessError: Command '['pip', 'install', 'torch==2.2.0']' returned non-zero exit status 1."
    log = json.dumps(
        [
            {
                "stream_name": "stdout",
                "time": 1.0,
                "data": "original setup error\n" + "progress\n" * 50,
            },
            {"stream_name": "stderr", "time": 14.0, "data": f"{log_tail}\n"},
        ]
    )
    api = FailedKernelApi(log=log)

    outcome: list[BaseException] = []

    def run() -> None:
        try:
            kaggle.monitor_remote_jobs(
                cast(kaggle.KaggleApi, api), [manifest], 0.01, None
            )
            kaggle.finalize_remote_job(cast(kaggle.KaggleApi, api), manifest, args)
        except BaseException as exc:
            outcome.append(exc)

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(timeout=10)

    assert not worker.is_alive(), "poller kept waiting on a kernel in status error"
    assert outcome, "a failed kernel finished without an error"
    assert log_tail in str(outcome[0])
    assert "original setup error" in str(outcome[0])
    assert "progress\n" * 50 in str(outcome[0])


@pytest.mark.parametrize("log", ["", "[]", "plain provider stderr\n"])
@pytest.mark.parametrize("status", ["error", "cancelled"])
def test_failed_kernel_missing_or_plain_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, log: str, status: str
) -> None:
    monkeypatch.setattr(
        sys, "argv", ["pdf-mineru", "--pdf", str(LOREM_PDF), "--job-dir", str(tmp_path)]
    )
    args = kaggle.parse_args()
    args.device = "cuda"
    manifest = kaggle.prepare_job("someone", args)
    api = FailedKernelApi(log, status=status)
    kaggle.monitor_remote_jobs(cast(kaggle.KaggleApi, api), [manifest], 0.01, None)
    with pytest.raises(RuntimeError, match="GPU setup failed") as exc:
        kaggle.finalize_remote_job(cast(kaggle.KaggleApi, api), manifest, args)
    assert (
        "plain provider stderr" if log.startswith("plain") else "unavailable"
    ) in str(exc.value)


def test_completed_kernel_with_failed_mineru(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        sys, "argv", ["pdf-mineru", "--pdf", str(LOREM_PDF), "--job-dir", str(tmp_path)]
    )
    args = kaggle.parse_args()
    args.device = "cuda"
    manifest = kaggle.prepare_job("someone", args)
    log = json.dumps(
        [{"stream_name": "stderr", "data": "CUDA out of memory\n", "time": 1}]
    )
    summary = {
        "complete": False,
        "returncode": 1,
        "failure": "MinerU exited with code 1.",
    }
    response = SimpleNamespace(
        content=json.dumps(summary).encode(), raise_for_status=lambda: None
    )
    monkeypatch.setattr(kaggle.requests, "get", lambda *args, **kwargs: response)
    api = FailedKernelApi(
        log,
        status="complete",
        files=[
            SimpleNamespace(
                file_name="mineru-summary.json", url="https://example.invalid/summary"
            )
        ],
    )
    kaggle.monitor_remote_jobs(cast(kaggle.KaggleApi, api), [manifest], 0.01, None)
    with pytest.raises(RuntimeError, match="MinerU exited with code 1") as exc:
        kaggle.finalize_remote_job(cast(kaggle.KaggleApi, api), manifest, args)
    assert "CUDA out of memory" in str(exc.value)
    assert (Path(str(manifest["downloads_dir"])) / "mineru-summary.json").is_file()
    assert any(
        Path(p).read_text() == log
        for p in cast(list[str], manifest["downloaded_files"])
        if p.endswith(".log")
    )


def test_main_replays_captured_mineru_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Replay a real failed MinerU run captured in the repository, not a new GPU job."""
    raw = (LOREM_PDF.parent.parent / "kernel_log.txt").read_text()
    entries = json.loads(raw)
    transcript = "".join(entry["data"] for entry in entries)
    completion = next(
        line for line in transcript.splitlines() if '"event": "mineru_complete"' in line
    )
    summary = json.loads(completion)
    assert summary["returncode"] == 1 and summary["complete"] is False
    response = SimpleNamespace(
        content=json.dumps(
            {key: summary[key] for key in ("complete", "returncode", "failure")}
        ).encode(),
        raise_for_status=lambda: None,
    )
    monkeypatch.setattr(kaggle.requests, "get", lambda *args, **kwargs: response)
    pushes: list[dict[str, object]] = []

    class CapturedFailureApi(FailedKernelApi):
        def kernels_push(self, **kwargs: object) -> SimpleNamespace:
            pushes.append(kwargs)
            return super().kernels_push(**kwargs)

    api = CapturedFailureApi(
        raw,
        status="complete",
        files=[
            SimpleNamespace(
                file_name="mineru-summary.json", url="https://example.invalid/summary"
            )
        ],
    )
    monkeypatch.setattr(kaggle, "authenticate_kaggle", lambda: api)
    monkeypatch.chdir(tmp_path)
    job_dir = tmp_path / "job"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "pdf-mineru",
            "--pdf",
            str(LOREM_PDF),
            "--owner",
            "someone",
            "--job-dir",
            str(job_dir),
            "--poll-seconds",
            "0.01",
        ],
    )
    with pytest.raises(RuntimeError, match="MinerU exited with code 1") as exc:
        kaggle.main()
    reason = str(exc.value)
    assert "GPU-only" in reason
    assert len(pushes) == 1, "failed GPU job must not be retried"
    assert pushes[0]["acc"] == "P100"
    metadata = json.loads((job_dir / "kernel" / "kernel-metadata.json").read_text())
    assert metadata["enable_gpu"] is True
    assert reason.endswith(transcript), (
        "the captured notebook transcript was not surfaced in full"
    )
    state = json.loads((job_dir / "status.json").read_text())
    assert state["phase"] == "failed"
    assert state["failure"] == reason
    assert (
        json.loads((job_dir / "events.jsonl").read_text().splitlines()[-1])["error"]
        == reason
    )
    log_path = next((job_dir / "downloads").glob("*.log"))
    assert log_path.read_text() == raw
    assert len((tmp_path / "EXTRACTIONS.md").read_text().splitlines()) == 3


@pytest.mark.parametrize("submission_refused", [False, True])
def test_batch_failures_are_persisted_and_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    submission_refused: bool,
) -> None:
    log = json.dumps(
        [
            {
                "stream_name": "stderr",
                "data": "CUDA driver initialization error\n",
                "time": 1,
            }
        ]
    )

    pushes: list[dict[str, object]] = []

    class ParallelFailureApi(FailedKernelApi):
        def kernels_push(self, **kwargs: object) -> SimpleNamespace:
            pushes.append(kwargs)
            if submission_refused and len(pushes) == 2:
                return SimpleNamespace(error="GPU quota exhausted")
            return super().kernels_push(**kwargs)

        def kernels_status(self, kernel_ref: str) -> SimpleNamespace:
            if "-job-2-" in kernel_ref:
                first = next(
                    (tmp_path / "outputs" / "kaggle-jobs").glob(
                        "*-batch-1-*/status.json"
                    )
                )
                assert json.loads(first.read_text())["phase"] == "failed"
                assert "CUDA driver initialization error" in capsys.readouterr().out
            return super().kernels_status(kernel_ref)

    api = ParallelFailureApi(log)
    monkeypatch.setattr(kaggle, "authenticate_kaggle", lambda: api)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "pdf-mineru",
            "--pdf",
            str(LOREM_PDF.parent / "multi-page.pdf"),
            "--owner",
            "someone",
            "--batch-size",
            "1",
            "--max-parallel",
            "2",
            "--poll-seconds",
            "0.01",
        ],
    )
    with pytest.raises(RuntimeError, match="One or more batches failed"):
        kaggle.main()
    states = list((tmp_path / "outputs" / "kaggle-jobs").glob("*/status.json"))
    assert len(states) == 5
    assert len(pushes) == 2, "do not spend GPU quota on pending batches after a failure"
    assert all(push["acc"] == "P100" for push in pushes)
    assert "CUDA driver initialization error" in capsys.readouterr().out
    for path in states:
        state = json.loads(path.read_text())
        event = json.loads((path.parent / "events.jsonl").read_text().splitlines()[-1])
        if "-batch-1-" in path.parent.name or "-batch-2-" in path.parent.name:
            assert state["phase"] == "failed"
            diagnostic = (
                "GPU quota exhausted"
                if submission_refused and "-batch-2-" in path.parent.name
                else "CUDA driver initialization error"
            )
            assert diagnostic in state["failure"]
            assert event["event"] == "failed" and event["error"] == state["failure"]
        else:
            assert state["phase"] == "prepared"
            assert event["event"] == "prepared"
