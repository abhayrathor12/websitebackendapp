from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .models import MasterClassRegistration

FORM = {
    "name": "Test User",
    "email": "test@example.com",
    "phone": "9876543210",
    "company_email": "test@company.com",
    "pin_code": "110001",
    "company_name": "Test Co",
}


@mock.patch("blog.views.threading.Thread")  # no emails / Zoho calls in tests
class MasterclassRegistrationTests(TestCase):
    def setUp(self):
        self.api = APIClient()

    def post(self, data):
        return self.api.post("/api/test-register/", {"registration_data": data}, format="json")

    @override_settings(MASTERCLASS_SKIP_PAYMENT=True)
    def test_saves_optional_fields(self, _thread):
        res = self.post(FORM)
        self.assertEqual(res.status_code, 200, res.content)
        reg = MasterClassRegistration.objects.get()
        self.assertEqual(
            (reg.company_email, reg.pin_code, reg.company_name),
            ("test@company.com", "110001", "Test Co"),
        )

    @override_settings(MASTERCLASS_SKIP_PAYMENT=True)
    def test_optional_fields_can_be_blank(self, _thread):
        data = {k: FORM[k] for k in ("name", "email", "phone")}
        data.update(company_email="", pin_code="", company_name="")
        self.assertEqual(self.post(data).status_code, 200)
        reg = MasterClassRegistration.objects.get()
        self.assertEqual((reg.company_email, reg.pin_code, reg.company_name), ("", "", ""))

    @override_settings(MASTERCLASS_SKIP_PAYMENT=True)
    def test_bad_pin_code_rejected(self, _thread):
        self.assertEqual(self.post({**FORM, "pin_code": "12ab"}).status_code, 400)
        self.assertFalse(MasterClassRegistration.objects.exists())

    @override_settings(MASTERCLASS_SKIP_PAYMENT=False)
    def test_test_register_disabled_without_flag(self, _thread):
        self.assertEqual(self.post(FORM).status_code, 404)
        self.assertFalse(MasterClassRegistration.objects.exists())


# ─── Razorpay order notes + webhook (order.paid) ───
import hashlib
import hmac
import json

WEBHOOK_SECRET = "test-webhook-secret"


def order_paid_event(payment_id="pay_TEST1", order_id="order_TEST1", notes=None, amount=589900):
    return {
        "event": "order.paid",
        "payload": {
            "payment": {"entity": {"id": payment_id, "order_id": order_id, "amount": amount, "status": "captured"}},
            "order": {"entity": {"id": order_id, "amount_paid": amount, "notes": FORM if notes is None else notes}},
        },
    }


@override_settings(RAZORPAY_WEBHOOK_SECRET=WEBHOOK_SECRET)
@mock.patch("blog.views.threading.Thread")
class RazorpayWebhookTests(TestCase):
    def setUp(self):
        self.api = APIClient()

    def send(self, event, secret=WEBHOOK_SECRET):
        body = json.dumps(event)
        signature = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
        return self.api.generic(
            "POST", "/api/razorpay-webhook/", body, content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=signature,
        )

    def test_saves_registration_when_browser_never_verified(self, thread):
        res = self.send(order_paid_event())
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["status"], "saved")
        reg = MasterClassRegistration.objects.get()
        self.assertEqual((reg.name, reg.email, reg.payment_id, reg.order_id), ("Test User", "test@example.com", "pay_TEST1", "order_TEST1"))
        self.assertEqual(str(reg.amount), "5899.00")
        self.assertEqual((reg.company_email, reg.pin_code, reg.company_name), ("test@company.com", "110001", "Test Co"))
        thread.assert_called_once()  # welcome / portal emails started

    def test_does_nothing_when_already_saved(self, thread):
        MasterClassRegistration.objects.create(name="X", email="x@example.com", phone="1", payment_id="pay_TEST1")
        res = self.send(order_paid_event())
        self.assertEqual(res.json()["status"], "already recorded")
        self.assertEqual(MasterClassRegistration.objects.count(), 1)
        thread.assert_not_called()

    def test_repeated_webhook_saves_once(self, thread):
        self.send(order_paid_event())
        self.send(order_paid_event())
        self.assertEqual(MasterClassRegistration.objects.count(), 1)
        self.assertEqual(thread.call_count, 1)

    def test_bad_signature_rejected(self, thread):
        res = self.send(order_paid_event(), secret="wrong")
        self.assertEqual(res.status_code, 400)
        self.assertFalse(MasterClassRegistration.objects.exists())

    def test_other_events_ignored(self, thread):
        res = self.send({**order_paid_event(), "event": "payment.failed"})
        self.assertEqual(res.json()["status"], "ignored")
        self.assertFalse(MasterClassRegistration.objects.exists())

    def test_order_without_notes(self, thread):
        res = self.send(order_paid_event(notes=[]))  # Razorpay sends [] for empty notes
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "no registration details")
        self.assertFalse(MasterClassRegistration.objects.exists())

    @override_settings(RAZORPAY_WEBHOOK_SECRET=None)
    def test_not_configured(self, thread):
        self.assertEqual(self.send(order_paid_event()).status_code, 503)

    def test_get_not_allowed(self, thread):
        self.assertEqual(self.api.get("/api/razorpay-webhook/").status_code, 405)


