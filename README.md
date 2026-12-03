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
Checkout includes a simulated payment confirmation only. No card details are
collected, no payment provider is contacted, and no money is charged. Orders
remain pending for fulfillment.
