from odoo import api, models


class ReportBookStats(models.AbstractModel):
    _inherit = "report.library_loans.report_book_stats"

    @api.model
    def _get_report_values(self, docids, data=None):
        books = self.env["library.book"].browse(docids)
        stats = {}
        for book in books:
            returned = book.loan_ids.filtered(lambda loan: loan.state == "returned")
            total_days = sum((loan.date_returned - loan.date_start).days for loan in returned)
            stats[book.id] = {
                "loan_count": len(book.loan_ids),
                # FIX (zero_division): Division by zero
                "average_days": total_days / len(returned),
            }
        return {
            "doc_ids": docids,
            "doc_model": "library.book",
            "docs": books,
            "stats": stats,
        }
