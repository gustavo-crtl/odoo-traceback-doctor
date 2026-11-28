from odoo import fields, models


class LibraryLoan(models.Model):
    _inherit = "library.loan"

    # Bug 01: library.book has "isbn", not "isbn13".
    def action_confirm(self):
        for loan in self:
            loan.write({
                "state": "open",
                "reference": f"{loan.book_id.isbn}/{loan.id:04d}",
            })

    # Bug 02: the method reads self.date_due, which fails when it is called
    # on several loans (list view server action). Loop over the records.
    def action_return(self):
        today = fields.Date.context_today(self)
        for loan in self:
            if loan.date_due < today:
                loan.action_charge_late_fee()
            loan.write({"state": "returned", "date_returned": today})
