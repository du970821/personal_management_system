from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select

from .conftest import DEFAULT_USER_PASSWORD, new_client, register_user


def _ok(resp, status=200):
    assert resp.status_code == status, resp.text
    return resp.json() if resp.status_code != 204 else None


def _create_domain_data(client, label: str, password: str = DEFAULT_USER_PASSWORD):
    c = register_user(client.app, f"{label}@example.invalid", password)
    today = date.today()
    brand = _ok(c.post("/api/v1/brands", json={"name": f"{label} Brand"}), 201)
    store = _ok(
        c.post(
            f"/api/v1/brands/{brand['id']}/stores",
            json={"label": f"{label} Store", "url": "https://example.invalid/store", "sort_order": 0},
        ),
        201,
    )
    size = _ok(c.put(f"/api/v1/brands/{brand['id']}/sizes/top", json={"size_label": "M"}))
    tag = _ok(c.post("/api/v1/tags", json={"name": f"{label} Tag", "color": "#409EFF"}), 201)
    purchase = _ok(
        c.post(
            "/api/v1/purchases",
            json={
                "brand_id": brand["id"],
                "item_name": f"{label} Shirt",
                "category": "top",
                "size_label": "M",
                "purchased_at": str(today),
            },
        ),
        201,
    )
    wishlist = _ok(
        c.post(
            "/api/v1/wishlist",
            json={
                "brand_id": brand["id"],
                "name": f"{label} Jacket",
                "category": "outerwear",
                "size_label": "L",
            },
        ),
        201,
    )
    sub = _ok(
        c.post(
            "/api/v1/subscriptions",
            json={
                "service_name": f"{label} Sub",
                "amount": "9.90",
                "billing_cycle": "monthly",
                "next_renewal_date": str(today + timedelta(days=3)),
            },
        ),
        201,
    )
    renewed = _ok(
        c.post(
            f"/api/v1/subscriptions/{sub['id']}/renew",
            json={"expected_next_renewal_date": sub["next_renewal_date"]},
        )
    )
    asset = _ok(c.post("/api/v1/assets", json={"name": f"{label} Laptop"}), 201)
    doc = _ok(
        c.post("/api/v1/documents", json={"name": f"{label} Passport", "doc_type": "passport"}), 201
    )
    ins = _ok(
        c.post("/api/v1/insurance-policies", json={"name": f"{label} Insurance"}), 201
    )
    todo = _ok(c.post("/api/v1/todos", json={"title": f"{label} Todo"}), 201)
    _ok(c.post("/api/v1/auth/step-up", json={"password": password}))
    vault = _ok(
        c.post(
            "/api/v1/vault/items",
            json={
                "name": f"{label} Secret",
                "item_type": "password",
                "secret": f"{label}-secret-value",
            },
        ),
        201,
    )
    _ok(
        c.put(
            "/api/v1/tags/links",
            json={"entity_type": "brand", "entity_id": brand["id"], "tag_ids": [tag["id"]]},
        )
    )
    assert c.put(f"/api/v1/favorites/brand/{brand['id']}").status_code == 204
    return {
        "client": c,
        "label": label,
        "user_id": c.auth_data["user"]["id"],
        "brand": brand,
        "store": store,
        "size": size,
        "tag": tag,
        "purchase": purchase,
        "wishlist": wishlist,
        "subscription": sub,
        "renewal": renewed["renewal"],
        "asset": asset,
        "document": doc,
        "insurance": ins,
        "todo": todo,
        "vault": vault,
    }


def _add_internal_rows(data, *, job_status: str = "failed"):
    from app.db import get_session_factory
    from app.models import Notification, ReminderJob

    now = datetime.now(timezone.utc)
    uid = uuid.UUID(data["user_id"])
    with get_session_factory()() as db:
        notification = Notification(
            user_id=uid,
            type="reminder",
            title=f"{data['label']} Notification",
            body="internal test notification",
        )
        job = ReminderJob(
            user_id=uid,
            source_type="subscription",
            source_id=uuid.UUID(data["subscription"]["id"]),
            title=f"{data['label']} Reminder Job",
            body="internal test job",
            link="/subscriptions",
            channel="in_app",
            dedupe_key=f"{data['label']}-manual-reminder-job",
            scheduled_at=now,
            status=job_status,
            attempts=1,
            max_attempts=5,
            next_attempt_at=now,
        )
        db.add_all([notification, job])
        db.commit()
        data["notification"] = {"id": str(notification.id)}
        data["job"] = {"id": str(job.id)}


