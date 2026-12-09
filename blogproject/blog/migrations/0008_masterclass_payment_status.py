from django.db import migrations, models
from django.db.models import F


def mark_existing_as_paid(apps, schema_editor):
    """Every registration saved before this change was saved only after payment."""
    Registration = apps.get_model("blog", "MasterClassRegistration")
    Registration.objects.update(payment_status="paid", paid_at=F("created_at"))


class Migration(migrations.Migration):

    dependencies = [
        ("blog", "0007_masterclass_optional_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="masterclassregistration",
            name="payment_status",
            field=models.CharField(
                choices=[("pending", "Pending"), ("paid", "Paid")],
                db_index=True,
                default="pending",
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name="masterclassregistration",
            name="paid_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="masterclassregistration",
            name="payment_id",
            field=models.CharField(blank=True, max_length=100, null=True, unique=True),
        ),
        migrations.AlterField(
            model_name="masterclassregistration",
            name="order_id",
            field=models.CharField(blank=True, db_index=True, max_length=100, null=True),
        ),
        migrations.AlterField(
            model_name="masterclassregistration",
            name="amount",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10),
        ),
        migrations.RunPython(mark_existing_as_paid, migrations.RunPython.noop),
    ]
