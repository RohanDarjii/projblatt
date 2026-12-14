from datetime import date
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase
from PIL import Image
from weasyprint import HTML as WeasyPrintHTML

from . import pdf_fonts
from .pdf_fonts import (
    DEFAULT_FONT_ID,
    DEFAULT_FONT_SIZE,
    DEFAULT_HYPHENATION,
    FONT_REGISTRY,
    validate_pdf_formatting_settings,
)
from .utils import PDFGenerator, _pdf_resource_fetcher
from .forms import ProjectSheetForm, RichTextTextarea
from .rich_text import RICH_TEXT_FIELDS, sanitize_rich_text
from .templatetags.custom_filters import linebreaks_no_hyphenation
from .views import export_project_pdf, view_project_pdf


class PDFFormattingSettingsTests(SimpleTestCase):
    def test_backward_compatible_defaults_and_allowlisted_fonts(self):
        defaults = validate_pdf_formatting_settings({})
        self.assertEqual(defaults.font_id, DEFAULT_FONT_ID)
        self.assertEqual(defaults.font_size, DEFAULT_FONT_SIZE)
        self.assertEqual(defaults.hyphenation, DEFAULT_HYPHENATION)

        for font in FONT_REGISTRY:
            with self.subTest(font=font.id):
                settings = validate_pdf_formatting_settings({"font": font.id})
                self.assertEqual(settings.font_family, font.family)
                self.assertEqual(settings.font_stack, font.css_stack)

    def test_font_size_bounds_and_rejects_non_numeric_values(self):
        self.assertEqual(validate_pdf_formatting_settings({"font_size": "8"}).font_size, 8)
        self.assertEqual(validate_pdf_formatting_settings({"font_size": "16"}).font_size, 16)
        for invalid_size in ("7", "17", "9pt", "12px", "12; color:red"):
            with self.subTest(size=invalid_size):
                self.assertEqual(
                    validate_pdf_formatting_settings(
                        {"font_size": invalid_size}
                    ).font_size,
                    DEFAULT_FONT_SIZE,
                )

    def test_rejects_untrusted_font_and_hyphenation_values(self):
        settings = validate_pdf_formatting_settings(
            {
                "font": 'Arial"; color: red; /*',
                "hyphenation": "1; color:red",
            }
        )
        self.assertEqual(settings.font_id, DEFAULT_FONT_ID)
        self.assertTrue(settings.hyphenation)
        self.assertNotIn("color", settings.font_stack)
        self.assertFalse(
            validate_pdf_formatting_settings({"hyphenation": "0"}).hyphenation
        )

    def test_description_filter_protects_urls_and_emails_without_unescaping_text(self):
        rendered = linebreaks_no_hyphenation(
            "Email team@example.de. Link https://example.de/Abwasserbehandlungsanlage.\n"
            "<script>alert(1)</script>"
        )
        self.assertIn('<span class="no-hyphen">team@example.de</span>', rendered)
        self.assertIn(
            '<span class="no-hyphen">https://example.de/Abwasserbehandlungsanlage.</span>',
            rendered,
        )
        self.assertIn("&lt;script&gt;", rendered)
        self.assertNotIn("<script>", rendered)

    def test_fontconfig_detection_reports_real_variants_and_fallbacks(self):
        inventory_output = "\n".join(
            (
                "Aptos\tRegular",
                "Aptos\tLight",
                "Aptos\tSemiBold",
                "Aptos\tBold",
                "Aptos\tItalic",
                "Aptos\tBold Italic",
                "DejaVu Sans\tBook",
                "DejaVu Serif\tBook",
                "DejaVu Sans Mono\tBook",
            )
        )

        def fontconfig_result(arguments):
            if arguments[0] == "fc-list":
                return inventory_output
            if arguments[-1] == "serif":
                return "DejaVu Serif"
            if arguments[-1] == "monospace":
                return "DejaVu Sans Mono"
            return "DejaVu Sans"

        pdf_fonts.refresh_font_availability_cache()
        with patch.object(pdf_fonts.time, "monotonic", return_value=1000), patch.object(
            pdf_fonts, "_run_fontconfig", side_effect=fontconfig_result
        ) as fontconfig:
            registry = {font["id"]: font for font in pdf_fonts.get_font_registry()}
            pdf_fonts.get_font_registry()

        aptos = registry["Aptos"]
        self.assertTrue(aptos["available"])
        self.assertEqual(aptos["supported_weights"], [300, 400, 600, 700])
        self.assertEqual(aptos["supported_styles"], ["italic", "normal"])
        self.assertFalse(registry["Arial"]["available"])
        self.assertEqual(registry["Arial"]["actual_fallback"], "DejaVu Sans")
        self.assertEqual(registry["Aptos Serif"]["actual_fallback"], "DejaVu Serif")
        self.assertEqual(
            registry["Aptos Mono"]["actual_fallback"], "DejaVu Sans Mono"
        )
        self.assertTrue(registry["Aptos Serif"]["css_stack"].endswith(", serif"))
        self.assertTrue(registry["Aptos Mono"]["css_stack"].endswith(", monospace"))
        self.assertEqual(
            sum(call.args[0][0] == "fc-list" for call in fontconfig.call_args_list),
            1,
        )
        pdf_fonts.refresh_font_availability_cache()


