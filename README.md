
# LibraHub — Smart Library Management System

## Features
- Admin-only login (no signup and no admins collection)
- Overview dashboard
- Add, view, search, edit, and delete books
- Add/search/delete members
- Issue and return books with a 14-day due date
- Transaction history filters
- Settings and admin profile pages
- MongoDB collections: `books`, `members`, `transactions`

## Default local login
- Username: `admin`
- Password: `LibraAdmin@123`

You can override the login with environment variables `LIBRA_ADMIN_USERNAME` and `LIBRA_ADMIN_PASSWORD`.

## Requirements
- Python 3.10 or newer (Python 3.15 may work, but if a package install fails use Python 3.12/3.13)
- MongoDB Community Server running locally, or a MongoDB connection URI

## Run on Windows / VS Code
Open a terminal in the project directory:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

If PowerShell blocks activation, run this in the current terminal:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
```

Open `http://127.0.0.1:5000`.

## MongoDB
The app uses database `library_db` and creates these collections automatically when first written:
- `books`
- `members`
- `transactions`

No admin collection or admin creation script is required.

## Important notes
- The fixed login password is intentionally not stored in MongoDB. Change it in `app.py` or through environment variables and restart Flask.
- Library settings in this starter version are stored in the signed browser session and are not persisted permanently.
- Set a strong `FLASK_SECRET_KEY` before deployment. Do not expose the Flask debug server or this starter app to the public internet without production security hardening.
