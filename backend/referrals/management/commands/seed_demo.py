from datetime import datetime, time, timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from referrals.models import AppointmentSlot, Organisation, Service, StaffProfile

# (username, display name, organisation name, organisation FHIR id, role)
PEOPLE = [
    ("gao", "Dr Mirabelle Gao", "Peninsula Family Practice", "peninsula", "gp"),
    ("brennan", "Dr Oliver Brennan", "Rhodes Bay Family Clinic", "rhodesbay", "gp"),
    ("nair", "Dr Priya Nair", "Ryde Road Family Doctors", "ryderoad", "gp"),
]


class Command(BaseCommand):
    help = "Create demo organisations, users and appointment slots (safe to run again)"

    def handle(self, *args, **options):
        clinic, _ = Organisation.objects.get_or_create(
            name="Macquarie Park Allergy & Immunology Clinic", kind="specialist")
        allergy, _ = Service.objects.get_or_create(organisation=clinic, name="Clinical Immunology & Allergy")

        accounts = [("mehta", "Dr Raj Mehta", clinic, allergy, "specialist")]
        for username, name, org_name, fhir_id, role in PEOPLE:
            org, _ = Organisation.objects.update_or_create(
                name=org_name, defaults={"kind": "gp", "fhir_id": fhir_id})
            accounts.append((username, name, org, None, role))

        for username, name, org, service, role in accounts:
            user, created = User.objects.get_or_create(username=username)
            if created:
                user.set_password("demo1234")
                user.save()
            StaffProfile.objects.update_or_create(
                user=user,
                defaults={"display_name": name, "organisation": org, "service": service, "role": role},
            )

        # Open 3 appointment slots a day for the next 10 working days
        if not AppointmentSlot.objects.filter(service=allergy, starts_at__gte=timezone.now()).exists():
            day, added = timezone.localdate(), 0
            while added < 10:
                day += timedelta(days=1)
                if day.weekday() >= 5:  # skip weekends
                    continue
                for hour, minute in [(9, 0), (11, 30), (15, 0)]:
                    starts = timezone.make_aware(datetime.combine(day, time(hour, minute)))
                    AppointmentSlot.objects.create(service=allergy, starts_at=starts)
                added += 1

        self.stdout.write(self.style.SUCCESS("Demo data ready. Password for every account: demo1234"))
