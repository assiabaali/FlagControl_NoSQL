"""Screens of ShopFlow: catalog, product page, cart, checkout and confirmation."""

from __future__ import annotations

import base64
import html
from pathlib import Path
from typing import Any

import shop_data as data
import streamlit as st
from icons import ICONS

# ---------------------------------------------------------------- shared pieces

IMAGES_DIR = Path(__file__).parent / "images"
MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


@st.cache_data
def _encode_image(path: str, modified: float) -> str:
    content = Path(path).read_bytes()
    if content.startswith(b"\x89PNG"):
        mime = "image/png"
    elif content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        mime = "image/jpeg"
    encoded = base64.b64encode(content).decode()
    return f"data:{mime};base64,{encoded}"


def image_uri(file_name: str) -> str | None:
    """Return the product photo as a data URI, or None if the file is missing."""
    stem = Path(file_name).stem
    for path in sorted(IMAGES_DIR.glob(f"{stem}.*")):
        if path.suffix.lower() in MIME_TYPES:
            return _encode_image(str(path), path.stat().st_mtime)
    return None


def tile_html(product: dict[str, Any], big: bool = False) -> str:
    background = data.TILE_COLORS[product["category"]][0]
    size = " tile-big" if big else ""
    uri = image_uri(product["image"]) if product.get("image") else None
    content = f'<img src="{uri}" alt="">' if uri else ICONS[product["icon"]]
    return f'<div class="tile{size}" style="background:{background}">{content}</div>'


def price_html(product: dict[str, Any], promo: bool) -> str:
    if not promo:
        price = product["price"]
        return f'<div class="price"><span class="now">{price} MAD</span></div>'
    new_price = data.unit_price(product, promo)
    return (
        f'<div class="price"><span class="now">{new_price} MAD</span>'
        f'<span class="old">{product["price"]} MAD</span>'
        f'<span class="off">-{round(data.DISCOUNT * 100)}%</span></div>'
    )


def rating_html(product: dict[str, Any]) -> str:
    return (
        f'<div class="stars">{data.stars(product["rating"])}'
        f'<span>{product["rating"]}</span></div>'
    )


def render_section(title: str, subtitle: str = "") -> None:
    st.markdown(
        f'<div class="sec"><span class="sec-title">{title}</span>'
        f'<span class="sec-sub">{subtitle}</span></div>',
        unsafe_allow_html=True,
    )


def render_stepper(active: int) -> None:
    labels = ["Cart", "Delivery and payment", "Confirmation"]
    items = "".join(
        f'<div class="step{" step-on" if index <= active else ""}">'
        f'<span class="step-n">{index + 1}</span>{label}</div>'
        for index, label in enumerate(labels)
    )
    st.markdown(f'<div class="stepper">{items}</div>', unsafe_allow_html=True)


def summary_html(summary: dict[str, int], delivery_note: str) -> str:
    saving = ""
    if summary["saving"]:
        saving = (
            f'<div class="sum-line save"><span>You save</span>'
            f'<span>-{summary["saving"]} MAD</span></div>'
        )
    fee = f'{summary["fee"]} MAD' if summary["fee"] else delivery_note
    return (
        f'<div class="sum-line"><span>Subtotal</span>'
        f'<span>{summary["subtotal"]} MAD</span></div>'
        f"{saving}"
        f'<div class="sum-line"><span>Delivery</span><span>{fee}</span></div>'
        f'<div class="total"><span>Total</span><b>{summary["total"]} MAD</b></div>'
    )


def back_to_catalog_button(key: str, primary: bool = False) -> None:
    st.button(
        "Continue shopping" if primary else "Back to catalog",
        key=key,
        icon=":material/storefront:" if primary else ":material/arrow_back:",
        type="primary" if primary else "secondary",
        on_click=data.go,
        args=("catalog",),
    )


def render_topbar(user: dict[str, Any]) -> None:
    """Logo, signed-in customer and the cart symbol (opens the cart page)."""
    with st.container(key="topbar"):
        col_logo, col_user, col_cart = st.columns(
            [5, 4, 1.6], vertical_alignment="center"
        )
        col_logo.button(
            "ShopFlow",
            key="nav_home",
            icon=":material/storefront:",
            on_click=data.go,
            args=("catalog",),
        )
        col_user.markdown(
            f'<div class="who"><span>{html.escape(user["name"])}</span>'
            f'<span class="who-plan">{html.escape(user["plan"])}</span></div>',
            unsafe_allow_html=True,
        )
        col_cart.button(
            str(data.cart_count()),
            key="nav_cart",
            icon=":material/shopping_cart:",
            on_click=data.go,
            args=("cart",),
        )


