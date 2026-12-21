from django.db import models
from django.utils import timezone


class TariffVersion(models.Model):
    tariff_id = models.BigAutoField(primary_key=True)
    resource = models.ForeignKey("resources.Resource", models.PROTECT, related_name="tariffs")
    approved_by = models.ForeignKey("accounts.Account", models.PROTECT, related_name="approved_tariffs")
    published_by = models.ForeignKey("accounts.Account", models.PROTECT, related_name="published_tariffs")
    valid_from = models.DateTimeField()
    valid_until = models.DateTimeField()
    published_at = models.DateTimeField(default=timezone.now)
    hourly_rate = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        managed = False
        db_table = "tariff_versions"
