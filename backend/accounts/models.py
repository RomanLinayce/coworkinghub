from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.hashers import check_password
from django.db import models
from django.utils import timezone


class Role(models.Model):
    role_code = models.TextField(primary_key=True)
    name = models.TextField(unique=True)

    class Meta:
        managed = False
        db_table = "roles"

    def __str__(self):
        return self.name


class AccountManager(BaseUserManager):
    def get_by_natural_key(self, username):
        return self.get(email__iexact=username.strip())


class Account(AbstractBaseUser):
    account_id = models.BigAutoField(primary_key=True)

    role = models.ForeignKey(
        Role,
        on_delete=models.PROTECT,
        db_column="role_code",
        related_name="accounts",
    )

    email = models.EmailField(unique=True)
    display_name = models.TextField()

    password = models.TextField(db_column="password_hash")

    created_at = models.DateTimeField(default=timezone.now)
    archived_at = models.DateTimeField(null=True, blank=True)

    last_login = None

    objects = AccountManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["display_name", "role"]

    class Meta:
        managed = False
        db_table = "accounts"

    @property
    def is_active(self):
        return self.archived_at is None

    def check_password(self, raw_password):
        return check_password(raw_password, self.password)

    def __str__(self):
        return self.display_name