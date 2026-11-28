from odoo import fields, models


class LibraryLoan(models.Model):
    _inherit = "library.loan"

    def action_confirm(self):
        for loan in self:
            loan.write({
                "state": "open",
                # FIX (missing_field): library.book has no attribute 'isbn13'
                "reference": f"{loan.book_id.isbn13}/{loan.id:04d}",
            })

    def action_return(self):
        today = fields.Date.context_today(self)
        # FIX (expected_singleton): Expected singleton on library.loan
        if self.date_due < today:
            self.action_charge_late_fee()
        self.write({"state": "returned", "date_returned": today})
