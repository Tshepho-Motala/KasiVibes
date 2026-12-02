from django.core.management.base import BaseCommand
from django.utils.text import slugify

from shop.models import Category, Product


SAMPLE_DATA = [
    {
        'category': 'Hoodies',
        'products': [
            {
                'name': 'Daveyton Morning Hoodie',
                'price': '449.00',
                'description': (
                    'Thick fleece for those cold East Rand mornings waiting for the taxi. '
                    'Relaxed fit, kangaroo pocket, soft inside. Easy to wear with jeans or a tracksuit.'
                ),
                'image_url': 'https://images.unsplash.com/photo-1556821840-3a63f95609a7?w=800&q=80',
                'color': 'Charcoal',
                'sizes': 'S,M,L,XL',
                'featured': True,
            },
            {
                'name': 'Eiselen Street Zip',
                'price': '499.00',
                'description': (
                    'Zip hoodie named after the main strip. Washed black, solid zipper, '
                    'hood that actually covers your ears when the wind picks up.'
                ),
                'image_url': 'https://images.unsplash.com/photo-1620799140408-edc6dcb6d633?w=800&q=80',
                'color': 'Black',
                'sizes': 'S,M,L,XL,XXL',
                'featured': False,
            },
        ],
    },
    {
        'category': 'Tees',
        'products': [
            {
                'name': 'Spaza Block Tee',
                'price': '199.00',
                'description': (
                    'Everyday cotton tee with a simple block print. Wash it, wear it to school, '
                    'wear it to the shops — it holds up.'
                ),
                'image_url': 'https://images.unsplash.com/photo-1521572163474-6864f9cf17ab?w=800&q=80',
                'color': 'White',
                'sizes': 'XS,S,M,L,XL',
                'featured': True,
            },
            {
                'name': 'Sunday Service Tee',
                'price': '189.00',
                'description': (
                    'Soft black tee for church, family braai, or just chilling at home. '
                    'Nothing fancy — just clean and comfortable.'
                ),
                'image_url': 'https://images.unsplash.com/photo-1583743814966-8936f5b7be1a?w=800&q=80',
                'color': 'Black',
                'sizes': 'S,M,L,XL',
                'featured': False,
            },
        ],
    },
    {
        'category': 'Tracksuits',
        'products': [
            {
                'name': 'Rank Ready Track Pants',
                'price': '379.00',
                'description': (
                    'Classic tracksuit pants with an elastic waist and side pockets. '
                    'Built for walking, waiting, and looking sorted without trying too hard.'
                ),
                'image_url': 'https://images.unsplash.com/photo-1473966968600-fa801b869a1a?w=800&q=80',
                'color': 'Black',
                'sizes': 'S,M,L,XL',
                'featured': True,
            },
            {
                'name': 'Kasi Denim',
                'price': '429.00',
                'description': (
                    'Loose denim for weekend rounds. Strong stitching, roomy legs, '
                    'fades nicely the more you wear it around the township.'
                ),
                'image_url': 'https://images.unsplash.com/photo-1542272454315-4c01d7abdf4a?w=800&q=80',
                'color': 'Indigo',
                'sizes': 'S,M,L,XL,XXL',
                'featured': False,
            },
        ],
    },
    {
        'category': 'Jackets',
        'products': [
            {
                'name': 'Corrugated Windbreaker',
                'price': '549.00',
                'description': (
                    'Light shell for sudden Gauteng rain. Packs small, dries quick, '
                    'looks sharp over a hoodie when you leave the house.'
                ),
                'image_url': 'https://images.unsplash.com/photo-1591047139829-d91aecb6caea?w=800&q=80',
                'color': 'Olive',
                'sizes': 'S,M,L,XL',
                'featured': True,
            },
            {
                'name': 'Ekurhuleni Bomber',
                'price': '699.00',
                'description': (
                    'Warm bomber for winter evenings. Ribbed cuffs, clean silhouette — '
                    'the jacket you put on when you’re going somewhere that matters.'
                ),
                'image_url': 'https://images.unsplash.com/photo-1551028719-00167b16eac5?w=800&q=80',
                'color': 'Black',
                'sizes': 'M,L,XL',
                'featured': False,
            },
        ],
    },
    {
        'category': 'Caps & Bags',
        'products': [
            {
                'name': 'East Rand Cap',
                'price': '149.00',
                'description': (
                    'Six-panel cap with an adjustable strap. Keeps the sun out of your eyes '
                    'at the soccer field or while you wait at the rank.'
                ),
                'image_url': 'https://images.unsplash.com/photo-1521369909029-2afed882baee?w=800&q=80',
                'color': 'Black',
                'sizes': 'ONE',
                'featured': False,
            },
            {
                'name': 'Corner Shop Sling',
                'price': '279.00',
                'description': (
                    'Small crossbody for your phone, card, and keys. Hands free when you’re '
                    'moving between home, school, and the shops.'
                ),
                'image_url': 'https://images.unsplash.com/photo-1553062407-98eeb64c6a62?w=800&q=80',
                'color': 'Black',
                'sizes': 'ONE',
                'featured': False,
            },
        ],
    },
]


class Command(BaseCommand):
    help = 'Seed Kasi Vibes sample categories and products (ZAR)'

    def handle(self, *args, **options):
        Product.objects.all().delete()
        Category.objects.all().delete()

        created_count = 0
        for group in SAMPLE_DATA:
            cat_name = group['category']
            category, _ = Category.objects.get_or_create(
                slug=slugify(cat_name),
                defaults={'name': cat_name},
            )
            for p in group['products']:
                slug = slugify(p['name'])
                _, created = Product.objects.update_or_create(
                    slug=slug,
                    defaults={
                        'category': category,
                        'name': p['name'],
                        'description': p['description'],
                        'price': p['price'],
                        'image_url': p['image_url'],
                        'color': p['color'],
                        'available_sizes': p['sizes'],
                        'is_featured': p['featured'],
                        'stock': 25,
                    },
                )
                if created:
                    created_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f'Seed complete. {created_count} products loaded for Kasi Vibes. '
                f'Total: {Product.objects.count()}'
            )
        )