def _assert_404(resp):
    assert resp.status_code == 404, f"{resp.status_code}: {resp.text}"
    assert resp.json()["error"]["code"] == "NOT_FOUND"


def test_isolated_lists_search_dashboard_and_export(client):
    a = _create_domain_data(client, "alpha")
    b = _create_domain_data(client, "bravo")
    _add_internal_rows(a)
    _add_internal_rows(b)

    for data, other in ((a, b), (b, a)):
        c = data["client"]
        label = data["label"]
        for path, key in [
            ("/api/v1/brands", "name"),
            ("/api/v1/purchases", "item_name"),
            ("/api/v1/wishlist", "name"),
            ("/api/v1/subscriptions", "service_name"),
            ("/api/v1/assets", "name"),
            ("/api/v1/documents", "name"),
            ("/api/v1/insurance-policies", "name"),
            ("/api/v1/todos", "title"),
            ("/api/v1/vault/items", "name"),
        ]:
            payload = _ok(c.get(path))
            assert payload["total"] == 1, (path, payload)
            assert label in payload["items"][0][key], (path, payload["items"][0])
            assert other["label"] not in str(payload)

        tags = _ok(c.get("/api/v1/tags"))
        assert len(tags["items"]) == 1 and tags["items"][0]["name"] == f"{label} Tag"

        favorites = _ok(c.get("/api/v1/favorites"))
        assert favorites["total"] == 1
        assert favorites["items"][0]["title"] == f"{label} Brand"
        assert other["label"] not in str(favorites)

        notifications = _ok(c.get("/api/v1/notifications"))
        assert notifications["total"] == 1
        assert notifications["items"][0]["title"] == f"{label} Notification"
        unread = _ok(c.get("/api/v1/notifications/unread-count"))
        assert unread["count"] == 1

        reminders = _ok(c.get("/api/v1/reminders"))
        assert reminders["total"] == 1
        assert reminders["items"][0]["title"] == f"{label} Reminder Job"

        settings = _ok(c.get("/api/v1/settings"))
        assert settings["vault"]["item_count"] == 1

        search = _ok(c.get("/api/v1/search", params={"q": "Brand"}))
        assert search["total"] == 1
        assert search["items"][0]["title"] == f"{label} Brand"
        assert _ok(c.get("/api/v1/search", params={"q": other["label"]}))["total"] == 0
        assert (
            _ok(c.get("/api/v1/search", params={"q": "Brand", "tag_id": other["tag"]["id"]}))[
                "total"
            ]
            == 0
        )
        assert (
            _ok(c.get("/api/v1/brands", params={"tag_id": other["tag"]["id"]}))["total"] == 0
        )

        dash = _ok(c.get("/api/v1/dashboard"))
        assert dash["counts"] == {
            "brands": 1,
            "purchases": 1,
            "wishlist": 1,
            "active_subscriptions": 1,
            "assets": 1,
            "documents": 1,
            "insurance_policies": 1,
            "vault_items": 1,
            "open_todos": 1,
            "unread_notifications": 1,
        }
        assert other["label"] not in str(dash)

        export = c.post("/api/v1/export", json={"include_vault_metadata": True})
        assert export.status_code == 200, export.text
        raw = export.text
        body = export.json()
        assert body["schema_version"] == "1.0"
        assert body["user"]["email"] == f"{label}@example.invalid"
        assert len(body["data"]["brands"]) == 1
        assert body["data"]["brands"][0]["name"] == f"{label} Brand"
        assert len(body["data"]["purchases"]) == 1
        assert len(body["data"]["subscriptions"]) == 1
        assert len(body["data"]["renewals"]) == 1
        assert len(body["data"]["assets"]) == 1
        assert len(body["data"]["documents"]) == 1
        assert len(body["data"]["insurance_policies"]) == 1
        assert len(body["data"]["todos"]) == 1
        assert len(body["data"]["tags"]) == 1
        assert len(body["data"]["favorites"]) == 1
        assert len(body["data"]["notifications"]) == 1
        assert body["data"]["settings"]["notification_email"] == f"{label}@example.invalid"
        assert len(body["vault"]["metadata"]) == 1
        assert other["label"] not in raw
        for forbidden in ("password_hash", "totp_ciphertext", "totp_nonce", "csrf_hash", "audit", "registration_attempts"):
            assert forbidden not in raw


