from odoo import api, fields, models


class LibraryBook(models.Model):
    _inherit = "library.book"

    def action_view_overdue_loans(self):
        self.ensure_one()
        overdue = self.env["library.loan"].search([
            # FIX (invalid_domain_field): Invalid field 'book' in a domain on library.loan
            ("book", "=", self.id),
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

    # FIX (compute_not_assigned): Compute of library.book.is_available did not assign a value
    @api.depends("loan_ids.state")
    def _compute_is_available(self):
        for book in self:
            if book.loan_ids.filtered(lambda loan: loan.state == "open"):
                book.is_available = False
