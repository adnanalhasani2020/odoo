from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests.common import TransactionCase


class TestFamilySale(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.owner, cls.member = cls.env["res.partner"].create([{"name": "Owner"}, {"name": "Buyer"}])
        cls.product = cls.env["product.product"].create({"name": "Rice", "type": "service"})
        today = fields.Date.today()
        cls.rule = cls.env["matjari.family.delegation"].create({
            "owner_id": cls.owner.id, "member_id": cls.member.id,
            "date_from": today - timedelta(days=2), "date_to": today + timedelta(days=2),
            "enabled": True, "spending_limit": 100,
            "product_ids": [Command.set(cls.product.ids)],
        })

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