# ---------------------------------------------------------------- catalog


def render_filters(flags: dict[str, Any]) -> list[dict[str, Any]]:
    """Advanced filters feature: price range and categories."""
    if not data.is_on(flags, "advanced_filters"):
        return data.PRODUCTS
    categories = sorted({product["category"] for product in data.PRODUCTS})
    with st.container(border=True, key="card_filters"):
        col_price, col_category = st.columns(2)
        low, high = col_price.slider(
            "Price (MAD)", 0, 1000, (0, 1000), key="price_range"
        )
        chosen = col_category.multiselect(
            "Categories", categories, default=categories, key="categories"
        )
    return [
        product
        for product in data.PRODUCTS
        if low <= product["price"] <= high and product["category"] in chosen
    ]


def render_product_card(
    product: dict[str, Any], flags: dict[str, Any], promo: bool
) -> None:
    pid = product["id"]
    reviews = rating_html(product) if data.is_on(flags, "customer_reviews") else ""
    with st.container(border=True, key=f"card_{pid}"):
        st.markdown(
            f"{tile_html(product)}"
            f'<div class="p-cat">{product["category"]}</div>'
            f'<div class="p-name">{html.escape(product["name"])}</div>'
            f"{reviews}{price_html(product, promo)}",
            unsafe_allow_html=True,
        )
        if data.is_on(flags, "wishlist"):
            details_col, heart_col = st.columns([4, 1])
        else:
            details_col, heart_col = st.container(), None
        details_col.button(
            "View details",
            key=f"details_{pid}",
            icon=":material/visibility:",
            on_click=data.go,
            args=("product", pid),
        )
        if heart_col is not None:
            saved = pid in st.session_state.wishlist
            heart_col.button(
                "",
                key=f"wish_{pid}",
                icon=":material/favorite:" if saved else ":material/favorite_border:",
                on_click=data.toggle_wishlist,
                args=(pid,),
            )
        st.button(
            "Add to cart",
            key=f"add_{pid}",
            icon=":material/add_shopping_cart:",
            type="primary",
            on_click=data.add_to_cart,
            args=(pid,),
        )
        if data.is_on(flags, "product_comparison"):
            st.checkbox("Compare", key=f"compare_{pid}")


def render_comparison(flags: dict[str, Any], promo: bool) -> None:
    """Product comparison feature: a table of the products ticked 'Compare'."""
    if not data.is_on(flags, "product_comparison"):
        return
    selected = [
        product
        for product in data.PRODUCTS
        if st.session_state.get(f"compare_{product['id']}", False)
    ]
    if len(selected) < 2:
        st.caption("Tick 'Compare' on two products or more to see them side by side.")
        return
    render_section("Comparison", f"{len(selected)} products")
    st.table(
        [
            {
                "Product": product["name"],
                "Category": product["category"],
                "Price (MAD)": data.unit_price(product, promo),
                "Rating": product["rating"],
            }
            for product in selected
        ]
    )


def render_catalog(flags: dict[str, Any], promo: bool) -> None:
    products = render_filters(flags)
    render_section("Catalog", f"{len(products)} products")
    if not products:
        st.info("No product matches your filters.")
        return
    for start in range(0, len(products), 3):
        columns = st.columns(3, gap="medium")
        for column, product in zip(columns, products[start : start + 3], strict=False):
            with column:
                render_product_card(product, flags, promo)
    render_comparison(flags, promo)


# ---------------------------------------------------------------- product page


