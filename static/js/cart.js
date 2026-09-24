window.CartAPI = (function () {
  function headers() {
    return {
      'Content-Type': 'application/json',
      'X-CSRFToken': window.CSRF_TOKEN || '',
    };
  }

  function updateBadge(data) {
    const el = document.getElementById('cart-count');
    if (el && data && typeof data.count !== 'undefined') {
      el.textContent = data.count;
    }
    return data;
  }

  async function add(productId, size, quantity) {
    const res = await fetch('/api/cart/add/', {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify({
        product_id: productId,
        size: size,
        quantity: quantity,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Could not add to cart');
    return updateBadge(data);
  }

  async function update(productId, size, quantity) {
    const res = await fetch('/api/cart/update/', {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify({
        product_id: productId,
        size: size,
        quantity: quantity,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Could not update cart');
    return updateBadge(data);
  }

  async function remove(productId, size) {
    const res = await fetch('/api/cart/remove/', {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify({
        product_id: productId,
        size: size,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Could not remove item');
    return updateBadge(data);
  }

  return { add, update, remove };
})();
