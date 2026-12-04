"""Domain logic for resolving and provisioning dashboard users.

Everything that touches `authorized_users` as an *identity* lives here, so the
DRF authentication class and the OAuth callback share one implementation.
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.db import IntegrityError

from ..models import AuthorizedUser

logger = logging.getLogger("cim")

DEV_USER_EMAIL = "dev@local"


def lookup_user(*, sub: str | None = None, email: str | None = None) -> AuthorizedUser | None:
    """Find an authorised user by Google `sub` first, then by email."""
    if sub:
        rec = AuthorizedUser.objects.filter(google_sub=sub).first()
        if rec:
            return rec
    if email:
        return AuthorizedUser.objects.filter(email=email.lower()).first()
    return None


def link_google_sub(rec: AuthorizedUser, sub: str) -> bool:
    """Attach `sub` to a record that an admin pre-provisioned by email.

    Returns False when the record already belongs to a different Google
    identity — those two accounts must never be merged.
    """
    if rec.google_sub == sub:
        return True
    if rec.google_sub:
        logger.warning("%s is linked to a different Google sub", rec.email)
        return False

    rec.google_sub = sub
    fields = ["google_sub"]
    if not rec.identity_provider:
        rec.identity_provider = "google"
        fields.append("identity_provider")
    try:
        rec.save(update_fields=fields)
    except IntegrityError:
        logger.warning("google_sub collision linking %s to sub=%s", rec.email, sub)
        return False
    return True


def provision_owner(*, email: str, name: str | None) -> AuthorizedUser | None:
    """Create an unknown Google account as an owner. Local development only.

    While `ALLOW_AUTO_PROVISION_OWNER=true` this applies to *every* unknown
    email, not just the first one — it exists so a fresh checkout has an owner
    to work with. Returns None in production or with the flag off, so a
    mis-set `APP_ENV` alone can never become a privilege-escalation path.
    """
    cfg = settings.CIM_SETTINGS
    if cfg["is_production"] or not cfg["allow_auto_provision_owner"]:
        return None
    return AuthorizedUser.objects.create(
        email=email.lower(), name=name, role="owner", markets=[], brands=[],
    )


def dev_user() -> AuthorizedUser | None:
    """Unsaved synthetic owner so the API works without Google OAuth locally.

    Returns None in production or without `ALLOW_DEV_AUTH=true`.
    """
    cfg = settings.CIM_SETTINGS
    if cfg["is_production"] or not cfg["allow_dev_auth"]:
        return None
    return AuthorizedUser(
        email=DEV_USER_EMAIL, name="Dev User", role="owner", markets=[], brands=[],
    )
