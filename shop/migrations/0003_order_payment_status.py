from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('shop', '0002_product_color'),
    ]

    operations = [
        migrations.AddField(
            model_name='order',
            name='payment_status',
            field=models.CharField(
                choices=[('unpaid', 'Unpaid'), ('simulated', 'Simulated (demo only)')],
                default='unpaid',
                max_length=20,
            ),
        ),
    ]
