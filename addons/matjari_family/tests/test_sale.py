from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests.common import TransactionCase, new_test_user


class TestFamilySale(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account = new_test_user(cls.env, login="family_owner", groups="base.group_portal")
        cls.buyer = new_test_user(cls.env, login="family_member", groups="base.group_portal")
        cls.owner, cls.member = cls.account.partner_id, cls.buyer.partner_id
        cls.product = cls.env["product.product"].create({"name": "Rice", "type": "service"})
        today = fields.Date.today()
        cls.rule = cls.env["matjari.family.delegation"].create({
            "owner_id": cls.owner.id, "member_id": cls.member.id,
            "date_from": today - timedelta(days=2), "date_to": today + timedelta(days=2),
            "enabled": True, "spending_limit": 100,
            "product_ids": [Command.set(cls.product.ids)],
        })

        if not cls.rule.with_user(cls.account)._portal_decision("invite", 0):
            raise AssertionError("Owner invitation failed")
        if not cls.rule.with_user(cls.buyer)._portal_decision("accept", 1):
            raise AssertionError("Member acceptance failed")

    def _quote(self, price):
        return self.env["sale.order"].create({
            "partner_id": self.owner.id,
            "family_buyer_id": self.member.id, "family_delegation_id": self.rule.id,
            "order_line": [Command.create({
                "product_id": self.product.id, "product_uom_qty": 1,
                "price_unit": price, "tax_ids": [Command.clear()],
            })],
        })

    def test_cumulative_and_cancel(self):
        first, second = self._quote(60), self._quote(41)
        first.action_confirm()
        self.assertEqual(self.rule.remaining, 40)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            second.action_confirm()
        self.assertEqual(second.state, "draft")
        first._action_cancel()
        self.assertEqual(self.rule.remaining, 100)
        self.assertEqual(len(self.rule.event_ids), 2)
        second.action_confirm()
        self.assertEqual(self.rule.remaining, 59)

    def test_revoked_after_quote(self):
        order = self._quote(15)
        self.rule.enabled = False
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            order.action_confirm()
        self.assertFalse(self.rule.event_ids)

    def test_blocked_product(self):
        self.rule.mode = "block"
        self.assertTrue(self.rule.with_user(self.account)._portal_decision("invite", 3))
        self.assertTrue(self.rule.with_user(self.buyer)._portal_decision("accept", 4))
        order = self._quote(12)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            order.action_confirm()

    def test_freeze_confirmed(self):
        order = self._quote(100)
        order.action_confirm()
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            order.order_line.price_unit = 200
        self.assertEqual(self.rule.remaining, 0)

    def test_buyer_mismatch(self):
        order = self._quote(20)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            order.family_buyer_id = self.owner

    def test_terms_require_fresh_consent(self):
        order = self._quote(25)
        self.rule.spending_limit = 120
        self.assertEqual(self.rule.consent, "draft")
        self.assertEqual(self.rule.consent_log_ids.mapped("decision"), ["reset", "accept", "invite"])
        self.assertFalse(self.rule.with_user(self.buyer)._portal_decision("accept", 1))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            order.action_confirm()
        self.assertFalse(self.rule.event_ids)

    def test_owner_withdrawal(self):
        order = self._quote(25)
        self.assertTrue(self.rule.with_user(self.account)._portal_decision("revoke", 2))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            order.action_confirm()

    def test_member_leave_and_reject(self):
        self.assertTrue(self.rule.with_user(self.buyer)._portal_decision("leave", 2))
        self.assertTrue(self.rule.with_user(self.account)._portal_decision("invite", 3))
        self.assertFalse(self.rule.with_user(self.account)._portal_decision("accept", 4))
        self.assertFalse(self.rule._portal_decision("accept", 4))
        self.assertTrue(self.rule.with_user(self.buyer)._portal_decision("reject", 4))
        self.assertFalse(self.rule._has_consent())

    def test_cannot_write_approval(self):
        with self.assertRaises(ValidationError):
            self.rule.write({"consent": "accepted"})

    def test_statement_visibility_after_revocation(self):
        order = self._quote(30)
        order.action_confirm()
        order._action_cancel()
        self.assertTrue(self.rule.with_user(self.account)._portal_decision("revoke", 2))
        events = self.env["matjari.family.event"]
        for user in (self.account, self.buyer):
            visible, more = events.with_user(user)._statement_page()
            self.assertEqual(visible.ids, self.rule.event_ids.sorted("id", reverse=True).ids)
            self.assertFalse(more)
            older, _ = events.with_user(user)._statement_page(visible[0].id)
            self.assertEqual(older.ids, visible[1:].ids)
        other = new_test_user(self.env, login="family_unrelated", groups="base.group_portal")
        visible, _ = events.with_user(other)._statement_page()
        self.assertFalse(visible)
