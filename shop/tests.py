import hashlib
import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings

from .models import Category, CustomerProfile, Order, OrderItem, Product
from .payments import payfast_signature, validate_payfast_itn


@override_settings(
    PAYFAST_MERCHANT_ID='test-merchant',
    PAYFAST_MERCHANT_KEY='test-key',
    PAYFAST_PASSPHRASE='test-passphrase',
    PAYFAST_PROCESS_URL='https://sandbox.payfast.co.za/eng/process',
    PAYFAST_VALIDATE_URL='https://sandbox.payfast.co.za/eng/query/validate',
    PAYFAST_RETURN_URL='https://store.example.com/',
    PAYFAST_CANCEL_URL='https://store.example.com/',
    PAYFAST_NOTIFY_URL='https://store.example.com/api/payments/payfast/itn/',
)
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

    def test_payfast_signature_preserves_field_order_and_encoding(self):
        data = {
            'merchant_id': '10000100',
            'item_name': 'Spaza Block Tee',
        }
        expected = hashlib.md5(
            b'merchant_id=10000100&item_name=Spaza+Block+Tee'
            b'&passphrase=test-passphrase'
        ).hexdigest()

        self.assertEqual(payfast_signature(data), expected)

    def test_payfast_itn_requires_signature_and_remote_validation(self):
        data = {
            'merchant_id': 'test-merchant',
            'payment_status': 'COMPLETE',
        }
        data['signature'] = payfast_signature(data)
        remote_response = MagicMock()
        remote_response.__enter__.return_value.read.return_value = b'VALID'

        with patch('shop.payments.urlopen', return_value=remote_response) as urlopen:
            self.assertTrue(validate_payfast_itn(data))
            request = urlopen.call_args.args[0]
            self.assertEqual(
                request.full_url,
                'https://sandbox.payfast.co.za/eng/query/validate',
            )
            self.assertIn(b'merchant_id=test-merchant', request.data)

        with patch('shop.payments.urlopen') as urlopen:
            self.assertFalse(validate_payfast_itn({'signature': 'invalid'}))
            urlopen.assert_not_called()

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
        })

        self.assertEqual(response.status_code, 201)
        order = Order.objects.get()
        self.assertIsNone(order.user)
        self.assertEqual(order.total, 398)
        self.assertEqual(order.status, 'pending')
        self.assertEqual(order.payment_status, 'pending')
        self.assertEqual(order.order_number, f'KV-{order.pk:08d}')
        self.assertEqual(response.json()['order']['id'], f'#{order.order_number}')
        self.assertEqual(response.json()['order']['payment_status'], 'pending')
        self.assertEqual(response.json()['payment']['fields']['amount'], '398.00')
        self.assertEqual(
            response.json()['payment']['fields']['m_payment_id'],
            order.order_number,
        )
        self.assertEqual(OrderItem.objects.get(order=order).quantity, 2)
        self.assertEqual(mail.outbox, [])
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
        })

        self.assertEqual(response.status_code, 409)
        self.assertFalse(Order.objects.exists())

    def test_checkout_requires_payfast_credentials(self):
        self.post_json('/api/cart/add/', {'product_id': self.product.pk, 'size': 'M'})
        with override_settings(
            PAYFAST_MERCHANT_ID='',
            PAYFAST_MERCHANT_KEY='',
            PAYFAST_PASSPHRASE='',
        ):
            response = self.post_json('/api/orders/', {
                'full_name': 'Test Customer',
                'email': 'customer@example.com',
                'address': '1 Main Street',
                'city': 'Daveyton',
                'postal_code': '1520',
            })

        self.assertEqual(response.status_code, 503)
        self.assertFalse(Order.objects.exists())

    def test_verified_payfast_payment_sends_order_confirmation_once(self):
        self.post_json('/api/cart/add/', {
            'product_id': self.product.pk,
            'size': 'M',
            'quantity': 2,
        })
        order_response = self.post_json('/api/orders/', {
            'full_name': 'Test Customer',
            'email': 'customer@example.com',
            'address': '1 Main Street',
            'city': 'Daveyton',
            'postal_code': '1520',
        })
        order = Order.objects.get()
        callback = {
            'merchant_id': 'test-merchant',
            'm_payment_id': order.order_number,
            'amount_gross': '398.00',
            'payment_status': 'COMPLETE',
            'signature': '',
        }
        callback['signature'] = payfast_signature(callback)

        with patch('shop.views.validate_payfast_itn', return_value=True):
            response = self.client.post('/api/payments/payfast/itn/', callback)
            duplicate = self.client.post('/api/payments/payfast/itn/', callback)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(duplicate.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, 'paid')
        self.assertEqual(order.status, 'paid')
        self.assertTrue(order.confirmation_email_sent)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['customer@example.com'])
        self.assertIn(order.order_number, mail.outbox[0].subject)
        self.assertIn('Spaza Block Tee (size M) x2', mail.outbox[0].body)
        self.assertIn('R 398.00', mail.outbox[0].body)
        self.assertIn('Payment status: Paid', mail.outbox[0].body)
        self.assertEqual(order_response.json()['order']['payment_status'], 'pending')

    def test_payfast_notification_rejects_invalid_verification(self):
        with patch('shop.views.validate_payfast_itn', return_value=False):
            response = self.client.post(
                '/api/payments/payfast/itn/',
                {'signature': 'invalid'},
            )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Order.objects.exists())
        self.assertEqual(mail.outbox, [])

    def test_payfast_notification_rejects_amount_mismatch(self):
        order = Order.objects.create(
            full_name='Test Customer',
            email='customer@example.com',
            address='1 Main Street',
            city='Daveyton',
            postal_code='1520',
            total='199.00',
        )
        callback = {
            'merchant_id': 'test-merchant',
            'm_payment_id': order.order_number,
            'amount_gross': '1.00',
            'payment_status': 'COMPLETE',
            'signature': 'signature-is-checked-by-payfast',
        }

        with patch('shop.views.validate_payfast_itn', return_value=True):
            response = self.client.post('/api/payments/payfast/itn/', callback)

        self.assertEqual(response.status_code, 400)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, 'unpaid')
        self.assertFalse(order.confirmation_email_sent)
        self.assertEqual(mail.outbox, [])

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