class RichTextSanitizationTests(SimpleTestCase):
    def test_empty_values_remain_empty(self):
        self.assertEqual(sanitize_rich_text(""), "")
        self.assertEqual(sanitize_rich_text("  \n "), "")
        self.assertEqual(sanitize_rich_text("<p><br></p>"), "")

    def test_legacy_plain_text_is_escaped_and_preserves_paragraph_breaks(self):
        rendered = sanitize_rich_text(
            "Einleitung <script>alert(1)</script>\nZeile zwei\n\nAbsatz zwei & mehr"
        )

        self.assertIn(
            "<p>Einleitung &lt;script&gt;alert(1)&lt;/script&gt;<br>Zeile zwei</p>",
            rendered,
        )
        self.assertIn("<p>Absatz zwei &amp; mehr</p>", rendered)
        self.assertNotIn("<script>", rendered)

    def test_nonbreaking_spaces_from_word_are_normalized(self):
        rendered = sanitize_rich_text(
            "<p>Die&nbsp;Kanal&#160;DN&#xA0;500&NonBreakingSpace;Alfter</p>"
        )

        self.assertEqual(rendered, "<p>Die Kanal DN 500 Alfter</p>")

    def test_semantic_lists_and_allowlisted_formatting_survive(self):
        rendered = sanitize_rich_text(
            '<p class="ql-align-center">Einleitung <strong>fett</strong></p>'
            "<ol><li>Erster Punkt<ul><li>Unterpunkt</li></ul></li>"
            "<li><em>Weiterer Punkt</em></li></ol>"
        )

        self.assertIn('<p class="ql-align-center">', rendered)
        self.assertIn("<strong>fett</strong>", rendered)
        self.assertIn("<ol><li>Erster Punkt<ul><li>Unterpunkt</li></ul></li>", rendered)
        self.assertIn("<em>Weiterer Punkt</em>", rendered)

    def test_unsafe_markup_and_unapproved_classes_are_removed(self):
        rendered = sanitize_rich_text(
            '<p onclick="alert(1)" class="ql-align-center evil">'
            'Sicher<script>alert(1)</script><img src="https://evil.example/x">'
            '<iframe src="https://evil.example"></iframe>'
            '<a href="javascript:alert(1)">Link</a></p>'
        )

        self.assertIn("Sicher", rendered)
        self.assertIn("Link", rendered)
        self.assertNotIn("onclick", rendered)
        self.assertNotIn("javascript:", rendered)
        self.assertNotIn("evil.example", rendered)
        self.assertNotIn("alert(1)", rendered)
        self.assertNotIn("evil", rendered)
        self.assertIn('class="ql-align-center"', rendered)

    def test_form_only_enhances_descriptive_fields_and_sanitizes_values(self):
        form = ProjectSheetForm(
            data={
                "performance_short": "<p>Leistungsübersicht</p>",
                "task_description": '<p onclick="alert(1)">Aufgabe</p>',
                "performance_description": "<ol><li>Leistung</li></ol>",
            }
        )

        for field_name in RICH_TEXT_FIELDS:
            with self.subTest(field=field_name):
                self.assertIsInstance(form.fields[field_name].widget, RichTextTextarea)
        self.assertNotIn("data-rich-text-editor", form.fields["client_info"].widget.attrs)
        form.is_valid()
        self.assertEqual(form.cleaned_data["task_description"], "<p>Aufgabe</p>")
        self.assertIn("<ol><li>Leistung</li></ol>", form.cleaned_data["performance_description"])

    def test_invalid_form_renders_sanitized_submitted_content_back_into_editor(self):
        submitted = '<p class="ql-align-right">Weiterbearbeiten</p>'
        form = ProjectSheetForm(data={"task_description": submitted})

        self.assertFalse(form.is_valid())
        self.assertEqual(
            form.fields["task_description"].widget.format_value(
                form["task_description"].value()
            ),
            submitted,
        )


class ProjectPDFViewTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.project = SimpleNamespace(project_title="Engineering project")

    def test_view_and_export_share_validated_settings_and_response_filename(self):
        for endpoint, disposition in (
            (view_project_pdf, "inline"),
            (export_project_pdf, "attachment"),
        ):
            request = self.factory.get(
                "/projects/4/pdf/",
                {"font": "Aptos", "font_size": "16", "hyphenation": "0"},
            )
            request.user = SimpleNamespace(is_authenticated=True)
            with self.subTest(disposition=disposition), patch(
                "projectsheets.views.get_object_or_404", return_value=self.project
            ), patch(
                "projectsheets.views.PDFGenerator.generate_pdf",
                return_value=b"%PDF-test",
            ) as generate_pdf:
                response = endpoint(request, pk=4)

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "application/pdf")
            self.assertEqual(
                response["Content-Disposition"],
                f'{disposition}; filename="engineering-project.pdf"',
            )
            self.assertEqual(
                generate_pdf.call_args.kwargs,
                {
                    "include_images": True,
                    "font_family": "Aptos",
                    "font_size": 16,
                    "hyphenation": False,
                },
            )

    def test_pdf_endpoints_use_defaults_without_query_parameters(self):
        request = self.factory.get("/projects/4/pdf/")
        request.user = SimpleNamespace(is_authenticated=True)
        with patch(
            "projectsheets.views.get_object_or_404", return_value=self.project
        ), patch(
            "projectsheets.views.PDFGenerator.generate_pdf",
            return_value=b"%PDF-test",
        ) as generate_pdf:
            response = view_project_pdf(request, pk=4)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            generate_pdf.call_args.kwargs,
            {
                "include_images": True,
                "font_family": DEFAULT_FONT_ID,
                "font_size": DEFAULT_FONT_SIZE,
                "hyphenation": DEFAULT_HYPHENATION,
            },
        )

    def test_pdf_endpoints_remain_login_protected(self):
        request = self.factory.get("/projects/4/pdf/")
        request.user = SimpleNamespace(is_authenticated=False)
        with patch("projectsheets.views.PDFGenerator.generate_pdf") as generate_pdf:
            response = view_project_pdf(request, pk=4)
        self.assertEqual(response.status_code, 302)
        generate_pdf.assert_not_called()


