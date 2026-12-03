import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .cart import Cart
from .models import Category, CustomerProfile, Order, OrderItem, Product
from .payments import (
    PayFastConfigurationError,
    PayFastValidationUnavailable,
    create_payfast_fields,
    payfast_is_configured,
    validate_payfast_itn,
)


class CheckoutError(Exception):
    def __init__(self, message, status):
        self.message = message
        self.status = status


def _account_order_data(order):
    status = {
        'pending': 'Processing',
        'paid': 'Processing',
        'shipped': 'Shipped',
        'cancelled': 'Cancelled',
    }.get(order.status, 'Processing')
    line_items = [
        {
            'name': item.product.name,
            'size': item.size,
            'quantity': item.quantity,
            'price': str(item.price),
            'subtotal': str(item.subtotal),
        }
        for item in order.items.all()
    ]
    return {
        'id': f'#{order.order_number}',
        'date': order.created_at.strftime('%b %d, %Y'),
        'total': str(order.total),
        'status': status,
        'payment_status': order.payment_status,
        'customer': order.full_name,
        'items': sum(item['quantity'] for item in line_items),
        'line_items': line_items,
    }


def _account_data(user):
    profile, _ = CustomerProfile.objects.get_or_create(user=user)
    orders = list(
        Order.objects.filter(Q(user=user) | Q(email__iexact=user.email))
        .prefetch_related('items__product')
    )
    full_name = user.get_full_name().strip() or user.email or user.get_username()
    return {
        'user': {
            'name': full_name,
            'email': user.email,
            'role': 'admin' if user.is_staff else 'customer',
            'member_since': user.date_joined.strftime('%Y'),
            'phone': profile.phone,
            'address': profile.address,
        },
        'orders': [_account_order_data(order) for order in orders],
        'order_count': len(orders),
    }


def _request_string(data, key):
    value = data.get(key, '')
    return value.strip() if isinstance(value, str) else ''


@require_GET
@ensure_csrf_cookie
def account_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({'user': None, 'orders': [], 'order_count': 0})
    return JsonResponse(_account_data(request.user))