def test_cross_user_access_and_references_are_404_without_side_effects(client):
    a = _create_domain_data(client, "alpha")
    b = _create_domain_data(client, "bravo")
    _add_internal_rows(a)
    bc = b["client"]

    # Direct resource access and mutations by B against A's resources all return 404.
    for method, path, body in [
        ("GET", f"/api/v1/brands/{a['brand']['id']}", None),
        ("PATCH", f"/api/v1/brands/{a['brand']['id']}", {"name": "hijacked"}),
        ("DELETE", f"/api/v1/brands/{a['brand']['id']}", None),
        ("PATCH", f"/api/v1/brands/{a['brand']['id']}/stores/{a['store']['id']}", {"label": "hijacked"}),
        ("DELETE", f"/api/v1/brands/{a['brand']['id']}/stores/{a['store']['id']}", None),
        ("PUT", f"/api/v1/brands/{a['brand']['id']}/sizes/top", {"size_label": "XL"}),
        ("DELETE", f"/api/v1/brands/{a['brand']['id']}/sizes/top", None),
        ("GET", f"/api/v1/purchases/{a['purchase']['id']}", None),
        ("PATCH", f"/api/v1/purchases/{a['purchase']['id']}", {"item_name": "hijacked"}),
        ("DELETE", f"/api/v1/purchases/{a['purchase']['id']}", None),
        ("GET", f"/api/v1/wishlist/{a['wishlist']['id']}", None),
        ("PATCH", f"/api/v1/wishlist/{a['wishlist']['id']}", {"name": "hijacked"}),
        ("DELETE", f"/api/v1/wishlist/{a['wishlist']['id']}", None),
        ("POST", f"/api/v1/wishlist/{a['wishlist']['id']}/convert", {"purchased_at": str(date.today())}),
        ("GET", f"/api/v1/subscriptions/{a['subscription']['id']}", None),
        ("PATCH", f"/api/v1/subscriptions/{a['subscription']['id']}", {"plan": "hijacked"}),
        ("DELETE", f"/api/v1/subscriptions/{a['subscription']['id']}", None),
        (
            "POST",
            f"/api/v1/subscriptions/{a['subscription']['id']}/renew",
            {"expected_next_renewal_date": a["subscription"]["next_renewal_date"]},
        ),
        ("GET", f"/api/v1/subscriptions/{a['subscription']['id']}/renewals", None),
        ("GET", f"/api/v1/assets/{a['asset']['id']}", None),
        ("PATCH", f"/api/v1/assets/{a['asset']['id']}", {"name": "hijacked"}),
        ("DELETE", f"/api/v1/assets/{a['asset']['id']}", None),
        ("GET", f"/api/v1/documents/{a['document']['id']}", None),
        ("PATCH", f"/api/v1/documents/{a['document']['id']}", {"name": "hijacked"}),
        ("DELETE", f"/api/v1/documents/{a['document']['id']}", None),
        ("GET", f"/api/v1/insurance-policies/{a['insurance']['id']}", None),
        ("PATCH", f"/api/v1/insurance-policies/{a['insurance']['id']}", {"name": "hijacked"}),
        ("DELETE", f"/api/v1/insurance-policies/{a['insurance']['id']}", None),
        ("GET", f"/api/v1/todos/{a['todo']['id']}", None),
        ("PATCH", f"/api/v1/todos/{a['todo']['id']}", {"title": "hijacked"}),
        ("DELETE", f"/api/v1/todos/{a['todo']['id']}", None),
        ("GET", f"/api/v1/vault/items/{a['vault']['id']}", None),
        ("PATCH", f"/api/v1/vault/items/{a['vault']['id']}", {"name": "hijacked"}),
        ("DELETE", f"/api/v1/vault/items/{a['vault']['id']}", None),
        ("POST", f"/api/v1/vault/items/{a['vault']['id']}/reveal", None),
        ("PATCH", f"/api/v1/tags/{a['tag']['id']}", {"name": "hijacked"}),
        ("DELETE", f"/api/v1/tags/{a['tag']['id']}", None),
        ("POST", f"/api/v1/notifications/{a['notification']['id']}/read", None),
        ("POST", f"/api/v1/reminders/{a['job']['id']}/retry", None),
    ]:
        resp = bc.request(method, path, json=body)
        _assert_404(resp)

    # Cross-user references on create/update/tag/favorite actions.
    _assert_404(
        bc.post(
            "/api/v1/purchases",
            json={
                "brand_id": a["brand"]["id"],
                "item_name": "cross purchase",
                "category": "top",
                "size_label": "M",
                "purchased_at": str(date.today()),
            },
        )
    )
    _assert_404(
        bc.post(
            "/api/v1/wishlist",
            json={
                "brand_id": a["brand"]["id"],
                "name": "cross wishlist",
                "category": "top",
            },
        )
    )
    _assert_404(
        bc.patch(
            f"/api/v1/purchases/{b['purchase']['id']}",
            json={"brand_id": a["brand"]["id"]},
        )
    )
    _assert_404(
        bc.patch(
            f"/api/v1/wishlist/{b['wishlist']['id']}",
            json={"brand_id": a["brand"]["id"]},
        )
    )
    _assert_404(
        bc.post(
            f"/api/v1/wishlist/{b['wishlist']['id']}/convert",
            json={"brand_id": a["brand"]["id"], "purchased_at": str(date.today())},
        )
    )
    _assert_404(
        bc.post(
            "/api/v1/vault/items",
            json={
                "name": "cross tag vault",
                "item_type": "password",
                "secret": "x",
                "tag_ids": [a["tag"]["id"]],
            },
        )
    )
    _assert_404(
        bc.patch(
            f"/api/v1/vault/items/{b['vault']['id']}",
            json={"tag_ids": [a["tag"]["id"]]},
        )
    )
    _assert_404(
        bc.put(
            "/api/v1/tags/links",
            json={"entity_type": "brand", "entity_id": a["brand"]["id"], "tag_ids": [b["tag"]["id"]]},
        )
    )
    _assert_404(
        bc.put(
            "/api/v1/tags/links",
            json={"entity_type": "brand", "entity_id": b["brand"]["id"], "tag_ids": [a["tag"]["id"]]},
        )
    )
    _assert_404(bc.put(f"/api/v1/favorites/brand/{a['brand']['id']}"))

    # B removing A's favorite is an idempotent no-op for B and must not touch A's favorite.
    assert bc.delete(f"/api/v1/favorites/brand/{a['brand']['id']}").status_code == 204
    assert _ok(a["client"].get("/api/v1/favorites"))["total"] == 1
    assert _ok(bc.get("/api/v1/favorites"))["total"] == 1
    assert _ok(bc.get("/api/v1/wishlist"))["items"][0]["status"] == "wanted"
    assert _ok(bc.get("/api/v1/purchases"))["total"] == 1
    assert _ok(bc.get("/api/v1/vault/items"))["total"] == 1
    assert [t["name"] for t in _ok(bc.get("/api/v1/brands"))["items"][0]["tags"]] == ["bravo Tag"]

    # A's data is unchanged and still usable/decryptable by A.
    a_brand = _ok(a["client"].get(f"/api/v1/brands/{a['brand']['id']}"))
    assert a_brand["name"] == "alpha Brand"
    assert [t["name"] for t in a_brand["tags"]] == ["alpha Tag"]
    assert len(a_brand["stores"]) == 1 and a_brand["size_profiles"][0]["size_label"] == "M"
    a_purchase = _ok(a["client"].get(f"/api/v1/purchases/{a['purchase']['id']}"))
    assert a_purchase["item_name"] == "alpha Shirt"
    a_tags = _ok(a["client"].get("/api/v1/tags"))
    assert a_tags["items"][0]["name"] == "alpha Tag"
    a_vault = _ok(a["client"].get("/api/v1/vault/items"))
    assert a_vault["total"] == 1
    _ok(a["client"].post("/api/v1/auth/step-up", json={"password": DEFAULT_USER_PASSWORD}))
    reveal = _ok(a["client"].post(f"/api/v1/vault/items/{a['vault']['id']}/reveal"))
    assert reveal["secret"] == "alpha-secret-value"


