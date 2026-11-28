{
    "name": "Library Loans (demo)",
    "version": "18.0.1.0.0",
    "summary": "Fictitious library addon used to demo odoo-traceback-doctor.",
    "author": "odoo-traceback-doctor demo",
    "license": "LGPL-3",
    "category": "Services",
    "depends": ["base", "web"],
    "data": [
        "security/library_security.xml",
        "security/ir.model.access.csv",
        "views/library_views.xml",
        "report/book_stats_report.xml",
    ],
    "demo": ["data/library_demo.xml"],
    "installable": True,
    "application": True,
}
