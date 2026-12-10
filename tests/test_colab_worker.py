"""Tests for the Google Colab + Google Drive checkpointed episode worker."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from scripts.colab_drive_worker import run_drive_batch
from tests.test_scanner_pipeline import MockFaceEmbedder, _create_synthetic_video


def test_colab_drive_worker_checkpoints_dedups_and_deletes_inbox(tmp_path) -> None:
    drive_root = tmp_path / "drive"
    inbox = drive_root / "inbox"
    inbox.mkdir(parents=True)

    ref_img = tmp_path / "ref.jpg"
    cv2.imwrite(str(ref_img), np.zeros((100, 100, 3), dtype=np.uint8))

    ep1 = inbox / "TMKOC - Episode 1.mp4"
    ep2 = inbox / "TMKOC - Episode 2.mp4"
    _create_synthetic_video(ep1, fps=10, seconds=4)
    _create_synthetic_video(ep2, fps=10, seconds=4)

    embedder = MockFaceEmbedder()

    # First run: limit to 1 episode -> processes Ep 1, deletes Ep 1 from inbox, next_pending = 2
    res1 = run_drive_batch(
        drive_root=drive_root,
        show_name="TMKOC",
        character_name="Jethalal",
        reference_image=ref_img,
        start_episode=1,
        end_episode=2,
        delete_inbox_after_scan=True,
        max_episodes_this_run=1,
        embedder=embedder,
    )
    assert res1["processed_now"] == [1]
    assert res1["last_completed_episode"] == 1
    assert res1["next_pending_episode"] == 2
    assert not ep1.exists()
    assert ep2.exists()

    # Second run: same start=1..2 -> skips Ep 1 (zero duplicate), processes Ep 2, deletes Ep 2
    res2 = run_drive_batch(
        drive_root=drive_root,
        show_name="TMKOC",
        character_name="Jethalal",
        reference_image=None,  # already enrolled in drive DB!
        start_episode=1,
        end_episode=2,
        delete_inbox_after_scan=True,
        embedder=embedder,
    )
    assert res2["processed_now"] == [2]
    assert res2["last_completed_episode"] == 2
    assert res2["next_pending_episode"] is None
    assert not ep2.exists()

    progress_data = json.loads(Path(res2["progress_file"]).read_text(encoding="utf-8"))
    assert progress_data["completed_episodes"] == [1, 2]