class PDFRenderingTests(SimpleTestCase):
    def _project(self, language):
        return SimpleNamespace(
            language=language,
            project_title="Wasserwirtschaft und Abwasserbehandlung",
            project_number="DE-100",
            object_name="Infrastrukturprojekt",
            client_info="Auftraggeber GmbH",
            partner_companies="Planung und Durchführung",
            country="Deutschland",
            location="Köln",
            date_from=date(2020, 1, 1),
            date_until=None,
            task_description="Die Planung der Abwasserbehandlungsanlage berücksichtigt "
            "sämtliche technischen Anforderungen.",
            performance_description="Durchführung und Überwachung der Arbeiten.",
            tech_value_text="Qualität und Nachhaltigkeit.",
            total_fee="100 EUR",
            images=SimpleNamespace(exists=lambda: False, all=lambda: []),
        )

    def test_template_uses_document_language_and_hyphenation_choice(self):
        for language in ("de", "en", "fr", "es"):
            project = self._project(language)
            with self.subTest(language=language), patch(
                "projectsheets.utils.HTML"
            ) as html:
                html.return_value.write_pdf.return_value = b"%PDF-test"
                PDFGenerator.generate_pdf(
                    project,
                    include_images=False,
                    font_family="Arial",
                    font_size=10,
                    hyphenation=False,
                )
                rendered_html = html.call_args.kwargs["string"]

            self.assertIn(f'<html lang="{language}">', rendered_html)
            self.assertIn(
                ".pdf-description p,\n.pdf-description li { hyphens: none; }",
                rendered_html,
            )
            self.assertIn("font-size: 10pt", rendered_html)
            self.assertIn('font-family: "Arial", "Liberation Sans"', rendered_html)

        with patch("projectsheets.utils.HTML") as html:
            html.return_value.write_pdf.return_value = b"%PDF-test"
            PDFGenerator.generate_pdf(
                self._project("de"),
                include_images=False,
                hyphenation=True,
            )
            rendered_html = html.call_args.kwargs["string"]
        self.assertIn(
            ".pdf-description p,\n.pdf-description li { hyphens: auto; }",
            rendered_html,
        )
        self.assertIn("hyphenate-limit-chars: 6 3 3", rendered_html)

    def test_technical_section_starts_at_top_of_new_page_for_large_text(self):
        project = self._project("de")
        project.performance_description = (
            "<p>" + "Leistung und Ausführung. " * 500 + "</p>"
        )

        with patch("projectsheets.utils.HTML") as html:
            html.return_value.write_pdf.return_value = b"%PDF-test"
            PDFGenerator.generate_pdf(
                project,
                include_images=False,
                font_size=12,
            )
            rendered_html = html.call_args.kwargs["string"]
            fetcher = html.call_args.kwargs["url_fetcher"]

        document = WeasyPrintHTML(
            string=rendered_html,
            url_fetcher=fetcher,
        ).render()
        header_positions = []
        for page_number, page in enumerate(document.pages):
            pending = [page._page_box]
            while pending:
                box = pending.pop()
                element = getattr(box, "element", None)
                if (
                    element is not None
                    and element.get("id") == "technical-section-start"
                ):
                    header_positions.append((page_number, box.position_y))
                    break
                pending.extend(getattr(box, "children", ()))

        self.assertEqual(len(header_positions), 1)
        page_number, header_y = header_positions[0]
        self.assertGreaterEqual(page_number, 2)
        self.assertLessEqual(header_y, 20 * 96 / 25.4 + 5)

    def test_semantic_rich_text_is_sanitized_and_rendered_in_pdf_template(self):
        project = self._project("de")
        project.task_description = (
            "<p>Einleitung</p><ol><li>Erster Punkt"
            "<ul><li><strong>Unterpunkt</strong></li></ul></li>"
            "<li>Zweiter Punkt</li></ol>"
            '<p class="ql-align-center"><u>Abschluss</u></p>'
            "<script>alert(1)</script>"
        )

        with patch("projectsheets.utils.HTML") as html:
            html.return_value.write_pdf.return_value = b"%PDF-test"
            PDFGenerator.generate_pdf(project, include_images=False)
            rendered_html = html.call_args.kwargs["string"]

        self.assertIn("<ol><li>Erster Punkt", rendered_html)
        self.assertIn("<ul><li><strong>Unterpunkt</strong></li></ul>", rendered_html)
        self.assertIn('<p class="ql-align-center"><u>Abschluss</u></p>', rendered_html)
        self.assertNotIn("alert(1)", rendered_html)

    def test_long_numbered_lists_flow_across_pdf_pages(self):
        project = self._project("de")
        list_items = "".join(
            f"<li>Leistung {number}: Planung und Ausführung der technischen Arbeiten.</li>"
            for number in range(1, 121)
        )
        project.task_description = f"<p>Einleitung.</p><ol>{list_items}</ol>"

        with patch("projectsheets.utils.HTML") as html:
            html.return_value.write_pdf.return_value = b"%PDF-test"
            PDFGenerator.generate_pdf(project, include_images=False)
            rendered_html = html.call_args.kwargs["string"]
            fetcher = html.call_args.kwargs["url_fetcher"]

        document = WeasyPrintHTML(
            string=rendered_html,
            url_fetcher=fetcher,
        ).render()
        self.assertGreater(len(document.pages), 2)
        self.assertTrue(document.write_pdf().startswith(b"%PDF"))

    def test_pdf_columns_stay_within_page_with_wide_main_image(self):
        project = self._project("de")
        image_buffer = BytesIO()
        Image.new("RGB", (2400, 100), "white").save(image_buffer, format="PNG")
        project.images = SimpleNamespace(
            exists=lambda: True,
            all=lambda: [
                SimpleNamespace(
                    image_data=image_buffer.getvalue(),
                    content_type="image/png",
                )
            ],
        )

        with patch("projectsheets.utils.HTML") as html:
            html.return_value.write_pdf.return_value = b"%PDF-test"
            PDFGenerator.generate_pdf(project, include_images=True)
            rendered_html = html.call_args.kwargs["string"]
            fetcher = html.call_args.kwargs["url_fetcher"]

        page = WeasyPrintHTML(
            string=rendered_html,
            url_fetcher=fetcher,
        ).render().pages[0]
        boxes = {"left": [], "right": []}

        def collect_columns(box):
            element = getattr(box, "element", None)
            classes = set(element.get("class", "").split()) if element is not None else set()
            for column in boxes:
                if column in classes and box.width > 0:
                    boxes[column].append(box)
            for child in getattr(box, "children", ()):
                collect_columns(child)

        collect_columns(page._page_box)
        left = max(boxes["left"], key=lambda box: box.width)
        right = max(boxes["right"], key=lambda box: box.width)
        page_right_margin = 18 * 96 / 25.4

        self.assertLessEqual(left.position_x + left.width, right.position_x)
        self.assertLessEqual(right.position_x + right.width, page.width - page_right_margin + 1)

    def test_pdf_resource_fetcher_rejects_external_and_local_urls(self):
        for url in ("https://example.com/image.png", "file:///etc/passwd"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                _pdf_resource_fetcher(url)

    def test_selected_settings_render_a_pdf_with_german_language_and_text(self):
        pdf_content = PDFGenerator.generate_pdf(
            self._project("de"),
            include_images=False,
            font_family="Aptos",
            font_size=16,
            hyphenation=True,
        )

        self.assertTrue(pdf_content.startswith(b"%PDF"))

    def test_available_sizes_and_representative_font_stacks_generate_pdfs(self):
        families = (
            "Aptos",
            "Aptos Display",
            "Aptos Narrow",
            "Arial",
            "Times New Roman",
            "Calibri",
            "Roboto",
            "Inter",
            "Open Sans",
            "Noto Sans",
            "Liberation Sans",
        )
        for family in families:
            with self.subTest(font=family):
                pdf_content = PDFGenerator.generate_pdf(
                    self._project("de"),
                    include_images=False,
                    font_family=family,
                    font_size=10,
                )
                self.assertTrue(pdf_content.startswith(b"%PDF"))

        for size in (9, 10, 12, 16):
            with self.subTest(font_size=size):
                pdf_content = PDFGenerator.generate_pdf(
                    self._project("de"),
                    include_images=False,
                    font_size=size,
                )
                self.assertTrue(pdf_content.startswith(b"%PDF"))
