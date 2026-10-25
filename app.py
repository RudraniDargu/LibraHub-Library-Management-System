from datetime import datetime, timedelta
from functools import wraps
import os

from bson import ObjectId
from flask import Flask, render_template, request, redirect, url_for, flash, session
from pymongo import MongoClient, DESCENDING
from pymongo.errors import PyMongoError

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "change-this-secret-before-deployment")

# Admin-only login. No admins collection or admin database is required.
ADMIN_USERNAME = os.environ.get("LIBRA_ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("LIBRA_ADMIN_PASSWORD", "admin123")

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/")
client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
db = client["library_db"]

books_col = db["books"]
members_col = db["members"]
transactions_col = db["transactions"]


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


@app.before_request
def protect_admin_pages():
    public_endpoints = {"login", "static", "health"}
    if request.endpoint in public_endpoints:
        return
    if not session.get("is_admin"):
        return redirect(url_for("login"))


def oid(value):
    return ObjectId(value) if ObjectId.is_valid(value) else None


def dashboard_stats():
    total_titles = books_col.count_documents({})
    total_copies = sum((b.get("total_copies", 0) for b in books_col.find({}, {"total_copies": 1})), 0)
    available_copies = sum((b.get("available_copies", 0) for b in books_col.find({}, {"available_copies": 1})), 0)
    issued_count = transactions_col.count_documents({"status": "Issued"})
    member_count = members_col.count_documents({})
    return {
        "total_titles": total_titles,
        "total_copies": total_copies,
        "available_copies": available_copies,
        "issued_count": issued_count,
        "member_count": member_count,
    }


@app.route("/health")
def health():
    try:
        client.admin.command("ping")
        return {"status": "ok", "database": "connected"}
    except PyMongoError:
        return {"status": "error", "database": "disconnected"}, 503


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("is_admin"):
        return redirect(url_for("index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session.clear()
            session["is_admin"] = True
            session["admin_username"] = ADMIN_USERNAME
            flash("Welcome to Libra!", "success")
            return redirect(url_for("index"))
        flash("Invalid username or password.", "error")
    return render_template("login.html")


@app.post("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


@app.route("/")
@login_required
def index():
    stats = dashboard_stats()
    recent_transactions = list(transactions_col.find().sort("issue_date", DESCENDING).limit(5))
    recent_books = list(books_col.find().sort("_id", DESCENDING).limit(5))
    return render_template(
        "index.html",
        stats=stats,
        recent_transactions=recent_transactions,
        recent_books=recent_books,
        now=datetime.now(),
    )


@app.route("/books")
@login_required
def books():
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()
    query = {}
    if search:
        query["$or"] = [
            {"title": {"$regex": search, "$options": "i"}},
            {"author": {"$regex": search, "$options": "i"}},
            {"isbn": {"$regex": search, "$options": "i"}},
            {"category": {"$regex": search, "$options": "i"}},
        ]
    if category:
        query["category"] = category
    book_list = list(books_col.find(query).sort("title", 1))
    categories = sorted([x for x in books_col.distinct("category") if x])
    return render_template("books.html", books=book_list, search=search, category=category, categories=categories)


@app.route("/books/add", methods=["GET", "POST"])
@login_required
def add_book():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        author = request.form.get("author", "").strip()
        isbn = request.form.get("isbn", "").strip()
        category = request.form.get("category", "").strip() or "General"
        publisher = request.form.get("publisher", "").strip()
        shelf = request.form.get("shelf", "").strip()
        description = request.form.get("description", "").strip()
        try:
            year = int(request.form.get("year") or 0)
            quantity = int(request.form.get("quantity") or 1)
        except ValueError:
            flash("Publication year and quantity must be valid numbers.", "error")
            return render_template("add_book.html", form=request.form)
        if not title or not author or quantity < 1:
            flash("Book title, author, and quantity (at least 1) are required.", "error")
            return render_template("add_book.html", form=request.form)
        if isbn and books_col.find_one({"isbn": isbn}):
            flash("A book with this ISBN already exists.", "error")
            return render_template("add_book.html", form=request.form)
        books_col.insert_one({
            "title": title, "author": author, "isbn": isbn, "category": category,
            "publisher": publisher, "year": year or None, "shelf": shelf,
            "description": description, "total_copies": quantity,
            "available_copies": quantity, "created_at": datetime.now(),
        })
        flash("Book added successfully.", "success")
        return redirect(url_for("books"))
    return render_template("add_book.html", form={})


@app.route("/books/edit/<book_id>", methods=["GET", "POST"])
@login_required
def edit_book(book_id):
    book_oid = oid(book_id)
    book = books_col.find_one({"_id": book_oid}) if book_oid else None
    if not book:
        flash("Book not found.", "error")
        return redirect(url_for("books"))
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        author = request.form.get("author", "").strip()
        isbn = request.form.get("isbn", "").strip()
        category = request.form.get("category", "").strip() or "General"
        publisher = request.form.get("publisher", "").strip()
        shelf = request.form.get("shelf", "").strip()
        description = request.form.get("description", "").strip()
        try:
            year = int(request.form.get("year") or 0)
            quantity = int(request.form.get("quantity") or 1)
        except ValueError:
            flash("Year and quantity must be valid numbers.", "error")
            return redirect(url_for("edit_book", book_id=book_id))
        issued = book.get("total_copies", 0) - book.get("available_copies", 0)
        if not title or not author or quantity < 1 or quantity < issued:
            flash("Enter valid details. Quantity cannot be less than copies currently issued.", "error")
            return redirect(url_for("edit_book", book_id=book_id))
        duplicate = books_col.find_one({"isbn": isbn, "_id": {"$ne": book_oid}}) if isbn else None
        if duplicate:
            flash("Another book already uses this ISBN.", "error")
            return redirect(url_for("edit_book", book_id=book_id))
        books_col.update_one({"_id": book_oid}, {"$set": {
            "title": title, "author": author, "isbn": isbn, "category": category,
            "publisher": publisher, "year": year or None, "shelf": shelf,
            "description": description, "total_copies": quantity,
            "available_copies": quantity - issued,
        }})
        flash("Book updated successfully.", "success")
        return redirect(url_for("books"))
    return render_template("edit_book.html", book=book)


@app.post("/books/delete/<book_id>")
@login_required
def delete_book(book_id):
    book_oid = oid(book_id)
    if not book_oid:
        flash("Invalid book ID.", "error")
    elif transactions_col.find_one({"book_id": book_oid, "status": "Issued"}):
        flash("Cannot delete a book with an active issue.", "error")
    else:
        books_col.delete_one({"_id": book_oid})
        flash("Book deleted successfully.", "success")
    return redirect(url_for("books"))


@app.route("/members", methods=["GET", "POST"])
@login_required
def members():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        member_id = request.form.get("member_id", "").strip()
        department = request.form.get("department", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        if not name or not member_id:
            flash("Member name and roll/member number are required.", "error")
        elif members_col.find_one({"member_id": member_id}):
            flash("This roll/member number already exists.", "error")
        else:
            members_col.insert_one({
                "name": name, "member_id": member_id, "department": department,
                "email": email, "phone": phone, "status": "Active",
                "created_at": datetime.now(),
            })
            flash("Member added successfully.", "success")
        return redirect(url_for("members"))
    search = request.args.get("search", "").strip()
    query = {"$or": [
        {"name": {"$regex": search, "$options": "i"}},
        {"member_id": {"$regex": search, "$options": "i"}},
        {"email": {"$regex": search, "$options": "i"}},
    ]} if search else {}
    member_list = list(members_col.find(query).sort("name", 1))
    return render_template("members.html", members=member_list, search=search)


@app.post("/members/delete/<member_id>")
@login_required
def delete_member(member_id):
    member_oid = oid(member_id)
    if not member_oid:
        flash("Invalid member ID.", "error")
    elif transactions_col.find_one({"member_id": member_oid, "status": "Issued"}):
        flash("Cannot delete a member with active issued books.", "error")
    else:
        result = members_col.delete_one({"_id": member_oid})
        flash("Member deleted successfully." if result.deleted_count else "Member not found.",
              "success" if result.deleted_count else "error")
    return redirect(url_for("members"))


@app.route("/transactions", methods=["GET", "POST"])
@login_required
def transactions():
    if request.method == "POST":
        action = request.form.get("action", "")
        member_oid = oid(request.form.get("member_id", ""))
        book_oid = oid(request.form.get("book_id", ""))
        if action == "issue":
            member = members_col.find_one({"_id": member_oid}) if member_oid else None
            book = books_col.find_one({"_id": book_oid}) if book_oid else None
            if not member or not book:
                flash("Select a valid member and book.", "error")
            elif book.get("available_copies", 0) < 1:
                flash("No copies of this book are currently available.", "error")
            else:
                now = datetime.now()
                due = now + timedelta(days=14)
                result = books_col.update_one(
                    {"_id": book_oid, "available_copies": {"$gt": 0}},
                    {"$inc": {"available_copies": -1}},
                )
                if result.modified_count:
                    transactions_col.insert_one({
                        "member_id": member_oid, "member_name": member["name"],
                        "book_id": book_oid, "book_title": book["title"],
                        "issue_date": now, "due_date": due,
                        "return_date": None, "status": "Issued",
                    })
                    flash(f"'{book['title']}' issued to {member['name']}.", "success")
                else:
                    flash("No copies are currently available.", "error")
        elif action == "return":
            transaction_oid = oid(request.form.get("transaction_id", ""))
            loan = transactions_col.find_one({"_id": transaction_oid, "status": "Issued"}) if transaction_oid else None
            if not loan:
                flash("Active transaction not found or already returned.", "error")
            else:
                result = transactions_col.update_one(
                    {"_id": transaction_oid, "status": "Issued"},
                    {"$set": {"status": "Returned", "return_date": datetime.now()}},
                )
                if result.modified_count:
                    books_col.update_one({"_id": loan["book_id"]}, {"$inc": {"available_copies": 1}})
                    flash("Book returned successfully.", "success")
        else:
            flash("Invalid transaction action.", "error")
        return redirect(url_for("transactions"))

    status = request.args.get("status", "All")
    query = {} if status == "All" else {"status": status}
    loan_list = list(transactions_col.find(query).sort("issue_date", DESCENDING))
    member_list = list(members_col.find().sort("name", 1))
    available_books = list(books_col.find({"available_copies": {"$gt": 0}}).sort("title", 1))
    return render_template(
        "transactions.html", transactions=loan_list, members=member_list,
        books=available_books, status=status, today=datetime.now().strftime("%Y-%m-%d"),
    )


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    if request.method == "POST":
        # Only non-sensitive library contact information is saved in app session.
        session["library_name"] = request.form.get("library_name", "Libra Library").strip()
        session["contact_email"] = request.form.get("contact_email", "").strip()
        session["address"] = request.form.get("address", "").strip()
        session["contact_number"] = request.form.get("contact_number", "").strip()
        flash("Settings saved for this browser session.", "success")
        return redirect(url_for("settings"))
    details = {
        "library_name": session.get("library_name", "Libra Library"),
        "contact_email": session.get("contact_email", ""),
        "address": session.get("address", ""),
        "contact_number": session.get("contact_number", ""),
    }
    return render_template("settings.html", details=details)


@app.route("/profile")
@login_required
def profile():
    admin = {"username": ADMIN_USERNAME, "email": "admin@libra.local", "role": "Administrator"}
    return render_template("profile.html", admin=admin)


@app.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    # Hardcoded-credential setup: password changes are not persisted.
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")
        if current != ADMIN_PASSWORD:
            flash("Current password is incorrect.", "error")
        elif len(new) < 8:
            flash("New password must be at least 8 characters.", "error")
        elif new != confirm:
            flash("New passwords do not match.", "error")
        else:
            flash("This version uses fixed credentials. Change ADMIN_PASSWORD in app.py to update it.", "error")
    return render_template("password.html")


if __name__ == "__main__":
    try:
        client.admin.command("ping")
        print("MongoDB connected successfully!")
    except PyMongoError:
        print("MongoDB connection failed. Ensure MongoDB is running.")
    print(f"Admin username: {ADMIN_USERNAME}")
    print("Admin password is configured in app.py/environment.")
    app.run(debug=True, use_reloader=False)
