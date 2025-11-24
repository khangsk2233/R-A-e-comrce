# app.py
import os
from flask import Flask, request, redirect, url_for, session, send_from_directory, render_template_string, flash
import sqlite3
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import stripe
from dotenv import load_dotenv

load_dotenv()

STRIPE_KEY = os.getenv("STRIPE_SECRET_KEY", "sk_test_your_key_here")
BASE_URL = os.getenv("BASE_URL", "http://localhost:5000")

stripe.api_key = STRIPE_KEY

UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

DB_PATH = os.path.join(os.path.dirname(__file__), "database.sqlite")

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET", "change-this-secret")
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB

# ----------------- Database helpers -----------------
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    db = get_db()
    c = db.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT, email TEXT UNIQUE, password TEXT, role TEXT
                )""")
    c.execute("""CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT, description TEXT, price REAL, image TEXT, seller_id INTEGER
                )""")
    c.execute("""CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER, buyer_id INTEGER, amount REAL,
                payment_method TEXT, payment_status TEXT, created_at TEXT
                )""")
    db.commit()
    db.close()

init_db()

# ----------------- Routes & Templates -----------------
base_head = """
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--accent:#0ea5a4;--muted:#666}
body{font-family:Inter,ui-sans-serif,system-ui,Helvetica,Arial;background:#f7fafc;margin:0;padding:0;color:#0f172a}
.nav{background:linear-gradient(90deg,#022c43,#0b6e6b);color:white;padding:12px;display:flex;justify-content:space-between;align-items:center}
.container{max-width:1100px;margin:18px auto;padding:12px}
.grid{display:flex;flex-wrap:wrap;gap:12px}
.card{background:white;border-radius:12px;box-shadow:0 6px 18px rgba(2,6,23,0.06);padding:12px;flex:1 1 240px;min-width:220px}
.btn{background:var(--accent);color:white;padding:8px 12px;border-radius:8px;text-decoration:none;display:inline-block}
.small{font-size:0.9rem;color:var(--muted)}
.header-row{display:flex;gap:12px;align-items:center}
.form-row{display:flex;flex-direction:column;gap:8px;margin-bottom:8px}
.input,textarea,select{padding:10px;border:1px solid #e6edf0;border-radius:8px;width:100%}
img.prod{width:100%;height:180px;object-fit:cover;border-radius:8px}
@media(max-width:700px){.header-row{flex-direction:column;align-items:flex-start}.grid{flex-direction:column}}
</style>
"""

nav_template = """
<div class="nav">
  <div style="font-weight:700">MyShop</div>
  <div style="display:flex;gap:8px;align-items:center">
    {% if user %}
      <div class="small">Hi, {{ user['name'] }} ({{ user['role'] }})</div>
      <a class="btn" href="/dashboard">Dashboard</a>
      <a class="btn" href="/logout">Logout</a>
    {% else %}
      <a class="btn" href="/login">Login</a>
      <a class="btn" href="/register">Register</a>
    {% endif %}
  </div>
</div>
"""

index_tpl = base_head + nav_template + """
<div class="container">
  <div class="header-row">
    <h2>All Products</h2>
    <div style="margin-left:auto">
      {% if user and user.role == 'seller' %}
        <a class="btn" href="/seller">Seller Panel</a>
      {% endif %}
    </div>
  </div>

  <div class="grid">
    {% for p in products %}
      <div class="card">
        <img class="prod" src="/uploads/{{ p['image'] }}" alt="">
        <h3>{{ p['title'] }}</h3>
        <div class="small">{{ p['description'] }}</div>
        <p style="font-weight:700">{{ "%.2f"|format(p['price']) }} PKR</p>
        <a class="btn" href="/product/{{ p['id'] }}">View</a>
      </div>
    {% else %}
      <div>No products yet.</div>
    {% endfor %}
  </div>
</div>
"""

register_tpl = base_head + nav_template + """
<div class="container">
  <h2>Register</h2>
  <form method="post" action="/register" class="card" style="max-width:480px">
    <div class="form-row"><label>Name</label><input class="input" name="name" required></div>
    <div class="form-row"><label>Email</label><input class="input" type="email" name="email" required></div>
    <div class="form-row"><label>Password</label><input class="input" type="password" name="password" required></div>
    <div class="form-row"><label>Role</label>
      <select name="role" class="input">
        <option value="buyer">Buyer</option>
        <option value="seller">Seller</option>
      </select>
    </div>
    <button class="btn" type="submit">Create account</button>
  </form>
</div>
"""

login_tpl = base_head + nav_template + """
<div class="container">
  <h2>Login</h2>
  <form method="post" action="/login" class="card" style="max-width:480px">
    <div class="form-row"><label>Email</label><input class="input" type="email" name="email" required></div>
    <div class="form-row"><label>Password</label><input class="input" type="password" name="password" required></div>
    <button class="btn" type="submit">Login</button>
  </form>
</div>
"""

dashboard_tpl = base_head + nav_template + """
<div class="container">
  <h2>Dashboard</h2>
  <div class="grid">
    <div class="card">
      <h3>Your info</h3>
      <div class="small">Name: {{ user['name'] }}</div>
      <div class="small">Email: {{ user['email'] }}</div>
      <div class="small">Role: {{ user['role'] }}</div>
    </div>
    {% if user.role == 'seller' %}
      <div class="card">
        <h3>Seller Actions</h3>
        <a class="btn" href="/seller">Go to Seller Panel</a>
      </div>
    {% endif %}
    <div class="card">
      <h3>Orders</h3>
      {% for o in orders %}
        <div style="border-bottom:1px solid #eee;padding:8px 0">
          Order #{{ o['id'] }} — {{ o['payment_method'] }} — <strong>{{ o['payment_status'] }}</strong>
        </div>
      {% else %}
        <div class="small">No orders yet.</div>
      {% endfor %}
    </div>
  </div>
</div>
"""

seller_panel_tpl = base_head + nav_template + """
<div class="container">
  <div class="header-row">
    <h2>Seller Panel</h2>
    <a class="btn" href="/add-product">Add Product</a>
  </div>
  <div class="grid">
    {% for p in products %}
      <div class="card">
        <img class="prod" src="/uploads/{{ p['image'] }}">
        <h3>{{ p['title'] }}</h3>
        <div class="small">{{ p['description'] }}</div>
        <p><strong>{{ "%.2f"|format(p['price']) }} PKR</strong></p>
      </div>
    {% else %}
      <div class="small">You have no products.</div>
    {% endfor %}
  </div>
</div>
"""

add_product_tpl = base_head + nav_template + """
<div class="container">
  <h2>Add Product</h2>
  <form method="post" enctype="multipart/form-data" class="card" style="max-width:640px">
    <div class="form-row"><label>Title</label><input class="input" name="title" required></div>
    <div class="form-row"><label>Description</label><textarea class="input" name="description" required></textarea></div>
    <div class="form-row"><label>Price (PKR)</label><input class="input" name="price" type="number" step="0.01" required></div>
    <div class="form-row"><label>Image</label><input class="input" type="file" name="image" accept="image/*" required></div>
    <button class="btn" type="submit">Add</button>
  </form>
</div>
"""

product_tpl = base_head + nav_template + """
<div class="container">
  <div class="grid">
    <div class="card" style="flex:2">
      <img class="prod" src="/uploads/{{ p['image'] }}">
      <h2>{{ p['title'] }}</h2>
      <div class="small">{{ p['description'] }}</div>
      <p style="font-weight:700">{{ "%.2f"|format(p['price']) }} PKR</p>
    </div>

    <div class="card" style="flex:1">
      <h3>Buy</h3>
      <form id="checkoutForm" method="post" action="/create-checkout/{{ p['id'] }}">
        <div class="form-row">
          <label>Select payment method</label>
          <select name="payment_method" class="input" id="paySelect">
            <option value="card">Card (Stripe)</option>
            <option value="cod">Cash On Delivery (COD)</option>
          </select>
        </div>
        <div id="cod_note" class="small" style="display:none">You chose Cash On Delivery. Please keep your phone reachable.</div>
        <button class="btn" type="submit">Proceed to Pay</button>
      </form>
    </div>
  </div>
</div>

<script>
document.getElementById('paySelect').addEventListener('change', function(){
  document.getElementById('cod_note').style.display = this.value === 'cod' ? 'block' : 'none';
});
</script>
"""

checkout_redirect_tpl = base_head + nav_template + """
<div class="container">
  <div class="card">
    <h3>Redirecting to payment...</h3>
    <p class="small">If you are not redirected automatically, <a href="{{ url }}">click here</a></p>
  </div>
</div>
"""

order_success_tpl = base_head + nav_template + """
<div class="container">
  <div class="card">
    <h2>Order Success</h2>
    <div class="small">Order #{{ order['id'] }}</div>
    <div>Amount: <strong>{{ "%.2f"|format(order['amount']) }} PKR</strong></div>
    <div>Payment: <strong>{{ order['payment_method'] }}</strong></div>
    <div>Status: <strong>{{ order['payment_status'] }}</strong></div>
    <a class="btn" href="/">Back to home</a>
  </div>
</div>
"""

admin_tpl = base_head + nav_template + """
<div class="container">
  <h2>Admin</h2>
  <div class="grid">
    <div class="card">
      <h3>Users</h3>
      {% for u in users %}<div class="small">{{ u['id'] }} - {{ u['email'] }} ({{ u['role'] }})</div>{% endfor %}
    </div>
    <div class="card">
      <h3>Orders</h3>
      {% for o in orders %}
        <div class="small">#{{ o['id'] }} — {{ o['payment_method'] }} — {{ o['payment_status'] }}</div>
      {% else %}<div class="small">No orders</div>{% endfor %}
    </div>
  </div>
</div>
"""

# ----------------- Helper utilities -----------------
def current_user():
    if 'user_id' not in session:
        return None
    db = get_db()
    u = db.execute("SELECT * FROM users WHERE id=?", (session['user_id'],)).fetchone()
    db.close()
    return u

# ----------------- Route implementations -----------------
@app.route("/")
def index():
    db = get_db()
    products = db.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    db.close()
    return render_template_string(index_tpl, products=products, user=current_user())

@app.route("/uploads/<filename>")
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        name = request.form['name']
        email = request.form['email']
        pwd = generate_password_hash(request.form['password'])
        role = request.form.get('role','buyer')
        db = get_db()
        try:
            db.execute("INSERT INTO users (name,email,password,role) VALUES (?,?,?,?)",(name,email,pwd,role))
            db.commit()
        except Exception as e:
            flash("Email already used.")
            return redirect("/register")
        db.close()
        return redirect("/login")
    return render_template_string(register_tpl, user=current_user())

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        email = request.form['email']
        pwd = request.form['password']
        db = get_db()
        u = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        db.close()
        if not u or not check_password_hash(u['password'], pwd):
            flash("Invalid credentials")
            return redirect("/login")
        session['user_id'] = u['id']
        return redirect("/dashboard")
    return render_template_string(login_tpl, user=current_user())

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

@app.route("/dashboard")
def dashboard():
    user = current_user()
    if not user:
        return redirect("/login")
    db = get_db()
    if user['role'] == 'seller':
        orders = []
    else:
        orders = db.execute("SELECT * FROM orders WHERE buyer_id=? ORDER BY id DESC",(user['id'],)).fetchall()
    db.close()
    return render_template_string(dashboard_tpl, user=user, orders=orders)

@app.route("/seller")
def seller_panel():
    user = current_user()
    if not user or user['role'] != 'seller':
        return redirect("/login")
    db = get_db()
    products = db.execute("SELECT * FROM products WHERE seller_id=? ORDER BY id DESC",(user['id'],)).fetchall()
    db.close()
    return render_template_string(seller_panel_tpl, user=user, products=products)

@app.route("/add-product", methods=["GET","POST"])
def add_product():
    user = current_user()
    if not user or user['role'] != 'seller':
        return redirect("/login")
    if request.method == "POST":
        title = request.form['title']
        desc = request.form['description']
        price = float(request.form['price'])
        file = request.files['image']
        filename = secure_filename(f"{int(datetime.utcnow().timestamp())}_{file.filename}")
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        db = get_db()
        db.execute("INSERT INTO products (title,description,price,image,seller_id) VALUES (?,?,?,?,?)",
                   (title,desc,price,filename,user['id']))
        db.commit()
        db.close()
        return redirect("/seller")
    return render_template_string(add_product_tpl, user=user)

@app.route("/product/<int:pid>")
def product_page(pid):
    db = get_db()
    p = db.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
    db.close()
    if not p:
        return "Product not found", 404
    return render_template_string(product_tpl, p=p, user=current_user())

@app.route("/create-checkout/<int:pid>", methods=["POST"])
def create_checkout(pid):
    user = current_user()
    if not user:
        return redirect("/login")
    payment_method = request.form.get('payment_method','card')
    db = get_db()
    p = db.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
    if not p:
        return "Product not found", 404

    amount = float(p['price'])
    if payment_method == 'cod':
        # Create COD order
        cur = db.cursor()
        cur.execute("INSERT INTO orders (product_id,buyer_id,amount,payment_method,payment_status,created_at) VALUES (?,?,?,?,?,?)",
                    (pid, user['id'], amount, 'cod', 'pending', datetime.utcnow().isoformat()))
        db.commit()
        order_id = cur.lastrowid
        db.close()
        return redirect(url_for('order_success', oid=order_id))
    else:
        # Create Stripe Checkout Session
        try:
            session_ck = stripe.checkout.Session.create(
                payment_method_types=['card'],
                line_items=[{
                    'price_data':{
                        'currency':'pkr' if False else 'usd', # Stripe doesn't support PKR widely; using USD in test mode. Adjust as needed.
                        'product_data': {'name': p['title']},
                        'unit_amount': int(amount * 100)  # amount in cents
                    },
                    'quantity':1
                }],
                mode='payment',
                success_url=BASE_URL + '/stripe-success?session_id={CHECKOUT_SESSION_ID}&pid=' + str(pid),
                cancel_url=BASE_URL + '/product/' + str(pid)
            )
        except Exception as e:
            db.close()
            return f"Stripe error: {e}", 500

        # Temporarily store an order row with payment_status 'awaiting'
        cur = db.cursor()
        cur.execute("INSERT INTO orders (product_id,buyer_id,amount,payment_method,payment_status,created_at) VALUES (?,?,?,?,?,?)",
                    (pid, user['id'], amount, 'card', 'awaiting', datetime.utcnow().isoformat()))
        db.commit()
        order_id = cur.lastrowid
        db.close()

        # We attach order_id as metadata in session to reconcile later (optional)
        return render_template_string(checkout_redirect_tpl, url=session_ck.url, user=user)

@app.route("/stripe-success")
def stripe_success():
    sid = request.args.get('session_id')
    pid = request.args.get('pid')
    user = current_user()
    # Verify session with stripe
    try:
        sess = stripe.checkout.Session.retrieve(sid)
        paid = (sess.payment_status == 'paid')
    except Exception as e:
        paid = False

    # Find the latest awaiting order for this user+product
    db = get_db()
    row = db.execute("SELECT * FROM orders WHERE buyer_id=? AND product_id=? AND payment_status='awaiting' ORDER BY id DESC LIMIT 1",
                     (user['id'], int(pid))).fetchone()
    if not row:
        db.close()
        return "Order not found", 404

    if paid:
        db.execute("UPDATE orders SET payment_status=? WHERE id=?", ('paid', row['id']))
    else:
        db.execute("UPDATE orders SET payment_status=? WHERE id=?", ('failed', row['id']))
    db.commit()
    order = db.execute("SELECT * FROM orders WHERE id=?", (row['id'],)).fetchone()
    db.close()
    return redirect(url_for('order_success', oid=order['id']))

@app.route("/order-success/<int:oid>")
def order_success(oid):
    db = get_db()
    order = db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    db.close()
    if not order:
        return "Order not found", 404
    return render_template_string(order_success_tpl, order=order, user=current_user())

@app.route("/admin")
def admin():
    user = current_user()
    # For simplicity, allow access if email is admin@example.com OR role is admin
    if not user or (user['role'] != 'admin' and user['email'] != 'admin@example.com'):
        return redirect("/login")
    db = get_db()
    users = db.execute("SELECT * FROM users").fetchall()
    orders = db.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
    db.close()
    return render_template_string(admin_tpl, users=users, orders=orders, user=user)

# ----------------- Run -----------------
if __name__ == "__main__":
    print("Starting Flask app on http://localhost:5000")
    app.run(debug=True, host="0.0.0.0", port=5000)