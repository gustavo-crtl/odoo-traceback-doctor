from odoo import api, fields, models


class LibraryBook(models.Model):
    _inherit = "library.book"

    def action_view_overdue_loans(self):
        self.ensure_one()
        overdue = self.env["library.loan"].search([
            ("book_id", "=", self.id),
            ("state", "=", "open"),
            ("date_due", "<", fields.Date.context_today(self)),
        ])
        return {
            "type": "ir.actions.act_window",
            "name": "Overdue Loans",
            "res_model": "library.loan",
            "view_mode": "list,form",
            "domain": [("id", "in", overdue.ids)],
        }

    @api.depends("loan_ids.state")
    def _compute_is_available(self):
        for book in self:
            book.is_available = not book.loan_ids.filtered(lambda loan: loan.state == "open")
