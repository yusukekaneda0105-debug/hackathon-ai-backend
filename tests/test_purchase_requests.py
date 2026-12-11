import asyncio
import os
import unittest
from datetime import UTC, datetime, timedelta
from typing import Annotated
from unittest.mock import patch
from uuid import uuid4

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, insert, select, update

from app.auth import FirebaseUser, bearer, require_user
from app.database import database_engine
from app.main import app
from app.models import ProductPurchaseRequest, Purchase, TradeNotification
from app.shipping import (
    Destination, MockShippingProvider, Parcel, ShippingUnavailable, get_shipping_provider,
)

DESTINATION = {"postal_code": "1000000", "address_line": "架空の配送先"}
PARCEL = {"weight_grams": 1000, "length_cm": 20, "width_cm": 10, "height_cm": 10}
SHIPPING_DETAILS = {"shipping_destination": DESTINATION}


def stub_user(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if credentials is None:
        raise HTTPException(401, "Firebase ID token required")
    uid = credentials.credentials
    if uid.startswith(("dev-", "unverified-")):
        return FirebaseUser(uid, "dev-one@example.invalid", None, uid.startswith("dev-"))
    if uid.startswith("dev2-"):
        return FirebaseUser(uid, "dev-two@example.invalid", None, True)
    return FirebaseUser(uid, None, None)


class ShippingProviderTest(unittest.TestCase):
    def test_deterministic_quote_and_arrangement(self):
        provider = MockShippingProvider()
        parcel = Parcel(**PARCEL)
        destination = Destination(**DESTINATION)
        with patch.dict(os.environ, {"MOCK_SHIPPING_RATES_JSON": '{"confirmation_adjustment_yen":75}'}):
            quote = provider.quote(destination, parcel)
            self.assertEqual(quote.estimated_yen, 460)
            self.assertEqual(quote, provider.quote(destination, parcel))
            remote = provider.quote(Destination(postal_code="9000000", address_line="架空"), parcel)
            self.assertEqual(remote.estimated_yen, 610)
        with patch.dict(os.environ, {"MOCK_SHIPPING_RATES_JSON": '{"base_yen":900}'}):
            shipment = provider.arrange(10, destination, parcel, quote)
            self.assertEqual(shipment, provider.arrange(10, destination, parcel, quote))
            self.assertEqual(shipment.confirmed_yen, 535)
            self.assertTrue(shipment.tracking_number.startswith("MOCK-"))


class PurchaseRequestTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        suffix = uuid4().hex
        self.seller = "seller-" + suffix
        self.buyer = "buyer-" + suffix
        self.other = "other-" + suffix
        developers = patch.dict(os.environ, {"DEVELOPER_EMAILS": "dev-one@example.invalid,dev-two@example.invalid"})
        developers.start()
        self.addCleanup(developers.stop)
        app.dependency_overrides[require_user] = stub_user
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(database_engine().dispose)
        self.addAsyncCleanup(self.client.aclose)
        self.addCleanup(app.dependency_overrides.clear)
        for uid in (self.seller, self.buyer, self.other):
            await self.call("PUT", "/me/university", 200, uid, json={"university_id": 1})

    async def call(self, method, path, status, user=None, **kwargs):
        headers = {"Authorization": "Bearer " + user} if user else {}
        response = await self.client.request(method, "/api/v1" + path, headers=headers, **kwargs)
        self.assertEqual(response.status_code, status, response.text)
        return response.json() if response.content else None

    async def product(self, *methods, price=2000, user=None):
        payload = {"title": "架空の商品", "description": "動作確認", "category": "books",
                   "price_yen": price, "condition": "good"}
        if methods:
            payload["delivery_methods"] = list(methods)
        return await self.call("POST", "/products", 201, user or self.seller, json=payload)

    async def create(self, product, methods, user=None, **details):
        return await self.call("POST", f"/products/{product['id']}/purchase-requests", 201,
                               user or self.buyer, json={"requested_methods": methods, **details})

    async def approve(self, route, method):
        return await self.call("PATCH", route, 200, self.seller, json={
            "action": "approve", "selected_method": method,
        })

    async def test_shipping_quote_settlement_visibility_and_progress(self):
        product = await self.product("shipping", price=2001)
        with patch.dict(os.environ, {"MOCK_SHIPPING_RATES_JSON": '{"confirmation_adjustment_yen":75}'}):
            trade = await self.create(product, ["shipping"], **SHIPPING_DETAILS)
        self.assertNotIn("quoted_shipping_yen", trade)
        self.assertEqual(trade["estimates"], [{"method": "shipping", "buyer_delivery_fee_yen": 200,
                                               "buyer_total_yen": 2201}])
        route = f"/purchase-requests/{trade['id']}"
        approved = await self.approve(route, "shipping")
        self.assertEqual(approved["fulfillment_status"], "awaiting_payment")
        self.assertEqual(approved["quoted_shipping_yen"], 460)
        self.assertNotIn("buyer_total_yen", approved["estimates"][0])
        await self.call("GET", route, 404, self.other)
        await self.call("PATCH", route + "/pay", 403, self.seller)
        label = {"status": "mock_label_created"}
        await self.call("PATCH", route + "/shipping", 409, self.seller, json=label)
        payer = {"Authorization": "Bearer " + self.buyer}
        payments = await asyncio.gather(*[
            self.client.patch("/api/v1" + route + "/pay", headers=payer) for _ in range(2)
        ])
        self.assertEqual(sorted(response.status_code for response in payments), [200, 409])
        paid = next(response.json() for response in payments if response.status_code == 200)
        self.assertTrue(paid["reserved"])
        self.assertIsNone(paid["purchase_id"])
        await self.call("PATCH", route, 409, self.buyer, json={"action": "cancel"})
        await self.call("POST", f"/products/{product['id']}/purchase-requests", 409, self.other,
                        json={"requested_methods": ["shipping"], **SHIPPING_DETAILS})
        self.assertEqual(await self.call("GET", "/me/purchases", 200, self.buyer), [])

        class FailingProvider(MockShippingProvider):
            def arrange(self, *args):
                raise ShippingUnavailable

        app.dependency_overrides[get_shipping_provider] = FailingProvider
        await self.call("PATCH", route + "/shipping", 503, self.seller, json=label)
        app.dependency_overrides.pop(get_shipping_provider)
        self.assertIsNone((await self.call("GET", route, 200, self.seller))["shipping_status"])
        arranged = await self.call("PATCH", route + "/shipping", 200, self.seller, json=label)
        self.assertEqual(arranged["confirmed_shipping_yen"], 535)
        self.assertEqual(arranged["settlement"]["seller_proceeds_yen"], 1266)
        await self.call("PATCH", route + "/shipping", 409, self.seller, json={"status": "mock_delivered"})
        await self.call("PATCH", route + "/shipping", 403, self.buyer, json={"status": "mock_in_transit"})
        await self.call("PATCH", route + "/shipping", 200, self.seller, json={"status": "mock_in_transit"})
        await self.call("PATCH", route + "/complete", 409, self.buyer)
        delivered = await self.call("PATCH", route + "/shipping", 200, self.seller, json={"status": "mock_delivered"})
        self.assertEqual(delivered["fulfillment_status"], "awaiting_shipping_receipt")
        self.assertIsNone(delivered["completed_at"])
        await self.call("PATCH", route + "/complete", 403, self.seller)
        receipts = await asyncio.gather(*[
            self.client.patch("/api/v1" + route + "/complete", headers=payer) for _ in range(2)
        ])
        self.assertEqual(sorted(response.status_code for response in receipts), [200, 409])
        done = next(response.json() for response in receipts if response.status_code == 200)
        self.assertEqual(done["fulfillment_status"], "completed")
        self.assertFalse(done["reserved"])
        self.assertNotIn("confirmed_shipping_yen", done)
        self.assertNotIn("seller_proceeds_yen", done["settlement"])
        for uid, role in ((self.buyer, "buyer"), (self.seller, "seller")):
            history = await self.call("GET", f"/me/purchase-requests?role={role}&completed_only=true", 200, uid)
            self.assertEqual(history, [await self.call("GET", route, 200, uid)])
            self.assertEqual(history[0]["viewer_role"], role)
        sale = (await self.call("GET", "/me/purchases", 200, self.buyer))[0]
        self.assertEqual((sale["id"], sale["price_yen"]), (done["purchase_id"], 2001))
        self.assertEqual((await self.call("GET", f"/products/{product['id']}", 200, self.buyer))["status"], "sold")
        async with database_engine().connect() as conn:
            self.assertEqual(await conn.scalar(select(func.count()).select_from(Purchase)
                                               .where(Purchase.product_id == product["id"])), 1)
        notices = await self.call("GET", "/me/notifications", 200, self.seller)
        self.assertEqual([n["event"] for n in notices], ["completed", "paid", "requested"])

    async def test_box_and_invalid_requests(self):
        product = await self.product("campus_box", "shipping")
        base = f"/products/{product['id']}/purchase-requests"
        body = {"requested_methods": ["campus_box"]}
        await self.call("POST", base, 401, json=body)
        await self.call("POST", base, 403, self.seller, json=body)
        for invalid in (
            {"requested_methods": ["campus_meetup"]},
            {"requested_methods": ["campus_box", "campus_box"]},
            {"requested_methods": ["shipping"]},
            {"requested_methods": ["shipping"], **SHIPPING_DETAILS, "shipping_parcel": PARCEL},
            {**body, **SHIPPING_DETAILS},
        ):
            await self.call("POST", base, 422, self.buyer, json=invalid)
        trade = await self.create(product, ["campus_box"])
        route = f"/purchase-requests/{trade['id']}"
        await self.approve(route, "campus_box")
        await self.call("PATCH", route, 200, self.buyer, json={"action": "cancel"})
        trade = await self.create(product, ["campus_box"])
        await self.call("PATCH", f"/purchase-requests/{trade['id']}", 200, self.seller, json={"action": "reject"})
        trade = await self.create(product, ["campus_box", "shipping"], **SHIPPING_DETAILS)
        route = f"/purchase-requests/{trade['id']}"
        approved = await self.approve(route, "campus_box")
        self.assertIsNone(approved["shipping_destination"])
        await self.call("PATCH", route + "/box-deposit", 409, self.seller)
        paid = await self.call("PATCH", route + "/pay", 200, self.buyer)
        self.assertEqual(paid["fulfillment_status"], "awaiting_box_deposit")
        self.assertEqual(paid["settlement"]["buyer_total_yen"], 2100)
        await self.call("PATCH", route + "/complete", 409, self.buyer)
        await self.call("PATCH", route + "/box-deposit", 403, self.buyer)
        deposit = await self.call("PATCH", route + "/box-deposit", 200, self.seller)
        self.assertEqual(deposit["fulfillment_status"], "awaiting_campus_box")
        self.assertEqual(deposit["settlement"]["seller_proceeds_yen"], 1700)
        await self.call("PATCH", route + "/box-deposit", 409, self.seller)
        await self.call("PATCH", route + "/complete", 200, self.buyer)

    async def test_concurrent_requests_and_approvals(self):
        product = await self.product()
        url = f"/api/v1/products/{product['id']}/purchase-requests"
        created = await asyncio.gather(*[
            self.client.post(url, headers={"Authorization": "Bearer " + user},
                             json={"requested_methods": ["campus_meetup"]})
            for user in (self.buyer, self.other)
        ])
        self.assertEqual(sorted(response.status_code for response in created), [201, 409])
        trade = next(response.json() for response in created if response.status_code == 201)
        updated = await asyncio.gather(*[
            self.client.patch(f"/api/v1/purchase-requests/{trade['id']}",
                              headers={"Authorization": "Bearer " + self.seller},
                              json={"action": "approve", "selected_method": "campus_meetup"})
            for _ in range(2)
        ])
        self.assertEqual(sorted(response.status_code for response in updated), [200, 409])

    async def test_skill_active_filter_keeps_existing_transitions(self):
        skill = await self.call("POST", "/skills", 201, self.seller,
                                json={"title": "架空のスキル", "description": "動作確認",
                                      "category": "study", "delivery_mode": "online", "price_type": "quote"})
        item = await self.call("POST", f"/skills/{skill['id']}/requests", 201, self.buyer,
                               json={"message": "架空の依頼"})
        for role, user in (("seller", self.seller), ("buyer", self.buyer)):
            active = await self.call("GET", f"/me/skill-requests?role={role}&active_only=true", 200, user)
            self.assertEqual([entry["id"] for entry in active], [item["id"]])
        for status in ("accepted", "completed"):
            await self.call("PATCH", f"/skill-requests/{item['id']}", 200, self.seller, json={"status": status})
        self.assertEqual(await self.call("GET", "/me/skill-requests?role=buyer&active_only=true", 200, self.buyer), [])
        self.assertEqual(len(await self.call("GET", "/me/skill-requests?role=buyer", 200, self.buyer)), 1)
        completed = await self.call("GET", "/me/skill-requests?role=buyer&completed_only=true", 200, self.buyer)
        self.assertEqual(completed[0], await self.call("GET", f"/skill-requests/{item['id']}", 200, self.seller))
        await self.call("GET", f"/skill-requests/{item['id']}", 404, self.other)
        for expected, user in ((["requested"], self.seller), (["completed", "accepted"], self.buyer)):
            notices = await self.call("GET", "/me/notifications", 200, user)
            self.assertEqual([n["event"] for n in notices], expected)
            self.assertTrue(all(n["kind"] == "skill" and n["request_id"] == item["id"] for n in notices))
            self.assertTrue(all(n["listing_title"] == skill["title"] for n in notices))

        bulk_path = f"/me/notifications/trades/skill/{item['id']}/read"
        self.assertEqual(await self.call("PATCH", bulk_path, 200, self.buyer), {"marked_read_count": 2})
        self.assertEqual(await self.call("GET", "/me/notifications/unread-count", 200, self.seller),
                         {"unread_count": 1})

        for actor, action, recipient, event in (
            (self.buyer, "cancelled", self.seller, "cancelled"),
            (self.seller, "declined", self.buyer, "rejected"),
        ):
            extra = await self.call("POST", f"/skills/{skill['id']}/requests", 201, self.buyer,
                                    json={"message": "確認用"})
            await self.call("PATCH", f"/skill-requests/{extra['id']}", 200, actor, json={"status": action})
            notice = (await self.call("GET", "/me/notifications?limit=1", 200, recipient))[0]
            self.assertEqual((notice["request_id"], notice["event"]), (extra["id"], event))

    async def test_notification_unread_count_and_idempotent_read(self):
        product = await self.product()
        await self.create(product, ["campus_meetup"])
        route = "/me/notifications"
        self.assertEqual(await self.call("GET", route + "/unread-count", 200, self.buyer), {"unread_count": 0})
        self.assertEqual(await self.call("GET", route + "/unread-count", 200, self.seller), {"unread_count": 1})
        notice = (await self.call("GET", route + "?unread_only=true", 200, self.seller))[0]
        self.assertIsNone(notice["read_at"])
        self.assertEqual(await self.call("GET", route + "?offset=1", 200, self.seller), [])
        read_route = f"{route}/{notice['id']}/read"
        await self.call("PATCH", read_route, 404, self.buyer)
        await self.call("GET", route, 401)
        read = await self.call("PATCH", read_route, 200, self.seller)
        self.assertIsNotNone(read["read_at"])
        self.assertEqual(read["listing_title"], product["title"])
        self.assertEqual(await self.call("PATCH", read_route, 200, self.seller), read)
        self.assertEqual(await self.call("GET", route + "?unread_only=true", 200, self.seller), [])
        self.assertEqual(await self.call("GET", route + "/unread-count", 200, self.seller), {"unread_count": 0})
        self.assertEqual(await self.call("GET", route, 200, self.seller), [read])

    async def test_bulk_read_is_scoped_and_can_reach_older_notifications(self):
        product = await self.product("campus_box")
        trade = await self.create(product, ["campus_box"])
        detail = f"/purchase-requests/{trade['id']}"
        await self.call("PATCH", detail, 200, self.seller, json={
            "action": "approve", "selected_method": "campus_box",
        })
        await self.call("PATCH", detail + "/pay", 200, self.buyer)
        await self.call("PATCH", detail + "/box-deposit", 200, self.seller)
        await self.call("PATCH", detail + "/complete", 200, self.buyer)

        # These newer notifications fill the first page without changing the target trade.
        fixture_start = 1_000_000 + trade["id"] * 128
        async with database_engine().begin() as conn:
            await conn.execute(insert(TradeNotification), [
                {"recipient_uid": self.seller, "kind": "skill", "request_id": fixture_start + i,
                 "event": "requested"} for i in range(101)
            ])
        route = "/me/notifications"
        first_page = await self.call("GET", route + "?unread_only=true&limit=100", 200, self.seller)
        self.assertEqual(len(first_page), 100)
        self.assertTrue(all(item["kind"] == "skill" for item in first_page))
        await self.call("GET", detail, 200, self.seller)
        self.assertEqual(await self.call("GET", route + "/unread-count", 200, self.seller), {"unread_count": 104})

        bulk_path = f"{route}/trades/product/{trade['id']}/read"
        self.assertEqual(await self.call("PATCH", bulk_path, 200, self.other), {"marked_read_count": 0})
        self.assertEqual(await self.call("PATCH", bulk_path, 200, self.seller), {"marked_read_count": 3})
        self.assertEqual(await self.call("PATCH", bulk_path, 200, self.seller), {"marked_read_count": 0})
        self.assertEqual(await self.call("GET", route + "/unread-count", 200, self.seller), {"unread_count": 101})
        self.assertEqual(await self.call("GET", route + "/unread-count", 200, self.buyer), {"unread_count": 2})
        self.assertEqual(await self.call("PATCH", bulk_path, 200, self.buyer), {"marked_read_count": 2})
        await self.call("PATCH", f"{route}/trades/invalid/{trade['id']}/read", 422, self.seller)

    async def test_favorites_are_private_and_exclude_own_or_withdrawn_listings(self):
        product = await self.product()
        skill = await self.call("POST", "/skills", 201, self.seller, json={
            "title": "架空のスキル", "description": "動作確認", "category": "study",
            "delivery_mode": "online", "price_type": "quote",
        })
        for kind, item, listing in (
            ("products", product, "/me/favorites"),
            ("skills", skill, "/me/favorites/skills"),
        ):
            item_path = f"/{kind}/{item['id']}"
            favorite = item_path + "/favorite"
            await self.call("PUT", favorite, 403, self.seller)
            for _ in range(2):
                await self.call("PUT", favorite, 204, self.buyer)
            found = await self.call("GET", listing, 200, self.buyer)
            self.assertEqual([x["id"] for x in found], [item["id"]])
            self.assertEqual(await self.call("GET", listing, 200, self.other), [])
            for _ in range(2):
                await self.call("DELETE", favorite, 204, self.buyer)
            self.assertEqual(await self.call("GET", listing, 200, self.buyer), [])
            await self.call("PUT", favorite, 204, self.buyer)
            await self.call("POST", item_path + "/withdraw", 204, self.seller)
            self.assertEqual(await self.call("GET", listing, 200, self.buyer), [])
            await self.call("PUT", favorite, 404, self.buyer)

    async def test_university_scope_and_allowlisted_developers(self):
        foreign = "foreign-" + uuid4().hex
        dev = "dev-" + uuid4().hex
        dev2 = "dev2-" + uuid4().hex
        unverified = "unverified-" + uuid4().hex
        self.assertEqual([u["id"] for u in await self.call("GET", "/universities", 200)], [1, 2])
        await self.call("GET", "/products", 401)
        self.assertTrue((await self.call("GET", "/me/university", 200, foreign))["selection_required"])
        await self.call("GET", "/products", 403, foreign)
        self.assertTrue((await self.call("GET", "/me/university", 200, unverified))["is_developer"])
        await self.call("GET", "/skills", 200, unverified)
        await self.call("PUT", "/me/university", 404, foreign, json={"university_id": 999})
        for _ in range(2):
            await self.call("PUT", "/me/university", 200, foreign, json={"university_id": 2})
        await self.call("PUT", "/me/university", 409, foreign, json={"university_id": 1})
        local = await self.product()
        remote = await self.product(user=foreign)
        common = await self.product(user=dev)
        self.assertEqual((local["university_id"], remote["university_id"]), (1, 2))
        self.assertTrue(common["is_global"])
        for viewer, visible, hidden in ((self.buyer, local, remote), (foreign, remote, local)):
            ids = {item["id"] for item in await self.call("GET", "/products?limit=100", 200, viewer)}
            self.assertIn(visible["id"], ids)
            self.assertIn(common["id"], ids)
            self.assertNotIn(hidden["id"], ids)
            url = f"/products/{hidden['id']}"
            await self.call("GET", url, 404, viewer)
            await self.call("POST", url + "/purchase-requests", 404, viewer,
                            json={"requested_methods": ["campus_meetup"]})
            await self.call("GET", f"/ml/similar-products?product_id={hidden['id']}", 404, viewer)
        skill = await self.call("POST", "/skills", 201, foreign, json={
            "title": "架空大学のスキル", "description": "デモ", "category": "study",
            "delivery_mode": "online", "price_type": "quote",
        })
        self.assertNotIn(skill["id"], {item["id"] for item in await self.call("GET", "/skills", 200, self.buyer)})
        self.assertIn(skill["id"], {item["id"] for item in await self.call("GET", "/skills", 200, foreign)})
        await self.call("GET", f"/skills/{skill['id']}", 404, self.buyer)
        await self.call("POST", f"/skills/{skill['id']}/requests", 404, self.buyer, json={"message": "デモ"})
        for uid in (dev, dev2):
            self.assertTrue((await self.call("GET", "/me/university", 200, uid))["is_developer"])
            for item in (local, remote, common):
                await self.call("GET", f"/products/{item['id']}", 200, uid)
        remote_trade = await self.create(remote, ["campus_meetup"], user=dev)
        self.assertEqual(remote_trade["listing_university_id"], 2)
        unassigned = await self.create(common, ["campus_meetup"], user=dev2)
        self.assertIsNone(unassigned["listing_university_id"])
        await self.call("PATCH", f"/purchase-requests/{unassigned['id']}", 409, dev,
                        json={"action": "approve", "selected_method": "campus_meetup"})
        await self.call("PUT", "/me/university", 200, dev, json={"university_id": 2})
        await self.call("PUT", "/me/university", 200, dev2, json={"university_id": 1})
        second = await self.product(user=dev)
        dev_trade = await self.create(second, ["campus_meetup"], user=dev2)
        dev_route = f"/purchase-requests/{dev_trade['id']}"
        await self.call("PATCH", dev_route, 200, dev, json={"action": "approve", "selected_method": "campus_meetup"})
        slots = await self.call("GET", "/meetup-slots", 200, dev)
        dev_point = {"point_id": 6, "slot_id": slots[1]["id"]}
        await self.call("PUT", dev_route + "/meetup", 200, dev, json=dev_point)
        matched = await self.call("PUT", dev_route + "/meetup", 200, dev2, json=dev_point)
        self.assertEqual(matched["meetup"]["status"], "agreed")
        second = await self.product(user=dev)
        cross = await self.create(second, ["campus_meetup"])
        route = f"/purchase-requests/{cross['id']}"
        approved = await self.call("PATCH", route, 200, dev,
                                   json={"action": "approve", "selected_method": "campus_meetup"})
        self.assertEqual(approved["listing_university_id"], 2)
        listed = await self.call("GET", "/me/purchase-requests?role=buyer", 200, self.buyer)
        self.assertEqual(listed[0]["listing_university_id"], 2)
        await self.call("GET", "/universities/2/meetup-points", 404, self.buyer)
        points_path = f"/universities/2/meetup-points?request_id={cross['id']}"
        for uid in (self.buyer, dev):
            detail = await self.call("GET", route, 200, uid)
            self.assertEqual(detail["listing_university_id"], 2)
            points = await self.call("GET", points_path, 200, uid)
            self.assertEqual([point["name"] for point in points], [f"地点{i}" for i in range(1, 6)])
            await self.call("GET", points_path.replace("universities/2", "universities/1"), 404, uid)
            await self.call("PUT", route + "/meetup", 404, uid, json={**dev_point, "point_id": 1})
        for uid in (foreign, dev2):
            await self.call("GET", points_path, 404, uid)
        await self.call("POST", f"/trades/product/{cross['id']}/messages", 201, self.buyer, json={"body": "相談"})

        # A matching choice saved before the listing-university rule cannot be used for payment.
        old_choice = {**dev_point, "point_id": 1}
        async with database_engine().begin() as conn:
            await conn.execute(update(ProductPurchaseRequest).where(ProductPurchaseRequest.id == cross["id"])
                               .values(buyer_meetup=old_choice, seller_meetup=old_choice))
        await self.call("PATCH", route + "/pay", 409, self.buyer)
        await self.call("PUT", route + "/meetup", 200, dev, json=dev_point)
        agreed = await self.call("PUT", route + "/meetup", 200, self.buyer, json=dev_point)
        self.assertEqual(agreed["meetup"]["status"], "agreed")
        await self.call("PATCH", route + "/pay", 200, self.buyer)

    async def test_meetup_matching_and_receipt(self):
        product = await self.product()
        trade = await self.create(product, ["campus_meetup"])
        route = f"/purchase-requests/{trade['id']}"
        await self.approve(route, "campus_meetup")
        now = datetime(2026, 12, 12, 0, 3, tzinfo=UTC)
        with patch("app.meetup.current_time", return_value=now), patch("app.purchase_requests.current_time", return_value=now):
            slots = await self.call("GET", "/meetup-slots", 200, self.buyer)
            self.assertTrue(slots[0]["starts_at_jst"].endswith("+09:00"))
            selection = {"point_id": 1, "slot_id": slots[0]["id"]}
            await self.call("PUT", route + "/meetup", 404, self.buyer, json={**selection, "point_id": 6})
            for invalid in ("2026-12-12T00:00:00Z", "2026-12-28T00:00:00Z", "2026-12-12T00:13:00Z"):
                await self.call("PUT", route + "/meetup", 422, self.buyer, json={**selection, "slot_id": invalid})
            for user, point, expected in (
                (self.buyer, 1, "one_selected"), (self.seller, 2, "mismatch"), (self.seller, 1, "agreed"),
                (self.buyer, 2, "mismatch"),
            ):
                choice = await self.call("PUT", route + "/meetup", 200, user, json={**selection, "point_id": point})
                self.assertEqual(choice["meetup"]["status"], expected)
            await self.call("PATCH", route + "/pay", 409, self.buyer)
            wrong_time = await self.call("PUT", route + "/meetup", 200, self.seller, json={
                "point_id": 2, "slot_id": slots[1]["id"],
            })
            self.assertEqual(wrong_time["meetup"]["status"], "mismatch")
            await self.call("PUT", route + "/meetup", 200, self.seller, json={**selection, "point_id": 2})
            with patch("app.meetup.current_time", return_value=now + timedelta(hours=1)):
                await self.call("PATCH", route + "/pay", 409, self.buyer)
            paid = await self.call("PATCH", route + "/pay", 200, self.buyer)
            self.assertEqual(paid["fulfillment_status"], "awaiting_campus_meetup")
            await self.call("PUT", route + "/meetup", 409, self.buyer, json=selection)
            await self.call("PATCH", route + "/complete", 409, self.buyer)
        with patch("app.purchase_requests.current_time", return_value=now + timedelta(hours=1)):
            done = await self.call("PATCH", route + "/complete", 200, self.buyer)
            self.assertEqual(done["fulfillment_status"], "completed")

    async def test_messages_goods_and_skills_are_private(self):
        product = await self.product()
        goods = await self.create(product, ["campus_meetup"])
        skill = await self.call("POST", "/skills", 201, self.seller, json={
            "title": "架空スキル", "description": "デモ", "category": "study",
            "delivery_mode": "online", "price_type": "quote",
        })
        booking = await self.call("POST", f"/skills/{skill['id']}/requests", 201, self.buyer, json={"message": "依頼"})
        for kind, trade in (("product", goods), ("skill", booking)):
            route = f"/trades/{kind}/{trade['id']}/messages"
            await self.call("GET", route, 404, self.other)
            await self.call("POST", route, 404, self.other, json={"body": "他者"})
            await self.call("POST", route, 422, self.buyer, json={"body": " "})
            await self.call("POST", route, 422, self.buyer, json={"body": "a" * 2001})
            first = await self.call("POST", route, 201, self.buyer, json={"body": " 一件目 "})
            second = await self.call("POST", route, 201, self.buyer, json={"body": "二件目"})
            self.assertTrue(first["is_mine"])
            earlier = (await self.call("GET", route + f"?before_id={second['id']}", 200, self.seller))[0]
            self.assertEqual(earlier["body"], "一件目")
            self.assertFalse(earlier["is_mine"])
            through = {"through_id": first["id"]}
            await self.call("PATCH", route + "/read", 404, self.other, json=through)
            for user, count in ((self.buyer, 0), (self.seller, 1), (self.seller, 0)):
                self.assertEqual(await self.call("PATCH", route + "/read", 200, user, json=through),
                                 {"marked_read_count": count})
            self.assertEqual(await self.call("GET", route + "/unread-count", 200, self.seller), {"unread_count": 1})
            notice = (await self.call("GET", "/me/notifications?limit=1", 200, self.seller))[0]
            self.assertEqual((notice["kind"], notice["event"]), (kind, "message"))
            self.assertNotIn("body", notice)
