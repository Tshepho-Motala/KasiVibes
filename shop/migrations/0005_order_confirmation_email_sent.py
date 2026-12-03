from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('shop', '0004_order_user_customerprofile'),
    ]

    operations = [
        migrations.AddField(
            model_name='order',
            name='confirmation_email_sent',
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name='order',
            name='payment_status',
            field=models.CharField(
                choices=[
                    ('unpaid', 'Unpaid'),
                    ('pending', 'Pending'),
                    ('paid', 'Paid'),
                    ('simulated', 'Simulated (demo only)'),
                ],
                default='unpaid',
                max_length=20,
            ),
        ),
    ]
