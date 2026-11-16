"""The agent is shown at most MAX_ELEMENTS controls. Which ones, and whether it is told about the rest.

Runs 26-68 kept clicking "element 151" right after opening the Procurement menu. The portal's listings page
has 163 controls with that menu open; the list kept the first 150 in page order, and the submenu sits at the
end of the markup, so Sales Orders had no id and the agent guessed the next number. The pages below are small
copies of that situation, run in a real browser (the scan is JavaScript).
"""

import re
import tempfile
import unittest

try:
    from qa_agent.browser import MAX_ELEMENTS, Browser, _cut_note
    HAVE_PLAYWRIGHT = True
except ImportError:
    HAVE_PLAYWRIGHT = False


def listed_ids(observation: str) -> dict[int, str]:
    """{id: the rest of its line} for every element line of an observation."""
    return {int(m.group(1)): m.group(2) for m in re.finditer(r"^\[(\d+)\] (.*)$", observation, re.M)}


# 200 buttons stacked down the page (about 20 fit on screen), and a menu that is last in the markup but
# floats at the top of the screen, like a dropdown rendered at the end of <body>.
LONG_PAGE_WITH_MENU = (
    "<body style='margin:0'>"
    + "".join(f"<button style='display:block;height:40px'>Row {i}</button>" for i in range(1, 201))
    + "<div style='position:fixed;top:10px;right:10px;background:white'>"
      "<a href='#a'>Sales Orders</a><a href='#b'>Purchase Orders</a><a href='#c'>Shipments</a></div>"
      "<script>document.querySelector('a[href=\"#a\"]').onclick = () => { document.title = 'sales opened'; };</script>"
      "</body>")


@unittest.skipUnless(HAVE_PLAYWRIGHT, "playwright not installed")
class ElementCapTest(unittest.TestCase):
    def observe(self, html: str, tmp=None):
        self.b = Browser(tmp or tempfile.mkdtemp())
        self.b.__enter__()
        self.addCleanup(self.b.__exit__, None, None, None)
        self.b.page.set_content(html)
        return self.b.observe()

    def test_what_is_on_screen_is_listed_even_when_it_is_last_in_the_page(self):
        obs = self.observe(LONG_PAGE_WITH_MENU)
        ids = listed_ids(obs)
        self.assertEqual(len(ids), MAX_ELEMENTS)
        for name in ("Sales Orders", "Purchase Orders", "Shipments"):
            self.assertTrue(any(name in line for line in ids.values()), name)
        self.assertTrue(any("Row 1" in line for line in ids.values()))
        self.assertFalse(any('"Row 200"' in line for line in ids.values()))  # far below the fold: the one cut
        self.assertEqual(sorted(ids), list(range(1, MAX_ELEMENTS + 1)))      # ids stay 1..N with no gaps

    def test_page_order_is_kept_inside_the_list(self):
        ids = listed_ids(self.observe(LONG_PAGE_WITH_MENU))
        row1 = next(i for i, line in ids.items() if '"Row 1"' in line)
        row2 = next(i for i, line in ids.items() if '"Row 2"' in line)
        menu = next(i for i, line in ids.items() if "Sales Orders" in line)
        self.assertLess(row1, row2)
        self.assertLess(row2, menu)   # the menu is after the rows in the markup, so after them in the list

    def test_the_agent_is_told_when_the_list_is_not_the_whole_page(self):
        obs = self.observe(LONG_PAGE_WITH_MENU)
        self.assertIn("more elements below or beside the visible area are not listed", obs)
        self.assertIn("Do not guess ids", obs)
        listed = len(listed_ids(obs))
        self.assertIn(f"+{203 - listed} more", obs)  # 200 buttons + 3 links = 203 controls

    def test_an_id_from_the_list_works_for_an_element_that_used_to_be_cut(self):
        obs = self.observe(LONG_PAGE_WITH_MENU)
        sales = next(i for i, line in listed_ids(obs).items() if "Sales Orders" in line)
        self.assertEqual(self.b.execute("click", {"element_id": sales}), f"Clicked [{sales}]")
        self.assertEqual(self.b.page.title(), "sales opened")

    def test_a_small_page_is_listed_whole_with_no_note(self):
        obs = self.observe("<body><button>One</button><a href='#x'>Two</a></body>")
        self.assertEqual(len(listed_ids(obs)), 2)
        self.assertNotIn("not listed", obs)

    def test_the_note_says_so_when_even_the_screen_holds_more_than_the_list(self):
        crowded = "<body style='margin:0'>" + "".join(
            "<button style='width:20px;height:20px;padding:0'>x</button>" for _ in range(300)) + "</body>"
        obs = self.observe(crowded)
        self.assertEqual(len(listed_ids(obs)), MAX_ELEMENTS)
        self.assertIn(f"{300 - MAX_ELEMENTS} of them on screen", obs)   # all 300 are on screen, MAX_ELEMENTS are listed

    def test_note_wording(self):
        self.assertEqual(_cut_note(0, 0), "")
        self.assertIn("Scroll to reach them", _cut_note(13, 0))
        self.assertIn("5 of them on screen", _cut_note(7, 5))


if __name__ == "__main__":
    unittest.main()
