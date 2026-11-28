from odoo import fields, models


class LibraryLoan(models.Model):
    _name = "library.loan"
    _description = "Library Loan"
    _order = "date_start desc, id desc"

    reference = fields.Char(readonly=True, copy=False)
    book_id = fields.Many2one("library.book", required=True, ondelete="restrict")
    partner_id = fields.Many2one("res.partner", string="Member", required=True)
    date_start = fields.Date(default=fields.Date.context_today, required=True)
    date_due = fields.Date(required=True)
    date_returned = fields.Date(readonly=True)
    state = fields.Selection(
        [("draft", "Draft"), ("open", "Open"), ("returned", "Returned")],
        default="draft",
        required=True,
    )
    fine_ids = fields.One2many("library.fine", "loan_id", string="Fines")

    def action_confirm(self):
        for loan in self:
            loan.write({
                "state": "open",
                "reference": f"{loan.book_id.isbn13}/{loan.id:04d}",
            })

    def action_return(self):
        today = fields.Date.context_today(self)
        if self.date_due < today:
            self.action_charge_late_fee()
        self.write({"state": "returned", "date_returned": today})

    def action_charge_late_fee(self):
        today = fields.Date.context_today(self)
        for loan in self:
            days_late = (today - loan.date_due).days
            if days_late > 0:
                self.env["library.fine"].create({
                    "loan_id": loan.id,
                    "amount": days_late * 0.5,
                })
