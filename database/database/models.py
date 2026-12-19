from datetime import datetime
from decimal import Decimal

from database.db import db


# =====================================
# ADMIN USERS
# =====================================

class AdminUser(db.Model):
    __tablename__ = "admin_users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)

    is_active = db.Column(db.Boolean, default=True, nullable=False)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )


# =====================================
# CATEGORIES
# =====================================

class Category(db.Model):
    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    slug = db.Column(db.String(150), unique=True, nullable=False)
    description = db.Column(db.Text)

    image = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, default=True, nullable=False)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    products = db.relationship(
        "Product",
        back_populates="category"
    )


# =====================================
# PRODUCTS
# =====================================

class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(200), nullable=False)
    slug = db.Column(db.String(220), unique=True, nullable=False)

    description = db.Column(db.Text)

    price = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    compare_at_price = db.Column(db.Numeric(10, 2))

    category_id = db.Column(
        db.Integer,
        db.ForeignKey("categories.id"),
        nullable=True
    )

    main_image = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    is_featured = db.Column(db.Boolean, default=False, nullable=False)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    updated_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False
    )

    category = db.relationship(
        "Category",
        back_populates="products"
    )

    variants = db.relationship(
        "ProductVariant",
        back_populates="product",
        cascade="all, delete-orphan"
    )

    images = db.relationship(
        "ProductImage",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="ProductImage.sort_order"
    )


# =====================================
# PRODUCT GALLERY
# =====================================

class ProductImage(db.Model):
    __tablename__ = "product_images"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False)
    image_path = db.Column(db.String(255), nullable=False)
    alt_text = db.Column(db.String(200))
    sort_order = db.Column(db.Integer, default=0, nullable=False)
    is_primary = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    product = db.relationship("Product", back_populates="images")


# =====================================
# PRODUCT VARIANTS / SIZES / INVENTORY
# =====================================

class ProductVariant(db.Model):
    __tablename__ = "product_variants"

    id = db.Column(db.Integer, primary_key=True)

    product_id = db.Column(
        db.Integer,
        db.ForeignKey("products.id"),
        nullable=False
    )

    size = db.Column(db.String(30), nullable=False)
    color = db.Column(db.String(50))

    sku = db.Column(db.String(100), unique=True)

    stock_quantity = db.Column(
        db.Integer,
        default=0,
        nullable=False
    )

    is_active = db.Column(db.Boolean, default=True, nullable=False)

    product = db.relationship(
        "Product",
        back_populates="variants"
    )


# =====================================
# CUSTOMERS
# =====================================

class Customer(db.Model):
    __tablename__ = "customers"

    id = db.Column(db.Integer, primary_key=True)

    full_name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), index=True)
    phone = db.Column(db.String(30), nullable=False)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    orders = db.relationship(
        "Order",
        back_populates="customer"
    )


# =====================================
# ORDERS
# =====================================

class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)

    order_number = db.Column(
        db.String(50),
        unique=True,
        nullable=False
    )

    customer_id = db.Column(
        db.Integer,
        db.ForeignKey("customers.id"),
        nullable=True
    )

    # Customer information snapshot
    customer_name = db.Column(db.String(150), nullable=False)
    customer_email = db.Column(db.String(150))
    customer_phone = db.Column(db.String(30), nullable=False)

    # Delivery address
    governorate = db.Column(db.String(100), nullable=False)
    city = db.Column(db.String(100), nullable=False)
    country = db.Column(db.String(100), nullable=False, default="Egypt")
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    address = db.Column(db.Text, nullable=False)
    postal_code = db.Column(db.String(30))

    # Order amounts
    subtotal = db.Column(
        db.Numeric(10, 2),
        default=Decimal("0.00"),
        nullable=False
    )

    shipping_fee = db.Column(
        db.Numeric(10, 2),
        default=Decimal("0.00"),
        nullable=False
    )

    total = db.Column(
        db.Numeric(10, 2),
        default=Decimal("0.00"),
        nullable=False
    )

    # Payment information
    payment_method = db.Column(
        db.String(30),
        nullable=False
    )

    payment_status = db.Column(
        db.String(30),
        default="pending",
        nullable=False
    )

    # Order status
    status = db.Column(
        db.String(30),
        default="new",
        nullable=False
    )

    notes = db.Column(db.Text)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    updated_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False
    )

    customer = db.relationship(
        "Customer",
        back_populates="orders"
    )

    items = db.relationship(
        "OrderItem",
        back_populates="order",
        cascade="all, delete-orphan"
    )

    payment = db.relationship(
        "Payment",
        back_populates="order",
        uselist=False,
        cascade="all, delete-orphan"
    )


# =====================================
# ORDER ITEMS
# =====================================

class OrderItem(db.Model):
    __tablename__ = "order_items"

    id = db.Column(db.Integer, primary_key=True)

    order_id = db.Column(
        db.Integer,
        db.ForeignKey("orders.id"),
        nullable=False
    )

    product_id = db.Column(
        db.Integer,
        db.ForeignKey("products.id"),
        nullable=True
    )

    variant_id = db.Column(
        db.Integer,
        db.ForeignKey("product_variants.id"),
        nullable=True
    )

    # Product information snapshot
    product_name = db.Column(db.String(200), nullable=False)
    size = db.Column(db.String(30))
    color = db.Column(db.String(50))

    quantity = db.Column(db.Integer, nullable=False)

    unit_price = db.Column(
        db.Numeric(10, 2),
        nullable=False
    )

    line_total = db.Column(
        db.Numeric(10, 2),
        nullable=False
    )

    order = db.relationship(
        "Order",
        back_populates="items"
    )


# =====================================
# PAYMENTS
# =====================================

class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)

    order_id = db.Column(
        db.Integer,
        db.ForeignKey("orders.id"),
        unique=True,
        nullable=False
    )

    payment_method = db.Column(
        db.String(30),
        nullable=False
    )

    amount = db.Column(
        db.Numeric(10, 2),
        nullable=False
    )

    status = db.Column(
        db.String(30),
        default="pending",
        nullable=False
    )

    # InstaPay transfer information
    transfer_reference = db.Column(db.String(150))
    proof_image = db.Column(db.String(255))

    admin_note = db.Column(db.Text)

    reviewed_at = db.Column(db.DateTime)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        nullable=False
    )

    order = db.relationship(
        "Order",
        back_populates="payment"
    )
 

class StoreSetting(db.Model):
    __tablename__ = "store_settings"
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.Text, nullable=True)
