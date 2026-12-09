import json
import os
import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import (
    ChatbotQuery,
    CollegeDocument,
    DetailImage,
    InventoryItem,
    PlacementSummary,
)
from .utils import load_logs_from_excel, log_interaction_to_excel
from .views import NOT_FOUND_MESSAGE


def make_pdf(text):
    """Build a tiny one-page text PDF (no extra libraries needed)."""
    stream = f"BT /F1 12 Tf 50 750 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)
    return out


class AiraFunctionalTests(TestCase):
    def setUp(self):
        _clear = __import__("aira_app.views", fromlist=["_clear_answer_cache"])._clear_answer_cache
        _clear()
        User = get_user_model()
        User.objects.create_user("admin", password="adminpass", is_staff=True, is_superuser=True)
        User.objects.create_user("kiosk", password="kioskpass")
        self.client = Client()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.temp_log_path = os.path.join(self.temp_dir.name, "test_query_log.xlsx")

        self.log_patcher = patch(
            "aira_app.utils.get_log_file_path",
            return_value=self.temp_log_path,
        )
        self.log_patcher.start()

        self.q1 = ChatbotQuery.objects.create(
            query="which are the programs offered, courses offered, list of courses",
            response="MBITS offers B.Tech in CSE, ECE, EEE, ME, CE and M.Tech programs.",
        )
        self.inv1 = InventoryItem.objects.create(
            name="Digital Projector",
            category="ELECTRONICS",
            quantity=4,
            location="Seminar Hall",
            notes="Epson HD",
        )
        self.placement = PlacementSummary.objects.create(
            total_offers=42,
            highest_package="₹12 LPA",
            average_package="₹4.5 LPA",
            top_recruiters="TCS, Infosys, EY",
        )

    def tearDown(self):
        self.log_patcher.stop()
        self.temp_dir.cleanup()

    def _login_admin(self):
        return self.client.post(reverse("login"), {"username": "admin", "password": "adminpass"})

    def _login_user(self):
        return self.client.post(reverse("login"), {"username": "kiosk", "password": "kioskpass"})

    def test_auth_and_role_guards(self):
        self.assertRedirects(self.client.get(reverse("home")), reverse("login"))
        self.assertRedirects(self.client.get(reverse("userhome")), reverse("login"))

        resp = self.client.post(reverse("login"), {"username": "bad", "password": "bad"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Invalid username or password")

        resp = self._login_user()
        self.assertRedirects(resp, reverse("userhome"))
        self.assertRedirects(self.client.get(reverse("home")), reverse("userhome"))
        self.assertRedirects(self.client.get(reverse("query_list")), reverse("userhome"))
        self.assertRedirects(self.client.get(reverse("analytics")), reverse("userhome"))

        self.assertRedirects(self.client.get(reverse("logout")), reverse("login"))
        self.assertRedirects(self.client.get(reverse("userhome")), reverse("login"))

        resp = self._login_admin()
        self.assertRedirects(resp, reverse("home"))
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)
        self.assertEqual(self.client.get(reverse("userhome")).status_code, 200)

    def test_all_templates_render_cleanly_without_raw_css(self):
        self._login_admin()
        routes = [
            reverse("home"),
            reverse("query_list"),
            reverse("add_query"),
            reverse("edit_query", args=[self.q1.pk]),
            reverse("analytics"),
            reverse("userhome"),
            reverse("announcements"),
            reverse("placement"),
            reverse("add_details"),
            reverse("inventory_view"),
            reverse("add_inventory"),
            reverse("edit_inventory", args=[self.inv1.pk]),
            reverse("inventory_details"),
            reverse("edit_placement_summary"),
            reverse("document_list"),
            reverse("add_document"),
        ]
        for url in routes:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Failed rendering {url}")
            html = resp.content.decode("utf-8")
            self.assertNotIn("</style>", html, f"Orphan </style> found in {url}")
            self.assertIn("aira-dark.css", html, f"Dark theme CSS missing in {url}")

    def test_login_page_is_skipped_when_already_signed_in(self):
        self._login_admin()
        self.assertRedirects(self.client.get(reverse("login")), reverse("home"))
        self.client.logout()
        resp = self.client.get(reverse("login"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("aira-dark.css", resp.content.decode())

    def test_query_crud_and_duplicate_protection(self):
        self._login_admin()

        resp = self.client.post(
            reverse("add_query"),
            {"query": "library timings", "response": "8 AM to 6 PM"},
        )
        self.assertRedirects(resp, reverse("query_list"))
        self.assertTrue(ChatbotQuery.objects.filter(query="library timings").exists())

        resp = self.client.post(
            reverse("add_query"),
            {"query": "Library Timings", "response": "Dup"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "The query already exists.")

        resp = self.client.get(reverse("query_list"), {"search": "library"})
        self.assertContains(resp, "8 AM to 6 PM")

        q_lib = ChatbotQuery.objects.get(query="library timings")
        resp = self.client.post(
            reverse("edit_query", args=[q_lib.pk]),
            {"query": "library hours", "response": "8 AM to 7 PM"},
        )
        self.assertRedirects(resp, reverse("query_list"))
        q_lib.refresh_from_db()
        self.assertEqual(q_lib.response, "8 AM to 7 PM")

        resp = self.client.get(reverse("delete_query", args=[q_lib.pk]))
        self.assertRedirects(resp, reverse("query_list"))
        self.assertFalse(ChatbotQuery.objects.filter(pk=q_lib.pk).exists())

    @patch("aira_app.views.query_vector_db_with_scores")
    @patch("aira_app.views._call_groq_llama", return_value="")
    def test_sql_first_then_chromadb_rag_then_not_found(self, mock_llama, mock_chroma):
        self._login_user()

        # 1. SQL match (ChatbotQuery) — should NOT hit ChromaDB
        resp = self.client.post(
            reverse("ask_gemini"),
            data=json.dumps({"query": "what are the courses offered here?", "lang": "en"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["source"], "db")
        self.assertIn("B.Tech", resp.json()["answer"])
        mock_chroma.assert_not_called()

        # 2. SQL match (PlacementSummary)
        resp = self.client.post(
            reverse("ask_gemini"),
            data=json.dumps({"query": "what is the highest package in placements?", "lang": "en"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["source"], "db")
        self.assertIn("₹12 LPA", resp.json()["answer"])

        # 3. SQL match (InventoryItem)
        resp = self.client.post(
            reverse("ask_gemini"),
            data=json.dumps({"query": "where is the digital projector?", "lang": "en"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["source"], "db")
        self.assertIn("Seminar Hall", resp.json()["answer"])

        # 4. Not in SQL -> checks ChromaDB -> Llama 3.1 formulates answer
        mock_chroma.return_value = [
            {"document": "CS301 Operating Systems covers processes, threads, scheduling.", "title": "CS Syllabus", "distance": 0.42}
        ]
        mock_llama.return_value = "CS301 Operating Systems covers processes, threads, and CPU scheduling."
        resp = self.client.post(
            reverse("ask_gemini"),
            data=json.dumps({"query": "what does CS301 operating systems cover?", "lang": "en"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["source"], "rag")
        self.assertIn("Operating Systems", resp.json()["answer"])
        mock_chroma.assert_called()

        # 5. Neither SQL nor ChromaDB has data -> returns NOT_FOUND_MESSAGE
        mock_chroma.return_value = []
        resp = self.client.post(
            reverse("ask_gemini"),
            data=json.dumps({"query": "how to bake a pepperoni pizza at home?", "lang": "en"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["source"], "none")
        self.assertEqual(resp.json()["answer"], NOT_FOUND_MESSAGE)

        # Verify Excel log recorded all 5 queries (4 matched, 1 unmatched)
        logs = load_logs_from_excel()
        self.assertEqual(len(logs), 5)
        self.assertEqual(sum(1 for l in logs if l["matched"]), 4)
        self.assertEqual(sum(1 for l in logs if not l["matched"]), 1)

    def test_analytics_filters(self):
        log_interaction_to_excel("courses offered", "courses offered", "B.Tech...")
        log_interaction_to_excel("random unknown query", "", NOT_FOUND_MESSAGE)

        self._login_admin()
        resp = self.client.get(reverse("analytics"), {"status": "all", "period": "daily"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["total_queries"], 2)
        self.assertEqual(resp.context["matched_count"], 1)
        self.assertEqual(resp.context["unmatched_count"], 1)

        resp_m = self.client.get(reverse("analytics"), {"status": "matched", "period": "weekly"})
        self.assertEqual(resp_m.context["total_queries"], 1)

    def test_inventory_and_placement_crud(self):
        self._login_admin()

        resp = self.client.post(
            reverse("add_inventory"),
            {
                "name": "Oscilloscope",
                "category": "LAB",
                "quantity": "6",
                "location": "ECE Lab",
                "notes": "Tektronix",
            },
        )
        self.assertRedirects(resp, reverse("inventory_view"))

        resp = self.client.get(reverse("inventory_view"), {"search": "ECE Lab"})
        self.assertContains(resp, "Oscilloscope")
        resp_u = self.client.get(reverse("inventory_details"), {"search": "Tektronix"})
        self.assertContains(resp_u, "Oscilloscope")

        resp = self.client.post(
            reverse("edit_placement_summary"),
            {
                "total_offers": "55",
                "highest_package": "₹15 LPA",
                "average_package": "₹5.2 LPA",
                "top_recruiters": "TCS, Google, EY",
            },
        )
        self.assertEqual(resp.status_code, 200)
        resp_p = self.client.get(reverse("placement"))
        self.assertContains(resp_p, "₹15 LPA")
        self.assertContains(resp_p, "55")

    def test_document_validation_and_search(self):
        self._login_admin()

        bad_file = SimpleUploadedFile("notes.txt", b"hello", content_type="text/plain")
        resp = self.client.post(
            reverse("add_document"),
            {"title": "Bad File", "pdf_file": bad_file},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Only PDF files")

        CollegeDocument.objects.create(title="Academic Calendar 2026", pdf_file="pdfs/cal.pdf", extracted_text="Term starts")
        resp = self.client.get(reverse("document_list"), {"search": "Calendar"})
        self.assertContains(resp, "Academic Calendar 2026")


class MatchingTests(TestCase):
    """The trained Q&A matcher must find real matches and refuse look-alikes."""

    def setUp(self):
        from .views import _clear_answer_cache

        _clear_answer_cache()
        rows = [
            ("where is the cafeteria", "Left turn."),
            ("where is the lift, direction, reach", "Right turn."),
            ("where is the principal office, directions, direction, reach", "Next to the lobby."),
            ("which are the programs offered, courses offered, list of courses", "BTech, MCA."),
            ("which are the pg courses available, list of pg courses", "MTech."),
            ("Who is the head of the department (hod) of computer science and engineering (cse)", "Prof. A"),
            ("Who is the head of the department (hod) of civil engineering (ce)", "Prof. B"),
            ("what is the mission of mbits college", "Mission text."),
            ("tell about this college, tell about mbits", "College intro."),
        ] + [(f"where is the room{i}, directions, direction, reach", "x") for i in range(5)] \
          + [(f"filler topic number{i}, extra{i}", "x") for i in range(12)]
        for q, a in rows:
            ChatbotQuery.objects.create(query=q, response=a)

    def match(self, q):
        from .views import _match_chatbot_candidates

        _, pairs = _match_chatbot_candidates(q)
        return pairs[0].response if pairs else None

    def test_finds_the_right_answer(self):
        self.assertEqual(self.match("where is the cafeteria"), "Left turn.")
        self.assertEqual(self.match("directions to the cafeteria"), "Left turn.")
        self.assertEqual(self.match("what courses do you offer"), "BTech, MCA.")
        self.assertEqual(self.match("list of pg courses"), "MTech.")
        self.assertEqual(self.match("who is the hod of cse"), "Prof. A")
        self.assertEqual(self.match("mission of the college"), "Mission text.")
        self.assertEqual(self.match("tell me about this college"), "College intro.")

    def test_generic_words_do_not_cause_wrong_answers(self):
        for q in ("where is the library", "directions to the library", "where is the physics lab",
                  "who is the hod of physics", "how to bake a pizza"):
            self.assertIsNone(self.match(q), q)


@override_settings(AIRA_INDEX_IN_BACKGROUND=False, EMBEDDING_BACKEND="hash", CHROMA_MAX_DISTANCE=1.7)
class PdfToChromaTests(TestCase):
    """PDF upload -> text extraction -> ChromaDB -> RAG answer (real ChromaDB, offline embeddings)."""

    def setUp(self):
        from . import vector_store
        from .views import _clear_answer_cache

        self.tmp = tempfile.TemporaryDirectory()
        self.override = override_settings(
            CHROMA_DB_DIR=os.path.join(self.tmp.name, "chroma"),
            MEDIA_ROOT=os.path.join(self.tmp.name, "media"),
        )
        self.override.enable()
        vector_store.reset_vector_store()
        _clear_answer_cache()
        User = get_user_model()
        User.objects.create_user("admin", password="adminpass", is_staff=True, is_superuser=True)
        self.client = Client()
        self.client.login(username="admin", password="adminpass")
        self.log_patcher = patch("aira_app.utils.get_log_file_path", return_value=os.path.join(self.tmp.name, "log.xlsx"))
        self.log_patcher.start()

    def tearDown(self):
        from . import vector_store

        self.log_patcher.stop()
        vector_store.reset_vector_store()
        self.override.disable()
        self.tmp.cleanup()

    def upload(self, title, text, name="doc.pdf"):
        return self.client.post(
            reverse("add_document"),
            {"title": title, "pdf_file": SimpleUploadedFile(name, make_pdf(text), content_type="application/pdf")},
        )

    def test_upload_indexes_into_chroma_and_answers_from_it(self):
        from . import vector_store

        resp = self.upload("Hostel Rules", "The hostel curfew is nine thirty in the evening for all residents")
        self.assertRedirects(resp, reverse("document_list"))
        doc = CollegeDocument.objects.get()
        self.assertEqual(doc.status, "indexed")
        self.assertGreaterEqual(doc.chunk_count, 1)
        self.assertEqual(vector_store.vector_store_status()["chunks"], doc.chunk_count)

        # nothing in MySQL matches -> ChromaDB -> Groq formulates the answer
        with patch("aira_app.views._call_groq_llama", return_value="The curfew is 9:30 PM.") as llm:
            from .views import resolve_aira_query

            answer, source, matched, _ = resolve_aira_query("what is the hostel curfew time for residents", "en")
        self.assertEqual(source, "rag")
        self.assertEqual(matched, "Hostel Rules")
        self.assertIn("9:30", answer)
        self.assertIn("curfew", llm.call_args[0][0])  # the retrieved excerpt was given to the LLM

    def test_duplicate_pdf_is_rejected_and_delete_removes_chunks(self):
        from . import vector_store

        self.upload("First", "Library membership costs five hundred rupees per year")
        dup = self.upload("Same file again", "Library membership costs five hundred rupees per year", "copy.pdf")
        self.assertEqual(dup.status_code, 200)
        self.assertContains(dup, "already uploaded")
        self.assertEqual(CollegeDocument.objects.count(), 1)

        doc = CollegeDocument.objects.get()
        self.client.post(reverse("delete_document", args=[doc.pk]))
        self.assertEqual(CollegeDocument.objects.count(), 0)
        self.assertEqual(vector_store.vector_store_status()["chunks"], 0)

    def test_pdf_without_text_is_reported_not_silently_ignored(self):
        self.upload("Blank", "")
        doc = CollegeDocument.objects.get()
        self.assertEqual(doc.status, "no_text")
        self.assertIn("No selectable text", doc.status_message)

    def test_fake_pdf_is_rejected(self):
        resp = self.client.post(reverse("add_document"), {
            "title": "x", "pdf_file": SimpleUploadedFile("evil.pdf", b"not a pdf at all"),
        })
        self.assertContains(resp, "not a valid PDF")
        self.assertEqual(CollegeDocument.objects.count(), 0)


class PipelineOrderTests(TestCase):
    def setUp(self):
        from .views import _clear_answer_cache

        _clear_answer_cache()
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = patch("aira_app.utils.get_log_file_path", return_value=os.path.join(self.tmp.name, "l.xlsx"))
        self.patch.start()
        for i in range(10):
            ChatbotQuery.objects.create(query=f"filler{i}, other{i}", response="x")
        ChatbotQuery.objects.create(query="where is the cafeteria", response="Take a left.")
        ChatbotQuery.objects.create(query="library membership fee, fine rules", response="Rs 500 a year.")

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    @patch("aira_app.views.query_vector_db_with_scores", return_value=[])
    @patch("aira_app.views._call_groq_llama", return_value="")
    def test_mysql_first_and_nothing_found_is_not_cached(self, llm, chroma):
        from .views import resolve_aira_query

        answer, source, _, _ = resolve_aira_query("where is the cafeteria", "en")
        self.assertEqual((source, answer), ("db", "Take a left."))
        chroma.assert_not_called()

        answer, source, _, _ = resolve_aira_query("tell me about quantum gardening", "en")
        self.assertEqual((source, answer), ("none", NOT_FOUND_MESSAGE))
        self.assertEqual(chroma.call_count, 1)
        resolve_aira_query("tell me about quantum gardening", "en")
        self.assertEqual(chroma.call_count, 2)  # "not found" answers are never cached

    @patch("aira_app.views.query_vector_db_with_scores")
    @patch("aira_app.views._call_groq_llama")
    def test_llm_says_not_found_for_a_loose_mysql_match_continues_to_chroma(self, llm, chroma):
        from .views import resolve_aira_query

        chroma.return_value = [{"document": "The canteen opens at 8.", "title": "Handbook", "page": 3, "distance": 0.3}]
        llm.side_effect = ["NOT_FOUND", "The canteen opens at 8 AM."]
        answer, source, matched, _ = resolve_aira_query("membership rules", "en")
        self.assertEqual(llm.call_count, 2)  # 1st: loose MySQL match rejected, 2nd: RAG answer
        self.assertEqual(source, "rag")
        self.assertEqual(answer, "The canteen opens at 8 AM.")


class BulkUploadAndLoginTests(TestCase):
    def setUp(self):
        User = get_user_model()
        User.objects.create_user("admin", password="adminpass", is_staff=True, is_superuser=True)
        self.client = Client()
        self.client.login(username="admin", password="adminpass")

    def test_long_trained_question_is_stored(self):
        long_query = ", ".join(f"phrase number {i}" for i in range(60))  # > 255 characters
        self.client.post(reverse("add_query"), {"query": long_query, "response": "ok"})
        self.assertEqual(ChatbotQuery.objects.get().query, long_query)

    def test_bulk_upload_queries_and_inventory_from_excel(self):
        import io

        from openpyxl import Workbook

        def xlsx(rows):
            wb = Workbook()
            for r in rows:
                wb.active.append(r)
            buf = io.BytesIO()
            wb.save(buf)
            return SimpleUploadedFile("data.xlsx", buf.getvalue())

        resp = self.client.post(reverse("bulk_upload_queries"), {"file": xlsx([
            ["query", "response"], ["bus timings, when does the bus leave", "8 AM"], ["", "no query"],
            ["bus timings, when does the bus leave", "duplicate"],
        ])})
        self.assertContains(resp, "1 new question")
        self.assertEqual(ChatbotQuery.objects.count(), 1)

        resp = self.client.post(reverse("bulk_upload_inventory"), {"file": xlsx([
            ["name", "category", "quantity", "location", "notes"],
            ["Marker", "stationery", 40, "Store", ""], ["Oscilloscope", "Lab Equipment", 6, "ECE Lab", "x"],
            ["Marker", "STATIONERY", 55, "Store", ""],
        ])})
        self.assertContains(resp, "2 item(s) added, 1 updated")
        self.assertEqual(InventoryItem.objects.get(name="Marker").quantity, 55)
        self.assertEqual(InventoryItem.objects.get(name="Oscilloscope").category, "LAB")

        for name in ("bulk_queries_template", "bulk_inventory_template"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_login_page_has_logo_and_form(self):
        self.client.logout()
        html = self.client.get(reverse("login")).content.decode()
        self.assertIn("auth-logo", html)
        self.assertIn('name="username"', html)
        self.assertIn('name="password"', html)
        self.assertNotIn("cdnjs.cloudflare.com", html)  # works offline
