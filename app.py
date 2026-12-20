
import os
import re
import uuid
from PIL import Image
from datetime import datetime
from decimal import Decimal, InvalidOperation

from flask import (
    Flask,
    render_template,
    redirect,
    url_for,
    session,
    request,
    flash,
    jsonify
)

from werkzeug.utils import secure_filename

from jinja2 import ChoiceLoader, FileSystemLoader

from config import Config
from database.db import db


# ==================================================
# APP CONFIGURATION
# ==================================================

app = Flask(__name__)

app.config.from_object(Config)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "roxx-local-development-key-change-before-deploy"
)

app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

db.init_app(app)

with app.app_context():
    import database.models
    db.create_all()

app.jinja_loader = ChoiceLoader([
    FileSystemLoader(
        os.path.join(app.root_path, "admin", "templates")
    ),
    app.jinja_loader
])


# ==================================================
# GENERAL HELPERS
# ==================================================

def _slugify(value):
    value = re.sub(
        r"[^a-zA-Z0-9]+",
        "-",
        (value or "").strip().lower()
    ).strip("-")

    return value or "item"

def _roxx_image(path):
    if not path:
        return ""

    path = str(path).replace("\\", "/")

    if path.startswith(("http://", "https://", "/")):
        return path

    return url_for(
        "static",
        filename=path.removeprefix("static/")
    )


def _roxx_image_has_transparency(path):
    """
    Detects actual transparent pixels in local or remote images.
    """

    if not path:
        return False

    path = str(path).replace("\\", "/")

    try:
        if path.startswith(("http://", "https://")):
            import requests
            from io import BytesIO

            response = requests.get(
                path,
                timeout=10
            )
            response.raise_for_status()

            image_source = BytesIO(response.content)

        else:
            path = path.removeprefix("/static/")
            path = path.removeprefix("static/")
            path = path.lstrip("/")

            static_folder = os.path.abspath(app.static_folder)

            image_path = os.path.abspath(
                os.path.join(static_folder, path)
            )

            if os.path.commonpath(
                [static_folder, image_path]
            ) != static_folder:
                return False

            if not os.path.isfile(image_path):
                return False

            image_source = image_path

        with Image.open(image_source) as image:

            if (
                "A" not in image.getbands()
                and "transparency" not in image.info
            ):
                return False

            alpha = image.convert("RGBA").getchannel("A")

            minimum_alpha, maximum_alpha = alpha.getextrema()

            return minimum_alpha < 255

    except Exception:
        app.logger.exception(
            "Could not inspect image transparency: %s",
            path
        )

        return False
    
def _roxx_product_dict(product):

    gallery_images = []

    main_image = _roxx_image(product.main_image)

    if main_image:
        gallery_images.append(main_image)

    sorted_images = sorted(
        product.images,
        key=lambda image: (
            not image.is_primary,
            image.sort_order or 0
        )
    )

    for image in sorted_images:

        image_url = _roxx_image(image.image_path)

        if image_url and image_url not in gallery_images:
            gallery_images.append(image_url)

    back_image = next(
        (
            image
            for image in gallery_images
            if image != main_image
        ),
        ""
    )

    # Detect actual transparency for every gallery image.
    transparent_images = []

    for image in sorted_images:

        image_url = _roxx_image(image.image_path)

        if (
            image_url
            and image_url in gallery_images
            and _roxx_image_has_transparency(image.image_path)
        ):
            transparent_images.append(image_url)

    # Check the main image separately.
    if (
        main_image
        and main_image not in transparent_images
        and _roxx_image_has_transparency(product.main_image)
    ):
        transparent_images.append(main_image)

    return {
        "id": product.id,
        "name": product.name,
        "price": product.price,
        "compare_at_price": product.compare_at_price,
        "description": product.description or "",

        "category": (
            product.category.name
            if product.category
            else "ROXX ORIGINALS"
        ),

        "image": main_image,
        "images": gallery_images,
        "back_image": back_image,

        # Images that contain actual transparent pixels.
        "transparent_images": transparent_images,

        "variants": [
            {
                "id": variant.id,
                "size": variant.size,
                "title": variant.size,
                "color": variant.color,
                "stock": variant.stock_quantity,
                "available": (
                    variant.is_active
                    and variant.stock_quantity > 0
                )
            }
            for variant in product.variants
            if variant.is_active
        ]
    }

# ==================================================
# CART
# ==================================================

@app.context_processor
def roxx_cart_context():
    cart_data = session.get("roxx_cart", {})

    return {
        "cart_count": sum(
            int(item.get("quantity", 0))
            for item in cart_data.values()
        )
    }


def _roxx_cart_items():
    from database.models import Product, ProductVariant

    cart_data = session.get("roxx_cart", {})

    result = []
    total = Decimal("0.00")

    for key, row in cart_data.items():

        variant = ProductVariant.query.get(
            row.get("variant_id")
        )

        if not variant or not variant.is_active:
            continue

        product = Product.query.get(
            variant.product_id
        )

        if not product or not product.is_active:
            continue

        quantity = max(
            1,
            min(int(row.get("quantity", 1)), 20)
        )

        line_total = product.price * quantity
        total += line_total

        result.append({
            "key": key,
            "id": product.id,
            "variant_id": variant.id,
            "name": product.name,
            "category": (
                product.category.name
                if product.category else "ROXX ORIGINALS"
            ),
            "image": _roxx_image(product.main_image),
            "price": product.price,
            "size": variant.size,
            "color": variant.color,
            "quantity": quantity,
            "subtotal": line_total,
            "currencyCode": "EGP"
        })

    return result, total


# ==================================================
# INTRO
# ==================================================

@app.route("/")
def roxx_intro():
    from database.models import StoreSetting

    setting = StoreSetting.query.filter_by(
        key="intro_background"
    ).first()

    intro_background = (
        setting.value
        if setting and setting.value
        else "images/intro/intro-bg.jpeg"
    )

    return render_template(
        "index.html",
        intro_background=intro_background
    )


# ==================================================
# SHOP
# ==================================================
@app.route("/shop")
def home():
    from database.models import Product, StoreSetting

    products = [
        {
            "id": product.id,
            "name": product.name,
            "price": product.price,
            "compare_at_price": product.compare_at_price,
            "image": _roxx_image(product.main_image),
            "back_image": _roxx_image(
                next(
                    (
                        image.image_path
                        for image in product.images
                        if not image.is_primary
                    ),
                    ""
                )
            )
        }
        for product in Product.query.filter_by(
            is_active=True
        ).order_by(
            Product.is_featured.desc(),
            Product.created_at.desc()
        ).all()
    ]

    # ROXX MEDIA PLAYER SETTINGS
    media_settings = {
        setting.key: setting.value
        for setting in StoreSetting.query.filter(
            StoreSetting.key.in_([
                "shop_media_path",
                "shop_media_type"
            ])
        ).all()
    }

    return render_template(
        "shop.html",
        products=products,
        shop_media_path=media_settings.get("shop_media_path", ""),
        shop_media_type=media_settings.get("shop_media_type", "")
    )


# ==================================================
# NEW COLLECTION
# ==================================================

@app.route("/products")
def products_page():
    from database.models import Product

    products = [
        _roxx_product_dict(product)
        for product in Product.query.filter_by(
            is_active=True
        ).order_by(
            Product.created_at.desc()
        ).all()
    ]

    return render_template(
        "new_collection.html",
        products=products
    )

