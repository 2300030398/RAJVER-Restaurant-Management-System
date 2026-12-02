# Saffron & Co. — Restaurant Management System (updated)

This ZIP is an update of the supplied Django project. It keeps the original technology and UI architecture:
**Python + Django templates + HTML/CSS/JavaScript + Django ORM**, with SQLite by default and optional PostgreSQL/Supabase.

## Included application areas

### Customer
- Registration and login (phone number field; OTP provider is not configured in this project).
- Menu browsing, category/diet filters, search, cart and dine-in/takeaway ordering.
- Order history and live status polling.
- Table reservations.
- Customer profile with customer ID, account QR, visit count, spending summary and loyalty points.
- Feedback form for food, service and cleanliness.
- One-time exit QR after a bill is staff-confirmed as paid.

### Staff
- Kitchen order board, order status updates, POS, reservations and inventory.
- Inventory stock adjustments and low-stock alerts.
- Exit-pass verification. A valid token is accepted once only and an audit entry is recorded.

### Manager
- Menu CRUD and AI-assisted menu descriptions.
- Sales reports and revenue charts.
- Expanded analytics: monthly revenue, total/completed/pending/cancelled orders, customer count and peak order hour.
- AI business insights and 7-day sales forecast.

## Five AI features
1. **AI concierge chat** — answers restaurant/menu questions using the live menu.
2. **AI meal recommendations** — suggests menu items based on diet, spice, budget and mood.
3. **AI menu-description writer** — drafts dish descriptions for managers.
4. **AI business insights** — interprets sales, popular dishes and low stock.
5. **AI sales forecasting** — estimates the next 7 days from historical paid sales and explains the trend.

The app includes rule-based fallbacks so the features remain usable without a Gemini key. Add `GEMINI_API_KEY` to `.env` to enable Gemini responses. Numeric sales forecasts are calculated locally from recorded sales; they are estimates, not guarantees.

## Setup (Windows)

```powershell
cd new\rms
py -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Open http://127.0.0.1:8000

Demo accounts:
- Customer: `customer` / `customer123`
- Staff: `staff` / `staff123`
- Manager: `manager` / `manager123`

Run tests:

```powershell
python manage.py test restaurant
```

## Configuration

- `GEMINI_API_KEY`: optional Google AI Studio key.
- `DATABASE_URL`: optional PostgreSQL connection string; leave blank for SQLite.
- `TAX_RATE`: tax rate used for bills (default 0.05).
- `DJANGO_SECRET_KEY`: set a unique secret for deployment.
- `.env` is intentionally not included in this ZIP. Create it from `.env.example` and keep credentials private.

## Important integration boundaries

- **UPI / PhonePe:** this project currently records payment when an authorized staff member generates/confirms the bill. It does not include PhonePe merchant API credentials, webhook verification, or your restaurant's original QR image. Do not treat a payment screenshot as verification. A real PhonePe integration requires the merchant account's approved API credentials/webhook setup or the original QR image supplied by the restaurant.
- **Exit door:** the app generates and validates one-time exit QR passes and records successful scans. It does not physically unlock a door by itself. A compatible door controller/relay and a secured local integration service are required for physical unlocking.
- **OTP:** phone number registration is present, but SMS/WhatsApp OTP delivery needs a configured provider and credentials.
- **Capacity:** the demo seed data creates tables with a combined seating capacity of 20. For a real venue, configure table records to match its layout.
- **Hardware scanning:** staff can scan a QR using a phone camera/QR reader and paste the token into the verifier. A camera-based in-browser scanner is not bundled.

## Project architecture

```text
new/rms/
├── config/                 # Django settings and project URLs
├── restaurant/
│   ├── ai/                 # Gemini features and safe fallbacks
│   ├── management/         # Demo data command
│   ├── migrations/         # Database schema
│   ├── services/           # Order, billing, reservation, inventory, reports
│   ├── static/             # CSS and JavaScript
│   ├── templates/          # Customer, staff and manager pages
│   ├── api.py              # JSON endpoints
│   ├── models.py
│   ├── permissions.py
│   ├── urls.py
│   └── views.py
├── manage.py
├── requirements.txt
└── .env.example
```
