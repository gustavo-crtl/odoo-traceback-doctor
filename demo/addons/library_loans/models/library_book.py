from odoo import api, fields, models


class LibraryBook(models.Model):
    _name = "library.book"
    _description = "Library Book"
    _order = "name"

    name = fields.Char(required=True)
    author = fields.Char()
    isbn = fields.Char(string="ISBN")
    loan_ids = fields.One2many("library.loan", "book_id", string="Loans")
    is_available = fields.Boolean(compute="_compute_is_available")

    @api.depends("loan_ids.state")
    def _compute_is_available(self):
        for book in self:
            if book.loan_ids.filtered(lambda loan: loan.state == "open"):
                book.is_available = False

    def action_view_overdue_loans(self):
        self.ensure_one()
        overdue = self.env["library.loan"].search([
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
