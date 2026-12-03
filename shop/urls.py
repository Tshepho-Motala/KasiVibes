from django.urls import path
from . import views

app_name = 'shop'

urlpatterns = [
    path('', views.home, name='home'),
    path('shop/', views.catalog, name='catalog'),
    path('product/<slug:slug>/', views.product_detail, name='product_detail'),
    path('cart/', views.cart_page, name='cart'),
    path('checkout/', views.checkout, name='checkout'),
    path('api/products/', views.products_api, name='products_api'),
    path('api/cart/', views.cart_api, name='cart_api'),
    path('api/cart/add/', views.cart_add, name='cart_add'),
    path('api/cart/update/', views.cart_update, name='cart_update'),
    path('api/cart/remove/', views.cart_remove, name='cart_remove'),
    path('api/orders/', views.order_create_api, name='order_create_api'),
    path('api/payments/payfast/itn/', views.payfast_itn, name='payfast_itn'),
    path('api/account/', views.account_api, name='account_api'),
    path('api/account/register/', views.account_register_api, name='account_register_api'),
    path('api/account/login/', views.account_login_api, name='account_login_api'),
    path('api/account/logout/', views.account_logout_api, name='account_logout_api'),
    path('api/account/profile/', views.account_profile_api, name='account_profile_api'),
]
