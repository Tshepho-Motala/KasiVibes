# Kasi Vibes

Kasi Vibes combines the React/Vite storefront from `main` with the Django shop,
catalog, session cart, checkout, and admin from `master`.

## Requirements

- Python version supported by the Django version in `requirements.txt`
- Node.js and npm

## Run locally

From the project root, install the Django dependency and initialize the database:

```powershell
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_products
python manage.py runserver
```

In a second terminal, start the React development server:

```powershell
cd frontend
npm install
npm run dev
```

Open the Vite URL printed in the terminal (usually `http://localhost:5173`).
Vite proxies `/api/` and `/admin/` to Django, so the storefront uses Django's
session cart and database catalog.

Customers can register or sign in with an email and password from the account
screen. Profiles and authenticated order history are stored by Django; guest
checkout remains available. Passwords use Django's configured validators and
password hashing.

Create an administrator with `python manage.py createsuperuser`, then sign in
at `http://localhost:5173/admin/`.

## Build the combined app

Build the React assets and collect Django static files:

```powershell
cd frontend
npm run build
cd ..
python manage.py collectstatic
```

The Django root page serves the built React app when the build is present.
Checkout uses PayFast's hosted payment page, so this store never receives or
stores card details. Configure the merchant credentials in the environment
before accepting orders; credentials must not be committed to source control.
For local sandbox testing, set these in the same PowerShell window used to run
Django:

```powershell
$env:PAYFAST_SANDBOX = "true"
$env:PAYFAST_MERCHANT_ID = "<sandbox-merchant-id>"
$env:PAYFAST_MERCHANT_KEY = "<sandbox-merchant-key>"
$env:PAYFAST_PASSPHRASE = "<sandbox-passphrase>"
$env:SITE_URL = "https://<public-storefront-host>"
$env:PAYFAST_NOTIFY_URL = "https://<public-backend-host>/api/payments/payfast/itn/"
python manage.py runserver
```

The PayFast ITN URL must be publicly reachable over HTTPS, including for
sandbox testing. PayFast signatures and server-to-server ITN validation are
checked before an order is marked paid. A payment confirmation email is sent
only after a verified successful payment. In development, email is written to
the Django console; configure `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`,
`EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, and
`DEFAULT_FROM_EMAIL` for your mail provider.

For production, set `PAYFAST_SANDBOX` to `false` and use the live PayFast
merchant credentials, a production HTTPS `SITE_URL`/`PAYFAST_NOTIFY_URL`, and a
production email backend. Also set `DJANGO_DEBUG=false`,
`DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, and
`DJANGO_CSRF_TRUSTED_ORIGINS`; live payments are refused while Django debug mode
is enabled. Orders are assigned unique `KV-...` numbers and appear in account
history by their linked account or matching email address.
