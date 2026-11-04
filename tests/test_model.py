"""数据模型的导入路径与依赖方向。

这一步把 :class:`Stroke` / :class:`TypingJob` 从 ``engine`` 搬到 ``model``，目的之一是
让 ``settings`` 不再反向依赖 ``engine``。依赖方向的检查放在子进程里做，避免
「当前测试进程早就 import 过 engine」造成的假阴性。
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from keyboard_typer import engine, model
from keyboard_typer.constants import (
    DEFAULT_CHAR_DELAY_MS,
    DEFAULT_COUNTDOWN_SECONDS,
    DEFAULT_ENTER_DELAY_MS,
    DEFAULT_REPEAT,
)
from keyboard_typer.settings import TypingSettings

SRC = Path(__file__).resolve().parent.parent / "src"


def test_model_exposes_stroke_and_job() -> None:
    stroke = model.Stroke(model.CHAR, "a")
    assert stroke.kind == model.CHAR
    assert stroke.char == "a"
    assert stroke.is_enter is False
    assert model.Stroke(model.ENTER).is_enter is True
    assert model.TypingJob("hi").text == "hi"


def test_engine_reexports_model_types() -> None:
    """既有 ``from keyboard_typer.engine import Stroke, TypingJob`` 必须继续可用。"""
    assert engine.Stroke is model.Stroke
    assert engine.TypingJob is model.TypingJob
    assert engine.CHAR == model.CHAR
    assert engine.ENTER == model.ENTER


def test_typing_state_stays_in_engine() -> None:
    """状态机归属不变：``TypingState`` 仍然只属于引擎。"""
    assert engine.TypingState.IDLE.value == "idle"
    assert not hasattr(model, "TypingState")


def test_typing_job_defaults_unchanged() -> None:
    job = model.TypingJob("x")
    assert job.char_delay == DEFAULT_CHAR_DELAY_MS / 1000
    assert job.enter_delay == DEFAULT_ENTER_DELAY_MS / 1000
    assert job.repeat == DEFAULT_REPEAT
    assert job.countdown == DEFAULT_COUNTDOWN_SECONDS
    assert job.bypass_ime is True
    assert job.lock_target is True


def test_typing_job_is_immutable() -> None:
    job = model.TypingJob("x")
    with pytest.raises(FrozenInstanceError):
        job.repeat = 5  # type: ignore[misc]


def test_settings_builds_model_job() -> None:
    job = TypingSettings().to_job("hi")
    assert isinstance(job, model.TypingJob)
    assert job.text == "hi"


def test_settings_does_not_import_engine() -> None:
    """``settings`` 只依赖 ``model``，不应把整个引擎（含线程设施）拖进来。"""
    code = "import sys, keyboard_typer.settings;print('keyboard_typer.engine' in sys.modules)"
    env = {**os.environ, "PYTHONPATH": str(SRC), "PYTHONIOENCODING": "utf-8"}

    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(SRC.parent),
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False", f"settings 仍然导入了 engine：{result.stdout!r}"
