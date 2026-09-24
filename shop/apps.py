from django.apps import AppConfig


class ShopConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'shop'
    verbose_name = 'Kasi Vibes Shop'

    def ready(self):
        from django.contrib import admin
        admin.site.site_header = 'Kasi Vibes Admin'
        admin.site.site_title = 'Kasi Vibes'
        admin.site.index_title = 'Shop management'