def render_product_page(flags: dict[str, Any], promo: bool) -> None:
    product = data.PRODUCT_BY_ID.get(st.session_state.product)
    back_to_catalog_button("back_catalog")
    if product is None:
        st.info("This product does not exist.")
        return
    pid = product["id"]
    reviews_on = data.is_on(flags, "customer_reviews")
    left, right = st.columns([2, 3], gap="large")
    left.markdown(tile_html(product, big=True), unsafe_allow_html=True)
    with right:
        points = "".join(
            f"<li>{html.escape(item)}</li>" for item in product["features"]
        )
        express = ""
        if data.is_on(flags, "express_delivery"):
            express = '<div class="badge">Express delivery available: 24 h</div>'
        st.markdown(
            f'<div class="p-cat">{product["category"]}</div>'
            f'<div class="p-title">{html.escape(product["name"])}</div>'
            f'{rating_html(product) if reviews_on else ""}'
            f"{price_html(product, promo)}"
            f'<div class="p-desc">{html.escape(product["description"])}</div>'
            f'<ul class="p-points">{points}</ul>{express}',
            unsafe_allow_html=True,
        )
        qty_col, add_col = st.columns([1, 2], vertical_alignment="bottom")
        qty_col.number_input(
            "Quantity", 1, data.MAX_QUANTITY, 1, key=f"qty_{pid}"
        )
        add_col.button(
            "Add to cart",
            key=f"add_detail_{pid}",
            icon=":material/add_shopping_cart:",
            type="primary",
            on_click=data.add_from_detail,
            args=(pid,),
        )
        if data.is_on(flags, "wishlist"):
            saved = pid in st.session_state.wishlist
            st.button(
                "Saved to wishlist" if saved else "Save to wishlist",
                key=f"wish_detail_{pid}",
                icon=":material/favorite:" if saved else ":material/favorite_border:",
                on_click=data.toggle_wishlist,
                args=(pid,),
            )
    if reviews_on:
        render_section("Customer reviews", f"{len(product['reviews'])} reviews")
        for author, rating, text in product["reviews"]:
            st.markdown(
                f'<div class="review-card"><div class="stars">{data.stars(rating)}'
                f"</div><div>“{html.escape(text)}”</div>"
                f'<div class="muted">{html.escape(author)}</div></div>',
                unsafe_allow_html=True,
            )


# ---------------------------------------------------------------- cart


def render_cart_page(flags: dict[str, Any], promo: bool) -> None:
    render_stepper(0)
    lines = data.cart_lines(promo)
    if not lines:
        with st.container(border=True, key="card_empty"):
            st.markdown(
                '<div class="empty">Your cart is empty.<br>'
                "Browse the catalog and add a product.</div>",
                unsafe_allow_html=True,
            )
            back_to_catalog_button("continue_shopping", primary=True)
        return
    left, right = st.columns([3, 1.4], gap="large")
    with left, st.container(border=True, key="card_lines"):
        st.markdown('<div class="cart-title">Your cart</div>', unsafe_allow_html=True)
        for line in lines:
            product = line["product"]
            pid = product["id"]
            info, qty, total, remove = st.columns(
                [4, 2, 2, 2], vertical_alignment="center"
            )
            info.markdown(
                f'<div class="line-name">{html.escape(product["name"])}</div>'
                f'<div class="muted">{line["unit"]} MAD each</div>',
                unsafe_allow_html=True,
            )
            qty.number_input(
                "Quantity",
                1,
                data.MAX_QUANTITY,
                value=line["quantity"],
                key=f"cartqty_{pid}",
                on_change=data.set_quantity,
                args=(pid,),
                label_visibility="collapsed",
            )
            total.markdown(f"**{line['line']} MAD**")
            remove.button(
                "Remove",
                key=f"remove_{pid}",
                icon=":material/delete:",
                on_click=data.remove_from_cart,
                args=(pid,),
            )
    with right, st.container(border=True, key="card_summary"):
        st.markdown('<div class="cart-title">Summary</div>', unsafe_allow_html=True)
        summary = data.totals(lines, promo, express=False)
        st.markdown(
            summary_html(summary, "chosen at checkout"), unsafe_allow_html=True
        )
        st.button(
            "Proceed to checkout",
            key="goto_checkout",
            icon=":material/arrow_forward:",
            type="primary",
            on_click=data.go,
            args=("checkout",),
        )
        back_to_catalog_button("continue_shopping")


# ---------------------------------------------------------------- checkout