# ==================================================
# PRODUCT PAGE
# ==================================================

@app.route("/product/<int:product_id>")
def product_page(product_id):
    from database.models import Product

    product = Product.query.filter_by(
        id=product_id,
        is_active=True
    ).first_or_404()

    # All active products ordered by ID.
    active_products = Product.query.filter(
        Product.is_active.is_(True)
    ).order_by(
        Product.id.asc()
    ).all()

    current_index = next(
        (
            index
            for index, item in enumerate(active_products)
            if item.id == product.id
        ),
        -1
    )

    previous_product = None
    next_product = None

    if current_index != -1:

        if current_index > 0:
            previous_product = _roxx_product_dict(
                active_products[current_index - 1]
            )

        if current_index < len(active_products) - 1:
            next_product = _roxx_product_dict(
                active_products[current_index + 1]
            )

    related_products = [
        _roxx_product_dict(item)
        for item in Product.query.filter(
            Product.is_active.is_(True),
            Product.id != product.id
        ).order_by(
            Product.created_at.desc()
        ).limit(4).all()
    ]

    return render_template(
        "product.html",
        product=_roxx_product_dict(product),
        related_products=related_products,
        previous_product=previous_product,
        next_product=next_product
    )


# ==================================================
# ADD TO CART
# ==================================================

@app.route(
    "/add-to-cart/<int:product_id>",
    methods=["GET", "POST"]
)
def add_to_cart(product_id):
    from database.models import Product, ProductVariant

    product = Product.query.filter_by(
        id=product_id,
        is_active=True
    ).first_or_404()

    variant = ProductVariant.query.filter_by(
        id=request.values.get("variant_id", type=int),
        product_id=product.id,
        is_active=True
    ).first()

    if not variant and request.values.get("size"):
        variant = ProductVariant.query.filter_by(
            product_id=product.id,
            size=request.values["size"],
            is_active=True
        ).first()

    if not variant or variant.stock_quantity < 1:
        flash(
            "Please choose an available size.",
            "error"
        )

        return redirect(
            url_for(
                "product_page",
                product_id=product.id
            )
        )

    cart_data = session.get("roxx_cart", {})
    key = str(variant.id)

    quantity = max(
        1,
        min(
            request.values.get("quantity", 1, type=int) or 1,
            20
        )
    )

    existing_quantity = int(
        cart_data.get(key, {}).get("quantity", 0)
    )

    cart_data[key] = {
        "variant_id": variant.id,
        "quantity": min(
            existing_quantity + quantity,
            variant.stock_quantity,
            20
        )
    }

    session["roxx_cart"] = cart_data
    session.modified = True

    return redirect(url_for("cart"))


# ==================================================
# CART PAGE
# ==================================================

@app.route("/cart")
def cart():
    items, total = _roxx_cart_items()

    return render_template(
        "cart.html",
        cart_products=items,
        total=total,
        currency_code="EGP"
    )


# ==================================================
# CHANGE CART QUANTITY
# ==================================================

@app.route("/cart/change", methods=["POST"])
def roxx_cart_change():
    from database.models import ProductVariant

    key = request.form.get("key", "")
    quantity = request.form.get(
        "quantity",
        type=int
    )

    cart_data = session.get("roxx_cart", {})

    if key in cart_data:

        variant = ProductVariant.query.get(
            cart_data[key].get("variant_id")
        )

        if quantity is None or quantity <= 0:
            cart_data.pop(key, None)

        elif variant:
            cart_data[key]["quantity"] = min(
                max(quantity, 1),
                variant.stock_quantity,
                20
            )

    session["roxx_cart"] = cart_data
    session.modified = True

    return redirect(url_for("cart"))


# ==================================================
# INCREASE / DECREASE
# ==================================================

@app.route("/increase/<int:product_id>")
def increase(product_id):
    from database.models import ProductVariant

    variant_id = request.args.get(
        "variant_id",
        type=int
    )

    cart_data = session.get("roxx_cart", {})

    if variant_id:
        key = str(variant_id)

        if key in cart_data:
            variant = ProductVariant.query.get(variant_id)

            if variant:
                current = int(
                    cart_data[key].get("quantity", 1)
                )

                cart_data[key]["quantity"] = min(
                    current + 1,
                    variant.stock_quantity,
                    20
                )

    session["roxx_cart"] = cart_data
    session.modified = True

    return redirect(url_for("cart"))


@app.route("/decrease/<int:product_id>")
def decrease(product_id):
    variant_id = request.args.get(
        "variant_id",
        type=int
    )

    cart_data = session.get("roxx_cart", {})

    if variant_id:
        key = str(variant_id)

        if key in cart_data:
            quantity = int(
                cart_data[key].get("quantity", 1)
            )

            if quantity <= 1:
                cart_data.pop(key, None)
            else:
                cart_data[key]["quantity"] = quantity - 1

    session["roxx_cart"] = cart_data
    session.modified = True

    return redirect(url_for("cart"))


# ==================================================
# UPDATE CART
# ==================================================

@app.route("/update-cart", methods=["POST"])
def update_cart():
    from database.models import ProductVariant

    variant_id = request.form.get(
        "variant_id",
        type=int
    )

    quantity = request.form.get(
        "quantity",
        type=int
    )

    cart_data = session.get("roxx_cart", {})
    key = str(variant_id)

    if not variant_id or quantity is None:
        flash("Invalid cart update.", "error")
        return redirect(url_for("cart"))

    if key in cart_data:

        variant = ProductVariant.query.get(variant_id)

        if not variant:
            cart_data.pop(key, None)

        elif quantity <= 0:
            cart_data.pop(key, None)

        else:
            cart_data[key]["quantity"] = min(
                max(quantity, 1),
                variant.stock_quantity,
                20
            )

    session["roxx_cart"] = cart_data
    session.modified = True

    return redirect(url_for("cart"))


# ==================================================
# REMOVE FROM CART
# ==================================================

@app.route("/remove-from-cart", methods=["POST"])
def remove_from_cart():
    variant_id = request.form.get(
        "variant_id",
        type=int
    )

    cart_data = session.get("roxx_cart", {})

    if variant_id:
        cart_data.pop(str(variant_id), None)

    session["roxx_cart"] = cart_data
    session.modified = True

    return redirect(url_for("cart"))


# ==================================================
# CHECKOUT
# ==================================================

