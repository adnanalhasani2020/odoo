from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    family_buyer_id = fields.Many2one(
        "res.partner", copy=False, check_company=True, ondelete="restrict",
        groups="base.group_system",
    )

    @api.constrains("family_buyer_id", "family_delegation_id", "partner_id", "company_id")
    def _check_family_scope(self):
        for order in self.sudo():
            rule = order.family_delegation_id
            if not rule and not order.family_buyer_id:
                continue
            if not rule or order.family_buyer_id != rule.member_id or order.partner_id != rule.owner_id or order.company_id != rule.company_id:
                raise ValidationError(_("اختر تفويضاً مطابقاً للمشتري وصاحب الحساب والمتجر."))

    family_delegation_id = fields.Many2one(
        "matjari.family.delegation", copy=False, check_company=True,
        ondelete="restrict", groups="base.group_system",
    )

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        for order in orders.sudo():
            if order.family_delegation_id and order.state not in ("draft", "sent"):
                raise ValidationError(_("أنشئ عرض سعر أولاً ثم أكّده."))
        return orders

    def _family_reserve(self):
        self.ensure_one()
        rule = self.family_delegation_id
        rule.check_access("write")
        rule.lock_for_update()
        lines = self.order_line.filtered(lambda line: not line.display_type)
        if self.partner_invoice_id.commercial_partner_id != rule.owner_id.commercial_partner_id:
            raise ValidationError(_("عنوان الفاتورة لا يخص صاحب الحساب."))
        if any(not line.product_id or line.product_uom_qty <= 0 or line.price_total < 0
               or line.is_downpayment for line in lines):
            raise ValidationError(_("راجع الأصناف والكميات. لا يقبل التفويض دفعات مقدمة أو بنوداً سالبة."))
        today = fields.Date.context_today(self.with_context(tz=self.company_id.partner_id.tz or "UTC"))
        reason = rule._purchase_rejection(
            buyer=self.family_buyer_id, debtor=self.partner_id, store=self.company_id,
            currency=self.currency_id, products=lines.product_id, business_date=today,
            spent=rule.reserved, total=self.amount_total,
        )
        if reason:
            messages = {
                "consent_required": _("يجب أن يوافق صاحب الحساب وفرد الأسرة على الشروط الحالية."),
                "inactive": _("التفويض متوقف أو خارج فترة الصلاحية."),
                "limit_exceeded": _("إجمالي الطلب يتجاوز المتبقي من سقف التفويض."),
                "not_allowed": _("يوجد صنف خارج قائمة السماح."),
                "blocked": _("يوجد صنف محظور."),
                "scope_mismatch": _("راجع صاحب الحساب والمتجر والعملة."),
            }
            raise ValidationError(messages.get(reason, _("راجع بيانات التفويض ومبلغ الطلب.")))
        rule._record_event(self, self.amount_total, "reserve")

    def write(self, vals):
        protected = {"family_buyer_id", "family_delegation_id", "partner_id", "partner_invoice_id",
                     "company_id", "currency_id", "pricelist_id", "fiscal_position_id",
                     "order_line", "amount_total", "state"}
        if not protected.intersection(vals):
            return super().write(vals)
        previous = {}
        for order in self.sudo():
            if order.family_delegation_id or vals.get("family_delegation_id"):
                if order.state in ("sale", "cancel"):
                    if (protected - {"state"}).intersection(vals):
                        raise ValidationError(_("لا يمكن تعديل بيانات طلب الأسرة بعد تأكيده أو إلغائه."))
                    if vals.get("state", order.state) not in (order.state, "cancel"):
                        raise ValidationError(_("أنشئ عرض سعر جديداً لهذا التفويض."))
                if order.family_delegation_id and "state" in vals and "family_delegation_id" in vals:
                    raise ValidationError(_("عدّل التفويض قبل تغيير حالة الطلب."))
                previous[order.id] = order.state
        result = super().write(vals)
        for order in self:
            if order.id not in previous or not order.sudo().family_delegation_id:
                continue
            old = previous[order.id]
            if old != order.state and not self.env.user.has_group("base.group_system"):
                raise ValidationError(_("يحتاج طلب الأسرة إلى اعتماد مسؤول النظام."))
            if old != "sale" and order.state == "sale":
                order._family_reserve()
            elif old == "sale" and order.state == "cancel":
                rule = order.family_delegation_id
                rule.check_access("write")
                rule.lock_for_update()
                reserve = rule.event_ids.filtered(lambda e: e.order_id == order and e.kind == "reserve")
                reserve.ensure_one()
                rule._record_event(order, -reserve.amount, "release")
        return result


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def _guard_family_lines(self):
        for order in self.sudo().order_id:
            if order.family_delegation_id and order.state in ("sale", "cancel"):
                raise ValidationError(_("لا يمكن تغيير أصناف طلب الأسرة بعد التأكيد أو الإلغاء."))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._guard_family_lines()
        return lines

    def write(self, vals):
        if {"order_id", "product_id", "product_uom_qty", "product_uom_id", "price_unit",
            "discount", "tax_ids", "display_type", "is_downpayment", "price_total"} & vals.keys():
            self._guard_family_lines()
            result = super().write(vals)
            self._guard_family_lines()
            return result
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_family_lines(self):
        self._guard_family_lines()
