from django.conf import settings
from django.db import models, transaction

# Skin prick test (SPT) allergen panel: (code, name).
# Based on the aeroallergen and food panels commonly used by Australian allergy clinics.
# Codes are local codes (sent as "^L" in HL7); a real system would use LOINC or SNOMED CT.
ALLERGENS = [
    # House dust mite, insects and animals
    ("SPT-HDM", "House dust mite"),
    ("SPT-COCK", "Cockroach"),
    ("SPT-CAT", "Cat dander"),
    ("SPT-DOG", "Dog dander"),
    ("SPT-HORSE", "Horse dander"),
    # Moulds
    ("SPT-ALT", "Alternaria alternata"),
    ("SPT-ASP", "Aspergillus fumigatus"),
    ("SPT-CLA", "Cladosporium herbarum"),
    ("SPT-PEN", "Penicillium notatum"),
    # Grass pollens
    ("SPT-GRASS", "Rye grass pollen"),
    ("SPT-BERMUDA", "Bermuda (couch) grass pollen"),
    ("SPT-BAHIA", "Bahia grass pollen"),
    ("SPT-JOHNSON", "Johnson grass pollen"),
    # Weed pollens
    ("SPT-PLANTAIN", "Plantain pollen"),
    ("SPT-PATERSON", "Paterson's curse pollen"),
    # Tree pollens
    ("SPT-BIRCH", "Birch pollen"),
    ("SPT-OLIVE", "Olive pollen"),
    ("SPT-PLANE", "Plane tree pollen"),
    ("SPT-CYPRESS", "Cypress pollen"),
    ("SPT-SHEOAK", "She-oak (Casuarina) pollen"),
    # Foods
    ("SPT-PEANUT", "Peanut"),
    ("SPT-CASHEW", "Cashew"),
    ("SPT-SESAME", "Sesame"),
    ("SPT-EGG", "Egg white"),
    ("SPT-MILK", "Cow's milk"),
    ("SPT-WHEAT", "Wheat"),
    ("SPT-SOY", "Soy"),
    ("SPT-FISH", "Fish (cod)"),
    ("SPT-PRAWN", "Prawn"),
]


class Organisation(models.Model):
    KIND_CHOICES = [("gp", "GP clinic"), ("specialist", "Specialist clinic")]
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    fhir_id = models.CharField(max_length=64, blank=True)  # e.g peninsula

    def __str__(self):
        return self.name


class Service(models.Model):
    organisation = models.ForeignKey(Organisation, on_delete=models.CASCADE, related_name="services")
    name = models.CharField(max_length=200)  # e.g. Clinical Immunology & Allergy

    def __str__(self):
        return f"{self.organisation.name} – {self.name}"


class StaffProfile(models.Model):
    ROLE_CHOICES = [("gp", "GP"), ("specialist", "Specialist")]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    display_name = models.CharField(max_length=100)  # e.g. Dr Mirabelle Gao
    organisation = models.ForeignKey(Organisation, on_delete=models.PROTECT)
    service = models.ForeignKey(Service, null=True, blank=True, on_delete=models.SET_NULL)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)

    def __str__(self):
        return self.display_name


class Patient(models.Model):
    given_name = models.CharField(max_length=100)
    family_name = models.CharField(max_length=100)
    birth_date = models.DateField()
    gender = models.CharField(max_length=20)
    medicare_number = models.CharField(max_length=20, blank=True)
    mobile = models.CharField(max_length=20, blank=True)
    fhir_id = models.CharField(max_length=64, blank=True)  # Patient ID in the GP practice system (FHIR)
    history = models.JSONField(default=list)  # [{"type": "condition", "text": "..."}]

    def __str__(self):
        return f"{self.given_name} {self.family_name}"


class Referral(models.Model):
    STATUS_CHOICES = [
        ("sent", "Sent"),
        ("accepted", "Accepted, waiting for patient to book"),
        ("booked", "Appointment booked"),
        ("completed", "Results sent to GP"),
        ("declined", "Declined"),
    ]
    ALLOWED = {
        "sent": ["accepted", "declined"],
        "accepted": ["booked"],
        "booked": ["completed"],
    }
    URGENCY_CHOICES = [("routine", "Routine"), ("soon", "Soon")]

    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, related_name="referrals")
    referrer = models.ForeignKey(StaffProfile, on_delete=models.PROTECT, related_name="referrals_sent")
    from_org = models.ForeignKey(Organisation, on_delete=models.PROTECT, related_name="referrals_out")
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="referrals_in")
    reason = models.TextField()
    attachment = models.FileField(upload_to="attachments/", blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="sent")
    urgency = models.CharField(max_length=20, choices=URGENCY_CHOICES, blank=True)
    booking_token = models.UUIDField(null=True, blank=True, unique=True)  # one-time patient booking link
    created_at = models.DateTimeField(auto_now_add=True)

    @transaction.atomic
    def move_to(self, new_status, actor, note=""):
        """Move to a new status and log a timeline event. actor=None means the patient did it."""
        if new_status not in self.ALLOWED.get(self.status, []):
            raise ValueError(f"Cannot go from {self.status} to {new_status}")
        self.status = new_status
        self.save()
        ReferralEvent.objects.create(referral=self, status=new_status, actor=actor, note=note)


class ReferralEvent(models.Model):
    referral = models.ForeignKey(Referral, on_delete=models.CASCADE, related_name="events")
    status = models.CharField(max_length=20)
    actor = models.ForeignKey(StaffProfile, null=True, blank=True, on_delete=models.PROTECT)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class Message(models.Model):
    referral = models.ForeignKey(Referral, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(StaffProfile, on_delete=models.PROTECT)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class AppointmentSlot(models.Model):
    """A time the specialist clinic has opened for patients to book themselves."""
    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="slots")
    starts_at = models.DateTimeField()
    is_taken = models.BooleanField(default=False)

    class Meta:
        ordering = ["starts_at"]


class Appointment(models.Model):
    referral = models.OneToOneField(Referral, on_delete=models.CASCADE, related_name="appointment")
    slot = models.OneToOneField(AppointmentSlot, on_delete=models.PROTECT)
    booked_at = models.DateTimeField(auto_now_add=True)


class SkinTestResult(models.Model):
    referral = models.ForeignKey(Referral, on_delete=models.CASCADE, related_name="results")
    code = models.CharField(max_length=20)       # e.g. SPT-CAT
    allergen = models.CharField(max_length=100)  # e.g. Cat dander
    wheal_mm = models.DecimalField(max_digits=4, decimal_places=1)  # wheal diameter in mm

    @property
    def positive(self):
        return self.wheal_mm >= 3  # simple rule for the demo: wheal of 3 mm or more is positive


class Correspondence(models.Model):
    """Correspondence received by the GP: specialist letter and SPT results, received over HL7."""
    patient = models.ForeignKey(Patient, on_delete=models.PROTECT)
    referral = models.ForeignKey(Referral, null=True, blank=True, on_delete=models.SET_NULL)
    title = models.CharField(max_length=200)
    body = models.TextField()
    results = models.JSONField(default=list)  # [{"allergen": ..., "wheal_mm": ..., "flag": "A"}]
    hl7_raw = models.TextField()
    message_control_id = models.CharField(max_length=50, unique=True)  # MSH-10, used to ignore duplicate messages
    received_at = models.DateTimeField(auto_now_add=True)