@app.route("/checkout", methods=["GET", "POST"])
def checkout():
    from database.models import (
        Customer,
        Order,
        OrderItem,
        Payment,
        ProductVariant,
        StoreSetting
    )

    items, subtotal = _roxx_cart_items()

    if not items:
        flash("Your bag is empty.", "error")
        return redirect(url_for("cart"))

    # =====================================
    # STORE SETTINGS
    # =====================================

    settings = {
        item.key: item.value
        for item in StoreSetting.query.all()
    }

    instapay_enabled = settings.get("instapay_enabled", "1") == "1"
    cod_enabled = settings.get("cod_enabled", "0") == "1"

    instapay_name = settings.get("instapay_name", "")
    instapay_address = settings.get("instapay_address", "")
    instapay_instructions = settings.get("instapay_instructions", "")
    instapay_qr = settings.get("instapay_qr", "")

    try:
        cod_shipping_fee = Decimal(
            settings.get("cod_shipping_fee", "0") or "0"
        )

        if not cod_shipping_fee.is_finite() or cod_shipping_fee < 0:
            cod_shipping_fee = Decimal("0.00")

    except (InvalidOperation, TypeError, ValueError):
        cod_shipping_fee = Decimal("0.00")

    # InstaPay is ALWAYS free shipping.
    instapay_shipping_fee = Decimal("0.00")

    # =====================================
    # GET CHECKOUT
    # =====================================

    if request.method == "GET":

        if not instapay_enabled and not cod_enabled:
            flash("No payment methods are currently available.", "error")
            return redirect(url_for("cart"))

        return render_template(
            "checkout.html",
            cart_products=items,
            subtotal=subtotal,
            total=subtotal,
            currency_code="EGP",

            instapay_enabled=instapay_enabled,
            cod_enabled=cod_enabled,

            instapay_shipping_fee=instapay_shipping_fee,
            cod_shipping_fee=cod_shipping_fee,

            instapay_name=instapay_name,
            instapay_address=instapay_address,
            instapay_instructions=instapay_instructions,
            instapay_qr=instapay_qr
        )

    # =====================================
    # PAYMENT METHOD
    # =====================================

    payment_method = request.form.get(
        "payment_method",
        ""
    ).strip().lower()

    if payment_method not in {"instapay", "cod"}:
        flash("Please select a valid payment method.", "error")
        return redirect(url_for("checkout"))

    if payment_method == "instapay" and not instapay_enabled:
        flash("InstaPay is currently unavailable.", "error")
        return redirect(url_for("checkout"))

    if payment_method == "cod" and not cod_enabled:
        flash("Cash on Delivery is currently unavailable.", "error")
        return redirect(url_for("checkout"))

    # =====================================
    # SHIPPING CALCULATION
    # =====================================

    if payment_method == "instapay":
        shipping_fee = instapay_shipping_fee
    else:
        shipping_fee = cod_shipping_fee

    total = subtotal + shipping_fee

    # =====================================
    # CUSTOMER INFORMATION
    # =====================================

    required = [
        "customer_name",
        "customer_phone",
        "governorate",
        "city",
        "address"
    ]

    if any(
        not request.form.get(field, "").strip()
        for field in required
    ):
        flash("Please complete all required delivery details.", "error")
        return redirect(url_for("checkout"))

    customer_name = request.form.get("customer_name", "").strip()
    customer_phone = request.form.get("customer_phone", "").strip()
    customer_email = request.form.get("customer_email", "").strip()

    governorate = request.form.get("governorate", "").strip()
    city = request.form.get("city", "").strip()
    address = request.form.get("address", "").strip()
    postal_code = request.form.get("postal_code", "").strip()

    notes = request.form.get("notes", "").strip()

    # =====================================
    # INSTAPAY PAYMENT PROOF
    # =====================================

    proof_path = None
    proof_file = None

    if payment_method == "instapay":

        proof_file = request.files.get("proof_image")

        if not proof_file or not proof_file.filename:
            flash("Please upload your payment screenshot.", "error")
            return redirect(url_for("checkout"))

        extension = (
            proof_file.filename.rsplit(".", 1)[-1].lower()
            if "." in proof_file.filename else ""
        )

        if extension not in {"jpg", "jpeg", "png", "webp"}:
            flash("Only JPG, JPEG, PNG and WEBP images are allowed.", "error")
            return redirect(url_for("checkout"))

        try:
            proof_file.stream.seek(0)

            image = Image.open(proof_file.stream)
            image.verify()

            proof_file.stream.seek(0)

        except Exception:
            flash("The uploaded payment screenshot is invalid.", "error")
            return redirect(url_for("checkout"))

    # =====================================
    # CHECK INVENTORY
    # =====================================

    variants = {}

    for item in items:

        variant = ProductVariant.query.get(item["variant_id"])

        if (
            not variant
            or not variant.is_active
            or not variant.product
            or not variant.product.is_active
            or variant.stock_quantity < item["quantity"]
        ):
            flash(
                f"Insufficient stock for {item['name']}. Please update your bag.",
                "error"
            )
            return redirect(url_for("cart"))

        variants[item["variant_id"]] = variant

    # =====================================
    # SAVE PAYMENT PROOF
    # =====================================

    if proof_file:

        upload_folder = os.path.join(
            app.static_folder,
            "uploads",
            "payments"
        )

        os.makedirs(upload_folder, exist_ok=True)

        filename = f"{uuid.uuid4().hex}.{extension}"

        proof_file.save(
            os.path.join(upload_folder, filename)
        )

        proof_path = f"uploads/payments/{filename}"

    # =====================================
    # CREATE ORDER
    # =====================================

    try:

        customer = Customer.query.filter_by(
            phone=customer_phone
        ).first()

        if not customer:

            customer = Customer(
                full_name=customer_name,
                email=customer_email or None,
                phone=customer_phone
            )

            db.session.add(customer)
            db.session.flush()

        order = Order(
            order_number="RX" + uuid.uuid4().hex[:8].upper(),

            customer=customer,

            customer_name=customer_name,
            customer_email=customer_email or None,
            customer_phone=customer_phone,

            governorate=governorate,
            city=city,
            country="Egypt",
            address=address,
            postal_code=postal_code or None,

            subtotal=subtotal,
            shipping_fee=shipping_fee,
            total=total,

            payment_method=payment_method,
            payment_status="pending",

            status="new",
            notes=notes or None
        )

        db.session.add(order)
        db.session.flush()

        # =====================================
        # ORDER ITEMS & INVENTORY
        # =====================================

        for item in items:

            variant = variants[item["variant_id"]]

            variant.stock_quantity -= item["quantity"]

            order_item = OrderItem(
                order_id=order.id,
                product_id=item["id"],
                variant_id=variant.id,

                product_name=item["name"],
                size=item["size"],
                color=item["color"],

                quantity=item["quantity"],
                unit_price=item["price"],
                line_total=item["subtotal"]
            )

            db.session.add(order_item)

        # =====================================
        # PAYMENT RECORD
        # =====================================

        payment = Payment(
            order_id=order.id,
            payment_method=payment_method,
            amount=total,
            status="pending",

            transfer_reference=(
                request.form.get("transfer_reference", "").strip()
                if payment_method == "instapay"
                else None
            ),

            proof_image=proof_path
        )

        db.session.add(payment)

        db.session.commit()

        # =====================================
        # CLEAR CART
        # =====================================

        session["roxx_cart"] = {}
        session.modified = True

        return render_template(
            "success.html",
            order=order
        )

    except Exception:

        db.session.rollback()

        # Remove uploaded proof if order creation failed.
        if proof_path:
            saved_file = os.path.join(
                app.static_folder,
                proof_path
            )

            if os.path.exists(saved_file):
                os.remove(saved_file)

        app.logger.exception("Checkout order creation failed.")

        flash(
            "We couldn't complete your order. Please try again.",
            "error"
        )

        return redirect(url_for("checkout"))

# ==================================================
# ABOUT
# ==================================================

@app.route("/about")
def about():
    return render_template("about.html")


# ==================================================
# CONTACT
# ==================================================

