from django.contrib import admin
from . import models

for m in [models.Organisation, models.Service, models.StaffProfile, models.Patient,
          models.Referral, models.ReferralEvent, models.Message, models.AppointmentSlot,
          models.Appointment, models.SkinTestResult, models.Correspondence]:
    admin.site.register(m)