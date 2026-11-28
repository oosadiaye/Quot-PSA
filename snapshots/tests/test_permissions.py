"""Tests for snapshots/permissions.py — resolvers and DRF permission classes.

All tests are marked ``integration`` so they participate in the shared
pytest-django DB setup (SnapshotJob lives in the public schema, which is
set up by the normal ``migrate`` run).

Resolver helpers that call into tenant-schema infrastructure (schema_context,
_user_has_all_access) are patched at the module boundary so these tests run
without a full multi-tenant Postgres stack.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth import get_user_model
from snapshots.models import SnapshotJob
from snapshots.permissions import (
    CanAccessSnapshot,
    CanCreateSnapshot,
    is_platform_superadmin,
    is_tenant_admin_of,
    tenant_schemas_with_all_access,
)


User = get_user_model()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def superuser(db):
    return User.objects.create_user(
        username='super', password='x', is_superuser=True
    )


@pytest.fixture
def tenant_admin(db):
    """Ordinary user who will be granted all_access via mocks."""
    return User.objects.create_user(username='ada', password='x')


@pytest.fixture
def snapshot_job(db, tenant_admin):
    """A succeeded SnapshotJob in 'delta_state' schema."""
    return SnapshotJob.objects.create(
        schema_name='delta_state',
        triggered_by=tenant_admin,
        status=SnapshotJob.Status.SUCCEEDED,
    )


# ---------------------------------------------------------------------------
# is_platform_superadmin
# ---------------------------------------------------------------------------

def test_is_platform_superadmin_returns_false_for_none():
    assert is_platform_superadmin(None) is False


def test_is_platform_superadmin_returns_false_for_anonymous():
    from django.contrib.auth.models import AnonymousUser
    assert is_platform_superadmin(AnonymousUser()) is False


@pytest.mark.integration
def test_is_platform_superadmin_true_for_is_superuser(superuser):
    assert is_platform_superadmin(superuser) is True


@pytest.mark.integration
def test_is_platform_superadmin_false_when_no_superuser_and_no_profile(tenant_admin):
    """Regular user (not is_superuser AND no SuperAdminProfile) returns False."""
    # tenant_admin has is_superuser=False by default; SuperAdminProfile lookup
    # will return no rows because no profile was created for this user.
    assert is_platform_superadmin(tenant_admin) is False


@pytest.mark.integration
def test_is_platform_superadmin_true_via_is_superuser_flag(superuser):
    """Fast path: is_superuser=True returns True without DB lookup."""
    assert is_platform_superadmin(superuser) is True


@pytest.mark.integration
def test_is_platform_superadmin_false_for_anonymous_or_none():
    assert is_platform_superadmin(None) is False
    assert is_platform_superadmin(MagicMock(is_authenticated=False)) is False


# ---------------------------------------------------------------------------
# CanCreateSnapshot — superadmin
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_superadmin_can_create_for_any_schema(superuser):
    perm = CanCreateSnapshot()
    req = MagicMock()
    req.user = superuser
    req.method = 'POST'
    req.data = {'schema_name': 'delta_state'}
    assert perm.has_permission(req, MagicMock()) is True


# ---------------------------------------------------------------------------
# CanCreateSnapshot — tenant admin (own schema)
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_tenant_admin_can_create_for_own_schema(tenant_admin):
    perm = CanCreateSnapshot()
    req = MagicMock()
    req.user = tenant_admin
    req.method = 'POST'
    req.data = {'schema_name': 'delta_state'}
    with patch(
        'snapshots.permissions.is_tenant_admin_of', return_value=True
    ) as mock_check:
        result = perm.has_permission(req, MagicMock())
    mock_check.assert_called_once_with(tenant_admin, 'delta_state')
    assert result is True


# ---------------------------------------------------------------------------
# CanCreateSnapshot — tenant admin (another tenant's schema)
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_tenant_admin_cannot_create_for_other_schema(tenant_admin):
    perm = CanCreateSnapshot()
    req = MagicMock()
    req.user = tenant_admin
    req.method = 'POST'
    req.data = {'schema_name': 'other_state'}
    with patch(
        'snapshots.permissions.is_tenant_admin_of', return_value=False
    ):
        result = perm.has_permission(req, MagicMock())
    assert result is False


# ---------------------------------------------------------------------------
# CanCreateSnapshot — anonymous / unauthenticated
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_anonymous_or_unknown_user_denied():
    perm = CanCreateSnapshot()
    req = MagicMock()
    req.user = MagicMock(is_authenticated=False)
    req.method = 'POST'
    req.data = {'schema_name': 'delta_state'}
    assert perm.has_permission(req, MagicMock()) is False


@pytest.mark.integration
def test_missing_schema_name_denied(tenant_admin):
    """POST with no schema_name in the body is denied for non-superadmins."""
    perm = CanCreateSnapshot()
    req = MagicMock()
    req.user = tenant_admin
    req.method = 'POST'
    req.data = {}
    assert perm.has_permission(req, MagicMock()) is False


# ---------------------------------------------------------------------------
# CanAccessSnapshot — superadmin can access any job
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_superadmin_can_access_any_job(superuser, snapshot_job):
    perm = CanAccessSnapshot()
    req = MagicMock()
    req.user = superuser
    req.method = 'GET'
    assert perm.has_object_permission(req, MagicMock(), snapshot_job) is True


# ---------------------------------------------------------------------------
# CanAccessSnapshot — tenant admin cannot access another tenant's job
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_tenant_admin_cannot_access_other_tenants_job(tenant_admin, db):
    # Create a job belonging to a different schema.
    other_job = SnapshotJob.objects.create(
        schema_name='other_state',
        triggered_by=tenant_admin,
        status=SnapshotJob.Status.QUEUED,
    )
    perm = CanAccessSnapshot()
    req = MagicMock()
    req.user = tenant_admin
    req.method = 'GET'
    with patch(
        'snapshots.permissions.is_tenant_admin_of', return_value=False
    ):
        result = perm.has_object_permission(req, MagicMock(), other_job)
    assert result is False


# ---------------------------------------------------------------------------
# tenant_schemas_with_all_access
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_tenant_schemas_with_all_access_returns_empty_for_anonymous():
    user = MagicMock(is_authenticated=False)
    assert tenant_schemas_with_all_access(user) == set()


@pytest.mark.integration
def test_tenant_schemas_with_all_access_returns_empty_for_none():
    assert tenant_schemas_with_all_access(None) == set()


@pytest.mark.integration
def test_tenant_schemas_with_all_access_returns_correct_set(tenant_admin):
    """For a tenant admin with all_access on two schemas, returns those two.

    The function uses lazy imports inside its body, so we patch at the
    source module rather than at 'snapshots.permissions.*'.
    """
    mock_utr_a = MagicMock()
    mock_utr_a.tenant.schema_name = 'alpha_state'
    mock_utr_b = MagicMock()
    mock_utr_b.tenant.schema_name = 'beta_state'

    mock_utr_model = MagicMock()
    mock_utr_model.objects.filter.return_value \
        .select_related.return_value = [mock_utr_a, mock_utr_b]

    # schema_context used as: `with schema_context(sn): ...`
    mock_ctx = MagicMock()
    mock_ctx.return_value.__enter__ = MagicMock(return_value=None)
    mock_ctx.return_value.__exit__ = MagicMock(return_value=False)

    with (
        patch('snapshots.permissions.is_platform_superadmin', return_value=False),
        # Patch the lazy import targets inside the function body.
        patch('tenants.models.UserTenantRole', mock_utr_model),
        patch('django_tenants.utils.schema_context', mock_ctx),
        patch('core.permissions._user_has_all_access', return_value=True),
        # Bypass the cache so the mock is always hit
        patch('snapshots.permissions._cache') as mock_cache,
    ):
        mock_cache.get.return_value = None
        result = tenant_schemas_with_all_access(tenant_admin)

    assert 'alpha_state' in result
    assert 'beta_state' in result


@pytest.mark.integration
def test_superadmin_tenant_schemas_returns_all(superuser):
    """Superadmin gets all Client schema names.

    is_platform_superadmin returns True, so the function uses
    Client.objects.values_list to collect all schema names.
    Patching at the tenants.models source so the lazy import picks it up.
    """
    fake_schemas = ['public', 'alpha_state', 'beta_state']
    mock_client = MagicMock()
    mock_client.objects.values_list.return_value = fake_schemas

    with (
        patch('snapshots.permissions.is_platform_superadmin', return_value=True),
        patch('tenants.models.Client', mock_client),
    ):
        result = tenant_schemas_with_all_access(superuser)

    assert result == set(fake_schemas)


# ---------------------------------------------------------------------------
# is_tenant_admin_of — direct resolver tests
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_is_tenant_admin_of_returns_false_when_schema_missing(tenant_admin):
    """Unknown schema_name → False (Client.DoesNotExist)."""
    from snapshots.permissions import is_tenant_admin_of, invalidate_snapshot_admin_cache
    invalidate_snapshot_admin_cache(tenant_admin.pk, 'nonexistent_schema')
    assert is_tenant_admin_of(tenant_admin, 'nonexistent_schema') is False


@pytest.mark.integration
def test_is_tenant_admin_of_returns_false_when_no_utr(tenant_admin):
    """User with no UserTenantRole for the tenant → False."""
    from tenants.models import Client
    from snapshots.permissions import is_tenant_admin_of, invalidate_snapshot_admin_cache
    # Create a tenant the user does NOT have a UTR for
    try:
        client = Client.objects.create(
            schema_name='nope_tenant', name='Nope', paid_until=None)
    except Exception:
        pytest.skip('Cannot create tenant in test (django-tenants setup)')
    invalidate_snapshot_admin_cache(tenant_admin.pk, 'nope_tenant')
    assert is_tenant_admin_of(tenant_admin, 'nope_tenant') is False


@pytest.mark.integration
def test_is_tenant_admin_of_uses_cache(tenant_admin, monkeypatch):
    """Second call within TTL hits cache, not DB."""
    from snapshots.permissions import (
        is_tenant_admin_of, invalidate_snapshot_admin_cache,
    )
    call_count = {'n': 0}

    # Patch the inner Client.objects.get to count invocations.
    from tenants.models import Client
    original_get = Client.objects.get

    def counting_get(*args, **kwargs):
        call_count['n'] += 1
        raise Client.DoesNotExist()  # forces False return path

    monkeypatch.setattr(Client.objects, 'get', counting_get)

    # Cold cache
    invalidate_snapshot_admin_cache(tenant_admin.pk, 'some_schema')
    is_tenant_admin_of(tenant_admin, 'some_schema')
    first = call_count['n']

    # Second call should hit cache (no Client.objects.get invocation)
    is_tenant_admin_of(tenant_admin, 'some_schema')
    second = call_count['n']

    assert first == 1
    assert second == 1, 'Second call should be cached'


@pytest.mark.integration
def test_nobody_is_admin_of_a_soft_deleted_tenant(tenant_admin, monkeypatch):
    """Snapshot paths skip the middleware that 403s a deactivated organisation, so the resolver must refuse it."""
    from snapshots.permissions import is_tenant_admin_of, invalidate_snapshot_admin_cache
    from tenants.models import Client, UserTenantRole

    monkeypatch.setattr(Client.objects, 'get', lambda *a, **k: MagicMock(is_deleted=True))
    asked = {'role_lookup': False}

    def role_filter(*a, **k):
        asked['role_lookup'] = True
        return MagicMock(exists=lambda: True)

    monkeypatch.setattr(UserTenantRole.objects, 'filter', role_filter)
    invalidate_snapshot_admin_cache(tenant_admin.pk, 'gone_tenant')
    assert is_tenant_admin_of(tenant_admin, 'gone_tenant') is False
    assert asked['role_lookup'] is False
