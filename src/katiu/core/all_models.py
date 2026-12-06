"""Importa todos los modelos para que `SQLModel.metadata` los conozca.

Alembic y los tests importan este módulo: si un modelo no aparece aquí, no existe para ellos.
"""

from katiu.accounts.models import User
from katiu.attendance.models import Attendance
from katiu.audit.models import AuditEvent
from katiu.classes.models import ClassSession, Plan, ScheduleSlot
from katiu.flow.models import FlowClass, FlowPayment
from katiu.payments.models import PackPurchase, Payment
from katiu.reminders.models import ReminderLog
from katiu.settings.models import AppSetting
from katiu.students.models import Student

__all__ = [
    "AppSetting",
    "Attendance",
    "AuditEvent",
    "ClassSession",
    "FlowClass",
    "FlowPayment",
    "PackPurchase",
    "Payment",
    "Plan",
    "ReminderLog",
    "ScheduleSlot",
    "Student",
    "User",
]
