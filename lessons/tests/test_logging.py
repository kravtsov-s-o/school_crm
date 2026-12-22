import logging

import pytest

from lessons.models import Lesson
from lessons.services import LessonChangeStatus


@pytest.mark.django_db
def test_conduct_logs_transition(lesson, caplog):
    caplog.set_level(logging.INFO)
    LessonChangeStatus(lesson, Lesson.Status.CONDUCTED).apply()
    assert f"lesson {lesson.pk}" in caplog.text
    assert "applied" in caplog.text


@pytest.mark.django_db
def test_status_only_transition_logs_info(lesson, caplog):
    LessonChangeStatus(lesson, Lesson.Status.CONDUCTED).apply()
    caplog.clear()
    caplog.set_level(logging.INFO)
    LessonChangeStatus(lesson, Lesson.Status.MISSED).apply()
    assert any(r.levelname == "INFO" for r in caplog.records)
    assert "status-only" in caplog.text
