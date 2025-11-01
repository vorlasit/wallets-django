from rest_framework import status, permissions, generics
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from django.contrib.auth import get_user_model
from .models import Wallet, WalletTransaction, PaymentQR
from .serializers import UserSerializer, WalletSerializer
from decimal import Decimal
import qrcode, base64
from io import BytesIO
from django.db import transaction
from django.contrib.auth.decorators import login_required, user_passes_test
from rest_framework.permissions import IsAuthenticated
from django.views.decorators.csrf import csrf_exempt
from django.contrib import messages

@login_required
def transfer_money_page(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        amount = request.POST.get('amount')

        if not username or not amount:
            messages.error(request, 'Please enter username and amount.')
            return redirect('transfer_money_page')

        try:
            amount = Decimal(amount)
        except:
            messages.error(request, 'Invalid amount.')
            return redirect('transfer_money_page')

        if amount <= 0:
            messages.error(request, 'Amount must be positive.')
            return redirect('transfer_money_page')

        try:
            receiver_user = User.objects.get(username=username)
        except User.DoesNotExist:
            messages.error(request, 'Receiver not found.')
            return redirect('transfer_money_page')

        if receiver_user == request.user:
            messages.error(request, 'Cannot transfer to yourself.')
            return redirect('transfer_money_page')

        # Wallets
        sender_wallet, _ = Wallet.objects.get_or_create(user=request.user)
        receiver_wallet, _ = Wallet.objects.get_or_create(user=receiver_user)

        if sender_wallet.balance < amount:
            messages.error(request, 'Insufficient balance.')
            return redirect('transfer_money_page')

        # ทำ Transaction แบบ atomic
        with transaction.atomic():
            sender_wallet.balance -= amount
            receiver_wallet.balance += amount
            sender_wallet.save()
            receiver_wallet.save()

            WalletTransaction.objects.create(
                wallet=sender_wallet,
                transaction_type='payment',
                amount=amount,
                reference=f'Transfer to {receiver_user.username}'
            )
            WalletTransaction.objects.create(
                wallet=receiver_wallet,
                transaction_type='receive',
                amount=amount,
                reference=f'Transfer from {request.user.username}'
            )

        messages.success(request, f'Transferred {amount} to {receiver_user.username} successfully.')
        return redirect('transfer_money_page')

    return render(request, 'transfer.html')
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def transfer_to_user(request):
    """
    POST /api/wallet/transfer/
    {
        "username": "receiver_username",
        "amount": "100.00"
    }
    """
    sender = request.user
    receiver_username = request.data.get('username')
    amount = request.data.get('amount')

    if not receiver_username or not amount:
        return Response({'error': 'username and amount are required'}, status=400)

    try:
        amount = Decimal(amount)
    except:
        return Response({'error': 'Invalid amount'}, status=400)

    if amount <= 0:
        return Response({'error': 'Amount must be positive'}, status=400)

    try:
        receiver_user = User.objects.get(username=receiver_username)
    except User.DoesNotExist:
        return Response({'error': 'Receiver not found'}, status=404)

    if sender == receiver_user:
        return Response({'error': 'Cannot transfer to yourself'}, status=400)

    # Get or create wallets
    sender_wallet, _ = Wallet.objects.get_or_create(user=sender)
    receiver_wallet, _ = Wallet.objects.get_or_create(user=receiver_user)

    if sender_wallet.balance < amount:
        return Response({'error': 'Insufficient balance'}, status=400)

    # Transfer
    sender_wallet.balance -= amount
    receiver_wallet.balance += amount
    sender_wallet.save()
    receiver_wallet.save()

    # Create transaction records
    WalletTransaction.objects.create(wallet=sender_wallet, transaction_type='payment', amount=amount,
                                     reference=f'Transfer to {receiver_user.username}')
    WalletTransaction.objects.create(wallet=receiver_wallet, transaction_type='receive', amount=amount,
                                     reference=f'Transfer from {sender.username}')

    return Response({
        'message': f'Transfer {amount} to {receiver_user.username} success',
        'sender_balance': str(sender_wallet.balance),
        'receiver_balance': str(receiver_wallet.balance)
    })
def is_admin(user):
    return user.is_superuser or user.is_staff

@login_required
@user_passes_test(is_admin)
def all_wallets(request):
    wallets = Wallet.objects.select_related('user').all().order_by('-balance')
    total_balance = sum(w.balance for w in wallets)
    return render(request, 'all_wallets.html', {
        'wallets': wallets,
        'total_balance': total_balance
    })
@login_required
@user_passes_test(is_admin)
def all_transactions(request):
    transactions = (
        WalletTransaction.objects.select_related('wallet__user')
        .order_by('-created_at')
    )
    total_amount = sum(t.amount for t in transactions)
    return render(request, 'all_transactions.html', {
        'transactions': transactions,
        'total_amount': total_amount,
    })
User = get_user_model()

# Register
class RegisterView(generics.CreateAPIView):
    queryset = User.objects.all()
    serializer_class = UserSerializer

@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def get_wallet(request):
    wallet, _ = Wallet.objects.get_or_create(user=request.user)
    serializer = WalletSerializer(wallet)
    return Response(serializer.data)

@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
def deposit(request):
    amount = Decimal(request.data.get('amount'))
    wallet, _ = Wallet.objects.get_or_create(user=request.user)
    wallet.balance += amount
    wallet.save()
    WalletTransaction.objects.create(wallet=wallet, transaction_type='deposit', amount=amount)
    return Response({'message': 'Deposit success', 'balance': str(wallet.balance)})

@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
def generate_qr(request):
    amount = Decimal(request.data.get('amount'))
    wallet, _ = Wallet.objects.get_or_create(user=request.user)
    qr_record = PaymentQR.objects.create(wallet=wallet, amount=amount)

    qr_data = {'qr_id': str(qr_record.id)}
    qr = qrcode.make(qr_data)
    buffer = BytesIO()
    qr.save(buffer, format="PNG")
    qr_base64 = base64.b64encode(buffer.getvalue()).decode('utf-8')

    return Response({'qr_id': str(qr_record.id), 'qr_code': qr_base64})

@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
@transaction.atomic
def pay_by_qr(request):
    qr_id = request.data.get('qr_id')
    try:
        qr_record = PaymentQR.objects.select_for_update().get(id=qr_id)
    except PaymentQR.DoesNotExist:
        return Response({'error': 'Invalid QR code'}, status=400)

    if qr_record.is_used:
        return Response({'error': 'QR code already used'}, status=400)

    sender_wallet, _ = Wallet.objects.get_or_create(user=request.user)
    receiver_wallet = qr_record.wallet
    amount = qr_record.amount

    if sender_wallet.balance < amount:
        return Response({'error': 'Insufficient balance'}, status=400)

    # Transfer
    sender_wallet.balance -= amount
    receiver_wallet.balance += amount
    sender_wallet.save()
    receiver_wallet.save()

    WalletTransaction.objects.create(wallet=sender_wallet, transaction_type='payment', amount=amount)
    WalletTransaction.objects.create(wallet=receiver_wallet, transaction_type='receive', amount=amount)

    # Mark QR used
    qr_record.is_used = True
    qr_record.save()

    return Response({'message': 'Payment success, QR closed'})
from django.shortcuts import render, redirect
 
@login_required
def wallet_view(request):
    wallet, _ = Wallet.objects.get_or_create(user=request.user)
    return render(request, 'wallet.html', {'wallet': wallet})

@login_required
def transaction_list(request):
    wallet, _ = Wallet.objects.get_or_create(user=request.user)
    transactions = WalletTransaction.objects.filter(wallet=wallet).order_by('-created_at')
    return render(request, 'transactions.html', {
        'wallet': wallet,
        'transactions': transactions
    })
