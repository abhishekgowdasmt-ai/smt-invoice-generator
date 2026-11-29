"""Public inquiry email rendering tests; no email provider is called."""
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import inquiry_email


class InquiryEmailRenderingTests(unittest.TestCase):
    def test_html_is_escaped_and_multiline_details_remain_readable(self):
        subject, content = inquiry_email.render_inquiry_email({
            "name": '<img src=x onerror="alert(1)">',
            "email": "traveler@example.com",
            "phone": "+91 9000000000",
            "company": "<script>bad()</script>",
            "service_type": "Outstation",
            "employee_count": 0,
            "details": "Pickup: Bengaluru\nDrop: Mysuru <b>unsafe</b>",
        })
        self.assertNotIn('<img src=x', content)
        self.assertNotIn('<script>', content)
        self.assertIn("&lt;img", content)
        self.assertIn("&lt;script&gt;bad()&lt;/script&gt;", content)
        self.assertIn("Pickup: Bengaluru<br>Drop: Mysuru &lt;b&gt;unsafe&lt;/b&gt;", content)
        self.assertNotIn("\r", subject)
        self.assertNotIn("\n", subject)

    def test_header_text_strips_control_lines(self):
        subject, _ = inquiry_email.render_inquiry_email({
            "company": "Fleet\r\nBcc: attacker@example.com",
            "service_type": "Outstation",
        })
        self.assertEqual(subject, "New SMT Quote Inquiry: Fleet Bcc: attacker@example.com - Outstation")


if __name__ == "__main__":
    unittest.main()
