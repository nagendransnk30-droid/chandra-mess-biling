import os
import io
import base64
from datetime import datetime

import qrcode
from flask import Flask, request, jsonify, render_template, send_file

from models import db, MenuItem, Order, OrderItem

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "DATABASE_URL", "sqlite:///restaurant.db"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-key")
# UPI ID for QR (override with env UPI_ID if needed)
UPI_ID = os.environ.get("UPI_ID", "nagendransnk30-3@okhdfcbank")

db.init_app(app)


def seed_menu():
    if MenuItem.query.count() > 0:
        return
    items = [
        {"name": "Idli", "price": 40.0, "image_url": "https://images.unsplash.com/photo-1596797038530-2c107229654b?w=400"},
        {"name": "Dosa", "price": 50.0, "image_url": "https://images.unsplash.com/photo-1630383789763-1c2e0fca4738?w=400"},
        {"name": "Vada", "price": 35.0, "image_url": "https://images.unsplash.com/photo-1589302168068-964664d93dc0?w=400"},
        {"name": "Poori", "price": 45.0, "image_url": "https://images.unsplash.com/photo-1565557623262-b51c2513a641?w=400"},
        {"name": "Biriyani", "price": 120.0, "image_url": "https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?w=400"},
        {"name": "Ice Cream", "price": 60.0, "image_url": "https://images.unsplash.com/photo-1563805042-7684c019e1cb?w=400"},
        {"name": "Chocolate", "price": 55.0, "image_url": "https://images.unsplash.com/photo-1511381939415-e44015466834?w=400"},
        {"name": "Tea", "price": 20.0, "image_url": "https://images.unsplash.com/photo-1576092768241-dec231879fc3?w=400"},
        {"name": "Coffee", "price": 35.0, "image_url": "https://images.unsplash.com/photo-1509042239860-f550ce710b93?w=400"},
    ]
    for data in items:
        db.session.add(MenuItem(**data))
    db.session.commit()


with app.app_context():
    db.create_all()
    seed_menu()


# ---------- Page routes ----------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/admin/menu")
def admin_menu():
    return render_template("admin.html")


@app.route("/reports")
def reports():
    return render_template("reports.html")


# ---------- Menu API ----------

@app.route("/api/menu", methods=["GET"])
def list_menu():
    items = MenuItem.query.order_by(MenuItem.id).all()
    return jsonify([m.to_dict() for m in items])


@app.route("/api/menu", methods=["POST"])
def create_menu_item():
    data = request.get_json() or {}
    name = data.get("name")
    price = data.get("price")
    image_url = data.get("image_url") or ""
    if not name or price is None:
        return jsonify({"error": "name and price required"}), 400
    try:
        price = float(price)
    except (TypeError, ValueError):
        return jsonify({"error": "invalid price"}), 400
    item = MenuItem(name=name.strip(), price=price, image_url=image_url.strip())
    db.session.add(item)
    db.session.commit()
    return jsonify(item.to_dict()), 201


@app.route("/api/menu/<int:item_id>", methods=["PUT"])
def update_menu_item(item_id):
    item = MenuItem.query.get_or_404(item_id)
    data = request.get_json() or {}
    if "name" in data:
        item.name = data["name"].strip()
    if "price" in data:
        try:
            item.price = float(data["price"])
        except (TypeError, ValueError):
            return jsonify({"error": "invalid price"}), 400
    if "image_url" in data:
        item.image_url = (data["image_url"] or "").strip()
    db.session.commit()
    return jsonify(item.to_dict())


@app.route("/api/menu/<int:item_id>", methods=["DELETE"])
def delete_menu_item(item_id):
    item = MenuItem.query.get_or_404(item_id)
    db.session.delete(item)
    db.session.commit()
    return "", 204