@mock.patch("blog.views.threading.Thread")
class CreateOrderAndVerifyTests(TestCase):
    def setUp(self):
        self.api = APIClient()

    @mock.patch("blog.views.client")
    def test_order_carries_registration_notes(self, client, _thread):
        client.order.create.return_value = {"id": "order_X"}
        res = self.api.post("/api/create-order/", {"registration_data": FORM}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        sent = client.order.create.call_args[0][0]
        self.assertEqual(sent["amount"], 589900)
        self.assertEqual(sent["notes"]["email"], "test@example.com")
        self.assertEqual(sent["notes"]["pin_code"], "110001")

    @mock.patch("blog.views.client")
    def test_invalid_form_blocked_before_payment(self, client, _thread):
        res = self.api.post("/api/create-order/", {"registration_data": {**FORM, "email": "bad"}}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertTrue(res.json()["message"].startswith("Email:"))
        client.order.create.assert_not_called()

    @mock.patch("blog.views.client")
    def test_old_frontend_without_data_still_works(self, client, _thread):
        client.order.create.return_value = {"id": "order_X"}
        self.assertEqual(self.api.post("/api/create-order/", {}, format="json").status_code, 200)
        self.assertNotIn("notes", client.order.create.call_args[0][0])

    @mock.patch("blog.views.client")
    def test_verify_after_webhook_still_success(self, client, _thread):
        """Webhook saved it first (race): verify-payment must still tell the browser 'success'."""
        client.payment.fetch.return_value = {"amount": 589900}
        MasterClassRegistration.objects.create(name="X", email="x@example.com", phone="1", payment_id="pay_RACE")
        with mock.patch("blog.views.MasterClassRegistration.objects.filter") as flt:
            flt.return_value.exists.return_value = False  # pretend the early check missed it
            res = self.api.post("/api/verify-payment/", {
                "razorpay_order_id": "order_R", "razorpay_payment_id": "pay_RACE", "razorpay_signature": "s",
                "registration_data": FORM,
            }, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertTrue(res.json()["success"])
        self.assertEqual(MasterClassRegistration.objects.count(), 1)


# ─── Pending registration on "Secure My Seat", completed when paid ───
from django.contrib.auth import get_user_model


@override_settings(RAZORPAY_WEBHOOK_SECRET=WEBHOOK_SECRET)
@mock.patch("blog.views.threading.Thread")
@mock.patch("blog.views.client")
class PendingRegistrationTests(TestCase):
    def setUp(self):
        self.api = APIClient()

    def create_order(self, client, order_id="order_P1", data=None):
        client.order.create.return_value = {"id": order_id}
        return self.api.post("/api/create-order/", {"registration_data": data or FORM}, format="json")

    def verify(self, client, order_id="order_P1", payment_id="pay_P1", data=None):
        client.payment.fetch.return_value = {"amount": 589900}
        return self.api.post("/api/verify-payment/", {
            "razorpay_order_id": order_id, "razorpay_payment_id": payment_id, "razorpay_signature": "s",
            "registration_data": data or FORM,
        }, format="json")

    def test_secure_click_saves_pending_details(self, client, thread):
        self.assertEqual(self.create_order(client).status_code, 200)
        reg = MasterClassRegistration.objects.get()
        self.assertEqual(reg.payment_status, "pending")
        self.assertEqual((reg.name, reg.email, reg.company_name, reg.order_id), ("Test User", "test@example.com", "Test Co", "order_P1"))
        self.assertIsNone(reg.payment_id)
        self.assertIsNone(reg.paid_at)
        thread.assert_not_called()  # no emails / portal access before payment

    def test_retry_same_email_reuses_pending_row(self, client, _thread):
        self.create_order(client, "order_A")
        self.create_order(client, "order_B", {**FORM, "email": "TEST@example.com", "phone": "9999999999"})
        reg = MasterClassRegistration.objects.get()
        self.assertEqual((reg.order_id, reg.phone), ("order_B", "9999999999"))

    def test_different_people_get_own_rows(self, client, _thread):
        self.create_order(client, "order_A")
        self.create_order(client, "order_B", {**FORM, "email": "other@example.com"})
        self.assertEqual(MasterClassRegistration.objects.filter(payment_status="pending").count(), 2)

    def test_paid_row_is_never_reused(self, client, _thread):
        self.create_order(client, "order_A")
        self.verify(client, "order_A", "pay_A")
        self.create_order(client, "order_B")  # same person registers again
        self.assertEqual(MasterClassRegistration.objects.get(order_id="order_A").payment_status, "paid")
        self.assertEqual(MasterClassRegistration.objects.get(order_id="order_B").payment_status, "pending")

    def test_verify_completes_pending_row(self, client, thread):
        self.create_order(client)
        res = self.verify(client)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertTrue(res.json()["success"])
        reg = MasterClassRegistration.objects.get()
        self.assertEqual((reg.payment_status, reg.payment_id, str(reg.amount)), ("paid", "pay_P1", "5899.00"))
        self.assertIsNotNone(reg.paid_at)
        thread.assert_called_once()

    def test_webhook_completes_pending_row(self, client, thread):
        self.create_order(client)
        res = RazorpayWebhookTests.send(self, order_paid_event("pay_P1", "order_P1"))
        self.assertEqual(res.json()["status"], "saved")
        reg = MasterClassRegistration.objects.get()
        self.assertEqual((reg.payment_status, reg.payment_id), ("paid", "pay_P1"))
        thread.assert_called_once()

    def test_verify_then_webhook_completes_once(self, client, thread):
        self.create_order(client)
        self.verify(client)
        res = RazorpayWebhookTests.send(self, order_paid_event("pay_P1", "order_P1"))
        self.assertEqual(res.json()["status"], "already recorded")
        self.assertEqual(MasterClassRegistration.objects.count(), 1)
        self.assertEqual(thread.call_count, 1)

    def test_order_without_pending_row_still_saved(self, client, thread):
        """An order made by the old page (no pending row): verify saves it from the form, as before."""
        res = self.verify(client, "order_OLD", "pay_OLD")
        self.assertEqual(res.status_code, 200, res.content)
        reg = MasterClassRegistration.objects.get()
        self.assertEqual((reg.payment_status, reg.order_id, reg.email), ("paid", "order_OLD", "test@example.com"))
        thread.assert_called_once()

    def test_pending_save_error_does_not_block_payment(self, client, _thread):
        with mock.patch("blog.views.save_pending_registration", side_effect=Exception("db down")):
            res = self.create_order(client)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["order_id"], "order_P1")

    def test_list_page_shows_status(self, client, _thread):
        self.create_order(client, "order_A")
        self.create_order(client, "order_B", {**FORM, "email": "paid@example.com"})
        self.verify(client, "order_B", "pay_B")
        staff = get_user_model().objects.create_user("staff", password="x", is_staff=True)
        self.client.force_login(staff)
        html = self.client.get("/api/masterclass-list/", SERVER_NAME="127.0.0.1").content.decode()
        self.assertIn('data-status="pending"', html)
        self.assertIn('data-status="paid"', html)
        self.assertIn("Pending: <strong>1</strong>", html)
        self.assertIn("Paid: <strong>1</strong>", html)
