from django.db import models
from django.utils import timezone


class BookingStatus(models.Model):
    status_code = models.TextField(primary_key=True)
    name = models.TextField(unique=True)

    class Meta:
        managed = False
        db_table = "booking_statuses"

    def __str__(self):
        return self.name


class Booking(models.Model):
    HOLDING = ("pending", "confirmed", "access_granted")
    booking_id = models.BigAutoField(primary_key=True)
    resource = models.ForeignKey("resources.Resource", models.PROTECT, related_name="bookings")
    client = models.ForeignKey("accounts.Account", models.PROTECT, related_name="bookings")
    status = models.ForeignKey(BookingStatus, models.PROTECT, db_column="status_code")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    created_at = models.DateTimeField(default=timezone.now)
    agreed_total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        managed = False
        db_table = "bookings"


class BookingPriceSegment(models.Model):
    pk = models.CompositePrimaryKey("booking_id", "starts_at")
    booking = models.ForeignKey(Booking, models.PROTECT, related_name="segments")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    tariff = models.ForeignKey("tariffs.TariffVersion", models.PROTECT)

    class Meta:
        managed = False
        db_table = "booking_price_segments"


class BookingEvent(models.Model):
    event_id = models.BigAutoField(primary_key=True)
    booking = models.ForeignKey(Booking, models.PROTECT, related_name="events")
    status = models.ForeignKey(BookingStatus, models.PROTECT, db_column="status_code")
    actor = models.ForeignKey("accounts.Account", models.PROTECT, null=True, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now)
    reason = models.TextField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "booking_events"