@app.route("/api/seed", methods=["POST"])
def seed_defaults():
    """Add default menu items that don't exist yet (by name)."""
    defaults = [
        ("Idli", 40.0, "https://images.unsplash.com/photo-1596797038530-2c107229654b?w=400"),
        ("Dosa", 50.0, "https://images.unsplash.com/photo-1630383789763-1c2e0fca4738?w=400"),
        ("Vada", 35.0, "https://images.unsplash.com/photo-1589302168068-964664d93dc0?w=400"),
        ("Poori", 45.0, "https://images.unsplash.com/photo-1565557623262-b51c2513a641?w=400"),
        ("Biriyani", 120.0, "https://images.unsplash.com/photo-1563379091339-03b21ab4a4f8?w=400"),
        ("Ice Cream", 60.0, "https://images.unsplash.com/photo-1563805042-7684c019e1cb?w=400"),
        ("Chocolate", 55.0, "https://images.unsplash.com/photo-1511381939415-e44015466834?w=400"),
        ("Tea", 20.0, "https://images.unsplash.com/photo-1576092768241-dec231879fc3?w=400"),
        ("Coffee", 35.0, "https://images.unsplash.com/photo-1509042239860-f550ce710b93?w=400"),
    ]
    existing = {m.name for m in MenuItem.query.all()}
    added = 0
    for name, price, image_url in defaults:
        if name not in existing:
            db.session.add(MenuItem(name=name, price=price, image_url=image_url))
            added += 1
    db.session.commit()
    return jsonify({"added": added})


# ---------- Orders API ----------

@app.route("/api/orders", methods=["POST"])
def create_order():
    data = request.get_json() or {}
    items_payload = data.get("items", [])
    if not items_payload:
        return jsonify({"error": "items required"}), 400
    total = 0.0
    order_items = []
    for row in items_payload:
        mid = row.get("menu_item_id")
        qty = int(row.get("quantity") or 0)
        if qty <= 0:
            continue
        menu_item = MenuItem.query.get(mid)
        if not menu_item:
            return jsonify({"error": f"menu_item_id {mid} not found"}), 400
        price_at_order = menu_item.price
        order_items.append(
            {"menu_item_id": mid, "quantity": qty, "price_at_order": price_at_order}
        )
        total += price_at_order * qty
    if not order_items:
        return jsonify({"error": "no valid items"}), 400
    order = Order(total=total, notes=data.get("notes"))
    db.session.add(order)
    db.session.flush()
    for oi in order_items:
        db.session.add(
            OrderItem(
                order_id=order.id,
                menu_item_id=oi["menu_item_id"],
                quantity=oi["quantity"],
                price_at_order=oi["price_at_order"],
            )
        )
    db.session.commit()
    return jsonify({"order_id": order.id, "total": order.total, "order": order.to_dict()})


@app.route("/api/orders/<int:order_id>")
def get_order(order_id):
    order = Order.query.get_or_404(order_id)
    return jsonify(order.to_dict())


@app.route("/api/orders/<int:order_id>/qr")
def order_qr(order_id):
    order = Order.query.get_or_404(order_id)
    # UPI deep link: pa=payee address, am=amount, tn=transaction note
    upi_str = f"upi://pay?pa={UPI_ID}&am={order.total:.2f}&tn=Order-{order.id}"
    img = qrcode.make(upi_str)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return send_file(buf, mimetype="image/png")


# ---------- Reports API ----------

@app.route("/api/reports/monthly")
def monthly_report():
    from sqlalchemy import func
    month_expr = func.strftime("%Y-%m", Order.created_at)
    rows = (
        db.session.query(
            month_expr.label("month"),
            func.sum(Order.total).label("total_sales"),
            func.count(Order.id).label("order_count"),
        )
        .group_by(month_expr)
        .order_by(month_expr.desc())
        .all()
    )
    result = [
        {"month": r.month, "total_sales": float(r.total_sales or 0), "order_count": r.order_count}
        for r in rows
    ]
    return jsonify(result)


if __name__ == "__main__":
    # host="0.0.0.0" so you can open the app from your phone using your computer's IP (e.g. http://192.168.1.x:5050)
    app.run(debug=True, host="0.0.0.0", port=5050)
