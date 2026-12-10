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

    event_ids = fields.One2many("matjari.family.event", "delegation_id", readonly=True)
    reserved = fields.Monetary(compute="_compute_usage")
    remaining = fields.Monetary(compute="_compute_usage")
    revision = fields.Integer(default=0, copy=False, readonly=True)

    @api.depends("event_ids.amount", "spending_limit")
    def _compute_usage(self):
        for rule in self:
            currency = rule.currency_id or self.env.company.currency_id
            rule.reserved = currency.round(sum(rule.event_ids.mapped("amount")))
            rule.remaining = currency.round(rule.spending_limit - rule.reserved)

    def write(self, vals):
        if "revision" in vals:
            raise ValidationError(_("يتولى النظام تحديث سجل الاستخدام."))
        self.check_access("write")
        self.lock_for_update()
        if {"owner_id", "member_id", "company_id", "date_from"} & vals.keys() and self.mapped("event_ids"):
            raise ValidationError(_("لا يمكن تغيير أطراف التفويض أو بدايته بعد استخدامه."))
        result = super().write(vals)
        for rule in self:
            if rule.remaining < 0:
                raise ValidationError(_("السقف الجديد أقل من المبلغ المستخدم."))
        return result

    def _record_event(self, order, amount, kind):
        self.ensure_one()
        # Update the locked row so a concurrent stale transaction cannot reuse its balance.
        super().write({"revision": self.revision + 1})
        self.env["matjari.family.event"].sudo().with_context({}).create({
            "delegation_id": self.id, "order_id": order.id, "amount": amount,
            "kind": kind, "actor_id": self.env.uid, "currency_id": order.currency_id.id,
            "company_id": order.company_id.id, "member_id": self.member_id.id,
            "owner_id": self.owner_id.id,
        })


class FamilyEvent(models.Model):
    _name = "matjari.family.event"
    _description = "Family purchase limit history"
    _order = "id desc"

    delegation_id = fields.Many2one("matjari.family.delegation", required=True, ondelete="restrict", index=True)
    order_id = fields.Many2one("sale.order", required=True, ondelete="restrict", index=True)
    actor_id = fields.Many2one("res.users", required=True, ondelete="restrict")
    member_id = fields.Many2one("res.partner", required=True, ondelete="restrict")
    owner_id = fields.Many2one("res.partner", required=True, ondelete="restrict")
    company_id = fields.Many2one("res.company", required=True, ondelete="restrict")
    currency_id = fields.Many2one("res.currency", required=True, ondelete="restrict")
    amount = fields.Monetary(required=True)
    kind = fields.Selection([("reserve", "حجز"), ("release", "إلغاء الحجز")], required=True)
    _once = models.Constraint("UNIQUE(order_id, kind)", "سُجلت هذه العملية من قبل.")
