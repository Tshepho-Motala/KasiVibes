import json

from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import Category, CustomerProfile, Order, OrderItem, Product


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
        self.assertIsNone(order.user)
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


class AccountApiTests(TestCase):
    def setUp(self):
        category = Category.objects.create(name='Tees', slug='account-tees')
        self.product = Product.objects.create(
            category=category,
            name='Account Test Tee',
            slug='account-test-tee',
            price='120.00',
            image_url='https://example.com/account-tee.jpg',
            available_sizes='M',
            stock=3,
        )

    def post_json(self, path, payload):
        return self.client.post(
            path,
            data=json.dumps(payload),
            content_type='application/json',
        )

    def test_anonymous_account_bootstrap_sets_csrf_cookie(self):
        response = self.client.get('/api/account/')

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()['user'])
        self.assertIn('csrftoken', response.cookies)

    def test_registration_creates_hashed_password_and_session(self):
        password = 'Vibes-Strong-Pass-42'
        response = self.post_json('/api/account/register/', {
            'name': 'Ada Lovelace',
            'email': 'Ada@example.com',
            'password': password,
        })

        self.assertEqual(response.status_code, 201)
        user = get_user_model().objects.get(email='ada@example.com')
        self.assertNotEqual(user.password, password)
        self.assertTrue(user.check_password(password))
        self.assertTrue(CustomerProfile.objects.filter(user=user).exists())
        self.assertIn('_auth_user_id', self.client.session)
        self.assertEqual(response.json()['user']['name'], 'Ada Lovelace')
        self.assertEqual(
            response.json()['user']['member_since'],
            user.date_joined.strftime('%Y'),
        )

    def test_registration_enforces_password_validators(self):
        response = self.post_json('/api/account/register/', {
            'name': 'Ada Lovelace',
            'email': 'ada@example.com',
            'password': 'short',
        })

        self.assertEqual(response.status_code, 400)
        self.assertIn('password', response.json()['errors'])
        self.assertFalse(get_user_model().objects.exists())

    def test_registration_rejects_duplicate_email(self):
        get_user_model().objects.create_user(
            username='ada@example.com',
            email='ada@example.com',
            password='Vibes-Strong-Pass-42',
        )

        response = self.post_json('/api/account/register/', {
            'name': 'Another Customer',
            'email': 'ADA@example.com',
            'password': 'Another-Strong-Pass-42',
        })

        self.assertEqual(response.status_code, 400)
        self.assertIn('email', response.json()['errors'])

    def test_login_and_logout_use_django_session(self):
        user = get_user_model().objects.create_user(
            username='customer@example.com',
            email='customer@example.com',
            password='Vibes-Strong-Pass-42',
        )

        failed_login = self.post_json('/api/account/login/', {
            'email': user.email,
            'password': 'incorrect password',
        })
        self.assertEqual(failed_login.status_code, 400)

        response = self.post_json('/api/account/login/', {
            'email': user.email,
            'password': 'Vibes-Strong-Pass-42',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/api/account/').json()['user']['email'], user.email)

        logout_response = self.post_json('/api/account/logout/', {})
        self.assertEqual(logout_response.status_code, 200)
        self.assertIsNone(self.client.get('/api/account/').json()['user'])

    def test_profile_changes_persist(self):
        user = get_user_model().objects.create_user(
            username='customer@example.com',
            email='customer@example.com',
            password='Vibes-Strong-Pass-42',
        )
        self.client.force_login(user)

        response = self.post_json('/api/account/profile/', {
            'name': 'Customer Updated',
            'email': 'updated@example.com',
            'phone': '0123456789',
            'address': '1 Main Street',
        })

        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        profile = CustomerProfile.objects.get(user=user)
        self.assertEqual(user.get_full_name(), 'Customer Updated')
        self.assertEqual(user.email, 'updated@example.com')
        self.assertEqual(profile.phone, '0123456789')
        self.assertEqual(profile.address, '1 Main Street')
        self.client.logout()
        login_response = self.post_json('/api/account/login/', {
            'email': 'updated@example.com',
            'password': 'Vibes-Strong-Pass-42',
        })
        self.assertEqual(login_response.status_code, 200)

    def test_authenticated_checkout_is_linked_to_account_history(self):
        user = get_user_model().objects.create_user(
            username='customer@example.com',
            email='customer@example.com',
            password='Vibes-Strong-Pass-42',
        )
        self.client.force_login(user)
        self.post_json('/api/cart/add/', {
            'product_id': self.product.pk,
            'size': 'M',
            'quantity': 1,
        })

        response = self.post_json('/api/orders/', {
            'full_name': 'Test Customer',
            'email': user.email,
            'address': '1 Main Street',
            'city': 'Daveyton',
            'postal_code': '1520',
            'payment_mode': 'demo',
        })

        self.assertEqual(response.status_code, 201)
        order = Order.objects.get()
        self.assertEqual(order.user, user)
        other_user = get_user_model().objects.create_user(
            username='other@example.com',
            email='other@example.com',
            password='Vibes-Strong-Pass-42',
        )
        Order.objects.create(
            user=other_user,
            full_name='Other Customer',
            email=other_user.email,
            address='2 Main Street',
            city='Daveyton',
            postal_code='1520',
            total='50.00',
        )
        account_orders = self.client.get('/api/account/').json()['orders']
        self.assertEqual(len(account_orders), 1)
        self.assertEqual(account_orders[0]['id'], f'#KV-{order.pk}')
