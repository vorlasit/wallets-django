from django.urls import path
from . import views
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

urlpatterns = [
    path('register/', views.RegisterView.as_view(), name='register'),
    path('token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    path('wallet/', views.get_wallet),
    path('wallet/deposit/', views.deposit),
    path('wallet/generate_qr/', views.generate_qr),
    path('wallet/pay_by_qr/', views.pay_by_qr),

    path('wallets/all/', views.all_wallets, name='all_wallets'),
    path('transactions/all/', views.all_transactions, name='all_transactions'),
    path('wallet/transfer/page/', views.transfer_money_page, name='transfer_money_page'),

    path('wallet/transfer/', views.transfer_to_user, name='transfer_to_user'),
    # Template View
    path('wallet/view/', views.wallet_view, name='wallet_view'),
    path('wallet/transactions/', views.transaction_list, name='wallet_transactions'),
]
