"""Catalog, prices, cart and order logic for ShopFlow (no screen code here)."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

import streamlit as st

DISCOUNT = 0.20
EXPRESS_FEE = 30
MAX_QUANTITY = 10
STANDARD = "Standard (3 to 5 days, free)"
EXPRESS = f"Express (24 h, +{EXPRESS_FEE} MAD)"
CARD_METHOD = "Credit card (demo)"
PAYMENT_METHODS = [CARD_METHOD, "Cash on delivery", "Bank transfer"]
PHONE_PATTERN = re.compile(r"^[0-9+ ]{8,15}$")
TILE_COLORS = {
    "Bags": ("#F7E6D4", "#C98A4B"),
    "Audio": ("#DCEEF1", "#2F8F9D"),
    "Watches": ("#F6EBCB", "#D8A93E"),
}
REASONS = {
    "feature_disabled": "Switched off",
    "user_blocked": "You are blocked",
    "user_targeted": "Selected for you",
    "rollout": "Inside the rollout",
    "outside_rollout": "Not in the rollout",
}

PRODUCTS: list[dict[str, Any]] = [
    {
        "id": "p1", "name": "Leather bag", "price": 450, "category": "Bags",
        "icon": "bag", "image": "leather_bag.jpg", "rating": 4.5,
        "description": "Full-grain leather bag with two inner pockets and a "
        "detachable strap. Fits a 13-inch laptop.",
        "features": ["Full-grain leather", "Fits a 13-inch laptop", "2-year warranty"],
        "reviews": [
            ("Amine", 5, "Great quality, worth the price."),
            ("Salma", 4, "Beautiful, the strap could be a bit longer."),
            ("Youssef", 5, "Looks even better in real life."),
        ],
    },
    {
        "id": "p2", "name": "Backpack", "price": 320, "category": "Bags",
        "icon": "backpack", "image": "backpack.jpg", "rating": 4.0,
        "description": "Water-resistant backpack with a padded laptop sleeve "
        "and a hidden zip pocket.",
        "features": ["Water-resistant", "Padded laptop sleeve", "Hidden pocket"],
        "reviews": [
            ("Nadia", 4, "Light and roomy, perfect for work."),
            ("Karim", 4, "Comfortable straps, good value."),
            ("Imane", 4, "Survived the rain without a problem."),
        ],
    },
    {
        "id": "p3", "name": "Wireless headphones", "price": 580,
        "category": "Audio", "icon": "headphones", "image": "headphones.jpg",
        "rating": 4.5,
        "description": "Over-ear wireless headphones with active noise "
        "cancelling and 30 hours of battery life.",
        "features": ["Noise cancelling", "30 h battery", "Bluetooth 5"],
        "reviews": [
            ("Omar", 5, "Clear sound and a long battery life."),
            ("Leila", 4, "Very comfortable, even after hours."),
            ("Hamza", 5, "The noise cancelling is impressive."),
        ],
    },
    {
        "id": "p4", "name": "Bluetooth speaker", "price": 260,
        "category": "Audio", "icon": "speaker", "image": "speaker.jpg",
        "rating": 3.5,
        "description": "Portable waterproof speaker with 12 hours of battery "
        "and a built-in microphone.",
        "features": ["Waterproof", "12 h battery", "Built-in microphone"],
        "reviews": [
            ("Sara", 4, "Good for the price, a bit bulky."),
            ("Anas", 3, "Fine sound, bass could be stronger."),
            ("Hajar", 4, "Perfect for the beach."),
        ],
    },
    {
        "id": "p5", "name": "Classic watch", "price": 680,
        "category": "Watches", "icon": "watch", "image": "classic_watch.jpg",
        "rating": 5.0,
        "description": "Stainless steel quartz watch with sapphire glass and "
        "a leather strap.",
        "features": ["Sapphire glass", "Leather strap", "3-year warranty"],
        "reviews": [
            ("Mehdi", 5, "Elegant, I wear it every day."),
            ("Zineb", 5, "A perfect gift."),
            ("Reda", 5, "Looks far more expensive than it is."),
        ],
    },
    {
        "id": "p6", "name": "Sport watch", "price": 390,
        "category": "Watches", "icon": "sportwatch", "image": "sport_watch.jpg",
        "rating": 4.0,
        "description": "GPS sport watch with a heart-rate monitor and a "
        "7-day battery.",
        "features": ["Built-in GPS", "Heart-rate monitor", "7-day battery"],
        "reviews": [
            ("Yassine", 4, "Accurate and comfortable."),
            ("Dounia", 4, "Great for running."),
            ("Walid", 4, "The battery really lasts a week."),
        ],
    },
]
PRODUCT_BY_ID = {product["id"]: product for product in PRODUCTS}


# ---------------------------------------------------------------- helpers


def is_on(flags: dict[str, Any], name: str) -> bool:
    """A feature that is missing or inactive is simply not shown."""
    return bool(flags.get(name, {}).get("active", False))


def reason_text(reason: str) -> str:
    if reason.startswith("group_targeted:"):
        return f"Your group: {reason.split(':', 1)[1]}"
    return REASONS.get(reason, reason)


def unit_price(product: dict[str, Any], promo: bool) -> int:
    price = product["price"]
    return round(price * (1 - DISCOUNT)) if promo else price


def stars(rating: float) -> str:
    full = round(rating)
    return "★" * full + "☆" * (5 - full)


# ---------------------------------------------------------------- state


def init_state() -> None:
    state = st.session_state
    state.setdefault("cart", {})
    state.setdefault("wishlist", set())
    state.setdefault("view", "catalog")
    state.setdefault("product", None)
    state.setdefault("orders", [])
    state.setdefault("last_order", None)
    state.setdefault("checkout_errors", [])


def go(view: str, product_id: str | None = None) -> None:
    """Show another screen (catalog, product, cart, checkout, confirmation)."""
    st.session_state.view = view
    if product_id is not None:
        st.session_state.product = product_id
    st.session_state.checkout_errors = []


def cart_count() -> int:
    return sum(st.session_state.cart.values())


def add_to_cart(product_id: str, quantity: int = 1) -> None:
    cart = st.session_state.cart
    cart[product_id] = min(cart.get(product_id, 0) + quantity, MAX_QUANTITY)
    st.session_state.pop(f"cartqty_{product_id}", None)


def add_from_detail(product_id: str) -> None:
    add_to_cart(product_id, st.session_state.get(f"qty_{product_id}", 1))


def set_quantity(product_id: str) -> None:
    st.session_state.cart[product_id] = st.session_state[f"cartqty_{product_id}"]


def remove_from_cart(product_id: str) -> None:
    st.session_state.cart.pop(product_id, None)
    st.session_state.pop(f"cartqty_{product_id}", None)


def toggle_wishlist(product_id: str) -> None:
    st.session_state.wishlist.symmetric_difference_update({product_id})


# ---------------------------------------------------------------- cart and orders


def cart_lines(promo: bool) -> list[dict[str, Any]]:
    lines = []
    for product_id, quantity in st.session_state.cart.items():
        product = PRODUCT_BY_ID[product_id]
        unit = unit_price(product, promo)
        lines.append(
            {
                "product": product,
                "quantity": quantity,
                "unit": unit,
                "line": unit * quantity,
            }
        )
    return lines


def totals(lines: list[dict[str, Any]], promo: bool, express: bool) -> dict[str, int]:
    subtotal = sum(line["line"] for line in lines)
    full_price = sum(line["product"]["price"] * line["quantity"] for line in lines)
    saving = full_price - subtotal if promo else 0
    fee = EXPRESS_FEE if express else 0
    return {"subtotal": subtotal, "saving": saving, "fee": fee, "total": subtotal + fee}


def delivery_is_express(express_on: bool) -> bool:
    return express_on and st.session_state.get("delivery") == EXPRESS


def validate_checkout() -> list[str]:
    state = st.session_state
    errors = []
    if not state.get("co_name", "").strip():
        errors.append("Please enter your full name.")
    if not PHONE_PATTERN.match(state.get("co_phone", "").strip()):
        errors.append("Please enter a valid phone number (8 to 15 digits).")
    if len(state.get("co_address", "").strip()) < 5:
        errors.append("Please enter your address.")
    if not state.get("co_city", "").strip():
        errors.append("Please enter your city.")
    return errors


def submit_checkout(express_on: bool, promo: bool) -> None:
    """Validate the form, create the order, empty the cart (payment is simulated)."""
    state = st.session_state
    errors = validate_checkout()
    if errors:
        state.checkout_errors = errors
        return
    express = delivery_is_express(express_on)
    lines = cart_lines(promo)
    today = date.today()
    first_day = today + timedelta(days=3)
    last_day = today + timedelta(days=5)
    if express:
        eta = f"tomorrow, {today + timedelta(days=1):%d/%m/%Y}"
    else:
        eta = f"{first_day:%d/%m/%Y} to {last_day:%d/%m/%Y}"
    order = {
        "number": f"SF-{1001 + len(state.orders)}",
        "name": state.co_name.strip(),
        "address": f"{state.co_address.strip()}, {state.co_city.strip()}",
        "payment": state.get("co_payment", CARD_METHOD),
        "delivery": EXPRESS if express else STANDARD,
        "eta": eta,
        "lines": lines,
        **totals(lines, promo, express),
    }
    state.orders.append(order)
    state.last_order = order
    for product_id in list(state.cart):
        state.pop(f"cartqty_{product_id}", None)
    state.cart = {}
    state.checkout_errors = []
    state.view = "confirmation"