@require_POST
def account_register_api(request):
    data = _read_json_object(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    full_name = _request_string(data, 'name')
    email = _request_string(data, 'email').lower()
    password = data.get('password')
    errors = {}
    if not full_name:
        errors['name'] = 'Enter your full name.'
    elif len(full_name) > 150:
        errors['name'] = 'Name must be 150 characters or fewer.'
    if not email:
        errors['email'] = 'Enter your email address.'
    else:
        try:
            validate_email(email)
        except ValidationError:
            errors['email'] = 'Enter a valid email address.'
        if len(email) > 150:
            errors['email'] = 'Email address must be 150 characters or fewer.'
        if get_user_model().objects.filter(
            Q(email__iexact=email) | Q(username__iexact=email)
        ).exists():
            errors['email'] = 'An account with this email already exists.'
    if not isinstance(password, str) or not password:
        errors['password'] = 'Enter a password.'
    if errors:
        return JsonResponse({'errors': errors}, status=400)

    first_name, _, last_name = full_name.partition(' ')
    User = get_user_model()
    candidate = User(
        username=email,
        email=email,
        first_name=first_name,
        last_name=last_name,
    )
    try:
        validate_password(password, user=candidate)
    except ValidationError as error:
        return JsonResponse({'errors': {'password': error.messages}}, status=400)

    try:
        with transaction.atomic():
            user = User.objects.create_user(
                username=email,
                email=email,
                first_name=first_name,
                last_name=last_name,
                password=password,
            )
            CustomerProfile.objects.create(user=user)
    except IntegrityError:
        return JsonResponse(
            {'errors': {'email': 'An account with this email already exists.'}},
            status=400,
        )
    login(request, user)
    return JsonResponse(_account_data(user), status=201)


@require_POST
def account_login_api(request):
    data = _read_json_object(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    email = _request_string(data, 'email').lower()
    password = data.get('password')
    if not email or not isinstance(password, str) or not password:
        return JsonResponse({'error': 'Enter your email address and password.'}, status=400)

    user_record = get_user_model().objects.filter(email__iexact=email).first()
    user = None
    if user_record is not None:
        user = authenticate(
            request,
            username=user_record.get_username(),
            password=password,
        )
    if user is None:
        return JsonResponse({'error': 'Email or password is incorrect.'}, status=400)

    CustomerProfile.objects.get_or_create(user=user)
    login(request, user)
    return JsonResponse(_account_data(user))


@require_POST
def account_logout_api(request):
    logout(request)
    return JsonResponse({'ok': True})


@require_POST
def account_profile_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Sign in to update your profile.'}, status=401)

    data = _read_json_object(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    full_name = _request_string(data, 'name')
    email = _request_string(data, 'email').lower()
    phone = _request_string(data, 'phone')
    address = _request_string(data, 'address')
    errors = {}
    if not full_name:
        errors['name'] = 'Enter your full name.'
    elif len(full_name) > 150:
        errors['name'] = 'Name must be 150 characters or fewer.'
    if not email:
        errors['email'] = 'Enter your email address.'
    else:
        try:
            validate_email(email)
        except ValidationError:
            errors['email'] = 'Enter a valid email address.'
        if len(email) > 150:
            errors['email'] = 'Email address must be 150 characters or fewer.'
        if get_user_model().objects.filter(email__iexact=email).exclude(
            pk=request.user.pk
        ).exists():
            errors['email'] = 'An account with this email already exists.'
    if len(phone) > 30:
        errors['phone'] = 'Phone number must be 30 characters or fewer.'
    if errors:
        return JsonResponse({'errors': errors}, status=400)

    first_name, _, last_name = full_name.partition(' ')
    user = request.user
    user.first_name = first_name
    user.last_name = last_name
    user.email = email
    user.save(update_fields=['first_name', 'last_name', 'email'])
    profile, _ = CustomerProfile.objects.get_or_create(user=user)
    profile.phone = phone
    profile.address = address
    profile.save(update_fields=['phone', 'address'])
    return JsonResponse(_account_data(user))


def home(request):
    frontend_index = Path(settings.BASE_DIR) / 'static' / 'frontend' / 'index.html'
    if frontend_index.is_file():
        return HttpResponse(frontend_index.read_text(encoding='utf-8'))

    featured = Product.objects.filter(is_featured=True)[:4]
    latest = Product.objects.all()[:8]
    categories = Category.objects.all()
    return render(request, 'shop/home.html', {
        'featured': featured,
        'latest': latest,
        'categories': categories,
    })


def catalog(request):
    products = Product.objects.select_related('category').all()
    categories = Category.objects.all()
    category_slug = request.GET.get('category')
    q = request.GET.get('q', '').strip()

    active_category = None
    if category_slug:
        active_category = get_object_or_404(Category, slug=category_slug)
        products = products.filter(category=active_category)
    if q:
        products = products.filter(name__icontains=q)

    return render(request, 'shop/catalog.html', {
        'products': products,
        'categories': categories,
        'active_category': active_category,
        'query': q,
    })


def product_detail(request, slug):
    product = get_object_or_404(Product.objects.select_related('category'), slug=slug)
    related = (
        Product.objects.filter(category=product.category)
        .exclude(pk=product.pk)[:4]
    )
    return render(request, 'shop/product.html', {
        'product': product,
        'related': related,
    })


@require_GET
@ensure_csrf_cookie
def products_api(request):
    products = Product.objects.select_related('category').all()
    return JsonResponse({
        'products': [
            {
                'id': product.pk,
                'name': product.name,
                'category': product.category.name,
                'price': str(product.price),
                'image': product.image_url,
                'color': product.color,
                'sizes': product.size_list(),
                'inventory': product.stock,
                'badge': 'Featured' if product.is_featured else None,
            }
            for product in products
        ],
    })


def cart_page(request):
    cart = Cart(request)
    return render(request, 'shop/cart.html', {
        'cart_items': list(cart),
        'cart_total': cart.total,
    })


@require_GET
@ensure_csrf_cookie
def cart_api(request):
    return JsonResponse(Cart(request).to_dict())


def _read_json_object(request):
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _positive_integer(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


@require_POST
def cart_add(request):
    data = _read_json_object(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    product_id = _positive_integer(data.get('product_id'))
    quantity = _positive_integer(data.get('quantity', 1))
    size = data.get('size', 'M')
    if product_id is None or quantity is None or not isinstance(size, str):
        return JsonResponse({'error': 'Invalid product, size, or quantity'}, status=400)

    product = Product.objects.filter(pk=product_id).first()
    if product is None:
        return JsonResponse({'error': 'Product not found'}, status=404)
    if size not in product.size_list():
        return JsonResponse({'error': 'Invalid size'}, status=400)

    cart = Cart(request)
    current_quantity = cart.quantity(product.pk, size)
    if current_quantity + quantity > product.stock:
        return JsonResponse({'error': 'Requested quantity exceeds available stock'}, status=409)
    cart.add(product, size, quantity)
    return JsonResponse(cart.to_dict())


@require_POST
def cart_update(request):
    data = _read_json_object(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    product_id = _positive_integer(data.get('product_id'))
    size = data.get('size')
    try:
        quantity = int(data.get('quantity', 1))
    except (TypeError, ValueError):
        return JsonResponse({'error': 'Invalid quantity'}, status=400)
    if product_id is None or not isinstance(size, str) or quantity < 0:
        return JsonResponse({'error': 'Invalid product, size, or quantity'}, status=400)

    product = Product.objects.filter(pk=product_id).first()
    if product is None:
        return JsonResponse({'error': 'Product not found'}, status=404)
    if size not in product.size_list():
        return JsonResponse({'error': 'Invalid size'}, status=400)
    if quantity > product.stock:
        return JsonResponse({'error': 'Requested quantity exceeds available stock'}, status=409)
    cart = Cart(request)
    cart.update(product_id, size, quantity)
    return JsonResponse(cart.to_dict())


@require_POST
def cart_remove(request):
    data = _read_json_object(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    product_id = _positive_integer(data.get('product_id'))
    size = data.get('size')
    if product_id is None or not isinstance(size, str):
        return JsonResponse({'error': 'Invalid product or size'}, status=400)
    cart = Cart(request)
    cart.remove(product_id, size)
    return JsonResponse(cart.to_dict())


def _create_order_from_cart(request, details):
    if not payfast_is_configured():
        raise CheckoutError(
            'PayFast requires merchant credentials and HTTPS return, cancel, and notification URLs.',
            503,
        )

    cart = Cart(request)
    items = list(cart)
    if not items:
        raise CheckoutError('Your cart is empty', 400)

    requested_by_product = {}
    for item in items:
        requested_by_product[item['product_id']] = (
            requested_by_product.get(item['product_id'], 0) + item['quantity']
        )

    with transaction.atomic():
        products = Product.objects.select_for_update().filter(
            pk__in=requested_by_product
        ).in_bulk()
        if len(products) != len(requested_by_product):
            raise CheckoutError('A cart product is no longer available', 409)
        for product_id, quantity in requested_by_product.items():
            if products[product_id].stock < quantity:
                raise CheckoutError(
                    f'{products[product_id].name} does not have enough stock',
                    409,
                )

        total = sum(
            (products[item['product_id']].price * item['quantity'] for item in items),
            Decimal('0'),
        )
        order = Order.objects.create(
            **details,
            user=request.user if request.user.is_authenticated else None,
            total=total,
            status='pending',
            payment_status='pending',
        )
        for item in items:
            product = products[item['product_id']]
            OrderItem.objects.create(
                order=order,
                product=product,
                size=item['size'],
                quantity=item['quantity'],
                price=product.price,
            )
        try:
            payment_fields = create_payfast_fields(order)
        except PayFastConfigurationError as error:
            raise CheckoutError(str(error), 503) from error

        for product_id, quantity in requested_by_product.items():
            product = products[product_id]
            product.stock -= quantity
            product.save(update_fields=['stock'])

    cart.clear()
    return order, payment_fields


@require_POST
def order_create_api(request):
    data = _read_json_object(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    fields = ('full_name', 'email', 'address', 'city', 'postal_code')
    details = {
        field: data.get(field, '').strip()
        if isinstance(data.get(field, ''), str) else ''
        for field in fields
    }
    details['email'] = details['email'].lower()
    details['phone'] = (
        data.get('phone', '').strip()
        if isinstance(data.get('phone', ''), str) else ''
    )
    errors = {
        field: 'This field is required.'
        for field, value in details.items()
        if field in fields and not value
    }
    if details['email']:
        try:
            validate_email(details['email'])
        except ValidationError:
            errors['email'] = 'Enter a valid email address.'
    if errors:
        return JsonResponse({'errors': errors}, status=400)

    try:
        order, payment_fields = _create_order_from_cart(request, details)
    except CheckoutError as error:
        return JsonResponse({'error': error.message}, status=error.status)

    return JsonResponse({
        'order': _account_order_data(order),
        'payment': {
            'url': settings.PAYFAST_PROCESS_URL,
            'fields': payment_fields,
        },
    }, status=201)


def checkout(request):
    cart = Cart(request)
    items = list(cart)
    if not items:
        return redirect('shop:cart')

    if request.method == 'POST':
        details = {
            'full_name': request.POST.get('full_name', '').strip(),
            'email': request.POST.get('email', '').strip().lower(),
            'phone': request.POST.get('phone', '').strip(),
            'address': request.POST.get('address', '').strip(),
            'city': request.POST.get('city', '').strip(),
            'postal_code': request.POST.get('postal_code', '').strip(),
        }
        errors = [
            f'{field.replace("_", " ").capitalize()} is required.'
            for field in ('full_name', 'email', 'address', 'city', 'postal_code')
            if not details[field]
        ]
        if details['email']:
            try:
                validate_email(details['email'])
            except ValidationError:
                errors.append('Enter a valid email address.')
        if errors:
            return render(request, 'shop/checkout.html', {
                'cart_items': items,
                'cart_total': cart.total,
                'errors': errors,
                'form': request.POST,
            })

        try:
            order, payment_fields = _create_order_from_cart(request, details)
        except CheckoutError as error:
            return render(request, 'shop/checkout.html', {
                'cart_items': items,
                'cart_total': cart.total,
                'errors': [error.message],
                'form': request.POST,
            }, status=error.status)
        return render(request, 'shop/payfast_redirect.html', {
            'payment_url': settings.PAYFAST_PROCESS_URL,
            'payment_fields': payment_fields,
            'order': order,
        })

    return render(request, 'shop/checkout.html', {
        'cart_items': items,
        'cart_total': cart.total,
        'errors': [],
        'form': {},
    })


def _payment_confirmation_message(order):
    lines = [
        f'- {item.product.name} (size {item.size}) x{item.quantity}: '
        f'R {item.subtotal:.2f}'
        for item in order.items.select_related('product')
    ]
    return '\n'.join([
        f'Payment confirmed for order #{order.order_number}.',
        '',
        'Items:',
        *lines,
        '',
        f'Total: R {order.total:.2f}',
        'Payment status: Paid',
    ])


@csrf_exempt
@require_POST
def payfast_itn(request):
    data = request.POST.dict()
    try:
        valid = validate_payfast_itn(data)
    except PayFastValidationUnavailable:
        return HttpResponse('PayFast validation temporarily unavailable', status=503)
    if not valid:
        return HttpResponseForbidden('Invalid PayFast notification')

    if data.get('merchant_id') != settings.PAYFAST_MERCHANT_ID:
        return HttpResponseForbidden('Unexpected PayFast merchant')

    order_prefix, separator, order_id = data.get('m_payment_id', '').partition('-')
    if (
        order_prefix != 'KV'
        or not separator
        or not order_id.isdigit()
        or len(order_id) > 19
    ):
        return HttpResponseBadRequest('Invalid order number')
    try:
        order = Order.objects.get(pk=int(order_id))
    except Order.DoesNotExist:
        return HttpResponseBadRequest('Order not found')
    if data.get('m_payment_id') != order.order_number:
        return HttpResponseBadRequest('Order number does not match')

    try:
        amount_gross = Decimal(data.get('amount_gross', ''))
    except InvalidOperation:
        return HttpResponseBadRequest('Invalid payment amount')
    if not amount_gross.is_finite() or amount_gross != order.total:
        return HttpResponseBadRequest('Payment amount does not match')
    if data.get('payment_status') != 'COMPLETE':
        return HttpResponse('Notification received')

    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order.pk)
        if order.payment_status != 'paid':
            order.payment_status = 'paid'
            order.status = 'paid'
        if not order.confirmation_email_sent:
            sent_count = send_mail(
                subject=f'Payment confirmed for order #{order.order_number}',
                message=_payment_confirmation_message(order),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[order.email],
                fail_silently=False,
            )
            if sent_count != 1:
                raise RuntimeError('Payment confirmation email was not accepted for delivery.')
            order.confirmation_email_sent = True
        order.save(update_fields=[
            'payment_status',
            'status',
            'confirmation_email_sent',
        ])

    return HttpResponse('OK')
