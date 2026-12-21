from django.db import models
from django.utils import timezone


class ResourceType(models.Model):
    type_code = models.TextField(primary_key=True)
    name = models.TextField(unique=True)

    class Meta:
        managed = False
        db_table = "resource_types"

    def __str__(self):
        return self.name


class EquipmentType(models.Model):
    equipment_code = models.TextField(primary_key=True)
    name = models.TextField(unique=True)

    class Meta:
        managed = False
        db_table = "equipment_types"

    def __str__(self):
        return self.name


class Resource(models.Model):
    resource_id = models.BigAutoField(primary_key=True)
    type = models.ForeignKey(ResourceType, models.PROTECT, db_column="type_code")
    resource_code = models.TextField(unique=True)
    name = models.TextField()
    zone = models.TextField()
    capacity = models.IntegerField()
    requires_approval = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)
    equipment = models.ManyToManyField(EquipmentType, through="ResourceEquipment")

    class Meta:
        managed = False
        db_table = "resources"

    def __str__(self):
        return self.name


class ResourceEquipment(models.Model):
    pk = models.CompositePrimaryKey("resource_id", "equipment_id")
    resource = models.ForeignKey(Resource, models.PROTECT)
    equipment = models.ForeignKey(EquipmentType, models.PROTECT, db_column="equipment_code")

    class Meta:
        managed = False
        db_table = "resource_equipment"


class ResourceOutage(models.Model):
    outage_id = models.BigAutoField(primary_key=True)
    resource = models.ForeignKey(Resource, models.PROTECT, related_name="outages")
    reported_by = models.ForeignKey("accounts.Account", models.PROTECT)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    reason = models.TextField()
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = "resource_outages"
