from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .inputs import phone_key, terms


class FamilyStoreAccount(models.Model):
    _name = "matjari.family.account"
    _description = "Family store registration"
    _rec_name = "partner_id"
    _check_company_auto = True

    company_id = fields.Many2one("res.company", required=True, ondelete="restrict",
                                 default=lambda self: self.env.company)
    partner_id = fields.Many2one("res.partner", required=True, check_company=True, ondelete="restrict")
    can_delegate = fields.Boolean(copy=False)
    product_ids = fields.Many2many("product.product", check_company=True)
    invitation_phone = fields.Char(copy=False)
    _one_account = models.Constraint("UNIQUE(company_id,partner_id)", "يوجد تسجيل لهذا العميل في المتجر.")
    _one_phone = models.Constraint("UNIQUE(company_id,invitation_phone)", "الرقم مسجل في هذا المتجر.")

    @api.constrains("invitation_phone", "partner_id", "can_delegate", "product_ids")
    def _validate_scope(self):
        for account in self:
            phone = account.invitation_phone
            if phone and (not phone_key(phone) or phone != phone_key(account.partner_id.phone)):
                raise ValidationError(_("رقم الدعوات يجب أن يطابق هاتف جهة الاتصال بالصيغة الدولية."))
            if account.can_delegate and not account.product_ids:
                raise ValidationError(_("حدّد أصناف المتجر المتاحة للتفويض."))

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([dict(vals, invitation_phone=self._normalize(vals.get("invitation_phone")))
                               for vals in vals_list])

    def _normalize(self, phone):
        if not phone:
            return False
        value = phone_key(phone)
        if not value:
            raise ValidationError(_("أدخل رقم الجوال بالصيغة الدولية مثل +967 متبوعاً برقم الجوال."))
        return value

    def write(self, vals):
        if {"company_id", "partner_id"}.intersection(vals):
            raise ValidationError(_("لا يمكن نقل تسجيل المتجر إلى شخص أو شركة أخرى."))
        if "invitation_phone" in vals:
            vals = dict(vals, invitation_phone=self._normalize(vals["invitation_phone"]))
        self.check_access("write")
        self.lock_for_update()
        result = super().write(vals)
        if {"can_delegate", "product_ids", "invitation_phone"}.intersection(vals):
            for account in self:
                rules = self.env["matjari.family.delegation"].sudo().search([
                    "|", ("store_account_id", "=", account.id), ("recipient_id", "=", account.id),
                ])
                if rules:
                    rules.write({"enabled": False})
        return result

    def _owned(self):
        user = self.env.user
        if user._is_public() or not user.active:
            return self.browse()
        return self.sudo().with_context({}).search([
            ("company_id", "in", user.company_ids.ids), ("company_id.active", "=", True),
            ("partner_id", "=", user.partner_id.id), ("can_delegate", "=", True),
        ])

    def _verified_recipient(self):
        self.ensure_one()
        if not self.invitation_phone:
            return False
        identity = self.env["matjari.phone.identity"].sudo().search([
            ("number", "=", self.invitation_phone), ("user_id.active", "=", True),
            ("user_id.partner_id", "=", self.partner_id.id),
            ("user_id.company_ids", "in", [self.company_id.id]),
        ], limit=1)
        return bool(identity)

    def _catalog(self):
        self.ensure_one()
        return self.product_ids.filtered(lambda p: p.active and p.sale_ok and
                                        (not p.company_id or p.company_id == self.company_id))

    def _save_terms(self, *, rule_id, version, phone, start, end, limit, mode, products):
        self.ensure_one()
        account = self._owned().filtered(lambda a: a.id == self.id)
        if not account:
            return False
        account.lock_for_update()
        company = account.company_id
        Rule = self.env["matjari.family.delegation"].sudo().with_context({})
        if rule_id:
            rule = Rule.browse(rule_id).exists()
            if not rule or rule.store_account_id != account or rule.owner_id != account.partner_id:
                return False
            rule.lock_for_update()
            if rule.consent_version != version or not rule._registration_valid():
                return False
        else:
            number = phone_key(phone)
            if not number:
                return False
            recipient = account.search([("company_id", "=", company.id), ("invitation_phone", "=", number)], limit=1)
            if not recipient or recipient == account or not recipient.partner_id.active:
                return False
            recipient.lock_for_update()
            if phone_key(recipient.partner_id.phone) != number or not recipient._verified_recipient():
                return False
            if not any(u.active and company in u.company_ids and not u._is_public()
                       for u in recipient.partner_id.user_ids):
                return False
            if Rule.search_count([("company_id", "=", company.id), ("owner_id", "=", account.partner_id.id),
                                  ("member_id", "=", recipient.partner_id.id)]):
                return False
        today = fields.Date.context_today(account.with_context(tz=company.partner_id.tz or "UTC"))
        try:
            vals = terms(start, end, limit, mode, products, account._catalog().ids,
                         company.currency_id.decimal_places, today)
        except (ValueError, TypeError):
            return False
        if company.currency_id.round(vals["spending_limit"]) != vals["spending_limit"]:
            return False
        vals["enabled"] = True
        if rule_id:
            if rule.event_ids:
                if vals.pop("date_from") != rule.date_from:
                    return False
            rule.write(vals)
        else:
            Rule.create(dict(vals, company_id=company.id, owner_id=account.partner_id.id,
                             member_id=recipient.partner_id.id, store_account_id=account.id,
                             recipient_id=recipient.id))
        return True
