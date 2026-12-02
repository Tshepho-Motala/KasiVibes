from decimal import Decimal
from .models import Product


class Cart:
    """Session-backed shopping cart."""

    SESSION_KEY = 'cart'

    def __init__(self, request):
        self.session = request.session
        cart = self.session.get(self.SESSION_KEY)
        if cart is None:
            cart = self.session[self.SESSION_KEY] = {}
        self.cart = cart

    def _item_key(self, product_id, size):
        return f'{product_id}:{size}'

    def add(self, product, size, quantity=1):
        key = self._item_key(product.id, size)
        if key in self.cart:
            self.cart[key]['quantity'] += quantity
        else:
            self.cart[key] = {
                'product_id': product.id,
                'size': size,
                'quantity': quantity,
                'price': str(product.price),
            }
        self.save()

    def quantity(self, product_id, size):
        return self.cart.get(self._item_key(product_id, size), {}).get('quantity', 0)

    def update(self, product_id, size, quantity):
        key = self._item_key(product_id, size)
        if key in self.cart:
            if quantity <= 0:
                del self.cart[key]
            else:
                self.cart[key]['quantity'] = quantity
            self.save()

    def remove(self, product_id, size):
        key = self._item_key(product_id, size)
        if key in self.cart:
            del self.cart[key]
            self.save()

    def clear(self):
        self.session[self.SESSION_KEY] = {}
        self.cart = self.session[self.SESSION_KEY]
        self.save()

    def save(self):
        self.session.modified = True

    def __iter__(self):
        product_ids = {item['product_id'] for item in self.cart.values()}
        products = {p.id: p for p in Product.objects.filter(id__in=product_ids)}
        for item in self.cart.values():
            product = products.get(item['product_id'])
            if not product:
                continue
            price = product.price
            quantity = item['quantity']
            yield {
                'product': product,
                'product_id': product.id,
                'name': product.name,
                'slug': product.slug,
                'image_url': product.image_url,
                'size': item['size'],
                'quantity': quantity,
                'price': price,
                'subtotal': price * quantity,
            }

    def __len__(self):
        return sum(item['quantity'] for item in self.cart.values())

    @property
    def total(self):
        return sum(
            (item['price'] * item['quantity'] for item in self),
            Decimal('0'),
        )

    def to_dict(self):
        items = list(self)
        return {
            'items': [
                {
                    'product_id': i['product_id'],
                    'name': i['name'],
                    'slug': i['slug'],
                    'image_url': i['image_url'],
                    'category': i['product'].category.name,
                    'color': i['product'].color,
                    'sizes': i['product'].size_list(),
                    'inventory': i['product'].stock,
                    'badge': 'Featured' if i['product'].is_featured else None,
                    'size': i['size'],
                    'quantity': i['quantity'],
                    'price': str(i['price']),
                    'subtotal': str(i['subtotal']),
                }
                for i in items
            ],
            'count': len(self),
            'total': str(self.total),
        }