def test_per_user_unique_names_and_tag_delete_scope(client):
    a = _create_domain_data(client, "alpha")
    b = _create_domain_data(client, "bravo")
    ac, bc = a["client"], b["client"]

    a_brand = _ok(ac.post("/api/v1/brands", json={"name": "Same Brand"}), 201)
    b_brand = _ok(bc.post("/api/v1/brands", json={"name": "Same Brand"}), 201)
    a_tag = _ok(ac.post("/api/v1/tags", json={"name": "Same Tag", "color": "#409EFF"}), 201)
    b_tag = _ok(bc.post("/api/v1/tags", json={"name": "Same Tag", "color": "#409EFF"}), 201)

    r = ac.post("/api/v1/brands", json={"name": "same brand"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CONFLICT"
    r = bc.post("/api/v1/tags", json={"name": "same tag"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CONFLICT"

    _ok(
        ac.put(
            "/api/v1/tags/links",
            json={"entity_type": "brand", "entity_id": a_brand["id"], "tag_ids": [a_tag["id"]]},
        )
    )
    _ok(
        bc.put(
            "/api/v1/tags/links",
            json={"entity_type": "brand", "entity_id": b_brand["id"], "tag_ids": [b_tag["id"]]},
        )
    )
    assert ac.delete(f"/api/v1/tags/{a_tag['id']}").status_code == 204
    assert _ok(bc.get("/api/v1/tags"))["items"][0]["name"] in {"bravo Tag", "Same Tag"}
    b_tag_ids = {t["id"] for t in _ok(bc.get("/api/v1/tags"))["items"]}
    assert b_tag["id"] in b_tag_ids
    b_brand_after = _ok(bc.get(f"/api/v1/brands/{b_brand['id']}"))
    assert [t["id"] for t in b_brand_after["tags"]] == [b_tag["id"]]
    a_brand_after = _ok(ac.get(f"/api/v1/brands/{a_brand['id']}"))
    assert a_brand_after["tags"] == []


def test_audit_records_are_attributed_and_not_exposed(client):
    from sqlalchemy import func, select

    from app.db import get_session_factory
    from app.models import AuditEvent, User

    a = _create_domain_data(client, "alpha")
    b = _create_domain_data(client, "bravo")
    # Failed login for a known user and an unknown email.
    new_client(client.app).post(
        "/api/v1/auth/login", json={"email": "alpha@example.invalid", "password": "wrong-password"}
    )
    new_client(client.app).post(
        "/api/v1/auth/login", json={"email": "unknown@example.invalid", "password": "wrong-password"}
    )
    assert a["client"].post("/api/v1/export", json={"include_vault_metadata": True}).status_code == 200
    assert b["client"].post("/api/v1/export", json={"include_vault_metadata": True}).status_code == 200

    with get_session_factory()() as db:
        a_uid = uuid.UUID(a["user_id"])
        b_uid = uuid.UUID(b["user_id"])
        for action in ("register", "login_success", "vault_create", "export"):
            assert db.scalar(
                select(func.count(AuditEvent.id)).where(
                    AuditEvent.action == action, AuditEvent.user_id == a_uid
                )
            ) >= 1
            assert db.scalar(
                select(func.count(AuditEvent.id)).where(
                    AuditEvent.action == action, AuditEvent.user_id == b_uid
                )
            ) >= 1
        known_fail = db.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "login_failed", AuditEvent.user_id == a_uid
            )
        ).all()
        assert len(known_fail) == 1
        unknown_fail = db.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "login_failed", AuditEvent.user_id.is_(None)
            )
        ).all()
        assert len(unknown_fail) == 1

    # There is no audit query API, and export never contains audit data.
    assert a["client"].get("/api/v1/audit-events").status_code == 404
    export = a["client"].post("/api/v1/export", json={"include_vault_metadata": False})
    assert export.status_code == 200
    assert "audit" not in export.text and "bravo" not in export.text


