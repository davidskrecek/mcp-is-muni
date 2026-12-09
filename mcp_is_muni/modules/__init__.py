"""
Modules package for IS MU client.
"""

from __future__ import annotations

from .courses import CoursesModule
from .mail import MailModule
from .materials import MaterialsModule
from .study import StudyModule

__all__ = ["CoursesModule", "MaterialsModule", "StudyModule", "MailModule"]
