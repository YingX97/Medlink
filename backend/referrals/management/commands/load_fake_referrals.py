import json
import random
import uuid
from datetime import datetime, time, timedelta
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from referrals.fhir.fhir_client import import_patient
from referrals.hl7.hl7_out import build_results_oru
from referrals.models import (ALLERGENS, Appointment, AppointmentSlot, Correspondence, Referral,
                              ReferralEvent, Service, SkinTestResult, StaffProfile)

SEED = Path(settings.BASE_DIR).parent / "fhir-seed" / "referrals.json"


def log(referral, status, actor, when, note=""):
    """Log a timeline event and backdate it to a moment in the past."""
    event = ReferralEvent.objects.create(referral=referral, status=status, actor=actor, note=note)
    ReferralEvent.objects.filter(pk=event.pk).update(created_at=when)


def past_slot(service, when):
    starts = timezone.make_aware(datetime.combine(when.date(), time(random.choice([9, 11, 15]), 0)))
    return AppointmentSlot.objects.create(service=service, starts_at=starts, is_taken=True)


class Command(BaseCommand):
    help = "Create referrals in every status from fhir-seed/referrals.json"

    @transaction.atomic
    def handle(self, *args, **options):
        if Referral.objects.exists():
            self.stdout.write("Referrals already exist, nothing to do")
            return
        random.seed(42)
        service = Service.objects.get(name="Clinical Immunology & Allergy")
        mehta = StaffProfile.objects.get(user__username="mehta")
        names = dict(ALLERGENS)
        now = timezone.now()

        for item in json.loads(SEED.read_text()):
            gp = StaffProfile.objects.get(organisation__fhir_id=item["practice"], role="gp")
            patient = import_patient(item["patient_fhir_id"])
            sent = now - timedelta(days=item["days_ago"])
            referral = Referral.objects.create(patient=patient, referrer=gp, from_org=gp.organisation,
                                               service=service, reason=item["reason"])
            log(referral, "sent", gp, sent)
            status = item["status"]

            if status == "declined":
                log(referral, "declined", mehta, sent + timedelta(days=1),
                    "Better suited to dermatology. Happy to see if symptoms change.")
            if status in ("accepted", "booked", "completed"):
                referral.urgency = item["urgency"]
                referral.booking_token = uuid.uuid4()
                log(referral, "accepted", mehta, sent + timedelta(days=1),
                    f"Accepted ({item['urgency']}). Booking link sent to patient")
            if status in ("booked", "completed"):
                if status == "booked":  # appointment is in the future
                    slot = AppointmentSlot.objects.filter(service=service, is_taken=False,
                                                          starts_at__gte=now).order_by("?").first()
                    slot.is_taken = True
                    slot.save()
                else:  # patient has already been seen
                    slot = past_slot(service, sent + timedelta(days=random.randint(7, 14)))
                Appointment.objects.create(referral=referral, slot=slot)
                log(referral, "booked", None, sent + timedelta(days=2), "Booked online by the patient")
            if status == "completed":
                results = [SkinTestResult.objects.create(referral=referral, code=code,
                                                         allergen=names[code], wheal_mm=mm)
                           for code, mm in item["wheals"].items()]
                positives = [r.allergen.lower() for r in results if r.positive]
                letter = (f"Skin prick test positive to {', '.join(positives)}." if positives
                          else "Skin prick test negative to all allergens tested.") + " Review in 3 months."
                control_id, hl7_text = build_results_oru(referral, results, letter)
                Correspondence.objects.create(referral=referral, patient=patient,
                                              title="Skin prick test results and specialist letter",
                                              body=letter, results=[{"allergen": r.allergen,
                                                                     "wheal_mm": float(r.wheal_mm),
                                                                     "flag": "A" if r.positive else "N"}
                                                                    for r in results],
                                              hl7_raw=hl7_text, message_control_id=control_id)
                log(referral, "completed", mehta, slot.starts_at + timedelta(hours=1),
                    "Skin test done, results sent to GP (HL7)")

            referral.status = status
            referral.save()
            Referral.objects.filter(pk=referral.pk).update(created_at=sent)
            self.stdout.write(f"{patient} · {gp.organisation} · {status}")

        self.stdout.write(self.style.SUCCESS(f"{Referral.objects.count()} referrals created"))