@app.route("/contact", methods=["GET", "POST"])
def contact():

    if request.method == "POST":

        name = request.form.get(
            "name", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip()

        message = request.form.get(
            "message", ""
        ).strip()

        if not name or not email or not message:
            flash(
                "Please complete all fields.",
                "error"
            )
            return redirect(url_for("contact"))

        print(
            "NEW ROXX CONTACT MESSAGE:",
            name,
            email,
            message
        )

        return render_template(
            "contact.html",
            sent=True
        )

    return render_template("contact.html")


# ==================================================
# ADMIN CONFIGURATION
# ==================================================

ADMIN_USERNAME = os.environ.get(
    "ROXX_ADMIN_USERNAME",
    ""
).strip()

ADMIN_PASSWORD = os.environ.get(
    "ROXX_ADMIN_PASSWORD",
    ""
)


def admin_logged_in():
    return session.get(
        "admin_logged_in",
        False
    )


def _admin_required():
    if not admin_logged_in():
        return redirect(url_for("admin_login"))

    return None


def _admin_models():
    from database.models import (
        Product,
        ProductVariant,
        ProductImage,
        Category,
        Order,
        Customer,
        Payment,
        OrderItem
    )

    return (
        Product,
        ProductVariant,
        ProductImage,
        Category,
        Order,
        Customer,
        Payment,
        OrderItem
    )


# ==================================================
# ADMIN LOGIN
# ==================================================

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():

    if admin_logged_in():
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":

        username = request.form.get(
            "username", ""
        ).strip()

        password = request.form.get(
            "password", ""
        )

        if not ADMIN_USERNAME or not ADMIN_PASSWORD:
            flash(
                "Admin login is not configured.",
                "error"
            )
            return redirect(url_for("admin_login"))

        if (
            username == ADMIN_USERNAME
            and password == ADMIN_PASSWORD
        ):
            session.clear()
            session["admin_logged_in"] = True

            return redirect(url_for("admin_dashboard"))

        flash(
            "Wrong username or password.",
            "error"
        )

    return render_template("admin_login.html")


# ==================================================
# ADMIN DASHBOARD
# ==================================================

@app.route("/admin")
def admin_dashboard():

    gate = _admin_required()
    if gate:
        return gate

    from database.models import Product, Order, Customer

    total_products = Product.query.count()
    active_products = Product.query.filter_by(
        is_active=True
    ).count()

    total_orders = Order.query.count()

    new_orders = Order.query.filter(
        Order.status.in_(["new", "pending"])
    ).count()

    total_customers = Customer.query.count()

    paid_revenue = db.session.query(
        db.func.coalesce(
            db.func.sum(Order.total),
            0
        )
    ).filter(
        Order.payment_status == "paid"
    ).scalar()

    recent_orders = Order.query.order_by(
        Order.created_at.desc()
    ).limit(8).all()

    return render_template(
        "dashboard.html",
        total_products=total_products,
        active_products=active_products,
        total_orders=total_orders,
        new_orders=new_orders,
        total_customers=total_customers,
        paid_revenue=paid_revenue,
        recent_orders=recent_orders,
        active_page="overview"
    )


# ==================================================
# ADMIN ORDERS
# ==================================================

@app.route("/admin/orders")
def admin_orders():
    gate = _admin_required()
    if gate:
        return gate

    from database.models import Order

    orders = Order.query.order_by(
        Order.created_at.desc()
    ).all()

    # Order statistics
    total_orders = len(orders)

    new_orders = sum(
        1 for order in orders
        if (order.status or "").lower() == "new"
    )

    processing_orders = sum(
        1 for order in orders
        if (order.status or "").lower() == "processing"
    )

    completed_orders = sum(
        1 for order in orders
        if (order.status or "").lower() == "completed"
    )

    return render_template(
        "admin_list.html",

        active_page="orders",
        title="Orders",

        description=(
            "Manage customer orders, track payments "
            "and control order fulfillment."
        ),

        orders=orders,

        total_orders=total_orders,
        new_orders=new_orders,
        processing_orders=processing_orders,
        completed_orders=completed_orders,

        order_statuses=[
            "new",
            "processing",
            "shipped",
            "completed",
            "cancelled"
        ],

        action_url=None,
        action_label=None
    )

@app.route(
    "/admin/update-order/<int:order_id>",
    methods=["POST"]
)
def admin_update_order(order_id):

    gate = _admin_required()
    if gate:
        return gate

    from database.models import Order

    order = Order.query.get_or_404(order_id)

    allowed = {
        "new",
        "processing",
        "shipped",
        "completed",
        "cancelled"
    }

    status = request.form.get(
        "status", ""
    ).lower()

    if status in allowed:
        order.status = status
        db.session.commit()

        flash(
            f"Order #{order.order_number} updated."
        )

    return redirect(
        request.referrer or url_for("admin_orders")
    )


# ==================================================
# ADMIN PRODUCTS
# ==================================================

@app.route("/admin/products")
def admin_products():

    gate = _admin_required()
    if gate:
        return gate

    from database.models import Product

    products = Product.query.order_by(
        Product.created_at.desc()
    ).all()

    rows = [
        [
            product.name,
            product.category.name if product.category else "—",
            f"{float(product.price):.2f} EGP",
            str(len(product.images)),
            str(sum(
                variant.stock_quantity
                for variant in product.variants
            )),
            "Active" if product.is_active else "Hidden",
            (
                f'<a class="admin-link" '
                f'href="{url_for("admin_product_edit", product_id=product.id)}">'
                f'Edit →</a>'
            )
        ]
        for product in products
    ]

    return render_template(
        "admin_list.html",
        active_page="products",
        title="Products",
        description="Manage product details, photo galleries, colors, sizes and stock.",
        columns=[
            "Product",
            "Category",
            "Price",
            "Photos",
            "Units in stock",
            "Status",
            ""
        ],
        rows=rows,
        action_url=url_for("admin_product_new"),
        action_label="Add product"
    )
# ==================================================
# DELETE EXISTING PRODUCT IMAGE
# ==================================================

@app.route(
    "/admin/products/<int:product_id>/images/<int:image_id>/delete",
    methods=["POST"]
)
def admin_product_image_delete(product_id, image_id):

    gate = _admin_required()
    if gate:
        return jsonify({
            "success": False,
            "message": "Unauthorized"
        }), 401

    from urllib.parse import urlparse
    import cloudinary
    import cloudinary.uploader

    from database.models import Product, ProductImage

    product = Product.query.get_or_404(product_id)

    image = ProductImage.query.filter_by(
        id=image_id,
        product_id=product_id
    ).first()

    if not image:
        return jsonify({
            "success": False,
            "message": "Image not found"
        }), 404

    image_path = image.image_path

    is_cloudinary = (
        image_path.startswith("https://res.cloudinary.com/")
        or image_path.startswith("http://res.cloudinary.com/")
    )

    is_main_image = (
        product.main_image == image_path
        or image.is_primary
    )

    remaining_images = []

    if is_main_image:
        remaining_images = ProductImage.query.filter(
            ProductImage.product_id == product_id,
            ProductImage.id != image_id
        ).order_by(
            ProductImage.sort_order.asc()
        ).all()

    shared_image = ProductImage.query.filter(
        ProductImage.image_path == image_path,
        ProductImage.id != image_id
    ).first()

    shared_main_image = Product.query.filter(
        Product.main_image == image_path,
        Product.id != product_id
    ).first()

    # Delete the Cloudinary image if it is not shared.
    if is_cloudinary and not shared_image and not shared_main_image:

        try:
            cloudinary.config(
                cloud_name=os.environ.get("CLOUDINARY_CLOUD_NAME"),
                api_key=os.environ.get("CLOUDINARY_API_KEY"),
                api_secret=os.environ.get("CLOUDINARY_API_SECRET"),
                secure=True
            )

            parsed_url = urlparse(image_path)
            upload_marker = "/image/upload/"

            if upload_marker not in parsed_url.path:
                raise ValueError("Invalid Cloudinary image URL.")

            public_id = parsed_url.path.split(
                upload_marker, 1
            )[1]

            # Remove Cloudinary version prefix.
            public_id = re.sub(
                r"^v\d+/",
                "",
                public_id
            )

            # Remove the file extension.
            public_id = re.sub(
                r"\.[^./]+$",
                "",
                public_id
            )

            result = cloudinary.uploader.destroy(
                public_id,
                resource_type="image",
                invalidate=True
            )

            if result.get("result") not in ("ok", "not found"):
                raise RuntimeError(
                    "Cloudinary could not delete the image."
                )

        except Exception:
            app.logger.exception(
                "Cloudinary image deletion failed"
            )

            return jsonify({
                "success": False,
                "message": "Could not delete image from Cloudinary."
            }), 500

    # Update the main image.
    if is_main_image:
        if remaining_images:
            for remaining_image in remaining_images:
                remaining_image.is_primary = False

            remaining_images[0].is_primary = True
            product.main_image = remaining_images[0].image_path
        else:
            product.main_image = None

    # Remove the database record.
    db.session.delete(image)

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Product image database deletion failed")

        return jsonify({
            "success": False,
            "message": "Could not delete image record."
        }), 500

    # Delete old local image files when they are not shared.
    if (
        not is_cloudinary
        and not shared_image
        and not shared_main_image
    ):

        local_path = image_path.replace("\\", "/")
        local_path = local_path.removeprefix("/static/")
        local_path = local_path.removeprefix("static/")
        local_path = local_path.lstrip("/")

        static_folder = os.path.abspath(app.static_folder)
        file_path = os.path.abspath(
            os.path.join(static_folder, local_path)
        )

        try:
            if os.path.commonpath(
                [static_folder, file_path]
            ) == static_folder:

                if os.path.isfile(file_path):
                    os.remove(file_path)

        except (ValueError, OSError):
            app.logger.exception(
                "Could not remove local product image"
            )

    return jsonify({
        "success": True,
        "message": "Image deleted successfully",
        "main_image": product.main_image
    })

# ==================================================
# ADMIN PRODUCT HELPERS
# ==================================================

def _save_product_images(product, files):
    import cloudinary
    import cloudinary.uploader

    from database.models import ProductImage

    # Configure Cloudinary from environment variables.
    cloudinary.config(
        cloud_name=os.environ.get("CLOUDINARY_CLOUD_NAME"),
        api_key=os.environ.get("CLOUDINARY_API_KEY"),
        api_secret=os.environ.get("CLOUDINARY_API_SECRET"),
        secure=True
    )

    # Ignore empty file inputs.
    files = [
        file for file in files
        if file and file.filename
    ]

    if not files:
        return

    if not all([
        os.environ.get("CLOUDINARY_CLOUD_NAME"),
        os.environ.get("CLOUDINARY_API_KEY"),
        os.environ.get("CLOUDINARY_API_SECRET")
    ]):
        raise RuntimeError("Cloudinary configuration is incomplete.")

    allowed = {"png", "jpg", "jpeg", "webp", "gif"}

    existing_orders = [
        image.sort_order or 0
        for image in product.images
    ]

    next_order = max(existing_orders, default=-1) + 1
    has_main_image = bool(product.main_image)

    for file in files:

        safe_name = secure_filename(file.filename)

        extension = (
            safe_name.rsplit(".", 1)[-1].lower()
            if "." in safe_name else ""
        )

        if extension not in allowed:
            raise ValueError(
                f"Unsupported image format: {extension}"
            )

        # Verify actual image content.
        try:
            file.stream.seek(0)

            with Image.open(file.stream) as uploaded_image:
                uploaded_image.verify()

            file.stream.seek(0)

        except Exception:
            raise ValueError(
                f"Invalid image file: {safe_name}"
            )

        # Upload to Cloudinary.
        result = cloudinary.uploader.upload(
            file.stream,
            folder="roxx/products",
            resource_type="image",
            unique_filename=True,
            overwrite=False
        )

        image_path = result["secure_url"]

        is_primary = not has_main_image

        image = ProductImage(
            product=product,
            image_path=image_path,
            alt_text=product.name,
            sort_order=next_order,
            is_primary=is_primary
        )

        db.session.add(image)

        if is_primary:
            product.main_image = image_path
            has_main_image = True

        next_order += 1


def _parse_variant_rows():
    """
    Reads the variant table submitted by product_form.html.
    """

    ids = request.form.getlist("variant_id[]")
    colors = request.form.getlist("variant_color[]")
    sizes = request.form.getlist("variant_size[]")
    skus = request.form.getlist("variant_sku[]")
    stocks = request.form.getlist("variant_stock[]")

    lengths = {
        len(ids),
        len(colors),
        len(sizes),
        len(skus),
        len(stocks)
    }

    if len(lengths) != 1:
        return None, "Invalid variant data. Please reload the page."

    rows = []
    submitted_skus = set()

    for index in range(len(ids)):

        variant_id = ids[index].strip()
        color = colors[index].strip()
        size = sizes[index].strip()
        sku = skus[index].strip() or None
        stock_value = stocks[index].strip()

        # Ignore a completely empty row.
        if not color and not size and not sku and (
            not stock_value or stock_value == "0"
        ):
            continue

        if not color or not size:
            return None, (
                "Every variant must have both a color and a size."
            )

        try:
            stock = int(stock_value)
        except (ValueError, TypeError):
            return None, (
                f"Invalid stock quantity for {color} / {size}."
            )

        if stock < 0:
            return None, (
                "Stock quantity cannot be negative."
            )

        if sku:
            if sku in submitted_skus:
                return None, (
                    f"Duplicate SKU in this product: {sku}"
                )

            submitted_skus.add(sku)

        rows.append({
            "id": int(variant_id) if variant_id else None,
            "color": color,
            "size": size,
            "sku": sku,
            "stock": stock
        })

    return rows, None


def _apply_variant_rows(product, rows):
    """
    Updates existing variants without changing their IDs.
    Existing variants omitted from the form are deactivated,
    never deleted, to protect historical order references.
    """

    from database.models import ProductVariant

    existing_variants = {
        variant.id: variant
        for variant in product.variants
    }

    submitted_ids = set()
    submitted_skus = set()

    # Validate variant IDs and SKU ownership before changing data.
    for row in rows:

        variant_id = row["id"]

        if variant_id:

            if variant_id not in existing_variants:
                return (
                    "An invalid variant was submitted. "
                    "Please reload the product."
                )

            submitted_ids.add(variant_id)

        sku = row["sku"]

        if sku:

            if sku in submitted_skus:
                return f"Duplicate SKU: {sku}"

            submitted_skus.add(sku)

            duplicate = ProductVariant.query.filter(
                ProductVariant.sku == sku
            ).first()

            if duplicate and duplicate.id != variant_id:
                return f"SKU already exists: {sku}"

    # Update existing variants or create new ones.
    for row in rows:

        variant_id = row["id"]

        if variant_id:

            variant = existing_variants[variant_id]

            variant.color = row["color"]
            variant.size = row["size"]
            variant.sku = row["sku"]
            variant.stock_quantity = row["stock"]

        else:

            variant = ProductVariant(
                product=product,
                color=row["color"],
                size=row["size"],
                sku=row["sku"],
                stock_quantity=row["stock"],
                is_active=True
            )

            db.session.add(variant)

    # Deactivate removed variants instead of deleting them.
    for variant_id, variant in existing_variants.items():

        if variant_id not in submitted_ids:
            variant.is_active = False

    return None


def _apply_legacy_variants(product, raw):
    """
    Backwards compatibility for the old textarea format.
    """

    from database.models import ProductVariant

    for line in (raw or "").splitlines():

        parts = [
            item.strip()
            for item in line.split("|")
        ]

        if (
            len(parts) < 3
            or not parts[0]
            or not parts[1]
        ):
            continue

        try:
            stock = int(parts[2])
        except (ValueError, TypeError):
            stock = 0

        if stock < 0:
            stock = 0

        sku = (
            parts[3]
            if len(parts) > 3 and parts[3]
            else None
        )

        db.session.add(
            ProductVariant(
                product=product,
                color=parts[0],
                size=parts[1],
                stock_quantity=stock,
                sku=sku
            )
        )


def _read_product_prices():
    """
    Validates product price fields.
    """

    try:
        price = Decimal(
            request.form.get("price", "").strip()
        )

        compare_value = request.form.get(
            "compare_at_price", ""
        ).strip()

        compare = (
            Decimal(compare_value)
            if compare_value else None
        )

        if not price.is_finite() or price < 0:
            raise InvalidOperation

        if compare is not None:
            if not compare.is_finite() or compare < 0:
                raise InvalidOperation

    except (InvalidOperation, ValueError, TypeError):
        return None, None, (
            "Enter valid non-negative prices."
        )

    return price, compare, None


# ==================================================
# ADD PRODUCT
# ==================================================

@app.route(
    "/admin/products/new",
    methods=["GET", "POST"]
)
def admin_product_new():

    gate = _admin_required()
    if gate:
        return gate

    from database.models import Product, Category

    if request.method == "POST":

        name = request.form.get(
            "name", ""
        ).strip()

        if not name:
            flash("Product name is required.")
            return redirect(url_for("admin_product_new"))

        price, compare, price_error = _read_product_prices()

        if price_error:
            flash(price_error)
            return redirect(url_for("admin_product_new"))

        # Parse the new variant table before saving anything.
        variant_rows, variant_error = _parse_variant_rows()

        if variant_error:
            flash(variant_error)
            return redirect(url_for("admin_product_new"))

        slug = _slugify(name)

        base = slug
        number = 2

        while Product.query.filter_by(slug=slug).first():
            slug = f"{base}-{number}"
            number += 1

        category_value = request.form.get(
            "category_id", ""
        ).strip()

        category_id = None

        if category_value:
            try:
                category_id = int(category_value)
            except ValueError:
                flash("Invalid category.")
                return redirect(url_for("admin_product_new"))

            if not Category.query.get(category_id):
                flash("Selected category does not exist.")
                return redirect(url_for("admin_product_new"))

        try:

            product = Product(
                name=name,
                slug=slug,
                price=price,
                compare_at_price=compare,
                description=request.form.get(
                    "description", ""
                ).strip(),
                category_id=category_id,
                is_active=bool(
                    request.form.get("is_active")
                ),
                is_featured=bool(
                    request.form.get("is_featured")
                )
            )

            db.session.add(product)
            db.session.flush()

            # Add variants.
            variant_error = _apply_variant_rows(
                product,
                variant_rows
            )

            if variant_error:
                db.session.rollback()
                flash(variant_error)
                return redirect(url_for("admin_product_new"))

            # Add uploaded images.
            _save_product_images(
                product,
                request.files.getlist("images")
            )

            db.session.commit()

        except Exception:
            db.session.rollback()
            app.logger.exception("Product creation failed")

            flash(
                "Could not create the product. Please check the information."
            )

            return redirect(url_for("admin_product_new"))

        flash("Product created successfully.")

        return redirect(url_for("admin_products"))

    return render_template(
        "product_form.html",
        active_page="products",
        heading="Add product",
        product=None,
        categories=Category.query.order_by(
            Category.name
        ).all()
    )


# ==================================================
# EDIT PRODUCT
# ==================================================

@app.route(
    "/admin/products/<int:product_id>/edit",
    methods=["GET", "POST"]
)
def admin_product_edit(product_id):

    gate = _admin_required()
    if gate:
        return gate

    from database.models import Product, Category

    product = Product.query.get_or_404(product_id)

    if request.method == "POST":

        name = request.form.get(
            "name", ""
        ).strip()

        if not name:
            flash("Product name is required.")
            return redirect(
                url_for(
                    "admin_product_edit",
                    product_id=product.id
                )
            )

        price, compare, price_error = _read_product_prices()

        if price_error:
            flash(price_error)
            return redirect(
                url_for(
                    "admin_product_edit",
                    product_id=product.id
                )
            )

        variant_rows, variant_error = _parse_variant_rows()

        if variant_error:
            flash(variant_error)
            return redirect(
                url_for(
                    "admin_product_edit",
                    product_id=product.id
                )
            )

        category_value = request.form.get(
            "category_id", ""
        ).strip()

        category_id = None

        if category_value:
            try:
                category_id = int(category_value)
            except ValueError:
                flash("Invalid category.")
                return redirect(
                    url_for(
                        "admin_product_edit",
                        product_id=product.id
                    )
                )

            if not Category.query.get(category_id):
                flash("Selected category does not exist.")
                return redirect(
                    url_for(
                        "admin_product_edit",
                        product_id=product.id
                    )
                )

        try:

            product.name = name
            product.description = request.form.get(
                "description", ""
            ).strip()

            product.price = price
            product.compare_at_price = compare
            product.category_id = category_id

            product.is_active = bool(
                request.form.get("is_active")
            )

            product.is_featured = bool(
                request.form.get("is_featured")
            )

            # Update variants without deleting old IDs.
            variant_error = _apply_variant_rows(
                product,
                variant_rows
            )

            if variant_error:
                db.session.rollback()
                flash(variant_error)

                return redirect(
                    url_for(
                        "admin_product_edit",
                        product_id=product.id
                    )
                )

            # New photos are appended; existing photos stay.
            _save_product_images(
                product,
                request.files.getlist("images")
            )

            db.session.commit()

        except Exception:
            db.session.rollback()
            app.logger.exception("Product update failed")

            flash(
                "Could not update the product. Please check the information."
            )

            return redirect(
                url_for(
                    "admin_product_edit",
                    product_id=product.id
                )
            )

        flash("Product updated successfully.")

        return redirect(url_for("admin_products"))

    variants = "\n".join(
        (
            f"{variant.color or ''} | "
            f"{variant.size} | "
            f"{variant.stock_quantity} | "
            f"{variant.sku or ''}"
        )
        for variant in product.variants
    )

    return render_template(
        "product_form.html",
        active_page="products",
        heading="Edit product",
        product=product,
        categories=Category.query.order_by(
            Category.name
        ).all(),
        existing_variants=variants
    )

# ==================================================
# ADMIN CATEGORIES
# ==================================================

@app.route("/admin/categories")
def admin_categories():

    gate = _admin_required()
    if gate:
        return gate

    from database.models import Category

    categories = Category.query.order_by(
        Category.name
    ).all()

    rows = [
        [
            category.name,
            category.slug,
            str(len(category.products)),
            "Active" if category.is_active else "Hidden"
        ]
        for category in categories
    ]

    return render_template(
        "admin_list.html",
        active_page="categories",
        title="Categories",
        description="Organize products into store categories.",
        columns=[
            "Name",
            "Slug",
            "Products",
            "Status"
        ],
        rows=rows,
        action_url=url_for("admin_category_new"),
        action_label="Add category"
    )


@app.route(
    "/admin/categories/new",
    methods=["GET", "POST"]
)
def admin_category_new():

    gate = _admin_required()
    if gate:
        return gate

    from database.models import Category

    if request.method == "POST":

        name = request.form.get(
            "name", ""
        ).strip()

        slug = _slugify(
            request.form.get("slug") or name
        )

        if not name:
            flash("Category name is required.")
            return redirect(url_for("admin_category_new"))

        if Category.query.filter_by(slug=slug).first():
            slug = f"{slug}-{uuid.uuid4().hex[:5]}"

        db.session.add(
            Category(
                name=name,
                slug=slug,
                description=request.form.get(
                    "description", ""
                )
            )
        )

        db.session.commit()

        flash("Category created.")

        return redirect(url_for("admin_categories"))

    return render_template(
        "category_form.html",
        active_page="categories"
    )


# ==================================================
# ADMIN INVENTORY
# ==================================================

@app.route("/admin/inventory")
def admin_inventory():

    gate = _admin_required()
    if gate:
        return gate

    from database.models import ProductVariant

    variants = ProductVariant.query.join(
        ProductVariant.product
    ).order_by(
        ProductVariant.stock_quantity.asc()
    ).all()

    rows = [
        [
            variant.product.name,
            variant.color or "—",
            variant.size,
            str(variant.stock_quantity),
            variant.sku or "—",
            "Active" if variant.is_active else "Hidden"
        ]
        for variant in variants
    ]

    return render_template(
        "admin_list.html",
        active_page="inventory",
        title="Inventory",
        description="Stock levels by product color and size.",
        columns=[
            "Product",
            "Color",
            "Size",
            "Available units",
            "SKU",
            "Status"
        ],
        rows=rows,
        action_url=url_for("admin_products"),
        action_label="Manage products"
    )


# ==================================================
# ADMIN CUSTOMERS
# ==================================================

@app.route("/admin/customers")
def admin_customers():

    gate = _admin_required()
    if gate:
        return gate

    from database.models import Customer

    customers = Customer.query.order_by(
        Customer.created_at.desc()
    ).all()

    rows = [
        [
            customer.full_name,
            customer.email or "—",
            customer.phone,
            str(len(customer.orders)),
            (
                customer.created_at.strftime("%d %b %Y")
                if customer.created_at else "—"
            )
        ]
        for customer in customers
    ]

    return render_template(
        "admin_list.html",
        active_page="customers",
        title="Customers",
        description="Customer records created through checkout.",
        columns=[
            "Customer",
            "Email",
            "Phone",
            "Orders",
            "Joined"
        ],
        rows=rows,
        action_url=None,
        action_label=None
    )


# ==================================================
# ADMIN PAYMENTS
# ==================================================

@app.route("/admin/payments")
def admin_payments():

    gate = _admin_required()
    if gate:
        return gate

    from database.models import Payment

    payments = Payment.query.order_by(
        Payment.created_at.desc()
    ).all()

    rows = []

    for payment in payments:

        order = payment.order

        if not order:
            continue

        review_form = (
            f'<form class="admin-inline-form" method="post" '
            f'action="{url_for("admin_payment_review", payment_id=payment.id)}">'
            f'<select name="status">'
            f'<option value="pending">Pending</option>'
            f'<option value="paid">Verify paid</option>'
            f'<option value="rejected">Reject</option>'
            f'</select>'
            f'<button class="admin-btn secondary" '
            f'style="padding:7px 9px">Save</button></form>'
        )

        proof = (
            f'<a class="admin-link" target="_blank" '
            f'href="{url_for("static", filename=payment.proof_image)}">'
            f'View proof</a>'
            if payment.proof_image else "—"
        )

        rows.append([
            f"#{order.order_number}",
            payment.payment_method,
            f"{float(payment.amount):.2f} EGP",
            payment.status,
            proof,
            review_form
        ])

    return render_template(
        "admin_list.html",
        active_page="payments",
        title="Payments",
        description="Review transfer proofs and payment status.",
        columns=[
            "Order",
            "Method",
            "Amount",
            "Payment status",
            "Proof",
            "Review"
        ],
        rows=rows,
        action_url=None,
        action_label=None
    )


@app.route(
    "/admin/payments/<int:payment_id>/review",
    methods=["POST"]
)
def admin_payment_review(payment_id):

    gate = _admin_required()
    if gate:
        return gate

    from database.models import Payment

    payment = Payment.query.get_or_404(payment_id)

    status = request.form.get("status", "").lower()

    if status not in {"pending", "paid", "rejected"}:
        flash("Invalid payment status.", "error")
        return redirect(url_for("admin_payments"))

    payment.status = status
    payment.reviewed_at = datetime.utcnow()

    if payment.order:
        payment.order.payment_status = status

    db.session.commit()

    flash("Payment review saved.")

    return redirect(url_for("admin_payments"))

# ==================================================
# ADMIN SETTINGS
# ==================================================

@app.route("/admin/settings", methods=["GET", "POST"])
def admin_settings():

    gate = _admin_required()
    if gate:
        return gate

    from database.models import StoreSetting

    # =====================================
    # SAVE SETTING
    # =====================================

    def save_setting(key, value):

        row = StoreSetting.query.filter_by(
            key=key
        ).first()

        if not row:
            row = StoreSetting(
                key=key,
                value=str(value)
            )

            db.session.add(row)

        else:
            row.value = str(value)

    # =====================================
    # GET SETTING
    # =====================================

    def get_setting(key):

        row = StoreSetting.query.filter_by(
            key=key
        ).first()

        return row.value if row and row.value else ""

    # =====================================
    # SAVE IMAGE
    # =====================================

    def save_uploaded_image(file, prefix):

        if not file or not file.filename:
            return None

        extension = (
            file.filename.rsplit(".", 1)[-1].lower()
            if "." in file.filename else ""
        )

        if extension not in {"jpg", "jpeg", "png", "webp"}:
            raise ValueError(
                "Only JPG, JPEG, PNG and WEBP images are allowed."
            )

        try:

            file.stream.seek(0)

            image = Image.open(file.stream)
            image.verify()

            file.stream.seek(0)

        except Exception:

            raise ValueError(
                "The uploaded file is not a valid image."
            )

        folder = os.path.join(
            app.static_folder,
            "images",
            "settings"
        )

        os.makedirs(folder, exist_ok=True)

        filename = (
            f"{prefix}-{uuid.uuid4().hex}.{extension}"
        )

        file.save(
            os.path.join(folder, filename)
        )

        return f"images/settings/{filename}"

    # =====================================
    # SAVE ROXX MEDIA
    # =====================================

    def save_shop_media(file):

        if not file or not file.filename:
            return None, None

        extension = (
            file.filename.rsplit(".", 1)[-1].lower()
            if "." in file.filename else ""
        )

        allowed_images = {
            "jpg",
            "jpeg",
            "png",
            "webp"
        }

        allowed_videos = {
            "mp4",
            "webm"
        }

        if extension in allowed_images:

            try:

                file.stream.seek(0)

                image = Image.open(file.stream)
                image.verify()

                file.stream.seek(0)

            except Exception:

                raise ValueError(
                    "The uploaded image is invalid."
                )

            media_type = "image"

        elif extension in allowed_videos:

            media_type = "video"

        else:

            raise ValueError(
                "ROXX Media Player supports JPG, PNG, WEBP, MP4 and WEBM only."
            )

        folder = os.path.join(
            app.static_folder,
            "images",
            "settings",
            "media"
        )

        os.makedirs(folder, exist_ok=True)

        filename = (
            f"roxx-media-{uuid.uuid4().hex}.{extension}"
        )

        file.save(
            os.path.join(folder, filename)
        )

        return (
            f"images/settings/media/{filename}",
            media_type
        )

    # =====================================
    # DELETE OLD MEDIA FILE
    # =====================================

    def delete_shop_media_file(path):

        if not path:
            return

        path = str(path).replace("\\", "/")

        # Only delete files inside our media folder.
        if not path.startswith("images/settings/media/"):
            return

        static_folder = os.path.abspath(
            app.static_folder
        )

        file_path = os.path.abspath(
            os.path.join(static_folder, path)
        )

        media_folder = os.path.abspath(
            os.path.join(
                static_folder,
                "images",
                "settings",
                "media"
            )
        )

        try:

            if os.path.commonpath(
                [media_folder, file_path]
            ) != media_folder:
                return

        except ValueError:
            return

        if os.path.isfile(file_path):
            os.remove(file_path)

    # =====================================
    # POST
    # =====================================

    if request.method == "POST":

        new_media_path = None

        try:

            # =====================================
            # REMOVE ROXX MEDIA
            # =====================================

            if request.form.get("remove_shop_media") == "1":

                old_media_path = get_setting(
                    "shop_media_path"
                )

                save_setting(
                    "shop_media_path",
                    ""
                )

                save_setting(
                    "shop_media_type",
                    ""
                )

                db.session.commit()

                delete_shop_media_file(
                    old_media_path
                )

                flash(
                    "ROXX Media Player media removed successfully.",
                    "success"
                )

                return redirect(
                    url_for("admin_settings")
                )

            # =====================================
            # SHIPPING FEES
            # =====================================

            instapay_shipping_fee = Decimal(
                request.form.get(
                    "instapay_shipping_fee",
                    "0"
                ).strip() or "0"
            )

            cod_shipping_fee = Decimal(
                request.form.get(
                    "cod_shipping_fee",
                    "0"
                ).strip() or "0"
            )

            if (
                not instapay_shipping_fee.is_finite()
                or not cod_shipping_fee.is_finite()
                or instapay_shipping_fee < 0
                or cod_shipping_fee < 0
            ):

                raise ValueError(
                    "Shipping fees must be valid positive amounts."
                )

            # =====================================
            # PAYMENT METHODS
            # =====================================

            save_setting(
                "instapay_enabled",
                "1" if request.form.get(
                    "instapay_enabled"
                ) == "1" else "0"
            )

            save_setting(
                "cod_enabled",
                "1" if request.form.get(
                    "cod_enabled"
                ) == "1" else "0"
            )

            # =====================================
            # INSTAPAY DETAILS
            # =====================================

            save_setting(
                "instapay_name",
                request.form.get(
                    "instapay_name",
                    ""
                ).strip()
            )

            save_setting(
                "instapay_address",
                request.form.get(
                    "instapay_address",
                    ""
                ).strip()
            )

            save_setting(
                "instapay_instructions",
                request.form.get(
                    "instapay_instructions",
                    ""
                ).strip()
            )

            # =====================================
            # SHIPPING
            # =====================================

            save_setting(
                "instapay_shipping_fee",
                str(instapay_shipping_fee)
            )

            save_setting(
                "cod_shipping_fee",
                str(cod_shipping_fee)
            )

            # =====================================
            # INSTAPAY QR CODE
            # =====================================

            qr_file = request.files.get(
                "instapay_qr"
            )

            if qr_file and qr_file.filename:

                qr_path = save_uploaded_image(
                    qr_file,
                    "instapay-qr"
                )

                save_setting(
                    "instapay_qr",
                    qr_path
                )

            # =====================================
            # INTRO BACKGROUND
            # =====================================

            intro_file = request.files.get(
                "intro_background"
            )

            if intro_file and intro_file.filename:

                intro_path = save_uploaded_image(
                    intro_file,
                    "intro"
                )

                save_setting(
                    "intro_background",
                    intro_path
                )

            # =====================================
            # ROXX MEDIA PLAYER
            # =====================================

            media_file = request.files.get(
                "shop_media"
            )

            if media_file and media_file.filename:

                new_media_path, media_type = save_shop_media(
                    media_file
                )

                old_media_path = get_setting(
                    "shop_media_path"
                )

                save_setting(
                    "shop_media_path",
                    new_media_path
                )

                save_setting(
                    "shop_media_type",
                    media_type
                )

            else:

                old_media_path = None

            # =====================================
            # COMMIT
            # =====================================

            db.session.commit()

            # Delete previous media only after successful commit.
            if new_media_path and old_media_path:

                delete_shop_media_file(
                    old_media_path
                )

            flash(
                "Store settings saved successfully.",
                "success"
            )

        except ValueError as error:

            db.session.rollback()

            # Remove newly uploaded media if saving failed.
            if new_media_path:
                delete_shop_media_file(
                    new_media_path
                )

            flash(
                str(error),
                "error"
            )

        except Exception:

            db.session.rollback()

            if new_media_path:
                delete_shop_media_file(
                    new_media_path
                )

            app.logger.exception(
                "Failed to save store settings."
            )

            flash(
                "Something went wrong while saving settings.",
                "error"
            )

        return redirect(
            url_for("admin_settings")
        )

    # =====================================
    # LOAD SETTINGS
    # =====================================

    values = {
        item.key: item.value
        for item in StoreSetting.query.all()
    }

    return render_template(
        "store_settings.html",
        active_page="settings",
        values=values
    )
# ==================================================
# ADMIN LIVE ORDERS
# ==================================================

@app.route("/admin/api/orders/live")
def admin_live_orders():

    gate = _admin_required()

    if gate:
        return jsonify({
            "error": "unauthorized"
        }), 401

    from database.models import Order

    orders = Order.query.filter(
        Order.latitude.isnot(None),
        Order.longitude.isnot(None)
    ).order_by(
        Order.created_at.desc()
    ).limit(100).all()

    return jsonify([
        {
            "id": order.id,
            "lat": order.latitude,
            "lng": order.longitude,
            "label": (
                f"Order #{order.order_number} — "
                f"{order.city}, {order.country}"
            )
        }
        for order in orders
    ])


# ==================================================
# ADMIN LOGOUT
# ==================================================

@app.route("/admin/logout")
def admin_logout():

    session.pop(
        "admin_logged_in",
        None
    )

    return redirect(url_for("admin_login"))


# ==================================================
# LOCAL RUN
# ==================================================

if __name__ == "__main__":

    app.run(
        debug=True,
        port=5000
    )
