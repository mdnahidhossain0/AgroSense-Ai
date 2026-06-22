"""
ai_engine/management/commands/rebuild_digital_twins.py
========================================================
Management command: Rebuild all stale Digital Twin profiles.

Usage:
    python manage.py rebuild_digital_twins
    python manage.py rebuild_digital_twins --user-id 42
    python manage.py rebuild_digital_twins --stale-only --hours 48
    python manage.py rebuild_digital_twins --dry-run

Designed to run as a nightly cron job to keep all profiles fresh.
"""
from __future__ import annotations

import logging
import time

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Rebuild Digital Twin profiles for all users (or a specific user)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--user-id",
            type=int,
            default=None,
            help="Rebuild twin for a specific user ID only.",
        )
        parser.add_argument(
            "--stale-only",
            action="store_true",
            default=True,
            help="Only rebuild profiles older than --hours (default: True).",
        )
        parser.add_argument(
            "--hours",
            type=int,
            default=24,
            help="Staleness threshold in hours (default: 24).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            default=False,
            help="Show which users would be rebuilt without actually doing it.",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=50,
            help="Number of users to process per batch (default: 50).",
        )

    def handle(self, *args, **options):
        from ai_engine.digital_twin.twin_engine import digital_twin_engine
        from ai_engine.models import DigitalTwin

        user_id = options["user_id"]
        stale_only = options["stale_only"]
        hours = options["hours"]
        dry_run = options["dry_run"]
        batch_size = options["batch_size"]

        cutoff = timezone.now() - timezone.timedelta(hours=hours)

        # Build queryset
        if user_id:
            users = User.objects.filter(pk=user_id, is_active=True)
        else:
            # Users with orders or chat history (likely have meaningful twins)
            users = User.objects.filter(is_active=True).order_by("id")

        if stale_only and not user_id:
            stale_twin_ids = DigitalTwin.objects.filter(
                last_updated__lt=cutoff
            ).values_list("user_id", flat=True)
            users = users.filter(pk__in=stale_twin_ids)

        total = users.count()
        self.stdout.write(f"[Digital Twin Rebuild] Found {total} users to process.")

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN — no changes will be made."))
            for u in users[:20]:
                self.stdout.write(f"  Would rebuild: user {u.pk} ({u.username})")
            if total > 20:
                self.stdout.write(f"  ... and {total - 20} more.")
            return

        success = 0
        failed = 0
        t0 = time.perf_counter()

        for i, user in enumerate(users.iterator(chunk_size=batch_size)):
            try:
                digital_twin_engine.rebuild_all_profiles(user)
                success += 1
                if (i + 1) % 10 == 0:
                    elapsed = round(time.perf_counter() - t0, 1)
                    self.stdout.write(
                        f"  [{i+1}/{total}] {success} rebuilt, {failed} failed — {elapsed}s"
                    )
            except Exception as exc:
                failed += 1
                logger.error("rebuild_digital_twins: user %s failed: %s", user.pk, exc)

        elapsed = round(time.perf_counter() - t0, 1)
        self.stdout.write(
            self.style.SUCCESS(
                f"\n✅ Rebuild complete: {success} rebuilt, {failed} failed in {elapsed}s."
            )
        )
