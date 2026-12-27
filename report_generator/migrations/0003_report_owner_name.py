from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('report_generator', '0002_report_kind_address_places'),
    ]

    operations = [
        migrations.AddField(
            model_name='report',
            name='owner_name',
            field=models.CharField(blank=True, default='', max_length=80),
        ),
    ]
