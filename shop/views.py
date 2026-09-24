import json
from decimal import Decimal

from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from .cart import Cart
from .models import Category, Order, OrderItem, Product


def home(request):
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


def cart_page(request):
    cart = Cart(request)
    return render(request, 'shop/cart.html', {
        'cart_items': list(cart),
        'cart_total': cart.total,
    })


@require_GET
def cart_api(request):
    return JsonResponse(Cart(request).to_dict())


@require_POST
def cart_add(request):
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    product_id = data.get('product_id')
    size = data.get('size', 'M')
    quantity = int(data.get('quantity', 1))

    product = get_object_or_404(Product, pk=product_id)
    if size not in product.size_list():
        return JsonResponse({'error': 'Invalid size'}, status=400)
    if quantity < 1:
        return JsonResponse({'error': 'Invalid quantity'}, status=400)

    cart = Cart(request)
    cart.add(product, size, quantity)
    return JsonResponse(cart.to_dict())


@require_POST
def cart_update(request):
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    product_id = int(data.get('product_id'))
    size = data.get('size')
    quantity = int(data.get('quantity', 1))

    cart = Cart(request)
    cart.update(product_id, size, quantity)
    return JsonResponse(cart.to_dict())


@require_POST
def cart_remove(request):
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    cart = Cart(request)
    cart.remove(int(data.get('product_id')), data.get('size'))
    return JsonResponse(cart.to_dict())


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
