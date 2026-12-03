from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from todo.http import make_server


class BrowserFunctionEvidenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        static = Path(__file__).resolve().parents[1] / "static"
        self.server = make_server("127.0.0.1", 0, root / "browser.sqlite3", static)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.tmp.cleanup()

    def test_FL_browser_real_user_flow(self) -> None:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            context = browser.new_context()
            page = context.new_page()
            page.goto(self.base_url)

            page.get_by_placeholder("What needs doing?").fill("Browser todo")
            page.get_by_role("button", name="Add").click()
            expect(page.get_by_text("Browser todo")).to_be_visible()

            checkbox = page.get_by_role("checkbox")
            checkbox.check()
            expect(checkbox).to_be_checked()
            checkbox.uncheck()
            expect(checkbox).not_to_be_checked()

            page.once("dialog", lambda dialog: dialog.accept("Edited in browser"))
            page.get_by_role("button", name="Edit").click()
            expect(page.get_by_text("Edited in browser")).to_be_visible()

            page.get_by_role("button", name="Delete").click()
            expect(page.get_by_text("Edited in browser")).to_have_count(0)

            target = "Deleted in the other tab"
            normal = "Still available"
            untouched = "Untouched todo"
            for title in (target, normal, untouched):
                page.get_by_placeholder("What needs doing?").fill(title)
                page.get_by_role("button", name="Add").click()
                expect(page.get_by_text(title, exact=True)).to_be_visible()

            list_url = f"{self.base_url}/api/todos"
            before = context.request.get(list_url).json()
            target_id = next(todo["id"] for todo in before if todo["title"] == target)
            target_url = f"{list_url}/{target_id}"
            other_tab = context.new_page()
            other_tab.goto(self.base_url)
            other_row = other_tab.get_by_role("listitem").filter(has_text=target)
            with other_tab.expect_response(
                lambda response: response.url == target_url and response.request.method == "DELETE"
            ) as deletion:
                other_row.get_by_role("button", name="Delete").click()
            self.assertEqual(deletion.value.status, 204)
            expect(other_row).to_have_count(0)

            stale_row = page.get_by_role("listitem").filter(has_text=target)
            stale_checkbox = stale_row.get_by_role("checkbox")
            expect(stale_checkbox).not_to_be_checked()
            refresh_statuses = []

            def record_refresh(response):
                if response.url == list_url and response.request.method == "GET":
                    refresh_statuses.append(response.status)

            page.on("response", record_refresh)
            with page.expect_response(
                lambda response: response.url == target_url and response.request.method == "PATCH"
            ) as rejected_completion:
                stale_checkbox.click()
            self.assertEqual(rejected_completion.value.status, 404)
            self.assertEqual(rejected_completion.value.request.post_data_json, {"completed": True})
            alert = page.get_by_role("alert")
            expect(alert).to_have_text("todo not found")
            expect(stale_row).to_have_count(0)
            self.assertEqual(refresh_statuses, [200])
            page.remove_listener("response", record_refresh)
            expect(alert).to_have_text("todo not found")

            remaining = [todo for todo in before if todo["id"] != target_id]
            self.assertEqual(context.request.get(list_url).json(), remaining)
            normal_id = next(todo["id"] for todo in remaining if todo["title"] == normal)
            normal_checkbox = page.get_by_role("checkbox", name=f"Mark {normal} complete")
            with page.expect_response(
                lambda response: response.url == f"{list_url}/{normal_id}" and response.request.method == "PATCH"
            ) as completion:
                normal_checkbox.click()
            self.assertEqual(completion.value.status, 200)
            expect(normal_checkbox).to_be_checked()
            expect(page.get_by_role("checkbox", name=f"Mark {untouched} complete")).not_to_be_checked()
            self.assertEqual(
                context.request.get(list_url).json(),
                [{**todo, "completed": True} if todo["id"] == normal_id else todo for todo in remaining],
            )

            browser.close()


if __name__ == "__main__":
    unittest.main()