def test_admin_and_new_user_are_isolated(client, authed):
    admin = authed
    _ok(admin.post("/api/v1/brands", json={"name": "Admin Brand"}), 201)
    _ok(admin.post("/api/v1/todos", json={"title": "Admin Todo"}), 201)

    user = register_user(client.app, "newbie@example.invalid", DEFAULT_USER_PASSWORD)
    for path in (
        "/api/v1/brands",
        "/api/v1/purchases",
        "/api/v1/wishlist",
        "/api/v1/subscriptions",
        "/api/v1/assets",
        "/api/v1/documents",
        "/api/v1/insurance-policies",
        "/api/v1/todos",
        "/api/v1/vault/items",
        "/api/v1/favorites",
        "/api/v1/notifications",
        "/api/v1/reminders",
    ):
        payload = _ok(user.get(path))
        assert payload["total"] == 0, (path, payload)
    assert _ok(user.get("/api/v1/tags"))["items"] == []

    _ok(user.post("/api/v1/brands", json={"name": "Newbie Brand"}), 201)
    assert [b["name"] for b in _ok(admin.get("/api/v1/brands"))["items"]] == ["Admin Brand"]
    assert [b["name"] for b in _ok(user.get("/api/v1/brands"))["items"]] == ["Newbie Brand"]
    assert _ok(user.get("/api/v1/search", params={"q": "Admin Brand"}))["total"] == 0
    assert _ok(admin.get("/api/v1/search", params={"q": "Newbie Brand"}))["total"] == 0
    user_export = user.post("/api/v1/export", json={})
    assert user_export.status_code == 200
    assert "Admin Brand" not in user_export.text and "Admin Todo" not in user_export.text
    admin_export = admin.post("/api/v1/export", json={})
    assert admin_export.status_code == 200
    assert "Newbie Brand" not in admin_export.text
    dash = _ok(user.get("/api/v1/dashboard"))
    assert dash["counts"]["brands"] == 1 and dash["counts"]["open_todos"] == 0
    assert "Admin" not in str(dash)


