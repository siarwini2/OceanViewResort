import django.core.validators
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('rooms', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='SuiteRate',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('suite', models.CharField(choices=[('deluxe', 'Deluxe Suite'), ('executive', 'Executive Suite'), ('premium', 'Premium Ocean Suite'), ('presidential', 'Presidential Suite')], max_length=20, unique=True)),
                ('base_rate', models.DecimalField(decimal_places=2, help_text='Nightly rate in PHP before any peak-season or holiday increase.', max_digits=10, validators=[django.core.validators.MinValueValidator(Decimal('1'))])),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'ordering': ['base_rate'],
            },
        ),
        migrations.CreateModel(
            name='PricingRule',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=80)),
                ('kind', models.CharField(choices=[('peak', 'Peak season'), ('holiday', 'Holiday')], default='peak', max_length=10)),
                ('percent', models.DecimalField(decimal_places=2, help_text='How much to add to the base rate, e.g. 30 for +30%.', max_digits=5, validators=[django.core.validators.MinValueValidator(Decimal('0.01')), django.core.validators.MaxValueValidator(Decimal('300'))], verbose_name='increase (%)')),
                ('start_date', models.DateField()),
                ('end_date', models.DateField(help_text='Last night the rule applies to (same as the start for one day).')),
                ('repeat_yearly', models.BooleanField(default=False, help_text='Apply every year on the same dates (good for Christmas, New Year...).')),
                ('is_active', models.BooleanField(default=True, help_text='Switch off to keep the rule saved without changing any prices.', verbose_name='dynamic active')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'ordering': ['start_date', 'name'],
            },
        ),
    ]
