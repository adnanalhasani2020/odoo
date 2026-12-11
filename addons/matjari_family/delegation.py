from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

from .policy import rejection
from .inputs import phone_key
from .consent import transition


CONSENT_FIELDS = {"approved_catalog", "consent", "consent_version", "invited_by", "invited_at", "decided_by", "decided_at"}
TERMS = {"owner_id", "member_id", "company_id", "date_from", "date_to",
         "spending_limit", "mode", "product_ids", "enabled"}


class FamilyDelegation(models.Model):
    _name = "matjari.family.delegation"
    _description = "Family purchase delegation"
    _rec_name = "member_id"
    _check_company_auto = True

    company_id = fields.Many2one("res.company", required=True, ondelete="restrict",
                                 default=lambda self: self.env.company)
    store_account_id = fields.Many2one("matjari.family.account", copy=False, readonly=True, ondelete="restrict")
    recipient_id = fields.Many2one("matjari.family.account", copy=False, readonly=True, ondelete="restrict")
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

    consent = fields.Selection([
        ("draft", "بانتظار صاحب الحساب"), ("pending", "بانتظار فرد الأسرة"),
        ("accepted", "مقبول"), ("rejected", "مرفوض"), ("revoked", "مسحوب"),
    ], required=True, default="draft", copy=False, readonly=True)
    approved_catalog = fields.Json(copy=False, readonly=True)
    consent_version = fields.Integer(default=0, copy=False, readonly=True)
    invited_by = fields.Many2one("res.users", copy=False, readonly=True, ondelete="restrict")
    invited_at = fields.Datetime(copy=False, readonly=True)
    decided_by = fields.Many2one("res.users", copy=False, readonly=True, ondelete="restrict")
    decided_at = fields.Datetime(copy=False, readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        clean = [dict(vals, approved_catalog=False, consent="draft", consent_version=0, invited_by=False,
                      invited_at=False, decided_by=False, decided_at=False) for vals in vals_list]
        return super().create(clean)

    consent_log_ids = fields.One2many("matjari.family.consent.log", "delegation_id", readonly=True)

    def _log_consent(self, decision, actor):
        self.ensure_one()
        self.env["matjari.family.consent.log"].sudo().with_context({}).create({
            "delegation_id": self.id, "company_id": self.company_id.id,
            "actor_id": actor, "decision": decision, "version": self.consent_version,
            "snapshot": {
                "owner": self.owner_id.id, "member": self.member_id.id,
                "start": str(self.date_from), "end": str(self.date_to),
                "limit": self.spending_limit, "currency": self.currency_id.id,
                "mode": self.mode, "enabled": self.enabled,
                "catalog": self.approved_catalog,
                "products": self.with_context(active_test=False).product_ids.ids,
            },
        })

    def _portal_decision(self, decision, expected):
        """Only called with the authenticated user's non-elevated environment."""
        self.ensure_one()
        actor = self.env.user
        rule = self.sudo().with_context({}, active_test=False).exists()
        if not rule or actor._is_public() or not actor.active or rule.company_id not in actor.company_ids:
            return False
        if actor.partner_id == rule.owner_id:
            role = "owner"
        elif actor.partner_id == rule.member_id:
            role = "member"
        else:
            return False
        rule.lock_for_update()
        target = transition(rule.consent, role, decision, rule.consent_version, expected)
        if not target:
            return False
        changes = {"consent": target, "consent_version": expected + 1}
        if target in ("pending", "accepted"):
            today = fields.Date.context_today(rule.with_context(tz=rule.company_id.partner_id.tz or "UTC"))
            if not rule._registration_valid() or not rule.enabled or today > rule.date_to or not rule.member_id.active or not rule.owner_id.active:
                return False
        if rule.store_account_id and target in ("pending", "accepted"):
            catalog = sorted(rule.store_account_id._catalog().ids)
            if not catalog or not set(rule.product_ids.ids).issubset(catalog):
                return False
            if target == "accepted" and rule.approved_catalog != catalog:
                return False
            changes["approved_catalog"] = catalog
        if target == "pending":
            changes.update(invited_by=actor.id, invited_at=fields.Datetime.now(),
                           decided_by=False, decided_at=False)
        else:
            changes.update(decided_by=actor.id, decided_at=fields.Datetime.now())
        super(FamilyDelegation, rule).write(changes)
        rule._log_consent(decision, actor.id)
        return True

    def _registration_valid(self):
        self.ensure_one()
        rule = self.sudo()
        account, recipient = rule.store_account_id, rule.recipient_id
        if not account and not recipient:
            # Existing delegations explicitly prepared by the store administrator.
            return True
        return bool(account and recipient and account.can_delegate and rule.company_id.active
                    and account.company_id == recipient.company_id == rule.company_id
                    and account.partner_id == rule.owner_id and recipient.partner_id == rule.member_id
                    and recipient._verified_recipient()
                    and recipient.invitation_phone == phone_key(rule.member_id.phone))

    def _has_consent(self):
        self.ensure_one()
        rule = self.sudo()
        return (rule._registration_valid() and rule.consent == "accepted" and rule.invited_by.active and rule.decided_by.active
                and rule.invited_by.partner_id == rule.owner_id
                and rule.decided_by.partner_id == rule.member_id
                and rule.owner_id.active and rule.member_id.active
                and rule.company_id in rule.invited_by.company_ids
                and rule.company_id in rule.decided_by.company_ids)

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
        if not self._has_consent():
            return "consent_required"
        if self.store_account_id and not set(products.ids).issubset(
            set(self.store_account_id._catalog().ids).intersection(self.approved_catalog or [])
        ):
            return "not_allowed"
        return rejection(
            enabled=self.enabled, owner=self.owner_id.id, member=self.member_id.id,
            company=self.company_id.id, currency=self.currency_id.id,
            buyer=buyer.id, debtor=debtor.id, store=store.id, tender=currency.id,
            start=self.date_from, end=self.date_to, today=business_date,
            mode=self.mode, selected=self.with_context(active_test=False).product_ids.ids, basket=products.ids,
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
        if {"store_account_id", "recipient_id"}.intersection(vals):
            raise ValidationError(_("لا يمكن تغيير ارتباط التفويض بتسجيل المتجر."))
        if CONSENT_FIELDS.intersection(vals):
            raise ValidationError(_("تتم الموافقة من حساب كل طرف في البوابة."))
        if "revision" in vals:
            raise ValidationError(_("يتولى النظام تحديث سجل الاستخدام."))
        self.check_access("write")
        self.lock_for_update()
        if {"owner_id", "member_id", "company_id"} & vals.keys() and self.mapped("consent_log_ids"):
            raise ValidationError(_("لا يمكن نقل سجل موافقات الأسرة بين حسابات أو متاجر مختلفة."))
        if {"owner_id", "member_id", "company_id", "date_from"} & vals.keys() and self.mapped("event_ids"):
            raise ValidationError(_("لا يمكن تغيير أطراف التفويض أو بدايته بعد استخدامه."))
        if TERMS.intersection(vals):
            for rule in self:
                super(FamilyDelegation, rule).write(dict(
                    vals, approved_catalog=False, consent="draft", consent_version=rule.consent_version + 1,
                    invited_by=False, invited_at=False, decided_by=False, decided_at=False,
                ))
                rule._log_consent("reset", self.env.uid)
            result = True
        else:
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


    @api.model
    def _statement_page(self, before=0):
        user = self.env.user
        domain = [
            ("company_id", "in", user.company_ids.ids),
            "|", ("owner_id", "=", user.partner_id.id), ("member_id", "=", user.partner_id.id),
        ]
        if before:
            domain.append(("id", "<", before))
        rows = self.sudo().search(domain, order="id desc", limit=26)
        return rows[:25], len(rows) > 25


class FamilyConsentLog(models.Model):
    _name = "matjari.family.consent.log"
    _description = "Family invitation history"
    _order = "id desc"

    delegation_id = fields.Many2one("matjari.family.delegation", required=True, ondelete="restrict", index=True)
    company_id = fields.Many2one("res.company", required=True, ondelete="restrict")
    actor_id = fields.Many2one("res.users", required=True, ondelete="restrict")
    decision = fields.Selection([
        ("invite", "دعوة بموافقة صاحب الحساب"), ("accept", "قبول"), ("reject", "رفض"),
        ("revoke", "سحب"), ("leave", "تخلّي"), ("reset", "تغيير الشروط"),
    ], required=True)
    version = fields.Integer(required=True)
    snapshot = fields.Json(required=True)
    _once = models.Constraint("UNIQUE(delegation_id, version)", "تم تسجيل هذا القرار سابقاً.")