def test_reminder_scheduler_is_scoped_per_user(client):
    from app.config import get_settings
    from app.db import get_session_factory
    from app.models import Notification, ReminderJob
    from app.services.reminder_service import deliver_pending, generate_jobs

    a = _create_domain_data(client, "alpha")
    b = _create_domain_data(client, "bravo")
    now = datetime.now(timezone.utc) + timedelta(days=60)
    settings = get_settings()
    with get_session_factory()() as db:
        created = generate_jobs(db, settings, now=now)
        assert created >= 2
        jobs = db.scalars(
            select(ReminderJob).where(
                ReminderJob.source_id.in_(
                    [uuid.UUID(a["subscription"]["id"]), uuid.UUID(b["subscription"]["id"])]
                )
            )
        ).all()
        assert len(jobs) == 2
        by_source = {str(j.source_id): j for j in jobs}
        ja = by_source[a["subscription"]["id"]]
        jb = by_source[b["subscription"]["id"]]
        assert ja.user_id == uuid.UUID(a["user_id"])
        assert jb.user_id == uuid.UUID(b["user_id"])
        assert ja.channel == "in_app" and jb.channel == "in_app"
        # Same dedupe key across different users is valid and stays user-scoped.
        assert ja.dedupe_key != jb.dedupe_key

        again = generate_jobs(db, settings, now=now)
        assert again == 0
        assert (
            db.scalar(
                select(func.count(ReminderJob.id)).where(
                    ReminderJob.source_id.in_(
                        [uuid.UUID(a["subscription"]["id"]), uuid.UUID(b["subscription"]["id"])]
                    )
                )
            )
            == 2
        )

    delivered = deliver_pending(get_session_factory(), settings, now=now)
    assert delivered >= 2
    with get_session_factory()() as db:
        job_rows = db.scalars(
            select(ReminderJob).where(
                ReminderJob.source_id.in_(
                    [uuid.UUID(a["subscription"]["id"]), uuid.UUID(b["subscription"]["id"])]
                )
            )
        ).all()
        for job in job_rows:
            note = db.scalars(
                select(Notification).where(Notification.reminder_job_id == job.id)
            ).first()
            assert note is not None
            assert note.user_id == job.user_id
        mapping = {str(j.source_id): j for j in job_rows}
        assert mapping[a["subscription"]["id"]].user_id == uuid.UUID(a["user_id"])
        assert mapping[b["subscription"]["id"]].user_id == uuid.UUID(b["user_id"])
