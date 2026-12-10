from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

from .policy import rejection


class FamilyDelegation(models.Model):
    _name = "matjari.family.delegation"
    _description = "Family purchase delegation"
    _rec_name = "member_id"
    _check_company_auto = True

    company_id = fields.Many2one("res.company", required=True, ondelete="restrict",
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    owner_id = fields.Many2one("res.partner", required=True, check_company=True, ondelete="restrict")
    member_id = fields.Many2one("res.partner", required=True, check_company=True, ondelete="restrict")
    enabled = fields.Boolean(default=False, copy=False)
    date_from = fields.Date(required=True)
    date_to = fields.Date(required=True)
    spending_limit = fields.Monetary(required=True)
    mode = fields.Selection([("allow", "السماح بالمحدد فقط"), ("block", "حظر المحدد")],
                            required=True, default="allow")
    product_ids = fields.Many2many("product.product", check_company=True)

    _distinct = models.Constraint("CHECK(owner_id <> member_id)", "اختر شخصاً آخر للتفويض.")
    _dates = models.Constraint("CHECK(date_from <= date_to)", "راجع تاريخ انتهاء التفويض.")
    _positive = models.Constraint("CHECK(spending_limit > 0)", "يجب أن يكون السقف موجباً.")
    _scope = models.Constraint("UNIQUE(company_id, owner_id, member_id)",
                               "عدّل التفويض الموجود لهذا الشخص في هذا المتجر.")

    @api.constrains("enabled", "mode", "product_ids")
    def _check_selection(self):
        for rule in self:
            if rule.enabled and rule.mode == "allow" and not rule.product_ids:
                raise ValidationError(_("اختر صنفاً واحداً على الأقل قبل تفعيل قائمة السماح."))

    def _purchase_rejection(self, *, buyer, debtor, store, currency, products,
                            business_date, spent, total):
        """Internal preflight. Caller verifies identities, account and ledger."""
        self.ensure_one()
        self.check_access("read")
        return rejection(
            enabled=self.enabled, owner=self.owner_id.id, member=self.member_id.id,
            company=self.company_id.id, currency=self.currency_id.id,
            buyer=buyer.id, debtor=debtor.id, store=store.id, tender=currency.id,
            start=self.date_from, end=self.date_to, today=business_date,
            mode=self.mode, selected=self.product_ids.ids, basket=products.ids,
            limit=self.spending_limit, spent=spent, total=total,
        )
