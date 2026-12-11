import asyncio
import os
import unittest
from typing import Annotated
from unittest.mock import patch
from uuid import uuid4

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, insert, select

from app.auth import FirebaseUser, bearer, require_user
from app.database import database_engine
from app.main import app
from app.models import Product, ProductPurchaseRequest, Purchase, TradeNotification
from app.shipping import (
    Destination, MockShippingProvider, Parcel, ShippingUnavailable, get_shipping_provider,
)

DESTINATION = {"postal_code": "1000000", "address_line": "架空の配送先"}
PARCEL = {"weight_grams": 1000, "length_cm": 20, "width_cm": 10, "height_cm": 10}
SHIPPING_DETAILS = {"shipping_destination": DESTINATION}


def stub_user(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if credentials is None:
        raise HTTPException(401, "Firebase ID token required")
    return FirebaseUser(credentials.credentials, None, None)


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
        app.dependency_overrides[require_user] = stub_user
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(database_engine().dispose)
        self.addAsyncCleanup(self.client.aclose)
        self.addCleanup(app.dependency_overrides.clear)

    async def call(self, method, path, status, user=None, **kwargs):
        headers = {"Authorization": "Bearer " + user} if user else {}
        response = await self.client.request(method, "/api/v1" + path, headers=headers, **kwargs)
        self.assertEqual(response.status_code, status, response.text)
        return response.json() if response.content else None

    async def product(self, *methods, price=2000):
        payload = {"title": "架空の商品", "description": "動作確認", "category": "books",
                   "price_yen": price, "condition": "good"}
        if methods:
            payload["delivery_methods"] = list(methods)
        return await self.call("POST", "/products", 201, self.seller, json=payload)

    async def create(self, product, methods, user=None, **details):
        return await self.call("POST", f"/products/{product['id']}/purchase-requests", 201,
                               user or self.buyer, json={"requested_methods": methods, **details})

    async def test_shipping_quote_settlement_visibility_and_progress(self):
        product = await self.product("campus_meetup", "shipping", price=2001)
        public = await self.call("GET", f"/products/{product['id']}", 200)
        self.assertEqual(public["delivery_methods"], ["campus_meetup", "shipping"])
        with patch.dict(os.environ, {"MOCK_SHIPPING_RATES_JSON": '{"confirmation_adjustment_yen":75}'}):
            trade = await self.create(product, ["campus_meetup", "shipping"], **SHIPPING_DETAILS)
        self.assertEqual(trade["quoted_shipping_yen"], 460)
        self.assertIsNone(trade["confirmed_shipping_yen"])
        self.assertEqual(trade["settlement_status"], "estimated")
        self.assertEqual(trade["estimates"][1]["seller_proceeds_yen"], 1341)
        self.assertEqual(trade["estimates"][1]["buyer_total_yen"], 2201)
        route = f"/purchase-requests/{trade['id']}"
        for role, user in (("buyer", self.buyer), ("seller", self.seller)):
            items = await self.call("GET", f"/me/purchase-requests?role={role}&active_only=true&limit=1", 200, user)
            self.assertEqual(items[0]["shipping_destination"], DESTINATION)
            self.assertEqual(await self.call("GET", f"/me/purchase-requests?role={role}&offset=1", 200, user), [])
        self.assertEqual(await self.call("GET", "/me/purchase-requests?role=seller", 200, self.other), [])
        action = {"action": "approve", "selected_method": "shipping"}
        await self.call("PATCH", route, 404, self.other, json=action)
        await self.call("PATCH", route, 403, self.buyer, json=action)
        await self.call("PATCH", route, 422, self.seller, json={**action, "shipping_cost_yen": 1})
        settled = await self.call("PATCH", route, 200, self.seller, json=action)
        self.assertTrue(settled["simulation"])
        self.assertEqual(settled["status"], "purchased")
        self.assertEqual(settled["settlement_status"], "mock_settled")
        self.assertEqual(settled["quoted_shipping_yen"], 460)
        self.assertEqual(settled["confirmed_shipping_yen"], 535)
        self.assertEqual(settled["settlement"]["seller_proceeds_yen"], 1266)
        self.assertEqual(settled["shipping_status"], "mock_label_created")
        self.assertEqual(settled["fulfillment_status"], "awaiting_shipping")
        self.assertTrue(settled["mock_tracking_number"].startswith("MOCK-"))
        sale = (await self.call("GET", "/me/purchases", 200, self.buyer))[0]
        self.assertEqual((sale["id"], sale["price_yen"]), (settled["purchase_id"], 2001))
        self.assertEqual((await self.call("GET", f"/products/{product['id']}", 200))["status"], "sold")
        await self.call("PATCH", route, 409, self.seller, json=action)
        await self.call("PATCH", route + "/shipping", 409, self.seller, json={"status": "mock_delivered"})
        await self.call("PATCH", route + "/shipping", 403, self.buyer, json={"status": "mock_in_transit"})
        await self.call("PATCH", route + "/shipping", 200, self.seller, json={"status": "mock_in_transit"})
        before_delivery = await self.call("PATCH", route + "/complete", 409, self.buyer)
        self.assertEqual(before_delivery["detail"], "Mock shipment has not been delivered")
        delivered = await self.call("PATCH", route + "/shipping", 200, self.seller,
                                    json={"status": "mock_delivered"})
        self.assertEqual(delivered["fulfillment_status"], "awaiting_shipping_receipt")
        self.assertIsNone(delivered["completed_at"])
        self.assertEqual(await self.call("GET", route, 200, self.buyer), delivered)
        self.assertEqual(await self.call("GET", "/me/purchase-requests?role=buyer&active_only=true", 200, self.buyer),
                         [delivered])
        self.assertEqual(await self.call("GET", "/me/purchase-requests?role=buyer&completed_only=true", 200, self.buyer),
                         [])
        await self.call("PATCH", route + "/complete", 403, self.seller)
        await self.call("PATCH", route + "/complete", 404, self.other)
        done = await self.call("PATCH", route + "/complete", 200, self.buyer)
        await self.call("PATCH", route + "/complete", 409, self.buyer)
        self.assertEqual(done["fulfillment_status"], "completed")
        self.assertIsNotNone(done["completed_at"])
        history = await self.call("GET", "/me/purchase-requests?role=buyer&completed_only=true", 200, self.buyer)
        self.assertEqual(history[0]["confirmed_shipping_yen"], 535)
        self.assertEqual(await self.call("GET", route, 200, self.seller), done)
        self.assertEqual(await self.call("GET", route, 200, self.buyer), done)
        self.assertEqual(done["settlement"], settled["settlement"])
        await self.call("GET", route, 404, self.other)
        notices = await self.call("GET", "/me/notifications", 200, self.buyer)
        self.assertEqual([n["event"] for n in notices], ["mock_delivered", "mock_in_transit", "accepted"])
        self.assertTrue(all(n["listing_title"] == product["title"] for n in notices))
        seller_notices = await self.call("GET", "/me/notifications", 200, self.seller)
        self.assertEqual([n["event"] for n in seller_notices], ["completed", "requested"])
        self.assertEqual(await self.call("GET", "/me/purchase-requests?role=buyer&active_only=true", 200, self.buyer), [])

    async def test_invalid_requests_cancellation_rejection_and_box(self):
        product = await self.product("campus_box", "shipping")
        url = f"/products/{product['id']}"
        body = {"requested_methods": ["campus_box"]}
        # The real production guard also denies a request without a bearer token.
        app.dependency_overrides.clear()
        await self.call("POST", url + "/purchase-requests", 401, json=body)
        app.dependency_overrides[require_user] = stub_user
        await self.call("POST", url + "/purchase", 409, self.buyer, json={})
        await self.call("POST", url + "/purchase-requests", 403, self.seller, json=body)
        for invalid in (
            {"requested_methods": ["campus_meetup"]},
            {"requested_methods": ["campus_box", "campus_box"]},
            {"requested_methods": ["shipping"]},
            {"requested_methods": ["shipping"], **SHIPPING_DETAILS, "shipping_parcel": PARCEL},
            {**body, **SHIPPING_DETAILS},
        ):
            await self.call("POST", url + "/purchase-requests", 422, self.buyer, json=invalid)
        trade = await self.create(product, ["campus_box", "shipping"], **SHIPPING_DETAILS)
        route = f"/purchase-requests/{trade['id']}"
        await self.call("POST", url + "/purchase-requests", 409, self.other, json=body)
        await self.call("PATCH", url, 409, self.seller, json={"price_yen": 1})
        await self.call("POST", url + "/withdraw", 409, self.seller)
        await self.call("PATCH", route, 422, self.seller, json={"action": "approve", "selected_method": "campus_meetup"})
        await self.call("PATCH", route, 403, self.seller, json={"action": "cancel"})
        cancelled = await self.call("PATCH", route, 200, self.buyer, json={"action": "cancel"})
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertIsNone(cancelled["shipping_destination"])
        trade = await self.create(product, ["campus_box"])
        rejected = await self.call("PATCH", f"/purchase-requests/{trade['id']}", 200, self.seller, json={"action": "reject"})
        self.assertEqual(rejected["status"], "rejected")
        trade = await self.create(product, ["campus_box", "shipping"], **SHIPPING_DETAILS)
        settled = await self.call("PATCH", f"/purchase-requests/{trade['id']}", 200, self.seller,
                                  json={"action": "approve", "selected_method": "campus_box"})
        self.assertIsNone(settled["shipping_destination"])
        self.assertNotIn("shipping_parcel", settled)
        self.assertIsNone(settled["confirmed_shipping_yen"])
        self.assertEqual(settled["settlement"]["buyer_total_yen"], 2100)
        self.assertEqual(settled["settlement"]["seller_proceeds_yen"], 1700)
        self.assertEqual(settled["fulfillment_status"], "awaiting_campus_box")
        complete_url = f"/purchase-requests/{trade['id']}/complete"
        await self.call("PATCH", complete_url, 403, self.seller)
        active = await self.call("GET", "/me/purchase-requests?role=buyer&active_only=true", 200, self.buyer)
        self.assertEqual([item["id"] for item in active], [trade["id"]])
        done = await self.call("PATCH", complete_url, 200, self.buyer)
        self.assertEqual(done["fulfillment_status"], "completed")
        await self.call("PATCH", complete_url, 409, self.buyer)
        self.assertEqual(await self.call("GET", "/me/purchase-requests?role=buyer&active_only=true", 200, self.buyer), [])
        notices = await self.call("GET", "/me/notifications", 200, self.seller)
        self.assertEqual([n["event"] for n in notices], ["completed", "requested", "requested", "cancelled", "requested"])
        self.assertEqual([n["event"] for n in await self.call("GET", "/me/notifications", 200, self.buyer)],
                         ["accepted", "rejected"])
        await self.call("POST", url + "/purchase-requests", 409, self.other, json=body)

    async def test_provider_failure_preserves_pending_request(self):
        product = await self.product("shipping")
        trade = await self.create(product, ["shipping"], **SHIPPING_DETAILS)
        route = f"/purchase-requests/{trade['id']}"

        class FailingProvider(MockShippingProvider):
            def arrange(self, *args):
                raise ShippingUnavailable

        app.dependency_overrides[get_shipping_provider] = FailingProvider
        action = {"action": "approve", "selected_method": "shipping"}
        await self.call("PATCH", route, 503, self.seller, json=action)
        app.dependency_overrides.pop(get_shipping_provider)
        self.assertEqual(await self.call("GET", "/me/purchases", 200, self.buyer), [])
        listed = (await self.call("GET", "/me/purchase-requests?role=buyer", 200, self.buyer))[0]
        self.assertEqual(listed["status"], "pending")
        self.assertEqual(await self.call("GET", "/me/notifications/unread-count", 200, self.buyer),
                         {"unread_count": 0})
        self.assertEqual((await self.call("GET", f"/products/{product['id']}", 200))["status"], "available")
        await self.call("PATCH", route, 200, self.seller, json=action)

    async def test_concurrent_creates_and_approvals(self):
        product = await self.product()
        self.assertEqual(product["delivery_methods"], ["campus_meetup"])
        url = f"/api/v1/products/{product['id']}/purchase-requests"
        body = {"requested_methods": ["campus_meetup"]}
        created = await asyncio.gather(*[
            self.client.post(url, headers={"Authorization": "Bearer " + user}, json=body)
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
        settled = next(response.json() for response in updated if response.status_code == 200)
        self.assertEqual(settled["settlement"]["seller_proceeds_yen"], 1800)
        self.assertEqual(settled["fulfillment_status"], "awaiting_campus_meetup")
        notices = await self.call("GET", "/me/notifications", 200, trade["buyer_uid"])
        self.assertEqual([n["event"] for n in notices], ["accepted"])
        completed = await self.call("PATCH", f"/purchase-requests/{trade['id']}/complete", 200, trade["buyer_uid"])
        self.assertEqual(completed["fulfillment_status"], "completed")
        async with database_engine().connect() as conn:
            self.assertEqual(await conn.scalar(select(func.count()).select_from(Purchase)
                                               .where(Purchase.product_id == product["id"])), 1)
            self.assertEqual(await conn.scalar(select(ProductPurchaseRequest.purchase_id)
                                               .where(ProductPurchaseRequest.id == trade["id"])),
                             settled["purchase_id"])
            self.assertEqual(await conn.scalar(select(Product.status)
                                               .where(Product.id == product["id"])), "sold")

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
        product = await self.product()
        trade = await self.create(product, ["campus_meetup"])
        detail = f"/purchase-requests/{trade['id']}"
        await self.call("PATCH", detail, 200, self.seller, json={
            "action": "approve", "selected_method": "campus_meetup",
        })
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
        self.assertEqual(await self.call("GET", route + "/unread-count", 200, self.seller), {"unread_count": 103})

        bulk_path = f"{route}/trades/product/{trade['id']}/read"
        self.assertEqual(await self.call("PATCH", bulk_path, 200, self.other), {"marked_read_count": 0})
        self.assertEqual(await self.call("PATCH", bulk_path, 200, self.seller), {"marked_read_count": 2})
        self.assertEqual(await self.call("PATCH", bulk_path, 200, self.seller), {"marked_read_count": 0})
        self.assertEqual(await self.call("GET", route + "/unread-count", 200, self.seller), {"unread_count": 101})
        self.assertEqual(await self.call("GET", route + "/unread-count", 200, self.buyer), {"unread_count": 1})
        self.assertEqual(await self.call("PATCH", bulk_path, 200, self.buyer), {"marked_read_count": 1})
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
