import json
from pathlib import Path

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

SEED_DIR = Path(settings.BASE_DIR).parent / "fhir-seed"


class Command(BaseCommand):
    help = "Upload every practice bundle in fhir-seed/ to the FHIR server"

    def handle(self, *args, **options):
        for path in sorted(SEED_DIR.glob("*.json")):
            if path.name == "referrals.json":
                continue
            resp = requests.post(settings.FHIR_BASE_URL, json=json.loads(path.read_text()),
                                 headers={"Content-Type": "application/fhir+json"}, timeout=60)
            resp.raise_for_status()
            self.stdout.write(self.style.SUCCESS(f"Uploaded {path.name}"))