@override_settings(
    PAYFAST_MERCHANT_ID='test-merchant',
    PAYFAST_MERCHANT_KEY='test-key',
    PAYFAST_PASSPHRASE='test-passphrase',
    PAYFAST_PROCESS_URL='https://sandbox.payfast.co.za/eng/process',
    PAYFAST_VALIDATE_URL='https://sandbox.payfast.co.za/eng/query/validate',
    PAYFAST_RETURN_URL='https://store.example.com/',
    PAYFAST_CANCEL_URL='https://store.example.com/',
    PAYFAST_NOTIFY_URL='https://store.example.com/api/payments/payfast/itn/',
)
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
        self.assertEqual(response.json()['order_count'], 0)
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
        self.assertEqual(account_orders[0]['id'], f'#{order.order_number}')
        self.assertEqual(account_orders[0]['line_items'][0]['name'], self.product.name)
        self.assertEqual(
            self.client.get('/api/account/').json()['order_count'],
            1,
        )

    def test_guest_order_is_found_in_account_history_by_email(self):
        user = get_user_model().objects.create_user(
            username='customer@example.com',
            email='customer@example.com',
            password='Vibes-Strong-Pass-42',
        )
        order = Order.objects.create(
            full_name='Guest Customer',
            email='CUSTOMER@example.com',
            address='1 Main Street',
            city='Daveyton',
            postal_code='1520',
            total='120.00',
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            size='M',
            quantity=1,
            price='120.00',
        )
        self.client.force_login(user)

        response = self.client.get('/api/account/')

        self.assertEqual(response.json()['order_count'], 1)
        self.assertEqual(response.json()['orders'][0]['id'], f'#{order.order_number}')
        self.assertEqual(response.json()['orders'][0]['line_items'][0]['size'], 'M')
