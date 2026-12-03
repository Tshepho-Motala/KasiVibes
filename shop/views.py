import json
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .cart import Cart
from .models import Category, CustomerProfile, Order, OrderItem, Product


def _account_order_data(order):
    status = {
        'pending': 'Processing',
        'paid': 'Processing',
        'shipped': 'Shipped',
        'cancelled': 'Cancelled',
    }.get(order.status, 'Processing')
    return {
        'id': f'#KV-{order.pk}',
        'date': order.created_at.strftime('%b %d, %Y'),
        'total': str(order.total),
        'status': status,
        'payment_status': order.payment_status,
        'customer': order.full_name,
        'items': sum(item.quantity for item in order.items.all()),
    }


def _account_data(user):
    profile, _ = CustomerProfile.objects.get_or_create(user=user)
    orders = Order.objects.filter(user=user).prefetch_related('items')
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
    }


def _request_string(data, key):
    value = data.get(key, '')
    return value.strip() if isinstance(value, str) else ''


@require_GET
@ensure_csrf_cookie
def account_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({'user': None, 'orders': []})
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


@require_POST
def order_create_api(request):
    data = _read_json_object(request)
    if data is None:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    if data.get('payment_mode') != 'demo':
        return JsonResponse(
            {'error': 'Only simulated demo payments are available; no real charge is made.'},
            status=400,
        )

    fields = ('full_name', 'email', 'address', 'city', 'postal_code')
    details = {
        field: data.get(field, '').strip()
        if isinstance(data.get(field, ''), str) else ''
        for field in fields
    }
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

    cart = Cart(request)
    items = list(cart)
    if not items:
        return JsonResponse({'error': 'Your cart is empty'}, status=400)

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
            return JsonResponse({'error': 'A cart product is no longer available'}, status=409)
        for product_id, quantity in requested_by_product.items():
            if products[product_id].stock < quantity:
                return JsonResponse(
                    {'error': f'{products[product_id].name} does not have enough stock'},
                    status=409,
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
            payment_status='simulated',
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
        for product_id, quantity in requested_by_product.items():
            product = products[product_id]
            product.stock -= quantity
            product.save(update_fields=['stock'])

    cart.clear()
    return JsonResponse({
        'order': {
            'id': f'#KV-{order.pk}',
            'date': order.created_at.strftime('%b %d, %Y'),
            'total': str(order.total),
            'status': 'Processing',
            'payment_status': order.payment_status,
            'customer': order.full_name,
            'items': sum(item['quantity'] for item in items),
        },
    }, status=201)


def checkout(request):
    cart = Cart(request)
    items = list(cart)
    if not items:
        return redirect('shop:cart')

    if request.method == 'POST':
        full_name = request.POST.get('full_name', '').strip()
        email = request.POST.get('email', '').strip()
        phone = request.POST.get('phone', '').strip()
        address = request.POST.get('address', '').strip()
        city = request.POST.get('city', '').strip()
        postal_code = request.POST.get('postal_code', '').strip()

        errors = []
        if not full_name:
            errors.append('Full name is required.')
        if not email:
            errors.append('Email is required.')
        if not address:
            errors.append('Address is required.')
        if not city:
            errors.append('City is required.')
        if not postal_code:
            errors.append('Postal code is required.')

        if errors:
            return render(request, 'shop/checkout.html', {
                'cart_items': items,
                'cart_total': cart.total,
                'errors': errors,
                'form': request.POST,
            })

        order = Order.objects.create(
            full_name=full_name,
            email=email,
            phone=phone,
            address=address,
            city=city,
            postal_code=postal_code,
            user=request.user if request.user.is_authenticated else None,
            total=cart.total or Decimal('0'),
            status='pending',
        )
        for item in items:
            OrderItem.objects.create(
                order=order,
                product=item['product'],
                size=item['size'],
                quantity=item['quantity'],
                price=item['price'],
            )
        cart.clear()
        return render(request, 'shop/order_success.html', {'order': order})

    return render(request, 'shop/checkout.html', {
        'cart_items': items,
        'cart_total': cart.total,
        'errors': [],
        'form': {},
    })
