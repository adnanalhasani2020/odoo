from odoo import fields
from odoo.exceptions import ValidationError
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
        values.update(accounts=request.env["matjari.family.account"]._owned(), page_name="family", rules=rules, viewer=partner.id, today=today,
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

    @route("/my/family/store/<int:account_id>", type="http", auth="user", website=True, methods=["GET"])
    def family_editor(self, account_id, edit="", **kwargs):
        accounts = request.env["matjari.family.account"]._owned()
        account = accounts.filtered(lambda a: a.id == account_id)
        if not account:
            return request.not_found()
        rule = request.env["matjari.family.delegation"].sudo().browse()
        if edit:
            if not edit.isascii() or not edit.isdigit() or len(edit) > 9:
                return request.not_found()
            rule = rule.browse(int(edit)).exists()
            if not rule or rule.store_account_id != account or rule.owner_id != account.partner_id:
                return request.not_found()
        values = self._prepare_portal_layout_values()
        values.update(page_name="family", account=account, rule=rule,
                      catalog=account._catalog().sorted("name"),
                      today=fields.Date.context_today(account.with_context(tz=account.company_id.partner_id.tz or "UTC")))
        response = request.render("matjari_family.family_editor", values)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @route("/my/family/store/<int:account_id>/save", type="http", auth="user",
           website=True, methods=["POST"], csrf=True)
    def family_save(self, account_id, **kwargs):
        form = request.httprequest.form
        try:
            with request.env.cr.savepoint():
                ok = request.env["matjari.family.account"].browse(account_id)._save_terms(
                    rule_id=int(form.get("rule_id", "0")), version=int(form.get("version", "0")),
                    phone=form.get("phone", ""), start=form.get("start", ""), end=form.get("end", ""),
                    limit=form.get("limit", ""), mode=form.get("mode", ""),
                    products=[int(value) for value in form.getlist("product")],
                )
        except (ValidationError, ValueError, OverflowError):
            ok = False
        return request.redirect("/my/family" if ok else "/my/family?failed=1")

    @route("/my/family/statement", type="http", auth="user", website=True, methods=["GET"])
    def family_statement(self, before="0", **kwargs):
        if not before.isascii() or not before.isdigit() or len(before) > 10:
            return request.not_found()
        events, has_more = request.env["matjari.family.event"]._statement_page(int(before))
        values = self._prepare_portal_layout_values()
        values.update(page_name="family_statement", events=events, has_more=has_more,
                      viewer=request.env.user.partner_id.id)
        response = request.render("matjari_family.family_statement", values)
        response.headers["Cache-Control"] = "private, no-store"
        return response
