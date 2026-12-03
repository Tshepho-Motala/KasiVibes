import hashlib
import hmac
from urllib.error import URLError
from urllib.parse import quote_plus, urlencode
from urllib.request import Request, urlopen

from django.conf import settings


class PayFastConfigurationError(Exception):
    pass


class PayFastValidationUnavailable(Exception):
    pass


def payfast_is_configured():
    credentials_configured = all((
        settings.PAYFAST_MERCHANT_ID,
        settings.PAYFAST_MERCHANT_KEY,
        settings.PAYFAST_PASSPHRASE,
    ))
    secure_callback_urls = all(
        url.startswith('https://')
        for url in (
            settings.PAYFAST_RETURN_URL,
            settings.PAYFAST_CANCEL_URL,
            settings.PAYFAST_NOTIFY_URL,
        )
    )
    return credentials_configured and secure_callback_urls


def payfast_signature(data):
    values = [
        (key, str(value).strip().replace('+', ' '))
        for key, value in data.items()
        if key != 'signature' and value not in (None, '')
    ]
    payload = urlencode(values)
    if settings.PAYFAST_PASSPHRASE:
        payload += '&passphrase=' + quote_plus(settings.PAYFAST_PASSPHRASE.strip())
    return hashlib.md5(payload.encode('utf-8')).hexdigest()


def create_payfast_fields(order):
    if not payfast_is_configured():
        raise PayFastConfigurationError(
            'PayFast requires merchant credentials and HTTPS return, cancel, and notification URLs.'
        )

    first_name, _, last_name = order.full_name.partition(' ')
    fields = {
        'merchant_id': settings.PAYFAST_MERCHANT_ID,
        'merchant_key': settings.PAYFAST_MERCHANT_KEY,
        'return_url': settings.PAYFAST_RETURN_URL,
        'cancel_url': settings.PAYFAST_CANCEL_URL,
        'notify_url': settings.PAYFAST_NOTIFY_URL,
        'name_first': first_name,
        'name_last': last_name,
        'email_address': order.email,
        'm_payment_id': order.order_number,
        'amount': f'{order.total:.2f}',
        'item_name': f'Order {order.order_number}',
    }
    fields['signature'] = payfast_signature(fields)
    return fields


def validate_payfast_itn(data):
    signature = data.get('signature', '')
    if not signature:
        return False
    try:
        signature_matches = hmac.compare_digest(
            signature.encode('ascii'),
            payfast_signature(data).encode('ascii'),
        )
    except UnicodeEncodeError:
        return False
    if not signature_matches:
        return False

    request = Request(
        settings.PAYFAST_VALIDATE_URL,
        data=urlencode(data).encode('utf-8'),
        headers={'Content-Type': 'application/x-www-form-urlencoded'},
        method='POST',
    )
    try:
        with urlopen(request, timeout=10) as response:
            return response.read().decode('utf-8').strip() == 'VALID'
    except (TimeoutError, URLError) as error:
        raise PayFastValidationUnavailable from error
