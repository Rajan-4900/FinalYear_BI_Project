from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('report_generator', '0003_report_owner_name'),
    ]

    operations = [
        migrations.AddField(
            model_name='report',
            name='detailed_pdf',
            field=models.BinaryField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='report',
            name='detailed_page_count',
            field=models.PositiveIntegerField(default=0),
        ),
    ]
