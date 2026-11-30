from django.contrib import admin

from . import models

for m in (models.Register, models.CashSession, models.CashMovement,
          models.CashCount, models.CashDiscrepancy, models.CashCorrection):
    admin.site.register(m)