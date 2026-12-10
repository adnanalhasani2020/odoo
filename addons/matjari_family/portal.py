from odoo import fields
from odoo.addons.portal.controllers.portal import CustomerPortal
from odoo.http import request, route


class FamilyPortal(CustomerPortal):
    @route("/my/family", type="http", auth="user", website=True, methods=["GET"])
    def family_home(self, **kwargs):
        user = request.env.user
        partner = user.partner_id
        rules = request.env["matjari.family.delegation"].sudo().with_context(active_test=False).search([
            ("company_id", "in", user.company_ids.ids),
            "|", ("owner_id", "=", partner.id),
            "&", ("member_id", "=", partner.id), ("consent", "!=", "draft"),
        ], order="id desc")
        today = {
            company.id: fields.Date.context_today(company.with_context(tz=company.partner_id.tz or "UTC"))
            for company in rules.company_id
        }
        values = self._prepare_portal_layout_values()
        values.update(page_name="family", rules=rules, viewer=partner.id, today=today,
                      failed=kwargs.get("failed") == "1")
        response = request.render("matjari_family.family_home", values)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @route("/my/family/<int:rule_id>/decision", type="http", auth="user",
           website=True, methods=["POST"], csrf=True)
    def family_decision(self, rule_id, decision="", version="", **kwargs):
        if not version.isascii() or not version.isdigit() or len(version) > 10:
            return request.redirect("/my/family?failed=1")
        rule = request.env["matjari.family.delegation"].browse(rule_id)
        ok = rule._portal_decision(decision, int(version))
        return request.redirect("/my/family" if ok else "/my/family?failed=1")