def render_payment_card() -> None:
    with st.container(border=True, key="card_payment"):
        st.markdown("#### Payment")
        method = st.radio("Payment method", data.PAYMENT_METHODS, key="co_payment")
        if method == data.CARD_METHOD:
            st.caption(
                "Demo only: no card data is collected and nothing is charged."
            )
            col_number, col_expiry, col_cvv = st.columns([3, 1, 1])
            col_number.text_input(
                "Card number", placeholder="4242 4242 4242 4242", max_chars=19
            )
            col_expiry.text_input("Expiry", placeholder="MM/YY", max_chars=5)
            col_cvv.text_input("CVV", placeholder="123", max_chars=3, type="password")
        elif method == "Cash on delivery":
            st.caption("You pay the delivery person when you receive your order.")
        else:
            st.caption("Bank transfer details are shown on the confirmation page.")


def render_checkout_page(
    user: dict[str, Any], flags: dict[str, Any], promo: bool
) -> None:
    lines = data.cart_lines(promo)
    if not lines:
        render_cart_page(flags, promo)
        return
    render_stepper(1)
    express_on = data.is_on(flags, "express_delivery")
    left, right = st.columns([3, 2], gap="large")
    with left:
        if st.session_state.checkout_errors:
            st.error("\n\n".join(st.session_state.checkout_errors))
        with st.container(border=True, key="card_delivery"):
            st.markdown("#### Delivery details")
            col_name, col_phone = st.columns(2)
            col_name.text_input("Full name", value=user["name"], key="co_name")
            col_phone.text_input(
                "Phone", key="co_phone", placeholder="+212 6 00 00 00 00"
            )
            st.text_input("Address", key="co_address")
            st.text_input("City", key="co_city")
            if express_on:
                st.radio(
                    "Delivery option", [data.STANDARD, data.EXPRESS], key="delivery"
                )
            else:
                st.caption("Delivery: standard, 3 to 5 days, free.")
        render_payment_card()
    with right, st.container(border=True, key="card_summary"):
        st.markdown(
            '<div class="cart-title">Order summary</div>', unsafe_allow_html=True
        )
        for line in lines:
            st.markdown(
                f'<div class="sum-line"><span>{line["quantity"]} × '
                f'{html.escape(line["product"]["name"])}</span>'
                f'<span>{line["line"]} MAD</span></div>',
                unsafe_allow_html=True,
            )
        express = data.delivery_is_express(express_on)
        summary = data.totals(lines, promo, express)
        st.markdown(summary_html(summary, "free"), unsafe_allow_html=True)
        st.button(
            f"Pay {summary['total']} MAD",
            key="pay_now",
            icon=":material/lock:",
            type="primary",
            on_click=data.submit_checkout,
            args=(express_on, promo),
        )
        st.button(
            "Back to cart",
            key="back_cart",
            icon=":material/arrow_back:",
            on_click=data.go,
            args=("cart",),
        )


# ---------------------------------------------------------------- confirmation


def render_confirmation_page() -> None:
    render_stepper(2)
    order = st.session_state.last_order
    if order is None:
        st.info("There is no order to show yet.")
        back_to_catalog_button("continue_shopping", primary=True)
        return
    with st.container(border=True, key="card_confirm"):
        st.markdown(
            f'<div class="thanks">Thank you, {html.escape(order["name"])}!</div>'
            f'<div class="muted">Your order <b>{order["number"]}</b> is confirmed.'
            " This is a demo: no real payment was made.</div>",
            unsafe_allow_html=True,
        )
        rows = "".join(
            f'<div class="sum-line"><span>{line["quantity"]} × '
            f'{html.escape(line["product"]["name"])}</span>'
            f'<span>{line["line"]} MAD</span></div>'
            for line in order["lines"]
        )
        facts = [
            ("Payment", order["payment"]),
            ("Delivery", order["delivery"]),
            ("Estimated arrival", order["eta"]),
            ("Address", order["address"]),
        ]
        details = "".join(
            f'<div class="sum-line"><span>{label}</span>'
            f"<span>{html.escape(value)}</span></div>"
            for label, value in facts
        )
        st.markdown(f"{rows}{details}", unsafe_allow_html=True)
        st.markdown(
            f'<div class="total"><span>Total paid</span>'
            f'<b>{order["total"]} MAD</b></div>',
            unsafe_allow_html=True,
        )
        back_to_catalog_button("continue_shopping", primary=True)