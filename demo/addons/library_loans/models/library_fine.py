from odoo import fields, models


class LibraryFine(models.Model):
    _name = "library.fine"
    _description = "Library Late Fee"

    loan_id = fields.Many2one("library.loan", required=True, ondelete="cascade")
    partner_id = fields.Many2one(related="loan_id.partner_id", store=True)
    amount = fields.Float(required=True)
