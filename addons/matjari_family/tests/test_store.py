from datetime import timedelta
from odoo import fields
from odoo.fields import Command
from odoo.tests.common import TransactionCase, new_test_user


class TestFamilyStore(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.owner = new_test_user(cls.env, login="store_owner", groups="base.group_portal")
        cls.member = new_test_user(cls.env, login="store_member", groups="base.group_portal")
        cls.product, cls.other = cls.env["product.product"].create([{"name": "Rice"}, {"name": "Tea"}])
        cls.member.partner_id.phone = "+967712345678"
        cls.identity_model = cls.env["matjari.phone.identity"].sudo()
        cls.identity_model._bind(cls.member, "+967712345678", "sms")
        Account = cls.env["matjari.family.account"]
        cls.account = Account.create({"partner_id": cls.owner.partner_id.id, "can_delegate": True,
                                      "product_ids": [Command.set(cls.product.ids)]})
        cls.recipient = Account.create({"partner_id": cls.member.partner_id.id,
                                        "invitation_phone": "00967 712 345 678"})
        cls.base = dict(rule_id=0, version=0, phone="+967712345678",
                        start=str(fields.Date.today() - timedelta(days=1)),
                        end=str(fields.Date.today() + timedelta(days=5)),
                        limit="100", mode="allow", products=cls.product.ids)

    def test_only_owner_can_save(self):
        self.assertFalse(self.account.with_user(self.member)._save_terms(**self.base))
        self.assertTrue(self.account.with_user(self.owner)._save_terms(**self.base))
        self.assertFalse(self.account.with_user(self.owner)._save_terms(**self.base))
        rule = self.env["matjari.family.delegation"].search([("store_account_id", "=", self.account.id)])
        self.assertEqual(rule.consent, "draft")
        self.assertEqual(rule.member_id, self.member.partner_id)
        self.assertTrue(rule.with_user(self.owner)._portal_decision("invite", 0))
        self.assertTrue(rule.with_user(self.member)._portal_decision("accept", 1))
        self.assertTrue(rule._has_consent())
        self.account.can_delegate = False
        self.assertFalse(rule._has_consent())
        self.assertFalse(rule.enabled)

    def test_unlisted_product(self):
        self.assertFalse(self.account.with_user(self.owner)._save_terms(**(self.base | dict(products=self.other.ids))))

    def test_changed_phone(self):
        self.member.partner_id.phone = "+967712345679"
        self.assertFalse(self.account.with_user(self.owner)._save_terms(**self.base))

    def test_block_mode_does_not_expand_catalog(self):
        self.assertTrue(self.account.with_user(self.owner)._save_terms(**(self.base | dict(products=[], mode="block"))))
        rule = self.env["matjari.family.delegation"].search([("store_account_id", "=", self.account.id)])
        self.assertTrue(rule.with_user(self.owner)._portal_decision("invite", 0))
        self.assertTrue(rule.with_user(self.member)._portal_decision("accept", 1))
        result = rule._purchase_rejection(
            buyer=rule.member_id, debtor=rule.owner_id, store=rule.company_id, currency=rule.currency_id,
            products=self.other, business_date=fields.Date.today(), spent=0, total=10)
        self.assertEqual(result, "not_allowed")

    def test_contact_phone_without_platform_identity_cannot_be_invited(self):
        self.identity_model.search([("user_id", "=", self.member.id)]).unlink()
        self.assertFalse(self.account.with_user(self.owner)._save_terms(**self.base))
