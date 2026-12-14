"""Role-based access control.

Endpoints depend on *permissions*, not role names, so changing what a role may
do is a one-line edit here and is unit-tested as a table. This matrix is static
code: nothing at runtime (and no model or learning component) can modify it.
"""

from __future__ import annotations

from enum import StrEnum
from types import MappingProxyType

from agenthive.domain.enums import Role


class Permission(StrEnum):
    TASKS_READ_OWN = "tasks:read_own"
    TASKS_CREATE = "tasks:create"
    TASKS_READ_ALL = "tasks:read_all"
    FILES_UPLOAD = "files:upload"
    APPROVALS_DECIDE = "approvals:decide"
    METRICS_READ = "metrics:read"
    EVALUATIONS_READ = "evaluations:read"
    ROUTING_READ = "routing:read"
    USERS_MANAGE = "users:manage"
    DB_QUERY = "db:query"


_VIEWER = frozenset({Permission.TASKS_READ_OWN})
_ANALYST = _VIEWER | {
    Permission.TASKS_CREATE,
    Permission.FILES_UPLOAD,
    Permission.APPROVALS_DECIDE,
    Permission.DB_QUERY,
}
_ADMIN = _ANALYST | {
    Permission.TASKS_READ_ALL,
    Permission.METRICS_READ,
    Permission.EVALUATIONS_READ,
    Permission.ROUTING_READ,
    Permission.USERS_MANAGE,
}

ROLE_PERMISSIONS: MappingProxyType[Role, frozenset[Permission]] = MappingProxyType(
    {
        Role.VIEWER: _VIEWER,
        Role.ANALYST: frozenset(_ANALYST),
        Role.ADMIN: frozenset(_ADMIN),
    }
)


def has_permission(role: Role, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS[role]
