import json

from django.test import TestCase

from .models import Category, Order, OrderItem, Product


class StorefrontApiTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name='Tees', slug='tees')
        self.product = Product.objects.create(
            category=category,
            name='Spaza Block Tee',
            slug='spaza-block-tee',
            price='199.00',
            image_url='https://example.com/tee.jpg',
            color='White',
            available_sizes='S,M',
            stock=5,
            is_featured=True,
        )

    def post_json(self, path, payload):
        return self.client.post(
            path,
            data=json.dumps(payload),
            content_type='application/json',
        )

    def test_products_api_uses_database_products(self):
        response = self.client.get('/api/products/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['products'], [{
            'id': self.product.pk,
            'name': 'Spaza Block Tee',
            'category': 'Tees',
            'price': '199.00',
            'image': 'https://example.com/tee.jpg',
            'color': 'White',
            'sizes': ['S', 'M'],
            'inventory': 5,
            'badge': 'Featured',
        }])

    def test_checkout_creates_order_and_decrements_inventory(self):
        self.post_json('/api/cart/add/', {
            'product_id': self.product.pk,
            'size': 'M',
            'quantity': 2,
        })

        response = self.post_json('/api/orders/', {
            'full_name': 'Test Customer',
            'email': 'customer@example.com',
            'phone': '0123456789',
            'address': '1 Main Street',
            'city': 'Daveyton',
            'postal_code': '1520',
            'payment_mode': 'demo',
        })

        self.assertEqual(response.status_code, 201)
        order = Order.objects.get()
        self.assertEqual(order.total, 398)
        self.assertEqual(order.status, 'pending')
        self.assertEqual(order.payment_status, 'simulated')
        self.assertEqual(response.json()['order']['payment_status'], 'simulated')
        self.assertEqual(OrderItem.objects.get(order=order).quantity, 2)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)
        self.assertEqual(self.client.get('/api/cart/').json()['count'], 0)

    def test_checkout_rejects_insufficient_stock_without_creating_order(self):
        self.post_json('/api/cart/add/', {
            'product_id': self.product.pk,
            'size': 'M',
            'quantity': 2,
        })
        self.product.stock = 1
        self.product.save(update_fields=['stock'])

        response = self.post_json('/api/orders/', {
            'full_name': 'Test Customer',
            'email': 'customer@example.com',
            'address': '1 Main Street',
            'city': 'Daveyton',
            'postal_code': '1520',
            'payment_mode': 'demo',
        })

        self.assertEqual(response.status_code, 409)
        self.assertFalse(Order.objects.exists())

    def test_checkout_rejects_non_demo_payment_mode(self):
        payload = {
            'full_name': 'Test Customer',
            'email': 'customer@example.com',
            'address': '1 Main Street',
            'city': 'Daveyton',
            'postal_code': '1520',
        }

        for payment_mode in (None, 'card'):
            with self.subTest(payment_mode=payment_mode):
                request_data = dict(payload)
                if payment_mode is not None:
                    request_data['payment_mode'] = payment_mode
                response = self.post_json('/api/orders/', request_data)
                self.assertEqual(response.status_code, 400)

        self.assertFalse(Order.objects.exists())

    def test_cart_uses_current_product_price(self):
        self.post_json('/api/cart/add/', {
            'product_id': self.product.pk,
            'size': 'M',
            'quantity': 1,
        })
        self.product.price = '210.00'
        self.product.save(update_fields=['price'])

        response = self.client.get('/api/cart/')

        self.assertEqual(response.json()['total'], '210.00')
        self.assertEqual(response.json()['items'][0]['price'], '210.00')
