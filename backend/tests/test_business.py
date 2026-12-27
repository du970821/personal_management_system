from __future__ import annotations


def _brand(client, name="Demo Brand", **extra):
    r = client.post("/api/v1/brands", json={"name": name, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def test_brand_size_and_purchase_snapshot(authed):
    client = authed
    brand = _brand(client, "Snapshot Brand", price_min="10.00", price_max="99.90")
    bid = brand["id"]

    r = client.put(f"/api/v1/brands/{bid}/sizes/top", json={"size_label": "M", "fit": "true_to_size"})
    assert r.status_code == 200, r.text
    assert r.json()["size_label"] == "M"

    # Duplicate brand name -> 409
    r = client.post("/api/v1/brands", json={"name": "snapshot brand"})
    assert r.status_code == 409

    # Store links
    r = client.post(f"/api/v1/brands/{bid}/stores", json={"label": "Shop", "url": "https://example.invalid/shop"})
    assert r.status_code == 201
    r = client.post(f"/api/v1/brands/{bid}/stores", json={"label": "Bad", "url": "javascript:alert(1)"})
    assert r.status_code == 422
    assert "javascript" not in r.text

    # Purchase copies current size as snapshot
    r = client.post(
        "/api/v1/purchases",
        json={
            "brand_id": bid,
            "item_name": "T Shirt",
            "category": "top",
            "size_label": "M",
            "price": "59.90",
            "purchased_at": "2026-01-10",
            "fit_rating": 5,
        },
    )
    assert r.status_code == 201, r.text
    purchase = r.json()
    assert purchase["size_label"] == "M"

    # Change brand size profile to L; history must stay M
    r = client.put(f"/api/v1/brands/{bid}/sizes/top", json={"size_label": "L"})
    assert r.status_code == 200
    r = client.get(f"/api/v1/purchases/{purchase['id']}")
    assert r.status_code == 200
    assert r.json()["size_label"] == "M"
    r = client.get(f"/api/v1/brands/{bid}")
    assert r.json()["size_profiles"][0]["size_label"] == "L"

    # Manual correction only affects that purchase
    r = client.patch(f"/api/v1/purchases/{purchase['id']}", json={"size_label": "XL"})
    assert r.status_code == 200
    assert r.json()["size_label"] == "XL"

    # Deleting a brand with purchases is blocked
    r = client.delete(f"/api/v1/brands/{bid}")
    assert r.status_code == 409

    # Wishlist -> purchase (duplicate conversion blocked)
    r = client.post("/api/v1/wishlist", json={"brand_id": bid, "name": "Jacket", "category": "outerwear", "size_label": "L"})
    assert r.status_code == 201
    wid = r.json()["id"]
    r = client.post(f"/api/v1/wishlist/{wid}/convert", json={"purchased_at": "2026-02-01", "price": "199.00"})
    assert r.status_code == 201, r.text
    assert r.json()["purchase"]["size_label"] == "L"
    assert r.json()["wishlist_item"]["status"] == "acquired"
    r = client.post(f"/api/v1/wishlist/{wid}/convert", json={"purchased_at": "2026-02-01"})
    assert r.status_code == 409


def test_subscription_renewal_boundaries(authed):
    client = authed
    r = client.post(
        "/api/v1/subscriptions",
        json={
            "service_name": "Monthly Demo",
            "amount": "12.00",
            "billing_cycle": "monthly",
            "next_renewal_date": "2024-01-31",
            "cancel_url": "https://example.invalid/cancel",
        },
    )
    assert r.status_code == 201, r.text
    sub = r.json()
    sid = sub["id"]
    assert sub["amount"] == "12.00"
    assert sub["next_renewal_date"] == "2024-01-31"

    # Expected date mismatch -> 409 with current value
    r = client.post(f"/api/v1/subscriptions/{sid}/renew", json={"expected_next_renewal_date": "2024-01-30"})
    assert r.status_code == 409
    assert r.json()["error"]["details"]["current_next_renewal_date"] == "2024-01-31"

    # Leap year clamping: 2024-01-31 -> 2024-02-29
    r = client.post(f"/api/v1/subscriptions/{sid}/renew", json={"expected_next_renewal_date": "2024-01-31"})
    assert r.status_code == 200, r.text
    assert r.json()["subscription"]["next_renewal_date"] == "2024-02-29"
    assert r.json()["renewal"]["previous_renewal_date"] == "2024-01-31"

    # Non-leap year: 2025-01-31 -> 2025-02-28
    r = client.patch(f"/api/v1/subscriptions/{sid}", json={"next_renewal_date": "2025-01-31"})
    assert r.status_code == 200
    r = client.post(f"/api/v1/subscriptions/{sid}/renew", json={"expected_next_renewal_date": "2025-01-31"})
    assert r.status_code == 200
    assert r.json()["subscription"]["next_renewal_date"] == "2025-02-28"

    r = client.get(f"/api/v1/subscriptions/{sid}")
    assert len(r.json()["renewals"]) == 2
    r = client.get(f"/api/v1/subscriptions/{sid}/renewals")
    assert r.json()["total"] == 2

    # Custom cycle requires days
    r = client.post(
        "/api/v1/subscriptions",
        json={
            "service_name": "Custom",
            "amount": "1.00",
            "billing_cycle": "custom",
            "next_renewal_date": "2026-01-01",
        },
    )
    assert r.status_code == 422
    r = client.post(
        "/api/v1/subscriptions",
        json={
            "service_name": "Custom",
            "amount": "1.00",
            "billing_cycle": "custom",
            "cycle_days": 10,
            "next_renewal_date": "2026-01-01",
        },
    )
    assert r.status_code == 201


def test_assets_documents_insurance_todos(authed):
    client = authed
    r = client.post(
        "/api/v1/assets",
        json={"name": "Laptop", "model": "X1", "purchase_date": "2025-01-01", "warranty_expires_on": "2026-01-01", "location": "Desk"},
    )
    assert r.status_code == 201
    aid = r.json()["id"]
    assert client.get(f"/api/v1/assets/{aid}").status_code == 200
    assert client.patch(f"/api/v1/assets/{aid}", json={"location": "Bag"}).json()["location"] == "Bag"

    r = client.post("/api/v1/documents", json={"name": "Passport", "doc_type": "passport", "expires_on": "2030-01-01"})
    assert r.status_code == 201
    assert r.json()["doc_type"] == "passport"

    r = client.post("/api/v1/insurance-policies", json={"name": "Health", "insurer": "Demo", "expires_on": "2027-01-01", "premium": "100.50"})
    assert r.status_code == 201
    assert r.json()["premium"] == "100.50"

    r = client.post("/api/v1/todos", json={"title": "Todo one", "priority": 4})
    assert r.status_code == 201
    tid = r.json()["id"]
    r = client.patch(f"/api/v1/todos/{tid}", json={"status": "done"})
    assert r.status_code == 200
    assert r.json()["completed_at"] is not None
    r = client.patch(f"/api/v1/todos/{tid}", json={"status": "open"})
    assert r.json()["completed_at"] is None

    # Invalid URL input must not echo in errors
    bad = "PMS_CANARY_URL_VALUE_DO_NOT_USE"
    r = client.post("/api/v1/wishlist", json={"name": "X", "category": "top", "url": f"javascript:{bad}"})
    assert r.status_code == 422
    assert bad not in r.text


def test_tags_favorites_search_and_cleanup(authed):
    client = authed
    tag = client.post("/api/v1/tags", json={"name": "Summer", "color": "#112233"}).json()
    brand = _brand(client, "Searchable Brand", notes="summer clothes")
    purchase = client.post(
        "/api/v1/purchases",
        json={"brand_id": brand["id"], "item_name": "Searchable Shirt", "category": "top", "size_label": "M", "purchased_at": "2026-01-01"},
    ).json()

    r = client.put("/api/v1/tags/links", json={"entity_type": "purchase", "entity_id": purchase["id"], "tag_ids": [tag["id"]]})
    assert r.status_code == 200
    assert len(r.json()["tags"]) == 1

    r = client.put(f"/api/v1/favorites/purchase/{purchase['id']}")
    assert r.status_code == 204
    r = client.put(f"/api/v1/favorites/purchase/{purchase['id']}")
    assert r.status_code == 204
    r = client.get("/api/v1/favorites")
    assert r.json()["total"] == 1
    assert r.json()["items"][0]["title"] == "Searchable Shirt"

    r = client.get("/api/v1/search", params={"q": "Searchable"})
    assert r.status_code == 200
    types = {item["entity_type"] for item in r.json()["items"]}
    assert "brand" in types and "purchase" in types

    # Tag name matches entities too
    r = client.get("/api/v1/search", params={"q": "Summer", "tag_id": tag["id"]})
    assert r.status_code == 200
    assert r.json()["total"] >= 1

    # Delete purchase cleans taggings and favorites
    assert client.delete(f"/api/v1/purchases/{purchase['id']}").status_code == 204
    from sqlalchemy import select
    from app.db import get_session_factory
    from app.models import Favorite, Tagging

    with get_session_factory()() as db:
        assert db.scalars(select(Tagging).where(Tagging.entity_id == purchase["id"])).all() == []
        assert db.scalars(select(Favorite).where(Favorite.entity_id == purchase["id"])).all() == []

    # Invalid search type
    assert client.get("/api/v1/search", params={"q": "x", "types": "nope"}).status_code == 422


def test_tag_links_missing_entity_and_invalid_tag(authed):
    client = authed
    r = client.put(
        "/api/v1/tags/links",
        json={"entity_type": "brand", "entity_id": "00000000-0000-0000-0000-000000000000", "tag_ids": []},
    )
    assert r.status_code == 404


def test_patch_explicit_null_on_non_nullable_fields_returns_422(authed):
    client = authed
    brand = _brand(client, "Null Guard Brand")
    store = client.post(
        f"/api/v1/brands/{brand['id']}/stores",
        json={"label": "Shop", "url": "https://example.invalid/shop"},
    ).json()
    purchase = client.post(
        "/api/v1/purchases",
        json={
            "brand_id": brand["id"],
            "item_name": "Null Guard Shirt",
            "category": "top",
            "size_label": "M",
            "purchased_at": "2026-01-01",
        },
    ).json()
    wishlist = client.post(
        "/api/v1/wishlist",
        json={"brand_id": brand["id"], "name": "Null Guard Wish", "category": "top"},
    ).json()
    subscription = client.post(
        "/api/v1/subscriptions",
        json={
            "service_name": "Null Guard Sub",
            "amount": "9.99",
            "billing_cycle": "monthly",
            "next_renewal_date": "2026-02-01",
        },
    ).json()
    asset = client.post("/api/v1/assets", json={"name": "Null Guard Asset"}).json()
    document = client.post("/api/v1/documents", json={"name": "Null Guard Doc"}).json()
    insurance = client.post("/api/v1/insurance-policies", json={"name": "Null Guard Policy"}).json()
    todo = client.post("/api/v1/todos", json={"title": "Null Guard Todo"}).json()
    tag = client.post("/api/v1/tags", json={"name": "Null Guard Tag", "color": "#112233"}).json()

    cases = [
        (f"/api/v1/brands/{brand['id']}", {"name": None}),
        (f"/api/v1/brands/{brand['id']}", {"currency": None}),
        (f"/api/v1/brands/{brand['id']}/stores/{store['id']}", {"label": None}),
        (f"/api/v1/brands/{brand['id']}/stores/{store['id']}", {"url": None}),
        (f"/api/v1/brands/{brand['id']}/stores/{store['id']}", {"sort_order": None}),
        (f"/api/v1/purchases/{purchase['id']}", {"brand_id": None}),
        (f"/api/v1/purchases/{purchase['id']}", {"item_name": None}),
        (f"/api/v1/purchases/{purchase['id']}", {"category": None}),
        (f"/api/v1/purchases/{purchase['id']}", {"size_label": None}),
        (f"/api/v1/purchases/{purchase['id']}", {"currency": None}),
        (f"/api/v1/purchases/{purchase['id']}", {"purchased_at": None}),
        (f"/api/v1/wishlist/{wishlist['id']}", {"name": None}),
        (f"/api/v1/wishlist/{wishlist['id']}", {"category": None}),
        (f"/api/v1/wishlist/{wishlist['id']}", {"currency": None}),
        (f"/api/v1/wishlist/{wishlist['id']}", {"priority": None}),
        (f"/api/v1/wishlist/{wishlist['id']}", {"status": None}),
        (f"/api/v1/subscriptions/{subscription['id']}", {"service_name": None}),
        (f"/api/v1/subscriptions/{subscription['id']}", {"amount": None}),
        (f"/api/v1/subscriptions/{subscription['id']}", {"currency": None}),
        (f"/api/v1/subscriptions/{subscription['id']}", {"billing_cycle": None}),
        (f"/api/v1/subscriptions/{subscription['id']}", {"next_renewal_date": None}),
        (f"/api/v1/subscriptions/{subscription['id']}", {"auto_renew": None}),
        (f"/api/v1/subscriptions/{subscription['id']}", {"status": None}),
        (f"/api/v1/subscriptions/{subscription['id']}", {"reminders_enabled": None}),
        (f"/api/v1/subscriptions/{subscription['id']}", {"remind_days": None}),
        (f"/api/v1/assets/{asset['id']}", {"name": None}),
        (f"/api/v1/assets/{asset['id']}", {"currency": None}),
        (f"/api/v1/assets/{asset['id']}", {"status": None}),
        (f"/api/v1/assets/{asset['id']}", {"reminders_enabled": None}),
        (f"/api/v1/assets/{asset['id']}", {"remind_days": None}),
        (f"/api/v1/documents/{document['id']}", {"name": None}),
        (f"/api/v1/documents/{document['id']}", {"doc_type": None}),
        (f"/api/v1/documents/{document['id']}", {"reminders_enabled": None}),
        (f"/api/v1/documents/{document['id']}", {"remind_days": None}),
        (f"/api/v1/insurance-policies/{insurance['id']}", {"name": None}),
        (f"/api/v1/insurance-policies/{insurance['id']}", {"currency": None}),
        (f"/api/v1/insurance-policies/{insurance['id']}", {"reminders_enabled": None}),
        (f"/api/v1/insurance-policies/{insurance['id']}", {"remind_days": None}),
        (f"/api/v1/todos/{todo['id']}", {"title": None}),
        (f"/api/v1/todos/{todo['id']}", {"priority": None}),
        (f"/api/v1/todos/{todo['id']}", {"status": None}),
        (f"/api/v1/tags/{tag['id']}", {"name": None}),
        (f"/api/v1/tags/{tag['id']}", {"color": None}),
        ("/api/v1/settings", {"timezone": None}),
        ("/api/v1/settings", {"email_enabled": None}),
        ("/api/v1/settings", {"feishu_enabled": None}),
        ("/api/v1/settings", {"webhook_enabled": None}),
        ("/api/v1/settings", {"default_remind_days": None}),
    ]
    for url, payload in cases:
        r = client.patch(url, json=payload)
        assert r.status_code == 422, (url, payload, r.status_code, r.text)
        assert r.json()["error"]["code"] == "VALIDATION_ERROR", (url, payload, r.text)

    # 可空字段仍允许显式 null 清空
    r = client.patch(f"/api/v1/brands/{brand['id']}", json={"notes": None, "price_min": None})
    assert r.status_code == 200, r.text
    assert r.json()["notes"] is None
    r = client.patch(f"/api/v1/subscriptions/{subscription['id']}", json={"plan": None})
    assert r.status_code == 200, r.text
    assert r.json()["plan"] is None
